# Technical indicator catalog

All outputs describe observed data. Periods count finalized bars, including the latest bar. Prices use USD, volumes use the provider's quantity unit and fractional returns use 1.0 for 100%. The defaults below come from `config/indicators.yaml`. Use `uv run --locked trading indicators describe rsi` for the active registry definition.

## Rolling indicators

C, H, L, O and V denote close, high, low, open and volume. A lag of n means n earlier observations, even across sessions. A zero denominator in a custom ratio returns null. Native TA-Lib conventions apply to native outputs, including flat-series RSI.

| Outputs | Definition and units | First eligible history |
| --- | --- | --- |
| EMA 9, 21, 50, 200 | TA-Lib SMA seed, smoothing 2/(n+1), USD | n |
| SMA 20, 50, 200 | Mean close, USD | n |
| slope_ema, deviation_ema, deviation_sma | EMA change in USD per bar, or C/mean − 1 | n+1 for slope, n for deviation |
| cross | Adjacent EMA difference moving from nonpositive to positive (+1), nonnegative to negative (−1) or neither (0) | Slower period + 1 |
| plus_di, minus_di, adx | Wilder directional movement relative to true range and smoothed directional strength, scale 0–100 | 15 for DI, 28 for ADX |
| rsi | Wilder ratio of smoothed gains to total movement, scaled to 100 | 15 |
| macd, macd_signal, macd_hist | TA-Lib fast 12 minus slow 26 EMA, signal EMA 9 and residual in USD | 34 |
| roc | 100 × (C / lagged close − 1), lag 5, 10 or 20 | lag + 1 |
| stoch_rsi_k, stoch_rsi_d | RSI 14 position in its 5-value range, 3-value SMA smoothing, scale 0–100 | 21 |
| return, log_return | C / lagged close − 1 and natural log price ratio, lags 1 and 5 | lag + 1 |
| acceleration | Change in the one-bar simple return | 3 |
| atr, natr | Wilder mean of max(H−L, abs(H−previous C), abs(L−previous C)), USD and 100 × ATR/C | 15 |
| bb_upper, bb_middle, bb_lower | SMA 20 plus or minus 2 population standard deviations | 20 |
| bb_width, percent_b | Band span divided by middle, and (C−lower)/span. Percent B can exceed the bands | 20 |
| std, realized_vol | Population standard deviation of 20 closes in USD, and square root of the sum of 20 squared log returns without annualization | 20 and 21 |
| range, body, upper_wick, lower_wick | H−L, C−O, H−max(O,C), min(O,C)−L in USD | 1 |
| obv | TA-Lib seeds with the first retained volume, then adds or subtracts volume by close direction | 1 |
| volume_mean, rvol, volume_roc | Mean of last 20 including current, V/mean of prior 20, V/V lagged 20 − 1 | 20, 21, 21 |
| dollar_volume | C × V, USD proxy | 1 |

## Intraday values

- **Trade VWAP** divides cumulative eligible trade price × size by cumulative size. Eligibility follows Phase 1 conditions (empty, @ or space). It is exact for observed eligible trades only. Gaps in the feed can affect the result.
- **Approximate bar VWAP** weights (H+L+C)/3 by bar volume from the session open. Missing slots suppress the approximation. `vwap_deviation` uses C/VWAP − 1 with observed trade VWAP preferred. Both source values stay separate.
- **Time-of-day RVOL** divides cumulative volume by the mean cumulative volume at the same elapsed close across five retained sessions. Missing slots or a zero mean yield null.
- **Liquidity** uses mid = (ask+bid)/2, spread = ask−bid, spread bps = 10,000 × spread/mid and imbalance = (bid size−ask size)/(bid size+ask size). Quote and trade ages are seconds since event time. Quotes older than 15 seconds yield null price and size features. IEX observations cover that feed alone.
- **Opening ranges** freeze the maximum H and minimum L after 5, 15 and 30 contiguous minutes. Coarser bars cannot reconstruct finer boundaries. Distance is C minus the boundary in USD.
- **Session context** includes the first open, previous complete adjacent session high, low and close, open/previous close − 1, and elapsed and remaining minutes at candle close. XNYS handles holidays, DST and early closes.

See the [data contract](feature_data_contracts.md) for readiness and [feature processing](feature_engineering.md) for numerical reproducibility.
