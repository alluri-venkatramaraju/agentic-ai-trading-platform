# Feature operations

Run from the project root. Default commands are local. No account or cloud access is needed for this smoke test.

```sh
make setup
uv run --locked trading indicators list
uv run --locked trading indicators describe ema_9
uv run --locked trading features --timeframe 60 benchmark --bars 220
uv run dvc repro
uv run dvc status
make feature-coverage
```

## Generate from local Silver

Keep global filters before the group. Place feature configuration and timeframe before the action. The width filters output while keeping other configured widths for alignment. The root dry run shows the market selection only.

```sh
uv run --locked trading --symbols AAPL --dry-run features generate
uv run --locked trading --symbols AAPL --start 2025-01-06 --end 2025-01-10 features --config config/features.yaml --indicators-file config/indicators.yaml --version v1 --timeframe 60 generate --history-days 45
```

The generation result includes a dataset ID. Substitute that value for PARENT. Use a verified local Phase 1 JSON receipt for MANIFEST. The following commands require matching local data.

```sh
uv run --locked trading features generate --manifest MANIFEST
uv run --locked trading features generate --manifest MANIFEST --after 2025-01-06T21:00:00Z
uv run --locked trading features validate PARENT
uv run --locked trading features query PARENT --include-unready
uv run --locked trading features snapshot PARENT
uv run --locked trading market-data replay --speed 0 | uv run --locked trading features stream PARENT
```

Plain Phase 1 replay JSON uses historical bar-close timing. To retain delayed availability, supply newline-delimited envelopes with `available` as an ISO UTC timestamp and `event` as the normalized object. Use the envelope path for live-origin records. Stream consumes stdin until EOF without opening a provider connection. Use a parent ID matching the replayed input.

## Recovery

- **No Silver input** — verify local commits, symbols, dates, feed and configured frames. The DVC synthetic fixture uses a disposable lake.
- **Rows absent from query** — inspect warm-up with `--include-unready`. Verify the parent, feature version, config hash and source origin.
- **Interrupted write** — preserve the SQLite spool and rerun generation with identical settings and destination. Previously sealed rows are drained first. Confirm object hashes and run validation before consuming the release.
- **Changed input** — restore the verified parent and matching config, or issue a new release. Never overwrite a commit marker. Retain the previous receipt for rollback.
- **Cloud operations** — stop for explicit authorization before any real read, write or push. Root network and S3 switches select the existing bucket. Gold generation additionally requires explicit publication. No remote garbage collection.
