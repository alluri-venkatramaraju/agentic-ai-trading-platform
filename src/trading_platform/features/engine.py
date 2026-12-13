"""Single-writer state machine driven by Phase 1 availability timestamps."""

from collections import deque
from copy import copy
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Literal, Self

import numpy as np
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from trading_platform.market_data.events import BarEvent, Event, QuoteEvent, TradeEvent
from trading_platform.market_data.quality import NY, session

from .formulas import build
from .metrics import Metrics
from .registry import Config, Registry, Values
from .session import Intraday, Tape


class Feature(BaseModel):
    """Immutable research observation. Values are nullable until individually available."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    schema_id: Literal["features1"]
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.-]{0,14}$")
    timestamp: AwareDatetime
    close: AwareDatetime
    available: AwareDatetime
    processed: AwareDatetime
    timeframe: Literal[1, 60, 300, 900]
    origin: Literal["provider", "local"]
    source: Literal["alpaca"]
    feed: Literal["iex", "sip"]
    version: str
    config_hash: str
    dataset: str
    values: Values
    aligned: dict[int, Values | None]
    warm: bool
    quality: Literal["ready", "warming", "missing"]
    finalized: Literal[True]
    revision: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_row(self) -> Self:
        """Reject time leakage, inconsistent readiness and invalid bounded quantities."""
        bounds = session(self.timestamp.astimezone(NY).date())
        if (
            not bounds
            or not bounds[0] <= self.timestamp < self.close <= bounds[1]
            or (self.timestamp - bounds[0]).total_seconds() % self.timeframe
            or self.close != self.timestamp + timedelta(seconds=self.timeframe)
            or not self.close <= self.available <= self.processed
        ):
            raise ValueError("Misaligned timestamp")
        if not self.dataset or self.warm == (self.quality == "warming"):
            raise ValueError("Invalid feature state")
        for group in [self.values, *self.aligned.values()]:
            if group:
                for name in (
                    "rsi",
                    "adx",
                    "stoch_rsi_k",
                    "stoch_rsi_d",
                    "plus_di",
                    "minus_di",
                ):
                    x = group.get(name)
                    if x is not None and not -1e-9 <= x <= 100 + 1e-9:
                        raise ValueError("Invalid oscillator")
                if abs(group.get("imbalance") or 0) > 1:
                    raise ValueError("Invalid imbalance")
        return self

    def consume(self, name: str, width: int | None = None) -> float:
        """Require readiness and a non-null named scalar at the requested width.

        Parameters
        ----------
        name : str
            Case-sensitive feature name.
        width : int | None
            Interval length in seconds.

        Returns
        -------
        float
            Validated scalar in the units documented in the indicator catalog.
        """
        data = (
            self.values
            if width is None or width == self.timeframe
            else self.aligned.get(width)
        )
        if self.quality != "ready" or not data or (value := data.get(name)) is None:
            raise ValueError("Feature unavailable")
        return value


class Window:
    """One trailing bar queue with a one-step session undo point."""

    def __init__(self, c: Config) -> None:
        """Bound retained candles independently of the duration of a replay.

        Parameters
        ----------
        c : Config
            Validated feature settings and indicator periods for the run.
        """
        self.bars: deque[BarEvent] = deque(maxlen=c.buffer)
        self.matrix = np.empty((5, c.buffer), dtype=float)
        self.session = Intraday(c)
        self.undo = self.session

    def append(self, b: BarEvent, start: datetime, end: datetime, v: Values) -> None:
        """Apply a new or latest replacement bar, preserving earlier emitted snapshots.

        Parameters
        ----------
        b : BarEvent
            Finalized bar or a higher revision of the current final bar.
        start : datetime
            Session opening time in UTC.
        end : datetime
            Exchange close in UTC, including early closes.
        v : Values
            Output mapping updated in place with session statistics.
        """
        if self.bars and self.bars[-1].timestamp == b.timestamp:
            self.bars.pop()
            self.session = self.undo
        self.undo = copy(self.session)
        self.undo.history = self.session.history.copy()
        if self.session.start:
            self.undo.ranges = self.session.ranges.copy()
            if self.session.start == start:
                self.session.slots.pop(
                    int((b.timestamp - start).total_seconds()) + b.timeframe, None
                )
        if len(self.bars) == self.bars.maxlen:
            self.matrix[:, :-1] = self.matrix[:, 1:]
        self.bars.append(b)
        self.matrix[:, len(self.bars) - 1] = (b.open, b.high, b.low, b.close, b.volume)
        self.session.push(b, start, end, v)


class Engine:
    """Consume ordered events for a fixed watchlist. Rebuild by replaying the same prefix."""

    def __init__(
        self,
        c: Config,
        dataset: str,
        symbols: tuple[str, ...],
        feed: str = "iex",
        registry: Registry | None = None,
    ) -> None:
        """Bind configuration, parent identity, feed and admitted symbols for this run.

        Parameters
        ----------
        c : Config
            Validated feature settings and indicator periods for the run.
        dataset : str
            Nonempty parent dataset or snapshot identifier.
        symbols : tuple[str, ...]
            Fixed watchlist bounding the number of independent states.
        feed : str
            Market feed identity. Cross-feed observations are rejected.
        registry : Registry | None
            Optional preconfigured calculation registry for this experiment.
        """
        self.c = c
        self.registry = registry or build(c)
        self.fingerprint = c.fingerprint
        self.dataset = dataset
        self.symbols = symbols
        self.feed = feed
        self.reset()

    def reset(self) -> None:
        """Discard all temporal state, including deduplication and session clocks."""
        self.latest: dict[tuple[str, int], tuple[datetime, datetime, Values]] = {}
        self.windows: dict[tuple[str, int], Window] = {}
        self.tapes: dict[str, tuple[datetime, Tape]] = {}
        self.seen: dict[str, None] = {}
        self.clock: datetime | None = None
        self.closed = False
        self.rejected = 0
        self.metrics = Metrics()
        self.started = perf_counter()
        self.generated = 0
        self.indicator_time = 0.0
        self.feature_time = 0.0

    def close(self) -> None:
        """Stop accepting input. No partial candle is synthesized at shutdown."""
        self.closed = True

    def reject(self) -> None:
        """Count a rejected input, optionally failing the replay immediately."""
        self.rejected += 1
        self.metrics.update(rejected=self.rejected)
        if self.c.late == "raise":
            raise ValueError("Invalid or late input")

    def push(
        self, at: datetime, e: Event, processed: datetime | None = None
    ) -> Feature | None:
        """Advance one observation without storage I/O.

        Parameters
        ----------
        at : datetime
            UTC availability supplied by Research.events or a stream clock.
        e : Event
            Normalized tick or finalized bar. Corrections replace only the latest bar.
        processed : datetime, optional
            Actual processing clock. Offline runs default to the virtual replay clock.

        Returns
        -------
        Feature or None
            A new observation for an accepted bar. Ticks update state only.
        """
        if at.utcoffset() is None or (
            processed is not None and (processed.utcoffset() is None or processed < at)
        ):
            raise ValueError("Invalid observation clock")
        at = at.astimezone(UTC)
        begin = perf_counter()
        if self.closed:
            raise RuntimeError("Engine stopped")
        if (
            e.event_id in self.seen
            or e.symbol not in self.symbols
            or e.feed != self.feed
            or (self.clock and at < self.clock)
            or at < e.timestamp
            or (
                e.quality not in ("valid", "out_of_order")
                and not (isinstance(e, BarEvent) and e.revision and e.quality == "late")
            )
        ):
            self.reject()
            return None
        bounds = session(e.timestamp.astimezone(NY).date())
        if not bounds or not bounds[0] <= e.timestamp < bounds[1]:
            self.reject()
            return None
        start, end = bounds
        if e.symbol in self.tapes and start < self.tapes[e.symbol][0]:
            self.reject()
            return None
        close = e.timestamp
        if isinstance(e, BarEvent):
            if self.c.origin != "single" and self.c.origin != e.origin:
                return None
            close = e.timestamp + timedelta(seconds=e.timeframe)
            if (
                close > min(at, end)
                or (e.timestamp - start).total_seconds() % e.timeframe
                or (e.revision and at < e.ingested)
            ):
                self.reject()
                return None
        self.clock = at
        self.seen[e.event_id] = None
        if len(self.seen) > self.c.buffer * len(self.symbols) * len(self.c.frames):
            self.seen.pop(next(iter(self.seen)))
        if e.symbol not in self.tapes or self.tapes[e.symbol][0] != start:
            self.tapes[e.symbol] = (start, Tape())
        tape = self.tapes[e.symbol][1]
        if isinstance(e, (TradeEvent, QuoteEvent)):
            if not tape.update(e):
                self.reject()
            return None
        if not isinstance(e, BarEvent) or e.timeframe not in self.c.frames:
            return None
        key = (e.symbol, e.timeframe)
        if key not in self.windows:
            self.windows[key] = Window(self.c)
        w = self.windows[key]
        if w.bars:
            last = w.bars[-1]
            if e.origin != last.origin or (e.timestamp, e.revision) <= (
                last.timestamp,
                last.revision,
            ):
                self.reject()
                return None
        v = tape.read(at, self.c.stale_seconds)
        w.append(e, start, end, v)
        tick = perf_counter()
        v.update(
            self.registry.evaluate(
                dict(
                    zip(
                        ("open", "high", "low", "close", "volume"),
                        w.matrix[:, : len(w.bars)],
                        strict=True,
                    )
                ),
                e.timeframe,
            )
        )
        self.indicator_time = perf_counter() - tick
        warm = len(w.bars) >= self.c.warmup
        ready = warm and all(v[k] is not None for k in self.c.required)
        aligned: dict[int, Values | None] = {}
        for width in self.c.frames:
            if width <= e.timeframe:
                continue
            prev = self.latest.get((e.symbol, width))
            aligned[width] = (
                prev[2].copy()
                if prev
                and start < prev[0] <= close
                and prev[1] <= at
                and (close - prev[0]).total_seconds() < width
                else None
            )
        if self.c.require_aligned and any(x is None for x in aligned.values()):
            ready = False
        if ready:
            self.latest[key] = (close, at, v.copy())
        else:
            self.latest.pop(key, None)
        row = Feature(
            aligned=aligned,
            schema_id=self.c.schema_id,
            symbol=e.symbol,
            timestamp=e.timestamp,
            close=close,
            available=at,
            processed=processed or at,
            timeframe=e.timeframe,
            origin=e.origin,
            source=e.source,
            feed=e.feed,
            version=self.c.version,
            config_hash=self.fingerprint,
            dataset=self.dataset,
            values=v,
            warm=warm,
            quality="ready" if ready else "warming" if not warm else "missing",
            finalized=True,
            revision=e.revision,
        )

        self.feature_time = perf_counter() - begin
        self.generated += 1
        self.metrics.update(
            indicator_seconds=self.indicator_time,
            feature_seconds=self.feature_time,
            generated=self.generated,
            ready=float(ready),
            warm=float(warm),
            age=(at - close).total_seconds(),
            buffer=len(w.bars),
            missing=sum(x is None for x in v.values()),
            stream_rate=self.generated / (perf_counter() - self.started),
        )
        return row
