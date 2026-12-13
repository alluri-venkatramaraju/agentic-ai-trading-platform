"""Typed, offline configuration and scalar indicator contracts."""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

import numpy as np
import yaml
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from trading_platform.market_data.events import BarEvent, digest, encode

type Vector = NDArray[np.float64]
type Inputs = dict[str, Vector]
type Values = dict[str, float | None]
type Period = Annotated[int, Field(ge=2, le=10000)]


class Params(BaseModel):
    """Indicator lookbacks in completed bars. MACD uses fast, slow and signal order."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    ema: tuple[Period, ...]
    sma: tuple[Period, ...]
    direction: Period
    rsi: Period
    macd: tuple[Period, Period, Period]
    stochastic: tuple[Period, Period]
    roc: tuple[PositiveInt, ...]
    returns: tuple[PositiveInt, ...]
    atr: Period
    bands: Period
    deviations: float = Field(gt=0, allow_inf_nan=False)
    volatility: Period
    volume: Period


class Config(BaseModel):
    """Immutable experiment policy. Frame widths and freshness limits use seconds."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    version: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    schema_id: Literal["features1"]
    frames: tuple[Literal[1, 60, 300, 900], ...]
    buffer: PositiveInt
    warmup: PositiveInt
    batch: PositiveInt
    stale_seconds: PositiveInt
    history_days: PositiveInt
    ranges: tuple[PositiveInt, ...]
    session: Literal["XNYS"]
    provider_vwap: bool = False
    origin: Literal["provider", "local", "single"] = "single"
    require_aligned: bool = False
    late: Literal["reject", "raise"]
    persist: bool
    disabled: tuple[str, ...]
    required: tuple[str, ...]
    params: Params

    @model_validator(mode="after")
    def bounds(self) -> Self:
        """Reject inconsistent lookbacks, duplicate widths and invalid MACD ordering."""
        if (
            not self.frames
            or len(set(self.frames)) != len(self.frames)
            or not self.required
            or self.warmup > self.buffer
            or self.params.macd[0] >= self.params.macd[1]
        ):
            raise ValueError("Invalid window configuration")
        return self

    @property
    def fingerprint(self) -> str:
        """Return a stable SHA-256 over normalized configuration including parameters."""
        return digest(
            encode(
                self.model_dump(
                    exclude=set() if self.provider_vwap else {"provider_vwap"}
                )
            ).encode()
        )


def load(
    features: Path = Path("config/features.yaml"),
    indicators: Path = Path("config/indicators.yaml"),
) -> Config:
    """Read two local YAML documents without loading credentials or environment overrides.

    Parameters
    ----------
    features : Path
        Local YAML file defining frame widths, limits and quality policy.
    indicators : Path
        Local YAML file of indicator parameters in bars.

    Returns
    -------
    Config
        Immutable validated feature configuration.
    """
    return Config(
        **yaml.safe_load(features.read_text()),
        params=yaml.safe_load(indicators.read_text()),
    )


@dataclass(frozen=True)
class Indicator:
    """A scalar nullable float output computed from the final row of named arrays.

    The registry supplies a bounded trailing window. History counts include
    the current bar. The callable must be causal and free of external state.
    """

    name: str
    history: int
    fields: tuple[str, ...]
    compute: Callable[[Inputs], float | None]
    version: str = "1"
    frames: tuple[int, ...] = (1, 60, 300, 900)


class Registry:
    """Validate definitions once and share them across independent rolling states."""

    def __init__(self, c: Config) -> None:
        """Start an empty catalog with the experiment's memory bound.

        Parameters
        ----------
        c : Config
            Validated feature settings and indicator periods for the run.
        """
        self.c = c
        self.items: dict[str, Indicator] = {}

    def add(self, item: Indicator) -> None:
        """Register one unique name or reject an impossible history requirement.

        Parameters
        ----------
        item : Indicator
            Scalar definition with a unique name, field requirements and minimum history.
        """
        if item.name in self.c.disabled:
            return
        if (
            item.name in self.items
            or not 1 <= item.history <= self.c.buffer
            or not set(item.fields) <= {"open", "high", "low", "close", "volume"}
        ):
            raise ValueError("Invalid indicator " + item.name)
        self.items[item.name] = item

    def calculate(self, bars: Sequence[BarEvent]) -> Values:
        """Evaluate the last finalized observation, preserving unavailable outputs as null.

        Parameters
        ----------
        bars : Sequence[BarEvent]
            Ordered bars for one symbol, origin and width. The last bar is the observation.

        Returns
        -------
        Values
            One float or null per enabled indicator.
        """
        cols = np.array(
            [(b.open, b.high, b.low, b.close, b.volume) for b in bars], dtype=float
        ).T
        arrays = dict(
            zip(("open", "high", "low", "close", "volume"), cols, strict=True)
        )
        return self.evaluate(arrays, bars[-1].timeframe)

    def evaluate(self, arrays: Inputs, width: int) -> Values:
        """Apply identical scalar definitions to ordered, equal-length cached vectors."""
        length = len(arrays["close"])
        return {
            n: float(x)
            if length >= i.history
            and width in i.frames
            and (x := i.compute(arrays)) is not None
            and np.isfinite(x)
            else None
            for n, i in self.items.items()
        }

    def batch(self, bars: Sequence[BarEvent]) -> Iterator[Values]:
        """Yield causal prefixes for a single ordered symbol and width.

        Parameters
        ----------
        bars : Sequence[BarEvent]
            Ordered bars for one symbol, origin and width. The last bar is the observation.

        Yields
        ------
        Values
            One mapping per completed bar, including warm-up rows.
        """
        for end in range(1, len(bars) + 1):
            yield self.calculate(bars[max(0, end - self.c.buffer) : end])
