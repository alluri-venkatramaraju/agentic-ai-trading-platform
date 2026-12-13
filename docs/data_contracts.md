# Market data contracts v1

[Event classes and Arrow schema](developer_guide.md#trading_platform.market_data.events) share symbol, source, feed, schema_version, event_id, timestamp, ingested, exchange, conditions, raw and quality. Timestamps must be aware and are normalized to UTC microseconds. Raw JSON retains the provider timestamp for sub-microsecond audit. Prices and quantities use Decimal and decimal128(24,9). REST and socket decimal tokens preserve their text in normalized raw JSON. Wire formatting and field order can change.

| Type | Payload | Validation |
|---|---|---|
| TradeEvent | price, size, provider ID in raw | Positive values |
| QuoteEvent | bid, ask, bid_size, ask_size, venue metadata in raw | Positive prices, nonnegative sizes, reject crossed markets |
| BarEvent | open, high, low, close, volume, timeframe in seconds, origin, revision | Positive bounded OHLC and nonnegative volume |
| MarketStatusEvent | status and original code details | Apply observed halts to that session |
| DataQualityEvent | reason and rejected payload | Invalid schema uses receipt time and UNKNOWN if symbol is untrusted |

## Ordering and quality

Trade identity hashes symbol, feed, timestamp, exchange and provider ID when present. Other records use feed and canonical wire payload. Keep recent identities up to ten times queue capacity. Out-of-order events inside the watermark may update open windows. Late inputs, duplicates, stale inputs, invalid rows and out-of-session events remain in bronze. Provider updated bars carry revision 1 and remain separate from their initial version. Distinct updates retain different hashes. Status and malformed records have separate paths. Do not infer a missing trade from a missing bar. Count intraday provider bar jumps and empty sessions as potential gaps. No synthetic bars are generated.

XNYS schedules supply holidays, DST and early closes. Regular sessions are half-open. Optional extended mode uses a 04:00 to 20:00 New York policy on session days. It does not model venue-specific shortened extended sessions. Observed halt codes H, P, T1 and T2 suspend admission until a trading/resumption code or new session. Absence of status is not proof of continuous trading.

## Local aggregation and replay

Use only validated trades with no conditions or regular sale markers (at sign or space). This conservative subset is not a consolidated tape eligibility implementation. Anchor 1, 60, 300 and 900 second half-open intervals to session open. Order by event time then identity for ties. Watermark equals maximum eligible symbol time minus five seconds by default. Emit completed nonempty windows only. Closed local revision zero bars remain immutable. For late data rebuild a distinct release and retain the prior snapshot. Keep provider and local origins separate when querying research inputs.

Replay uses Parquet availability, timestamp, symbol and identity. Historical provider bars are assumed available at close, historical local bars at their closed boundary, and revisions and streamed rows no earlier than observation. Live derived bars use finalization receipt time. Historical data lacks original dissemination delays and may already contain vendor corrections. Do not use historical ingestion timestamps as predictive features. Replay cannot prove true point-in-time correctness of a restated feed. Inject a simulation callback into Replay and use pause, resume and stop for programmatic control. Speed 0 yields cooperatively, 1 uses recorded intervals and larger values accelerate delivery.

[Documentation home](index.md)
