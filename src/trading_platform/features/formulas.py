"""Register descriptive trailing transforms without any strategy decisions."""

from collections.abc import Callable
from functools import partial
from typing import Any

import numpy as np
import talib as ta

from .registry import Config, Indicator, Inputs, Registry, Vector


def ratio(a: float, b: float) -> float | None:
    """Return the quotient or null for a zero denominator.

    Parameters
    ----------
    a : float
        Numerator in the feature’s native units.
    b : float
        Finalized bar or a higher revision of the current final bar.

    Returns
    -------
    float | None
        The quotient or null if the denominator is zero.
    """
    return a / b if b else None


def build(c: Config) -> Registry:
    """Bind configured periods to pure callbacks before processing events.

    Parameters
    ----------
    c : Config
        Validated feature settings and indicator periods for the run.

    Returns
    -------
    Registry
        Scalar definitions bound to the supplied periods.
    """
    r = Registry(c)
    p = c.params
    close = ("close",)
    hlc = ("high", "low", "close")

    def add(
        name: str,
        n: int,
        f: Callable[[Inputs], float | None],
        fields: tuple[str, ...] = close,
    ) -> None:
        """Bind one nullable scalar to its required history and input columns."""
        r.add(Indicator(name, n, fields, f))

    def native(
        name: str,
        n: int,
        fn: Any,
        fields: tuple[str, ...] = close,
        index: int | None = None,
    ) -> None:
        """Take the final value of a TA-Lib vector or selected tuple component."""

        def last(a: Inputs) -> float:
            """Pass arrays in native positional order."""
            out = fn(*(a[k] for k in fields))
            return float((out if index is None else out[index])[-1])

        add(name, n, last, fields)

    def average(name: str, n: int, fn: Callable[[Vector], Vector]) -> None:
        """Register mean, fractional distance and first difference."""
        native(name, n, fn)
        add(
            "deviation_" + name,
            n,
            lambda a: ratio(a["close"][-1] - fn(a["close"])[-1], fn(a["close"])[-1]),
        )
        if name.startswith("ema"):
            add(
                "slope_" + name, n + 1, lambda a: float(np.diff(fn(a["close"])[-2:])[0])
            )

    def crossover(fast: int, slow: int) -> None:
        """Encode a change of side in the adjacent EMA difference."""

        def cross(a: Inputs) -> float:
            """Use the two most recent signed differences only."""
            x, y = (ta.EMA(a["close"], fast) - ta.EMA(a["close"], slow))[-2:]
            return float(1 if x <= 0 < y else -1 if x >= 0 > y else 0)

        add(f"cross_{fast}_{slow}", max(fast, slow) + 1, cross)

    for n in p.ema:
        average(f"ema_{n}", n, partial(ta.EMA, timeperiod=n))
    for n in p.sma:
        average(f"sma_{n}", n, partial(ta.SMA, timeperiod=n))
    for fast, slow in zip(p.ema, p.ema[1:], strict=False):
        crossover(fast, slow)
    for name, func in (
        ("adx", ta.ADX),
        ("plus_di", ta.PLUS_DI),
        ("minus_di", ta.MINUS_DI),
    ):
        native(
            name,
            2 * p.direction if name == "adx" else p.direction + 1,
            partial(func, timeperiod=p.direction),
            hlc,
        )
    native("rsi", p.rsi + 1, partial(ta.RSI, timeperiod=p.rsi))
    fast, slow, signal = p.macd
    for i, name in enumerate(("macd", "macd_signal", "macd_hist")):
        native(
            name,
            slow + signal - 1,
            partial(ta.MACD, fastperiod=fast, slowperiod=slow, signalperiod=signal),
            index=i,
        )
    k, d = p.stochastic
    for i, name in enumerate(("stoch_rsi_k", "stoch_rsi_d")):
        native(
            name,
            p.rsi + k + d - 1,
            partial(ta.STOCHRSI, timeperiod=p.rsi, fastk_period=k, fastd_period=d),
            index=i,
        )
    for n in p.roc:
        native(f"roc_{n}", n + 1, partial(ta.ROC, timeperiod=n))

    def returns(n: int) -> None:
        """Register simple and continuously compounded fractional returns."""
        add(f"return_{n}", n + 1, lambda a: a["close"][-1] / a["close"][-1 - n] - 1)
        add(
            f"log_return_{n}",
            n + 1,
            lambda a: float(np.log(a["close"][-1] / a["close"][-1 - n])),
        )

    for n in p.returns:
        returns(n)
    add(
        "acceleration",
        3,
        lambda a: float(np.diff(a["close"][-2:] / a["close"][-3:-1])[0]),
    )
    for name, func in (("atr", ta.ATR), ("natr", ta.NATR)):
        native(name, p.atr + 1, partial(func, timeperiod=p.atr), hlc)
    bb = partial(
        ta.BBANDS, timeperiod=p.bands, nbdevup=p.deviations, nbdevdn=p.deviations
    )
    for i, name in enumerate(("upper", "middle", "lower")):
        native("bb_" + name, p.bands, bb, index=i)

    def band(a: Inputs, width: bool) -> float | None:
        """Scale band span by its center or locate close within the span."""
        u, m, l = (x[-1] for x in bb(a["close"]))
        return ratio(u - l, m) if width else ratio(a["close"][-1] - l, u - l)

    add("bb_width", p.bands, lambda a: band(a, True))
    add("percent_b", p.bands, lambda a: band(a, False))
    native("std", p.volatility, partial(ta.STDDEV, timeperiod=p.volatility))
    add(
        "realized_vol",
        p.volatility + 1,
        lambda a: float(
            np.linalg.norm(np.diff(np.log(a["close"][-1 - p.volatility :])))
        ),
    )
    ohlc = ("open", *hlc)
    add("range", 1, lambda a: a["high"][-1] - a["low"][-1], hlc)
    add("body", 1, lambda a: a["close"][-1] - a["open"][-1], ohlc)
    add(
        "upper_wick",
        1,
        lambda a: a["high"][-1] - max(a["open"][-1], a["close"][-1]),
        ohlc,
    )
    add(
        "lower_wick",
        1,
        lambda a: min(a["open"][-1], a["close"][-1]) - a["low"][-1],
        ohlc,
    )
    vol = ("volume",)
    native("obv", 1, ta.OBV, ("close", "volume"))
    add(
        "dollar_volume",
        1,
        lambda a: a["close"][-1] * a["volume"][-1],
        ("close", "volume"),
    )
    native("volume_mean", p.volume, partial(ta.SMA, timeperiod=p.volume), vol)
    add(
        "rvol",
        p.volume + 1,
        lambda a: ratio(a["volume"][-1], float(a["volume"][-1 - p.volume : -1].mean())),
        vol,
    )
    add(
        "volume_roc",
        p.volume + 1,
        lambda a: ratio(
            a["volume"][-1] - a["volume"][-1 - p.volume], a["volume"][-1 - p.volume]
        ),
        vol,
    )
    if not set(c.required) <= r.items.keys() or not set(c.disabled).isdisjoint(
        c.required
    ):
        raise ValueError("Missing required indicators")
    return r
