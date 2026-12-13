# CLI user guide

Run commands from the directory containing `pyproject.toml`. Use `uv run trading` to launch the project CLI. The examples use zsh or Bash. A trailing backslash continues a command on the next line. Leave no spaces or blank lines after it.

## Download one-minute bars

**Put `--symbols`, `--start` and `--end` before `market-data`.** Historical bar downloads use one-minute bars automatically. Omit `--timeframe 1m`.

Preview the selection without contacting Alpaca or S3.

```sh
uv run trading --dry-run --symbols AAPL,NVDA,SPY \
  --start 2026-11-01 --end 2026-12-12 \
  market-data download --kind bars
```

Look for the three symbols, feed `iex`, `network: false` and `s3: false` in the JSON output. Dates select completed exchange sessions inclusively. November 1 was a Sunday and December 12 was a Saturday. The first eligible session was November 2 and the last closed on December 11 at 21:00 UTC. A dry run previews the global selection only. Use the action's `--help` to check its options.

After authorization for an Alpaca read, download to the **local lake**.

```sh
uv run trading --network --symbols AAPL,NVDA,SPY \
  --start 2026-11-01 --end 2026-12-12 \
  market-data download --kind bars
```

Check [storage and quality](#check-storage-and-quality) after the download. To download trades or quotes, replace `--kind bars` with `--kind trades` or `--kind quotes`. Tick requests can be much larger. With no symbol or date filters, the default download uses the configured watchlist and 30 completed sessions.

## Understand option order

```text
uv run trading [global options] GROUP [group options] ACTION [arguments and action options]
```

| Location | Options | Purpose |
| --- | --- | --- |
| Before the group | `--symbols AAPL,NVDA`, `--start YYYY-MM-DD`, `--end YYYY-MM-DD` | Select symbols and dates. Use commas without spaces |
| Before the group | `--config-file config/market.yaml`, `--dry-run`, `--network`, `--s3` | Market settings, preview and destination |
| After `features` or `indicators` | `--config config/features.yaml`, `--indicators-file config/indicators.yaml`, `--version v1`, `--timeframe 60` | Select feature settings and output width |
| After `market-data download` | `--kind bars` | Choose bars, trades or quotes |
| After `market-data query` or `market-data replay` | `--width 60 --origin provider` | Select stored candles by width and origin |

Widths are seconds. Use 1, 60, 300 or 900. Filtering to 300 seconds requires existing five-minute candles. A width filter does not aggregate one-minute bars.

```sh
uv run trading --help
uv run trading market-data --help
uv run trading market-data download --help
uv run trading features --help
uv run trading features generate --help
```

## Set up and check credentials

```sh
uv sync --locked
uv run trading config check
uv run trading connectivity check
```

The first command installs locked packages. The two checks run locally. For authorized Alpaca reads, keep `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` together in the ignored project-root `.env` with `ALPACA_PAPER=true`. Exported pairs take precedence. Check that `credentials_present` is true without printing the credentials. The default connectivity check confirms offline mode.

### External access and S3

Run only the specific operation you have authorization for. The following probes make separate external reads. The first requests the latest bars and the second checks the configured bucket region. Neither tests write access.

```sh
uv run trading --network connectivity check
uv run trading --network --s3 connectivity check
```

**The next example writes to S3.** It requires both provider read and storage write approval. It selects the existing bucket in us-east-1 using the AWS credential chain. The SQLite spool remains local.

```sh
uv run trading --network --s3 --symbols AAPL,NVDA,SPY \
  --start 2026-11-01 --end 2026-12-12 \
  market-data download --kind bars
```

Use the same global `--network --s3` flags for subsequent authorized operations on that destination. Without them, queries and storage commands use the local lake. Cloud feature generation also requires `--publish` after `features generate`. Obtain separate approval before publishing.

### Stream market data

After provider streaming approval, start the read-only subscription. Press Ctrl+C once and allow pending data to drain.

```sh
uv run trading --network --symbols AAPL,NVDA,SPY market-data stream
```

## Check storage and quality

Use one ingestion or recovery worker per spool. The following commands inspect local data.

```sh
uv run trading storage status
uv run trading --symbols AAPL,NVDA,SPY market-data validate
uv run trading --symbols AAPL,NVDA,SPY market-data query --quality
```

Status prints `pending` as a row count and byte count, plus the health file path. Validation inspects Bronze records and exits with a failure for rejected, stale or gap records. A download checkpoint can exist before a batch becomes visible to queries.

If the worker has stopped with pending data, run **one** of the following equivalent commands. Either can publish pending records.

```sh
uv run trading storage recover
```

The alias is `uv run trading storage flush`. Check status again. Preserve the spool if recovery fails and follow the [recovery runbook](runbooks/data_recovery.md).

## Query and export

Inspect a single session of Silver bars. Each output line is a JSON record. The second command creates a new Parquet file. Choose an unused filename.

```sh
uv run trading --symbols AAPL --start 2026-11-02 --end 2026-11-02 \
  market-data query --width 60 --origin provider
uv run trading --symbols AAPL --start 2026-11-02 --end 2026-11-02 \
  market-data query --width 60 --origin provider --export data/aapl-20261102.parquet
```

## Daily research workflow

Once local Silver data is available, run the blocks in order in the same terminal. The shell variables carry the actual receipt path and dataset ID between steps.

### 1. Pin and verify the source

```sh
manifest=$(uv run trading --symbols AAPL,NVDA,SPY \
  --start 2026-11-01 --end 2026-12-12 dataset snapshot)
printf '%s\n' "$manifest"
uv run trading dataset verify "$manifest"
```

Expect a JSON receipt path followed by a verified object count. Add `--track` after `dataset snapshot` to register the receipt locally with DVC. Keep the original Parquet objects available.

### 2. Replay or inspect indicators

```sh
uv run trading --symbols AAPL market-data replay --snapshot "$manifest" --width 60 --speed 0
uv run trading indicators list
uv run trading indicators describe ema_9
```

Speed 0 runs without pacing, 1 follows recorded timing and 10 runs ten times faster. Replay emits normalized events on stdout and health information on stderr.

### 3. Generate and validate local Gold features

```sh
result=$(uv run trading --symbols AAPL,NVDA,SPY features --timeframe 60 \
  generate --manifest "$manifest")
printf '%s\n' "$result"
parent=$(printf '%s\n' "$result" | uv run python -c 'import json, sys; print(json.load(sys.stdin)["dataset"])')
uv run trading features --timeframe 60 validate "$parent"
uv run trading features --timeframe 60 query "$parent"
uv run trading features --timeframe 60 snapshot "$parent"
```

Generation returns a row count, parent dataset ID and configuration hash. Use the **dataset ID** for feature commands and the **receipt path** for market-data commands. Keep the same feature configuration throughout. Validation reports a count. Query returns ready rows by default. The final command writes a local feature receipt.

To inspect warm-up rows, use `uv run trading features --timeframe 60 query "$parent" --include-unready`. The default readiness threshold is 200 candles. See the [indicator catalog](indicator_catalog.md) and [feature contract](feature_data_contracts.md).

### 4. Calculate features from a replay

```sh
uv run trading market-data replay --snapshot "$manifest" --speed 0 | \
  uv run trading features --timeframe 60 stream "$parent"
```

This pipeline reads historical JSON lines and emits features to stdout. It does not open a provider subscription or publish Gold. For delayed live-origin events, preserve availability with the envelopes described in [feature operations](runbooks/features.md).

## Benchmark and reproduce offline

The benchmark and default DVC configuration use synthetic data. Run from the repository root. Review `params.yaml` first if the default input has changed.

```sh
uv run trading features benchmark --bars 220
uv run dvc repro
uv run dvc status
```

The benchmark reports throughput, latency, memory, CPU and parity differences. Expect zero differences. The DVC stages write local artifacts under `data/features_dvc/`. See [DVC release management](dvc_architecture.md) for lineage and recovery.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `No such option: --symbols` | Move the symbols and date flags before `market-data` |
| `No such option: --timeframe` | Omit it for downloads. Use `--width 60` after market query or replay, or `features --timeframe 60 generate` |
| `Paper data credentials required` | Run `config check` from the project root. Check that both keys are in the same credential source |
| Empty market query | Check destination, dates, symbol, width, origin and pending spool rows |
| No ready features | Inspect warm-up rows and verify the parent ID, config hash and available history |
| Mixed candle origins | Set `origin: provider` or `origin: local` in the selected feature YAML, then regenerate |
| Exit code 2 | Inspect help at the level where the flag belongs |
| Exit code 1 | Check stderr, the health file and validation output before retrying |

## Command reference

MkDocs builds the reference below from the installed Typer application. Each option belongs immediately after the command heading that lists it. In a plain Markdown viewer, use `uv run trading --help` or run `make docs-serve` and open [the local guide](http://127.0.0.1:8000/cli_user_guide/).

<!-- trading-cli-reference -->
