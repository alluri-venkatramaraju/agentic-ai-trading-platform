# Historical IEX research

Use the repository root and the ten symbols in `config/market.yaml`. The historical configuration is `config/history.yaml`. Run the local plan first. External operations require authorization for that run. The current release uses raw, unadjusted prices and volumes, including across corporate actions. Exchange dates are New York regular sessions. Stored times are UTC.

## Initial, resume and daily workflow

The same download command serves initial and daily runs. It reads S3 markers and stops for restoration if remote provider partitions are absent locally. Keep the original lake, SQLite spools and data/history together. Set `--sessions 5` to limit an invocation to five missing sessions. The default runs all missing sessions. Only request minute bars.

```sh
uv run --locked python scripts/backfill.py plan
uv run --locked python scripts/backfill.py download --network --s3
uv run --locked python scripts/backfill.py build
uv run --locked python scripts/backfill.py validate
uv run --locked python scripts/backfill.py publish --network --s3
uv run --locked python scripts/backfill.py snapshot --network --s3
uv run --locked --group reports python scripts/history_report.py
```

Rerun the interrupted command. Build replays up to 45 preceding sessions when extending the series. It skips completed symbol-days. Publication uses immutable keys and skips committed files. Snapshot checks remote descriptors and runs local DVC add on receipts. Keep the DVC pointer in version control. The synthetic dvc.yaml rehearsal remains separate. Running the default DVC pipeline does not restore historical files.

The initial selection expands backward until each symbol has 512 complete 15-minute candles. A 200-bar EMA has a 200-bar native seed and about 4.4% residual seed weight after a further 312 bars. Use the identical bounded window for reproducibility. Each rollup requires every minute of its interval. Missing slots are reported as offsets from exchange open in reports/history/sessions.json. Gaps do not automatically prove a provider outage. Recheck changed inputs and issue a new release for historical corrections. Daily resume assumes earlier committed partitions have not changed.

## Inspect or recompute features

```sh
uv run --locked trading --symbols AAPL --start 2026-12-11 --end 2026-12-11 features --config config/history.yaml --timeframe 60 query iex-raw-2026-c0b9fc0f877ca1c4
uv run --locked trading --start 2026-01-01 --end 2026-12-11 features --config config/history.yaml generate --history-days 60
```

The second command creates a separate local batch parent. Use a distinct feature version before experimenting with changed formulas. Keep the original snapshot pinned.

For an independently approved read-only live session, the following subscription emits finalized IEX provider minutes into a cold feature engine. No historical ticks are required. The live command was not executed during backfill.

```sh
uv run --locked python scripts/iex_stream.py --network | uv run --locked trading features --config config/history.yaml --timeframe 60 stream iex-live
```

## Local DuckDB analysis

Run from the repository root using DuckDB. Restrict symbol, date and width to prune partitions. Use the session report to compare against expected trading days. Change the version predicate and group by feature_version for release comparisons.

```sql
CREATE VIEW history AS SELECT * FROM read_parquet(
 'data/local/datalake/gold/technical_indicators/**/*.parquet', hive_partitioning=true);
SELECT feature_version,symbol,timeframe,min(date),max(date),count(distinct date),
 count(*) as rows,count(*)-count(distinct timestamp) as duplicates,
 count("values"['rsi']) as rsi_count,countif(quality='ready') as ready
FROM history GROUP BY ALL;
SELECT symbol,timestamp,"values"['ema_200'] AS ema200,"values"['rsi'] AS rsi
FROM history WHERE timeframe=60 AND date='2026-12-11' AND feature_version='iex_raw_v2'
QUALIFY row_number() OVER(PARTITION BY symbol ORDER BY timestamp DESC)=1;
SELECT timestamp,"values" FROM history WHERE symbol='AMD' AND timeframe=300
 AND date='2026-11-27' ORDER BY timestamp;
```

Open reports/history/index.html locally. Keep plotly.js and charts alongside the page. A view loads at most five sessions. The display uses observed bars only, with provider-weighted VWAP where inputs are complete and separate approximate OHLCV VWAP. Exact trade VWAP and quote metrics remain unavailable.
