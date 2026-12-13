"""Synthetic CPU measurements with independent disk and in-memory input paths."""

import resource
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from trading_platform.core.settings import Settings
from trading_platform.market_data.events import BarEvent, Row, digest
from trading_platform.market_data.quality import CAL, session
from trading_platform.storage.lake import Lake, Local

from .batch import Batch
from .offline import synthetic
from .registry import Config


def fixture(symbols: tuple[str, ...], width: int, n: int) -> Iterator[BarEvent]:
    """Generate ordered regular-session observations across exchange days.

    Parameters
    ----------
    symbols : tuple[str, ...]
        Fixed watchlist bounding the number of independent states.
    width : int
        Interval length in seconds.
    n : int
        Number of observations per symbol.

    Yields
    ------
    BarEvent
        Finalized candles in chronological and symbol order.
    """
    day = datetime(2025, 1, 6, tzinfo=UTC).date()
    count = 0
    while count < n:
        bounds = session(day)
        if not bounds:
            raise ValueError("Unavailable calendar")
        start, end = bounds
        for index in range(
            min((int((end - start).total_seconds()) // width), n - count)
        ):
            for symbol in sorted(symbols):
                yield synthetic(symbol, start, index, width)
            count += 1
        day = CAL.next_session(str(day)).date()


def measure(c: Config, symbols: tuple[str, ...], width: int, n: int) -> Row:
    """Time verified Parquet reads and a fresh event loop over identical ordered inputs.

    Returns
    -------
    dict
        Wall rates, mean latencies, CPU utilization, process peak RSS and parity count.
    """
    with TemporaryDirectory() as tmp:
        cfg = Settings(root=Path(tmp), symbols=symbols, feed="iex")
        lake = Lake(cfg, Local(cfg.root))
        bars = list(fixture(symbols, width, n))
        lake.publish([(b, False) for b in bars])
        job = Batch(lake, c)
        cpu = process_time()
        begin = perf_counter()
        hashes = [digest(row.model_dump_json().encode()) for row in job.run()]
        elapsed = perf_counter() - begin
        batch_cpu = process_time() - cpu
        engine = job.engine
        engine.reset()
        latency = indicator = 0.0
        differences = 0
        cpu = process_time()
        begin = perf_counter()
        for b, expected in zip(bars, hashes, strict=True):
            row = engine.push(b.ingested, b)
            if not row or digest(row.model_dump_json().encode()) != expected:
                differences += 1
            latency += engine.feature_time
            indicator += engine.indicator_time
        wall = perf_counter() - begin
        stream_cpu = process_time() - cpu
        engine.metrics.update(differences=differences)
        engine.close()
        count = len(bars)
        return {
            "frame": width,
            "rows": count,
            "symbols": len(symbols),
            "historical_rows_s": round(count / elapsed, 1),
            "stream_events_s": round(count / wall, 1),
            "indicator_us": round(indicator * 1e6 / count, 1),
            "feature_us": round(latency * 1e6 / count, 1),
            "batch_cpu_pct": round(batch_cpu * 100 / elapsed, 1),
            "stream_cpu_pct": round(stream_cpu * 100 / wall, 1),
            "peak_mib": round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                / (1024**2 if sys.platform == "darwin" else 1024),
                1,
            ),
            "differences": differences,
        }
