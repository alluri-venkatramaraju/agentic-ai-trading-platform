"""Calendar-aware normalization and bounded deduplication."""

from collections import Counter, OrderedDict
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xc

from trading_platform.core.settings import Settings

from .events import (
    BarEvent,
    DataQualityEvent,
    Event,
    MarketStatusEvent,
    Row,
    TradeEvent,
    digest,
    encode,
    parse,
)

NY = ZoneInfo("America/New_York")
CAL = xc.get_calendar("XNYS")


@lru_cache(maxsize=2048)
def session(day: date, extended: bool = False) -> tuple[datetime, datetime] | None:
    """Return actual exchange boundaries for a valid session.

    Use the XNYS calendar for regular hours and early closes. Extended mode
    uses fixed local hours on valid session dates.

    Parameters
    ----------
    day : date
        Exchange-local calendar date.
    extended : bool
        Use the optional 04:00 to 20:00 New York window on session days.

    Returns
    -------
    tuple[datetime, datetime] | None
        UTC open and exclusive close, or None outside the calendar or on a
        holiday.
    """
    label = day.isoformat()
    if (
        day < CAL.first_session.date()
        or day > CAL.last_session.date()
        or not CAL.is_session(label)
    ):
        return None
    if extended:
        return tuple_time(day, 4), tuple_time(day, 20)
    return CAL.session_open(label).to_pydatetime(), CAL.session_close(
        label
    ).to_pydatetime()


def tuple_time(day: date, hour: int) -> datetime:
    """Convert a local wall-clock boundary to UTC.

    Parameters
    ----------
    day : date
        Exchange-local calendar date.
    hour : int
        Hour on the New York local clock.

    Returns
    -------
    datetime
        UTC instant adjusted for daylight saving time.
    """
    return datetime.combine(day, time(hour), NY).astimezone(UTC)


def period(c: Settings, now: datetime) -> tuple[datetime, datetime]:
    """Choose the latest thirty completed sessions unless dates are given.

    Walk backward from the requested end or the current New York date. With no
    explicit range select the latest thirty completed sessions.

    Parameters
    ----------
    c : Settings
        Validated settings shared by this operation.
    now : datetime
        Aware reference instant used to exclude unfinished sessions.

    Returns
    -------
    tuple[datetime, datetime]
        UTC start and exclusive end used to enumerate sessions.

    Raises
    ------
    ValueError
        No usable sessions or positive range can be selected.
    """
    day = c.end or now.astimezone(NY).date()
    sessions = []
    for _ in range(370):
        span = session(day, c.extended)
        if span and (c.end or span[1] <= now):
            sessions.append(span)
        if len(sessions) == 30:
            break
        day -= timedelta(days=1)
    if not sessions:
        raise ValueError("No completed session")
    start = tuple_time(c.start, 0) if c.start else sessions[-1][0]
    if start >= sessions[0][1]:
        raise ValueError("Empty period")
    return start, sessions[0][1]


class Quality:
    """Track ordering independently per symbol and channel.

    Use one instance per ingestion run. Identity retention is bounded. The
    latest timestamp is independent for each symbol and channel, while halt
    state is scoped to a symbol and day.
    """

    def __init__(self, c: Settings) -> None:
        """Initialize bounded identity and market state.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        """
        self.c = c
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.latest: dict[tuple[str, str], datetime] = {}
        self.halts: dict[str, date] = {}
        self.counts: Counter[str] = Counter()

    def normalize(self, row: Row, received: datetime, live: bool = False) -> Event:
        """Preserve every input and mark unsafe records for quarantine.

        Invalid input becomes a rejected quality event. Valid records may
        still be excluded by watchlist, session, halt, freshness, ordering or
        duplicate checks. Gap counts never manufacture prices.

        Parameters
        ----------
        row : Row
            Provider mapping with an Alpaca message tag and symbol.
        received : datetime
            Timezone-aware processing receipt time shared by this input.
        live : bool
            Use observation time for visibility and live freshness checks.

        Returns
        -------
        Event
            A classified event or a rejected quality record for invalid payloads.
        """
        try:
            event = parse(row, self.c.feed, received)
        except (ValueError, KeyError, TypeError, OverflowError):
            raw = encode(row)
            self.counts["rejected"] += 1
            return DataQualityEvent(
                symbol=row.get("S") if row.get("S") in self.c.symbols else "UNKNOWN",
                timestamp=received,
                ingested=received,
                feed=self.c.feed,
                raw=raw,
                event_id=digest(raw.encode()),
                quality="rejected",
                reason="invalid_schema",
            )
        symbol, t = event.symbol, event.timestamp
        day = t.astimezone(NY).date()
        span = session(day, self.c.extended)
        key = (symbol, event.kind)
        previous = self.latest.get(key)
        status = "valid"
        if event.event_id in self.seen:
            status = "duplicate"
        elif not span or not span[0] <= t < span[1] or symbol not in self.c.symbols:
            status = "rejected"
        elif isinstance(event, MarketStatusEvent):
            if not previous or t >= previous:
                if event.status in ("H", "T1", "T2", "P"):
                    self.halts[symbol] = day
                if event.status in ("T", "R"):
                    self.halts.pop(symbol, None)
        elif (
            live
            and t > received + timedelta(seconds=self.c.watermark)
            or self.halts.get(symbol) == day
        ):
            status = "rejected"
        elif live and (received - t).total_seconds() > self.c.stale + (
            event.timeframe if isinstance(event, BarEvent) else 0
        ):
            status = "stale"
        elif previous and t < previous:
            status = (
                "late"
                if (previous - t).total_seconds() > self.c.watermark
                else "out_of_order"
            )
        if status not in ("duplicate", "rejected", "stale"):
            if (
                isinstance(event, BarEvent)
                and previous
                and t - previous > timedelta(minutes=1)
                and previous.astimezone(NY).date() == day
            ):
                self.counts["gap"] += 1
            self.latest[key] = max(t, previous or t)
            self.seen[event.event_id] = None
            if len(self.seen) > self.c.capacity * 10:
                self.seen.popitem(last=False)
        self.counts[status] += 1
        return event.model_copy(update={"quality": status})


