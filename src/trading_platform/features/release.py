"""Daily local release builder for validated IEX backfill. No network clients."""

import json
import resource
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime

from trading_platform.market_data.events import BarEvent, Row, digest, encode
from trading_platform.market_data.quality import session
from trading_platform.storage.lake import Lake, Local, Spool, available
from trading_platform.storage.research import Research

from .engine import Engine
from .gold import Gold
from .history import (
    BASE,
    CONFIG,
    START,
    aggregate,
    calendar,
    inventory,
    minutes,
    settings,
)
from .registry import load


def ordered(rows: list[BarEvent]) -> Iterator[tuple[datetime, BarEvent]]:
    """Match Phase 1 DuckDB tie ordering for a single symbol."""
    for b in sorted(rows, key=lambda e: (available(e, False), e.timestamp, e.event_id)):
        yield available(b, False), b


def materialize(task: tuple[str, list[tuple[date, list[Row]]], str]) -> Row:
    """Verify one symbol, warm prior sessions and checkpoint immutable daily outputs.

    Parameters
    ----------
    task : tuple
        Symbol, ordered source partition descriptors and logical series ID.
    """
    symbol, parts, parent = task
    t = time.monotonic()
    c = settings().model_copy(
        update={"symbols": (symbol,), "spool": BASE / "spool" / symbol}
    )
    cfg = load(CONFIG)
    lake = Lake(c, Local(c.root))
    reader = Research(lake)
    spool = Spool(lake)
    gold = Gold(lake, cfg)
    spool.flush()
    gold.flush()
    engine = Engine(cfg, parent, (symbol,))
    folder = BASE / cfg.fingerprint / symbol
    folder.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    outstanding = [
        i for i, (day, _) in enumerate(parts) if not (folder / f"{day}.json").exists()
    ]
    if not outstanding:
        return {"symbol": symbol, "skipped": len(parts)}
    first = max(0, min(outstanding) - 45)
    for day, objects in parts[first:]:
        stamp = folder / f"{day}.json"
        checksum = digest(encode(sorted(p["sha256"] for p in objects)).encode())
        if stamp.exists() and json.loads(stamp.read_text())["input"] != checksum:
            raise ValueError("Changed input requires new version")
        rows = minutes(reader, objects)
        span = session(day)
        if not span or not rows:
            raise ValueError(f"Missing {symbol} {day}")
        a, b = aggregate(rows, 300), aggregate(rows, 900)
        if not stamp.exists():
            spool.append([(e, False) for e in a + b])
            spool.flush()
        features = []
        for at, event in ordered(rows + a + b):
            result = engine.push(at, event)
            if result is None:
                raise ValueError("Rejected bar")
            if day >= START:
                features.append(result)
        if stamp.exists():
            continue
        if features:
            if any(
                not x.warm
                or x.values["spread"] is not None
                or x.values["trade_vwap"] is not None
                for x in features
            ):
                raise ValueError("Readiness or liquidity error")
            gold.save(features)
        expected = int((span[1] - span[0]).total_seconds() / 60)
        missing = sorted(
            set(range(expected))
            - {int((x.timestamp - span[0]).total_seconds() / 60) for x in rows}
        )
        report: Row = {
            "symbol": symbol,
            "day": day,
            "input": checksum,
            "warmup": day < START,
            "missing_offsets": missing,
            "expected": expected,
            "rows": [len(rows), len(a), len(b)],
            "features": len(features),
            "ready": sum(f.quality == "ready" for f in features),
            "digest": digest(b"".join(x.model_dump_json().encode() for x in features)),
        }
        Local(folder).put(stamp.name, encode(report).encode())
        counts["days"] += 1
        counts["features"] += len(features)
        if counts["days"] % 25 == 0:
            print(symbol, day, counts["features"], flush=True)
    engine.close()
    return {
        "symbol": symbol,
        **counts,
        "seconds": round(time.monotonic() - t, 2),
        "rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "cpu": time.process_time(),
    }


def build_local(workers: int = 5) -> None:
    """Refuse missing sessions and split independent watchlist state across local CPUs."""
    c = settings()
    index = inventory(Lake(c, Local(c.root)))
    cfg = load(CONFIG)
    dates = calendar(datetime.now(UTC))
    parent = "iex-raw-2026-" + cfg.fingerprint[:16]
    tasks = []
    for s in c.symbols:
        if any(not index.get((day, s)) for day in dates):
            raise ValueError(f"Missing session for {s}")
        groups = sorted(
            (day, v) for (day, sym), v in index.items() if sym == s and day <= dates[-1]
        )
        tasks.append((s, groups, parent))
    t = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        stats = list(pool.map(materialize, tasks))
    print(encode({"parent": parent, "workers": stats, "elapsed": time.monotonic() - t}))


if __name__ == "__main__":
    build_local()
