# Feature data contracts

The [Feature class](developer_guide.md#trading_platform.features.engine.Feature) validates the features1 schema. Explicit null denotes missing information. The release validator checks enabled names, configuration, available frames, ordering and duplicate revisions.

| Fields | Meaning |
| --- | --- |
| symbol, source, feed, origin | Instrument, provider, IEX or SIP and provider or locally aggregated bars |
| timestamp, close, timeframe | UTC interval start, exclusive end and width in seconds, anchored at regular exchange open |
| available, processed | Earliest delivered decision time and processing clock. Historical runs default to simulated processing at availability. A stream adapter may supply a later real clock |
| version, schema_id, config_hash | Experiment version, wire schema and SHA-256 of normalized configuration including periods |
| dataset | Parent receipt ID, selected object digest or explicit stream parent |
| values, aligned | Nullable float mapping and higher-width snapshots keyed by seconds. Missing or expired snapshots are null |
| warm, quality | Bar-count completion and one of warming, missing or ready |
| finalized, revision | Only closed bars are admitted. Higher revisions replace only the latest matching interval |

## Consumption rules

Close must precede or equal availability, which must precede or equal processing. A feature can exist before readiness. Defaults require 200 retained candles and non-null EMA 9 and RSI. Set `require_aligned: true` to require all configured higher widths. Optional inputs can still be absent. Use `Feature.consume(name, width)` to enforce both readiness and availability. Never substitute zero.

Each higher-width bar expires one width after its close and must have closed by the target candle's end. Stale quotes are suppressed independently of candle readiness. Missing trade or quote ages are null. Price indicators span sessions. Intraday aggregates reset on the first accepted event of the next exchange session.

Repeated event IDs within the bounded cache, backward clocks, early bars, older revisions and invalid observations are rejected. The late policy can raise instead. An accepted latest correction emits a new row at its own availability. Rebuild a new release from corrected ordered data for older changes. Replay from the same parent and prefix to reconstruct after shutdown. Resume only after all records sharing the checkpoint timestamp have committed.

[Gold storage](data_lake_design.md) · [Operations](runbooks/features.md)
