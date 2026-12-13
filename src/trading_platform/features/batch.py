"""Plan Silver reads, warm past data and yield a bounded feature stream."""

from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter

from trading_platform.market_data.events import Event, digest, encode
from trading_platform.storage.lake import Lake
from trading_platform.storage.research import Research

from .engine import Engine, Feature
from .registry import Config


class Batch:
    """Freeze an ordered input selection and reuse its identity across retries."""

    def __init__(
        self,
        lake: Lake,
        c: Config,
        manifest: Path | None = None,
        history_days: int = 30,
    ) -> None:
        """Prune by feed, symbol, date and width, retaining earlier calendar days for warm-up.

        Parameters
        ----------
        lake : Lake
            Phase 1 store and selection settings. Remote operations require separate authorization.
        c : Config
            Validated feature settings and indicator periods for the run.
        manifest : Path | None
            Optional pinned Phase 1 receipt. Its hashes are checked before feature generation.
        history_days : int
            Calendar days before the requested start retained solely for warm-up.
        """
        cfg = lake.c
        self.start = cfg.start
        earlier = cfg.start - timedelta(days=history_days) if cfg.start else None
        self.reader = Research(
            Lake(cfg.model_copy(update={"start": earlier}), lake.store)
        )
        parts = self.reader.restore(manifest) if manifest else lake.parts()
        widths = {1: "1s", 60: "1m", 300: "5m", 900: "15m"}
        self.parts = [
            p
            for p in self.reader.select(parts)
            if "/bars_" not in p["key"]
            or (
                (c.origin == "single" or f"/origin={c.origin}/" in p["key"])
                and any("/bars_" + widths[f] + "/" in p["key"] for f in c.frames)
            )
        ]
        origins: dict[tuple[str, str], str] = {}
        for part in self.parts:
            key = part["key"]
            if "/bars_" in key:
                tags = dict(x.split("=", 1) for x in key.split("/") if "=" in x)
                group = (tags["symbol"], key.split("/bars_")[1].split("/")[0])
                if origins.setdefault(group, tags["origin"]) != tags["origin"]:
                    raise ValueError("Select one bar origin in feature configuration")
        if not self.parts:
            raise ValueError("No Silver input")
        parent = (
            manifest.stem
            if manifest
            else digest(
                encode(sorted((p["key"], p["sha256"]) for p in self.parts)).encode()
            )
        )
        self.engine = Engine(c, parent, cfg.symbols, cfg.feed)

    def run(self, after: datetime | None = None) -> Iterator[Feature]:
        """Rebuild from the bounded input prefix and emit only rows after an inclusive checkpoint.

        Parameters
        ----------
        after : datetime | None
            Skip output at or before this UTC availability clock while still rebuilding state.

        Yields
        ------
        Feature
            Feature records after filtering, with the original parent identity.
        """
        self.engine.reset()
        for row in process(self.engine, self.reader.events(self.parts)):
            if (not self.start or row.timestamp.date() >= self.start) and (
                not after or row.available > after
            ):
                self.engine.metrics.update(
                    batch_rate=self.engine.generated
                    / (perf_counter() - self.engine.started)
                )
                yield row


def process(
    engine: Engine, events: Iterable[tuple[datetime, Event]]
) -> Iterator[Feature]:
    """Consume a Phase 1 event iterator, stopping cleanly on exhaustion or cancellation.

    Parameters
    ----------
    engine : Engine
        State machine owned by this iterator. Closed on exhaustion or cancellation.
    events : Iterable[tuple[datetime, Event]]
        Pairs of availability time and normalized event in Phase 1 replay order.

    Yields
    ------
    Feature
        One record per accepted final bar. Ticks only advance state.
    """
    try:
        for at, event in events:
            row = engine.push(at, event)
            if row:
                yield row
    finally:
        engine.close()
