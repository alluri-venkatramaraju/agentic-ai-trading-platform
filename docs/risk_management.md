# Experimental paper policy

Only offline mode exists. Future limits use USD 1,000 starting capital, 0.5% planned risk per trade ($5 initially), 1% daily loss threshold ($10 initially) and 20% position allocation ($200 initially). Prohibit leverage, shorts and options. Default to flat by session close. These assumptions cannot guarantee maximum losses or profitability.

Before Phase 4 specify equity reference times, drawdown calculation, concurrency, quote age, order rate, broker restrictions and close buffers. Reserve cash and exposure atomically including open orders. Deny uncertain entries. Keep emergency cancellation and validated risk reduction available independently of models.

On breach halt new entries, request cancellation, reconcile acknowledgements and fills, and escalate unresolved exposure. Persist the halt through restart until verified recovery. Explicitly report residual positions after halts or failed liquidation. See [paper simulation limitations](https://docs.alpaca.markets/docs/paper-trading).

[Documentation home](index.md)
