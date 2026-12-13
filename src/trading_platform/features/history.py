"""Completed IEX regular sessions, missing-only acquisition and minute rollups."""

import asyncio
import json
import time
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

import httpx
import pyarrow.parquet as pq

from trading_platform.core.settings import Settings, load_settings
from trading_platform.market_data.alpaca import Historical
from trading_platform.market_data.events import SCHEMA, BarEvent, Row, digest, encode
from trading_platform.market_data.pipeline import Pipeline
from trading_platform.market_data.quality import CAL, bucket_start, session
from trading_platform.storage.lake import Lake, Local, available, partition
from trading_platform.storage.research import Research

from .registry import load

START = date(2026, 1, 1)
CONFIG = Path("config/history.yaml")
BASE = Path("data/history")
PILOT = (date(2026, 1, 2), date(2026, 11, 27))


def settings() -> Settings:
    """Require the approved venue, endpoints and storage layout before any I/O."""
    c = load_settings(Path("config/market.yaml"))
    if (
        c.feed,
        c.extended,
        c.region,
        c.bucket,
        c.prefix,
        c.manifest_prefix,
        c.compression,
    ) != (
        "iex",
        False,
        "us-east-1",
        "trading-ai-agent-us-east-1",
        "datalake",
        "manifests",
        "zstd",
    ) or set(c.symbols) != {
        "SPY",
        "QQQ",
        "AAPL",
        "MSFT",
        "NVDA",
        "AMD",
        "AMZN",
        "META",
        "TSLA",
        "GOOGL",
    }:
        raise ValueError("Historical configuration drift")
    return c.model_copy(update={"start": None, "end": None})


def calendar(now: datetime) -> list[date]:
    """Return closed XNYS dates including a full configured slowest-frame window."""
    cfg = load(CONFIG)
    schedule = CAL.schedule
    days = [
        t.date()
        for t in schedule[
            (schedule.close <= now) & (schedule.index >= START.isoformat())
        ].index
    ]
    required = cfg.buffer
    for label, row in (
        schedule[schedule.index < START.isoformat()].iloc[::-1].iterrows()
    ):
        days.insert(0, label.date())
        required -= int((row.close - row.open).total_seconds()) // max(cfg.frames)
        if required <= 0:
            return days
    raise ValueError("Insufficient calendar")


def tags(part: Row) -> tuple[date, str]:
    """Read the trading day and symbol from an immutable Hive partition."""
    fields = dict(p.split("=", 1) for p in part["key"].split("/") if "=" in p)
    return date.fromisoformat(fields["date"]), fields["symbol"]


def inventory(lake: Lake) -> dict[tuple[date, str], list[Row]]:
    """Index only committed provider minutes for the approved watchlist."""
    groups: dict[tuple[date, str], list[Row]] = defaultdict(list)
    for part in Research(lake).select(lake.parts(), width=60, origin="provider"):
        groups[tags(part)].append(part)
    return groups


def minutes(r: Research, parts: list[Row]) -> list[BarEvent]:
    """Verify files and typed records, enforcing one valid row per regular minute."""
    result: dict[datetime, BarEvent] = {}
    for part in parts:
        day, symbol = tags(part)
        span = session(day)
        for raw in pq.ParquetFile(r.fetch(part)).read().to_pylist():
            b = BarEvent.model_validate(
                {
                    k: v
                    for k, v in raw.items()
                    if k in BarEvent.model_fields and v is not None
                }
            )
            if (
                not span
                or b.symbol != symbol
                or b.feed != "iex"
                or b.timeframe != 60
                or b.origin != "provider"
                or b.timestamp in result
                or not span[0] <= b.timestamp < span[1]
                or b.timestamp.second
                or b.timestamp.microsecond
                or b.quality not in ("valid", "out_of_order")
                or b.revision
                or raw["available"] != b.timestamp + timedelta(minutes=1)
            ):
                raise ValueError(f"Invalid minute {symbol} {day}")
            result[b.timestamp] = b
    return [result[t] for t in sorted(result)]


def aggregate(bars: list[BarEvent], width: Literal[300, 900]) -> list[BarEvent]:
    """Emit only complete, contiguous candles in a single symbol-session.

    Parameters
    ----------
    bars : list[BarEvent]
        Validated ordered IEX minute candles without duplicate timestamps.
    width : int
        Target width in seconds. Missing minutes invalidate the entire bucket.
    """
    if not bars:
        return []
    span = session(bars[0].timestamp.date())
    if not span or width not in (300, 900):
        raise ValueError("Unsupported interval")
    buckets: dict[datetime, list[BarEvent]] = defaultdict(list)
    for b in bars:
        if (
            b.symbol != bars[0].symbol
            or b.timeframe != 60
            or b.feed != "iex"
            or not span[0] <= b.timestamp < span[1]
        ):
            raise ValueError("Mixed session")
        buckets[bucket_start(b.timestamp, span[0], width)].append(b)
    out = []
    for t, group in sorted(buckets.items()):
        if len(group) != width // 60 or any(
            b.timestamp != t + timedelta(minutes=i) for i, b in enumerate(group)
        ):
            continue
        inputs = [json.loads(b.raw, parse_float=Decimal) for b in group]
        volume = sum((b.volume for b in group), Decimal(0))
        weighted = sum(
            (
                Decimal(str(x["vw"])) * b.volume
                for x, b in zip(inputs, group, strict=True)
                if x.get("vw") is not None
            ),
            Decimal(0),
        )
        vw = (
            weighted / volume
            if volume and all(x.get("vw") is not None for x in inputs)
            else None
        )
        n = (
            sum(int(x["n"]) for x in inputs)
            if all(x.get("n") is not None for x in inputs)
            else None
        )
        key = digest(encode([width, [b.event_id for b in group]]).encode())
        out.append(
            group[0].model_copy(
                update={
                    "origin": "local",
                    "timeframe": width,
                    "high": max(b.high for b in group),
                    "low": min(b.low for b in group),
                    "close": group[-1].close,
                    "volume": volume,
                    "ingested": max(b.ingested for b in group),
                    "event_id": key,
                    "raw": encode(
                        {
                            "vw": vw,
                            "n": n,
                            "minutes": len(group),
                            "complete": True,
                            "adjustment": "raw",
                        }
                    ),
                }
            )
        )
    return out


