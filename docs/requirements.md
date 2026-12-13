# Acceptance requirements for future phases

- Configure US equity watchlists. Distinguish [IEX and SIP coverage](https://docs.alpaca.markets/docs/market-data-faq). Preserve trades, quotes, minute bars and news when authorized. Build 1s, 1m, 5m and 15m OHLCV from suitable inputs. Never infer trades from minute bars.
- Test holidays, early closes, halts, stale quotes, rate limits, reconnects, duplicates and late corrections. Use exchange-local calendars with UTC storage. Partition by provider, feed, event type, timeframe and date. Record source hashes, symbol universe, adjustments and retrieval time.
- Share completed-bar VWAP, EMA 9/21/50, SMA, RSI, MACD, ATR, Bollinger Bands, ADX, OBV, relative volume, opening range, spread, returns and realized volatility. Define warm-up and session resets.
- Evaluate VWAP, opening range breakout, EMA crossover, momentum and mean reversion independently. Signals include ID, time, symbol, strategy version and ID, BUY/SELL/HOLD, rationale, reference price, proposed size, stop, target, expiry and feature snapshot.
- Benchmark VectorBT, Backtrader, NautilusTrader and Qlib on common fixtures before selecting a replay engine. Include spreads, slippage, fees, latency, partial fills, sessions and capital. Report gross and net P&L, win rate, profit factor, maximum drawdown, Sharpe, Sortino, expectancy, turnover, holding time, costs and rejection count.
- Dashboard labels simulated balances and market provenance separately. Show cash, buying power, realized and unrealized P&L, positions, orders, trades, signals, limits, drawdown, predictions, strategy performance and health.
- Correlate structured logs with ingestion rates, reconnects, freshness, feature, signal, inference and execution latency, rejected signals and orders, exposure, daily P&L, drawdown and kill switch state. Exercise alerts against recovery runbooks.

[Documentation home](index.md)
