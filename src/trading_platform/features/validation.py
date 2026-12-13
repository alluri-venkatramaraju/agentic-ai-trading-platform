"""Validate releases against the selected research schema and lineage."""

from collections.abc import Iterable

from .engine import Feature
from .formulas import build
from .registry import Config


def validate(rows: Iterable[Feature], c: Config) -> int:
    """Check an ordered release with memory proportional to symbols and widths.

    Parameters
    ----------
    rows : Iterable[Feature]
        Feature records ordered by availability. Each symbol and width advances independently.
    c : Config
        Validated feature settings and indicator periods for the run.

    Returns
    -------
    int
        Number of validated records. Empty inputs raise ValueError.
    """
    names = set(build(c).items) | {
        "quote_age",
        "trade_age",
        "trade_vwap",
        "spread",
        "spread_bps",
        "mid",
        "imbalance",
        "prev_high",
        "prev_low",
        "prev_close",
        "session_open",
        "overnight_gap",
        "minutes_open",
        "minutes_left",
        "bar_vwap_approx",
        "vwap_deviation",
        "tod_rvol",
    }
    if c.provider_vwap:
        names.update({"provider_bar_vwap", "provider_session_vwap"})
    names.update(
        f"or_{m}_{side}{suffix}"
        for m in c.ranges
        for side in ("high", "low")
        for suffix in ("", "_distance")
    )
    last: dict[tuple[str, int], Feature] = {}
    count = 0
    fingerprint = c.fingerprint
    for row in rows:
        key = (row.symbol, row.timeframe)
        prev = last.get(key)
        if prev and (
            (row.timestamp, row.revision) <= (prev.timestamp, prev.revision)
            or row.available < prev.available
        ):
            raise ValueError("Duplicate or backward feature")
        if (
            row.version != c.version
            or row.config_hash != fingerprint
            or row.timeframe not in c.frames
            or row.values.keys() != names
            or set(row.aligned) != {w for w in c.frames if w > row.timeframe}
            or any(v is not None and v.keys() != names for v in row.aligned.values())
        ):
            raise ValueError("Feature contract mismatch")
        age = row.values["quote_age"]
        if (age is None or age > c.stale_seconds) and row.values["mid"] is not None:
            raise ValueError("Stale quote")
        if (row.quality == "ready") != (
            row.warm
            and all(row.values[k] is not None for k in c.required)
            and (
                not c.require_aligned
                or all(v is not None for v in row.aligned.values())
            )
        ):
            raise ValueError("Invalid readiness")
        last[key] = row
        count += 1
    if not count:
        raise ValueError("No features")
    return count