def bucket_start(timestamp: datetime, opening: datetime, width: int) -> datetime:
    """Floor a regular event to a session-anchored interval of width seconds."""
    step = timedelta(seconds=width)
    return opening + ((timestamp - opening) // step) * step


class Windows:
    """Finalize nonempty eligible windows using per-symbol event time.

    Maintain open intervals per symbol and duration. Finalization removes
    state, so a correction to a closed interval requires a separate rebuild.
    """

    def __init__(self, c: Settings) -> None:
        """Allocate bounded per-window state.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        """
        self.c = c
        self.pending: dict[tuple[str, datetime, int], BarEvent] = {}
        self.edges: dict[
            tuple[str, datetime, int], tuple[tuple[datetime, str], tuple[datetime, str]]
        ] = {}
        self.water: dict[str, datetime] = {}
        self.excluded = 0

    def push(self, t: TradeEvent) -> list[BarEvent]:
        """Apply one validated trade and emit intervals closed by its watermark.

        Align buckets to the exchange session. Only eligible trades advance
        the watermark. Event time and identity break ties when selecting open
        and close.

        Parameters
        ----------
        t : TradeEvent
            Normalized trade with its assigned quality and provider conditions.

        Returns
        -------
        list[BarEvent]
            Newly finalized bars for this symbol, possibly empty.
        """
        span = session(t.timestamp.astimezone(NY).date(), self.c.extended)
        if (
            not span
            or not span[0] <= t.timestamp < span[1]
            or t.quality not in ("valid", "out_of_order")
            or set(t.conditions) - {"@", " "}
        ):
            self.excluded += 1
            return []
        watermark = t.timestamp - timedelta(seconds=self.c.watermark)
        self.water[t.symbol] = max(self.water.get(t.symbol, watermark), watermark)
        for width in self.c.windows:
            start = bucket_start(t.timestamp, span[0], width)
            key = (t.symbol, start, width)
            end = start + timedelta(seconds=width)
            if end <= self.water[t.symbol]:
                continue
            order = (t.timestamp, t.event_id)
            old = self.pending.get(key)
            if old:
                first, last = self.edges[key]
                self.pending[key] = old.model_copy(
                    update={
                        "open": t.price if order < first else old.open,
                        "close": t.price if order > last else old.close,
                        "high": max(t.price, old.high),
                        "low": min(t.price, old.low),
                        "volume": old.volume + t.size,
                        "ingested": max(old.ingested, t.ingested),
                    }
                )
                self.edges[key] = (min(first, order), max(last, order))
            else:
                self.edges[key] = (order, order)
                self.pending[key] = BarEvent(
                    symbol=t.symbol,
                    timestamp=start,
                    ingested=t.ingested,
                    feed=t.feed,
                    event_id=digest(encode([t.feed, *key, "local", 0]).encode()),
                    raw="{}",
                    timeframe=width,
                    origin="local",
                    open=t.price,
                    high=t.price,
                    low=t.price,
                    close=t.price,
                    volume=t.size,
                )
        return self.finish(self.water[t.symbol], t.symbol)

    def finish(self, cutoff: datetime, symbol: str | None = None) -> list[BarEvent]:
        """Close only complete windows through a trusted event-time boundary.

        A window qualifies when its end is at or before the cutoff. Remove
        emitted bars and their ordering state. Empty windows are never
        created.

        Parameters
        ----------
        cutoff : datetime
            Inclusive upper bound on eligible window closing times.
        symbol : str | None
            Restrict finalization to this instrument. None selects all.

        Returns
        -------
        list[BarEvent]
            Closed nonempty bars removed from pending state.
        """
        bars = []
        for key in sorted(self.pending):
            name, start, width = key
            if (symbol is None or name == symbol) and start + timedelta(
                seconds=width
            ) <= cutoff:
                bars.append(self.pending.pop(key))
                del self.edges[key]
                self.water[name] = max(self.water.get(name, cutoff), cutoff)
        return bars
