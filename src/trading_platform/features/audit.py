"""Local historical quality audit, pinned exports and representative replay checks."""

import asyncio
import json
import resource
import time
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import numpy as np
import talib as ta

from trading_platform.market_data.events import BarEvent, Row, digest, encode
from trading_platform.market_data.replay import Replay
from trading_platform.storage.lake import Lake, Local
from trading_platform.storage.research import Research

from .engine import Engine
from .gold import Gold
from .history import BASE, CONFIG, START, calendar, settings, tags
from .registry import load

REPORT = Path("reports/history")
SAMPLE = (
    ("AAPL", date(2026, 1, 2)),
    ("AMD", date(2026, 11, 27)),
    ("SPY", date(2026, 12, 11)),
)


def progress() -> list[Row]:
    """Require a checkpoint and warm feature outputs for each requested instrument-day."""
    c = settings()
    root = BASE / load(CONFIG).fingerprint
    days = calendar(datetime.now(UTC))
    rows = []
    for s in c.symbols:
        for day in days:
            if day < START:
                continue
            record = json.loads((root / s / f"{day}.json").read_text())
            if (
                not record["features"]
                or record["features"] != record["ready"]
                or record["features"] != sum(record["rows"])
            ):
                raise ValueError("Missing feature outputs")
            rows.append(record)
    return rows


async def replay(symbol: str, day: date) -> Row:
    """Rebuild a sample session from Silver, comparing the saved daily hash and TA-Lib."""
    cfg = load(CONFIG)
    c = settings().model_copy(update={"symbols": (symbol,), "end": day})
    lake = Lake(c, Local(c.root))
    r = Research(lake)
    parts = r.select(lake.parts())
    dates = sorted({tags(p)[0] for p in parts})
    recent = set(dates[-8:])
    tail = set(dates[-47:])
    use = [
        p
        for p in parts
        if tags(p)[0] in recent
        or tags(p)[0] in tail
        and ("/bars_15m/" in p["key"] or "/bars_5m/" in p["key"])
    ]
    engine = Engine(cfg, "iex-raw-2026-" + cfg.fingerprint[:16], (symbol,))
    replay = Replay(0)
    t = time.monotonic()
    out = []
    prices: list[float] = []
    checked = 0
    async for b in replay.play(r.events(use)):
        if not isinstance(b, BarEvent) or not replay.time:
            raise ValueError("Unexpected replay input")
        row = engine.push(replay.time, b)
        if not row:
            raise ValueError("Replay rejected")
        if b.timeframe == 60:
            prices.append(float(b.close))
        if b.timestamp.date() == day:
            out.append(row.model_dump_json().encode())
            if len(out) == 1 and engine.push(replay.time, b) is not None:
                raise ValueError("Duplicate accepted")
            if b.timeframe == 60:
                vec = np.asarray(prices[-cfg.buffer :])
                for name, ref in (
                    ("rsi", ta.RSI(vec, 14)),
                    ("ema_200", ta.EMA(vec, 200)),
                    ("macd", ta.MACD(vec)[0]),
                ):
                    if not np.isclose(
                        row.consume(name), ref[-1], rtol=1e-9, atol=1e-10
                    ):
                        raise ValueError("Reference mismatch")
                    checked += 1
    expected = json.loads((BASE / cfg.fingerprint / symbol / f"{day}.json").read_text())
    if digest(b"".join(out)) != expected["digest"]:
        raise ValueError(f"Replay mismatch for {symbol}")
    return {
        "date": day,
        "symbol": symbol,
        "rows": len(out),
        "comparisons": checked,
        "differences": 0,
        "input": replay.count,
        "seconds": time.monotonic() - t,
        "peak_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def audit() -> None:
    """Materialize compact query results using only checksummed local committed files."""
    stats = progress()
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "sessions.json").write_text(encode(stats))
    cfg = load(CONFIG)
    c = settings()
    lake = Lake(c, Local(c.root))
    parts = Gold(lake, cfg).lake.parts()
    technical = [
        p
        for p in parts
        if "/technical_indicators/" in p["key"]
        and f"feature_version={cfg.version}/" in p["key"]
    ]
    expected = sum(x["features"] for x in stats)
    for kind in ("technical_indicators", "ml_features", "feature_quality"):
        if (
            sum(
                p["rows"]
                for p in parts
                if f"/{kind}/" in p["key"]
                and f"feature_version={cfg.version}/" in p["key"]
            )
            != expected
        ):
            raise ValueError("Output count mismatch")
    with duckdb.connect() as db:
        db.execute("SET threads=3; SET memory_limit='1200MB'; SET TimeZone='UTC'")
        db.read_parquet(
            [str(c.root / p["key"]) for p in technical], hive_partitioning=True
        ).create_view("features")
        result = db.sql("""SELECT symbol,timeframe,count(*) AS rows,count(distinct timestamp) AS unique_bars,
        count(*) FILTER(WHERE quality='ready' AND warm) AS ready,
        count(*) FILTER(WHERE available<"close" OR processed<available OR "close"<>timestamp+timeframe*interval '1 second' OR feed<>'iex' OR source<>'alpaca') AS bad_clock,
        count("values"['spread']) AS spreads,count("values"['trade_vwap']) AS trade_vwaps,
        count("values"['provider_session_vwap']) AS session_vwaps,
        count("values"['ema_200']) AS ema_count, count("values"['rsi']) AS rsi_count,
        count(distinct date) AS days, max(timestamp) AS last_bar,
        arg_max("values"['ema_9'],timestamp) AS ema9,arg_max("values"['ema_200'],timestamp) AS ema200,
        arg_max("values"['rsi'],timestamp) AS rsi,arg_max("values"['macd'],timestamp) AS macd,
        arg_max("values"['atr'],timestamp) AS atr
        FROM features GROUP BY symbol,timeframe ORDER BY symbol,timeframe""")
        records = [dict(zip(result.columns, x, strict=True)) for x in result.fetchall()]
        if (
            len(records) != len(c.symbols) * 3
            or sum(x["rows"] for x in records) != expected
            or any(
                x["bad_clock"]
                or x["spreads"]
                or x["trade_vwaps"]
                or not x["rows"]
                == x["unique_bars"]
                == x["ready"]
                == x["ema_count"]
                == x["rsi_count"]
                for x in records
            )
        ):
            raise ValueError("Output quality mismatch")
        (REPORT / "quality.json").write_text(encode(records))
        print(encode({"features": expected, "groups": len(records)}), flush=True)
    results = [asyncio.run(replay(s, d)) for s, d in SAMPLE]
    (REPORT / "replay.json").write_text(encode(results))
    print(encode(results))


if __name__ == "__main__":
    audit()