async def acquire(days: list[date]) -> None:
    """Request missing regular sessions only and retain durable daily progress."""
    c = settings()
    lake = Lake(c, Local(c.root))
    pipe = Pipeline(lake)
    pipe.spool.flush()
    index = inventory(lake)
    checkpoints = BASE / "progress"
    checkpoints.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=30) as client:
        for day in days:
            span = session(day)
            if not span or span[1] > datetime.now(UTC):
                raise ValueError("Not closed")
            todo = tuple(s for s in c.symbols if not index.get((day, s)))
            if not todo:
                continue
            api = Historical(c.model_copy(update={"symbols": todo}), client)
            before = pipe.total
            begin = time.monotonic()
            await api.download(
                span[0],
                span[1] - timedelta(microseconds=1),
                pipe.accept,
                "bars",
                checkpoints / "pages",
            )
            await asyncio.to_thread(pipe.spool.flush)
            status = encode(
                {
                    "date": day,
                    "symbols": todo,
                    "rows": pipe.total - before,
                    "timeframe": 60,
                    "retries": api.failures,
                    "seconds": round(time.monotonic() - begin, 3),
                }
            )
            (checkpoints / f"{day}.json").write_text(status)
            print(status, flush=True)


async def extend() -> None:
    """Back up only deficient symbols until the slowest complete window is populated."""
    c = settings()
    lake = Lake(c, Local(c.root))
    r = Research(lake)
    index = inventory(lake)
    target = load(CONFIG).buffer
    counts = dict.fromkeys(c.symbols, 0)
    pipe = Pipeline(lake)
    pipe.spool.flush()
    async with httpx.AsyncClient(timeout=30) as client:
        for label in CAL.schedule[CAL.schedule.index < START.isoformat()].index[::-1][
            :65
        ]:
            day = label.date()
            bounds = session(day)
            if not bounds:
                continue
            todo = tuple(
                s for s in c.symbols if counts[s] < target and (day, s) not in index
            )
            if todo:
                pipe = Pipeline(lake)
                api = Historical(c.model_copy(update={"symbols": todo}), client)
                before = pipe.total
                await api.download(
                    bounds[0],
                    bounds[1] - timedelta(microseconds=1),
                    pipe.accept,
                    "bars",
                    BASE / "progress" / "pages",
                )
                pipe.spool.flush()
                index = inventory(lake)
                status = encode(
                    {
                        "date": day,
                        "symbols": todo,
                        "timeframe": 60,
                        "rows": pipe.total - before,
                        "retries": api.failures,
                    }
                )
                (BASE / "progress" / f"{day}.json").write_text(status)
                print(status, flush=True)
            for s in c.symbols:
                if counts[s] < target:
                    counts[s] += len(
                        aggregate(minutes(r, index.get((day, s), [])), 900)
                    )
            if min(counts.values()) >= target:
                print(encode(counts))
                return
    raise ValueError("Insufficient complete warm-up candles")


def recover_prior(lake: Lake) -> None:
    """Revalidate earlier day downloads with fresh ordering state, preserving original Bronze."""
    r = Research(lake)
    existing = inventory(lake)
    target = load(CONFIG).buffer
    bronze = {
        tags(p): p
        for p in r.select(lake.parts(), "bronze")
        if "/bars/" in p["key"] and tags(p)[0] < START
    }
    counts = dict.fromkeys(lake.c.symbols, 0)
    for key, part in sorted(bronze.items(), reverse=True):
        day, symbol = key
        if counts[symbol] >= target:
            continue
        if key in existing:
            bars = minutes(r, existing[key])
        else:
            pipe = Pipeline(lake)
            raw = pq.ParquetFile(r.fetch(part)).read().to_pylist()
            if not all(x["quality"] == "late" for x in raw):
                raise ValueError("Unexpected Bronze status")
            bars = []
            for item in sorted(raw, key=lambda x: x["timestamp"]):
                event = pipe.quality.normalize(
                    json.loads(item["raw"]), item["ingested"], False
                )
                if (
                    not isinstance(event, BarEvent)
                    or event.quality != "valid"
                    or event.timestamp.date() != day
                    or event.symbol != symbol
                    or event.event_id != item["event_id"]
                ):
                    raise ValueError("Revalidation failed")
                bars.append(event)
            lake.publish_groups(
                {
                    partition(bars[0], True): [
                        b.model_dump() | {"available": available(b, False)}
                        for b in bars
                    ]
                },
                SCHEMA,
            )
        counts[symbol] += len(aggregate(bars, 900))
    print(encode(counts))
