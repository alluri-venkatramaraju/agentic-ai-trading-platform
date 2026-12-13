"""Wire events and typed, UTC-normalized contracts."""

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

import pyarrow as pa
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

Amount = Annotated[
    Decimal, Field(gt=0, max_digits=24, decimal_places=9, allow_inf_nan=False)
]
Size = Annotated[
    Decimal, Field(ge=0, max_digits=24, decimal_places=9, allow_inf_nan=False)
]
type Row = dict[str, Any]


def encode(value: Any) -> str:
    """Return stable JSON for hashing and raw envelopes.

    Parameters
    ----------
    value : Any
        Input to serialize or hash.

    Returns
    -------
    str
        Sorted compact JSON. Non-native values use string conversion.
    """
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False
    )


def digest(value: bytes) -> str:
    """Return a content identifier.

    Parameters
    ----------
    value : bytes
        Exact serialized bytes to fingerprint.

    Returns
    -------
    str
        Lowercase hexadecimal SHA-256 digest.
    """
    return hashlib.sha256(value).hexdigest()


class Base(BaseModel):
    """Shared immutable event identity and timing.

    All event variants share a symbol, UTC event and receipt times, source,
    feed, schema version, identity, quality and serialized raw payload. Frozen
    instances are copied when assigning quality.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.-]{0,14}$")
    timestamp: AwareDatetime
    ingested: AwareDatetime
    source: Literal["alpaca"] = "alpaca"
    feed: Literal["iex", "sip"]
    schema_version: str = "1"
    event_id: str = Field(min_length=1)
    exchange: str = ""
    conditions: tuple[str, ...] = ()
    raw: str
    quality: Literal[
        "valid", "late", "stale", "rejected", "gap", "out_of_order", "duplicate"
    ] = "valid"

    @field_validator("timestamp", "ingested")
    @classmethod
    def utc(cls, v: datetime) -> datetime:
        """Convert aware provider times to UTC.

        Parameters
        ----------
        v : datetime
            Timezone-aware timestamp accepted by the field validator.

        Returns
        -------
        datetime
            The same instant expressed in UTC.
        """
        return v.astimezone(UTC)


class TradeEvent(Base):
    """Single exchange trade.

    Price and size must be strictly positive decimals. The conditions and
    quality fields determine eligibility for local aggregation.
    """

    kind: Literal["trade"] = "trade"
    price: Amount
    size: Amount


class QuoteEvent(Base):
    """Two-sided quote.

    Sizes may be zero. Bid and ask must be positive. Locked quotes are
    accepted and crossed quotes are quarantined during normalization.
    """

    kind: Literal["quote"] = "quote"
    bid: Amount
    ask: Amount
    bid_size: Size
    ask_size: Size

    @model_validator(mode="after")
    def spread(self) -> Self:
        """Quarantine crossed quotes.

        Returns
        -------
        Self
            The checked quote with a nonnegative spread.

        Raises
        ------
        ValueError
            The bid exceeds the ask.
        """
        if self.bid > self.ask:
            raise ValueError("Crossed quote")
        return self


class BarEvent(Base):
    """A half-open interval with explicit origin and revision.

    The timestamp marks the start of a half-open interval measured in seconds.
    Origin distinguishes local and provider calculations. Revision
    distinguishes initial bars from provider updates.
    """

    kind: Literal["bar"] = "bar"
    open: Amount
    high: Amount
    low: Amount
    close: Amount
    volume: Size
    timeframe: Literal[1, 60, 300, 900] = 60
    origin: Literal["provider", "local"] = "provider"
    revision: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def bounds(self) -> Self:
        """Check OHLC ordering.

        Returns
        -------
        Self
            The bar after checking that open and close lie inside the range.

        Raises
        ------
        ValueError
            The reported extrema cannot contain the open and close.
        """
        if (
            not self.low
            <= min(self.open, self.close)
            <= max(self.open, self.close)
            <= self.high
        ):
            raise ValueError("Invalid OHLC")
        return self


class MarketStatusEvent(Base):
    """Trading status from the selected feed.

    The status code can change admission for the current exchange session. The
    raw message preserves additional venue details.
    """

    kind: Literal["status"] = "status"
    status: str


class DataQualityEvent(Base):
    """Rejected or flagged input with reason.

    Keep an invalid input for investigation with a reason and its serialized
    payload. Invalid timestamps fall back to receipt time.
    """

    kind: Literal["quality"] = "quality"
    reason: str


type Event = TradeEvent | QuoteEvent | BarEvent | MarketStatusEvent | DataQualityEvent
adapter = TypeAdapter[Event](Annotated[Event, Field(discriminator="kind")])


def parse(row: Row, feed: str, received: datetime) -> Event:
    """Map one Alpaca message without losing its raw provider fields.

    Dispatch t, q, b, u and s messages. The provider field c holds a close
    price for bars but conditions for trades and quotes. Preserve an update as
    a separate revision.

    Parameters
    ----------
    row : Row
        Provider mapping with an Alpaca message tag and symbol.
    feed : str
        Requested data coverage, either iex or sip.
    received : datetime
        Timezone-aware processing receipt time shared by this input.

    Returns
    -------
    Event
        Typed event with provider provenance and stable identity.

    Raises
    ------
    ValueError
        The event tag or a typed field is invalid.
    """
    tag = row["T"]
    key = (
        [row["S"], feed, row["t"], row.get("x"), row["i"]]
        if tag == "t" and "i" in row
        else [feed, row]
    )
    common: Row = {
        "symbol": row["S"],
        "feed": feed,
        "timestamp": row["t"],
        "ingested": received,
        "raw": encode(row),
        "conditions": (row.get("c") or ()) if tag in ("t", "q") else (),
        "exchange": row.get("x", row.get("bx", "")),
        "event_id": digest(encode(key).encode()),
    }
    if tag == "t":
        return TradeEvent(**common, price=row["p"], size=row["s"])
    if tag == "q":
        return QuoteEvent(
            **common,
            bid=row["bp"],
            ask=row["ap"],
            bid_size=row["bs"],
            ask_size=row["as"],
        )
    if tag in ("b", "u"):
        return BarEvent(
            **common,
            open=row["o"],
            high=row["h"],
            low=row["l"],
            close=row["c"],
            volume=row["v"],
            revision=int(tag == "u"),
        )
    if tag == "s":
        return MarketStatusEvent(**common, status=row["sc"])
    raise ValueError("Unsupported message")


SCHEMA = pa.schema(
    [
        (k, pa.string())
        for k in [
            "kind",
            "symbol",
            "event_id",
            "feed",
            "source",
            "schema_version",
            "exchange",
            "quality",
            "raw",
            "origin",
            "status",
            "reason",
        ]
    ]
    + [
        ("conditions", pa.list_(pa.string())),
        ("timeframe", pa.int32()),
        ("revision", pa.int32()),
    ]
    + [(k, pa.timestamp("us", "UTC")) for k in ("timestamp", "ingested", "available")]
    + [
        (k, pa.decimal128(24, 9))
        for k in [
            "price",
            "size",
            "bid",
            "ask",
            "bid_size",
            "ask_size",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ]
    ]
)
