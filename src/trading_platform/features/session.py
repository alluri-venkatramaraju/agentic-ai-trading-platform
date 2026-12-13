"""Regular-session state with independent tick and closed-bar clocks."""

import json
from collections import deque
from datetime import datetime
from decimal import Decimal

from trading_platform.market_data.events import BarEvent, QuoteEvent, TradeEvent
from trading_platform.market_data.quality import CAL

from .formulas import ratio
from .registry import Config, Values


class Tape:
    """Maintain eligible trade totals and the latest quote per symbol and XNYS session."""

    def __init__(self) -> None:
        """Initialize an empty session with no inferred price or liquidity."""
        self.quote: QuoteEvent | None = None
        self.trade: TradeEvent | None = None
        self.cash = Decimal(0)
        self.size = Decimal(0)

    def update(self, e: QuoteEvent | TradeEvent) -> bool:
        """Reject backward ticks and nonregular trades using Phase 1 eligibility rules.

        Parameters
        ----------
        e : QuoteEvent | TradeEvent
            Normalized regular-session quote or eligible trade.

        Returns
        -------
        bool
            True when the observation advanced the tape.
        """
        if isinstance(e, QuoteEvent):
            if self.quote and e.timestamp < self.quote.timestamp:
                return False
            self.quote = e
        else:
            if set(e.conditions) - {"@", " "} or (
                self.trade and e.timestamp < self.trade.timestamp
            ):
                return False
            self.trade = e
            self.cash += e.price * e.size
            self.size += e.size
        return True

    def read(self, at: datetime, limit: int) -> Values:
        """Return age in seconds, fresh quote metrics and cumulative observed trade VWAP.

        Parameters
        ----------
        at : datetime
            UTC decision clock used to compute quote and trade ages.
        limit : int
            Maximum quote age in seconds. Older prices and sizes become unavailable.

        Returns
        -------
        Values
            Fresh quote metrics and observed trade totals, with explicit missing values.
        """
        q, t = self.quote, self.trade
        age = (at - q.timestamp).total_seconds() if q else None
        values: Values = {
            "quote_age": age,
            "trade_age": (at - t.timestamp).total_seconds() if t else None,
            "trade_vwap": float(self.cash / self.size) if self.size else None,
            "spread": None,
            "spread_bps": None,
            "mid": None,
            "imbalance": None,
        }
        if q and age is not None and 0 <= age <= limit:
            mid = float(q.bid + q.ask) / 2
            spread = float(q.ask - q.bid)
            values.update(
                mid=mid,
                spread=spread,
                spread_bps=10000 * spread / mid,
                imbalance=ratio(
                    float(q.bid_size - q.ask_size), float(q.bid_size + q.ask_size)
                ),
            )
        return values


class Intraday:
    """Keep constant-size price aggregates and bounded same-slot volume history."""

    def __init__(self, c: Config) -> None:
        """Allocate per-frame state. A day contributes at most one entry per slot.

        Parameters
        ----------
        c : Config
            Validated feature settings and indicator periods for the run.
        """
        self.c = c
        self.complete = False
        self.last = self.duration = 0
        self.high = self.low = self.close = 0.0
        self.history: deque[dict[int, float]] = deque(maxlen=c.history_days)
        self.start: datetime | None = None
        self.previous: Values = {}

    def push(self, b: BarEvent, start: datetime, end: datetime, values: Values) -> None:
        """Attach session values at bar close, suppressing ranges with missing slots.

        Parameters
        ----------
        b : BarEvent
            Finalized regular-session candle.
        start, end : datetime
            Exchange bounds in UTC including early closes.
        values : Values
            Mutable output already containing the observed trade VWAP.
        """
        offset = int((b.timestamp - start).total_seconds())
        slot = offset + b.timeframe
        if start != self.start:
            self.previous = dict.fromkeys(("prev_high", "prev_low", "prev_close"))
            if self.start:
                if (
                    self.complete
                    and self.last == self.duration
                    and CAL.previous_session(str(start.date())).date()
                    == self.start.date()
                ):
                    self.previous.update(
                        prev_high=self.high, prev_low=self.low, prev_close=self.close
                    )
                self.history.append(self.slots)
            self.start = start
            self.duration = int((end - start).total_seconds())
            self.slots: dict[int, float] = {}
            self.ranges: Values = {}
            self.high, self.low = float(b.high), float(b.low)
            self.open = float(b.open) if offset == 0 else None
            self.last = 0
            self.complete = True
            self.cash = self.volume = 0.0
            self.provider_cash = Decimal(0)
            self.has_provider = True
        self.complete &= self.last == offset
        self.last = slot
        self.high = max(self.high, float(b.high))
        self.low = min(self.low, float(b.low))
        self.close = float(b.close)
        self.volume += float(b.volume)
        self.cash += float((b.high + b.low + b.close) * b.volume / 3)
        if self.complete:
            self.slots[slot] = self.volume
        past = [day[slot] for day in self.history if slot in day]
        prev = self.previous["prev_close"]
        approx = ratio(self.cash, self.volume) if self.complete else None
        trade = values["trade_vwap"]
        basis = trade if trade is not None else approx
        if self.c.provider_vwap:
            raw = json.loads(b.raw or "{}", parse_float=Decimal)
            reported = Decimal(str(raw["vw"])) if raw.get("vw") is not None else None
            if reported is not None and (not reported.is_finite() or reported <= 0):
                reported = None
            if reported is None and b.volume:
                self.has_provider = False
            elif reported is not None:
                self.provider_cash += reported * b.volume
            provider = (
                float(self.provider_cash / Decimal(str(self.volume)))
                if self.complete and self.has_provider and self.volume
                else None
            )
            values["provider_bar_vwap"] = (
                float(reported) if reported is not None else None
            )
            values["provider_session_vwap"] = provider
            if trade is None and provider is not None:
                basis = provider
        values.update(self.previous)
        values.update(
            session_open=self.open,
            overnight_gap=self.open / prev - 1 if self.open and prev else None,
            minutes_open=slot / 60,
            minutes_left=(self.duration - slot) / 60,
            bar_vwap_approx=approx,
            vwap_deviation=self.close / basis - 1 if basis else None,
            tod_rvol=ratio(self.volume * len(past), sum(past))
            if self.complete and len(past) == self.c.history_days
            else None,
        )
        for m in self.c.ranges:
            for label, price in (("high", self.high), ("low", self.low)):
                name = f"or_{m}_{label}"
                if slot == m * 60 and self.complete:
                    self.ranges[name] = price
                bound = self.ranges.get(name)
                values[name] = bound
                values[name + "_distance"] = (
                    self.close - bound if bound is not None else None
                )
