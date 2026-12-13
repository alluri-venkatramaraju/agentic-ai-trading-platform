# Agentic AI intraday trading platform

Phase 1 provides read-only market data ingestion, immutable storage and deterministic replay. Local and mocked checks are available. Phase 2 adds descriptive technical indicators, replayable feature generation and local Gold publication. No strategies or order execution are implemented.

See the [CLI user guide](docs/cli_user_guide.md) for option placement, downloads, replay, features and troubleshooting.

## Phase 2 research

Start with the [indicator catalog](docs/indicator_catalog.md), [feature workflow](docs/feature_engineering.md), [contracts](docs/feature_data_contracts.md) and [operating guide](docs/runbooks/features.md). See the [Phase 2 completion report](docs/phase2_report.md).

```sh
uv run --locked trading indicators describe rsi
uv run --locked trading features benchmark --bars 220
uv run dvc repro
make feature-coverage
```

The benchmark and default DVC stages use synthetic bars. Real cloud operations remain separately gated.

Start with the [developer guide](docs/developer_guide.md) to run a local example or the [technical guide](docs/technical_guide.md) to trace a record from the CLI to replay.

## Preview the documentation

Run `make docs-serve` and open <http://127.0.0.1:8000/> for the complete [documentation site](docs/index.md). The developer guide renders class and method documentation from Python docstrings. The preview reloads when Markdown or source files change. Run `make docs` to build and check the site in `site/`.

## Development

Open this repository directly in VS Code. Start Codex here or in a subdirectory so the repository skills are in its discovery path. With Python 3.12, uv, actionlint and Gitleaks available, run these commands from the repository root.

```sh
make setup
make validate-skills
make check
make security
```

Setup uses the lockfile. The dependency audit queries a public advisory service. Tests need no brokerage account, credentials or .env file.

## Working with skills

Check the [phase gates](ROADMAP.md) and [mandatory routes](AGENTS.md). Use the [catalog](docs/skills_catalog.md) to find the right skill. For example, ask Codex to “Use $platform-architect to review the offline module boundaries without editing files.” If the skill picker omits local skills, check the working directory and reopen the session at the repository root.

See the [architecture](docs/architecture.md), [security boundaries](docs/security.md) and [verification template](docs/templates/verification_report.md).

## Research storage

The project includes an initialized DVC project with S3 support. The default remote is `trading-storage` at `s3://trading-ai-agent-us-east-1/dvc-remote` in `us-east-1`. Authentication uses the existing AWS credential provider chain. Keep credentials out of configuration and logs. Do not reinitialize the project or replace the remote.

Local checks from the repository root use the project environment.

```sh
uv run dvc --version
uv run dvc root
uv run dvc config core.remote
uv run dvc config remote.trading-storage.region
uv run pytest -q tests/unit/test_research_storage.py
```

These checks establish local configuration only. Use [config/market.yaml](config/market.yaml) and the [settings schema](src/trading_platform/core/settings.py). Environment overrides use PLATFORM_ plus uppercase field names. Lists use JSON. Run from the project root. The CLI reads paper credentials from the ignored `.env` without exporting them. Use `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `ALPACA_PAPER=true` and optionally `ALPACA_DATA_FEED=iex`. Exported pairs take priority over file pairs. Within each source, PLATFORM_KEY and PLATFORM_SECRET take priority. Keep each pair together. PLATFORM_FEED overrides ALPACA_DATA_FEED, which overrides YAML. AWS uses the existing provider chain with optional PLATFORM_PROFILE. No credentials are needed for offline checks.

## Market data CLI

Global options precede the command group. Use --config-file, --symbols AAPL,MSFT, --start YYYY-MM-DD and --end YYYY-MM-DD to select inclusive trading dates. Defaults request 30 closed XNYS sessions of one-minute IEX bars. Extended sessions are off. Tick downloads require explicit --kind trades or --kind quotes.

```sh
uv run trading config check
uv run trading connectivity check
uv run trading --dry-run market-data download
uv run trading --dry-run market-data stream
uv run trading storage status
uv run trading storage flush
uv run trading storage recover
uv run trading market-data validate
uv run trading market-data query --quality
uv run trading --symbols AAPL market-data query --width 60 --origin provider
uv run trading market-data query --width 60 --export data/compact.parquet
uv run trading dataset snapshot --track
uv run trading dataset verify snapshots/<manifest-id>.json
uv run trading market-data replay --snapshot snapshots/<manifest-id>.json --speed 10
```

Replace manifest placeholders with the path printed by snapshot. Query, validation, snapshots and replay need published input. Use speed 0 for maximum speed and 1 for recorded timing. Query export compacts into a new file without deleting the source. The offline rehearsal is `uv run pytest -q tests/unit/test_market.py`. Exit codes are 0 for success, 1 for runtime or quality failure and 2 for usage errors. Empty query selections emit no rows.

### External commands require prior approval

```sh
uv run trading --network connectivity check
uv run trading --network --s3 connectivity check
uv run trading --network market-data download
uv run trading --network market-data stream
```

The first two send one Alpaca latest-bar request and one AWS HeadBucket respectively. Acquisition defaults to local storage. Adding --s3 to download or stream authorizes storage operations at the CLI level and requires separate upload approval. No command provisions resources or pushes DVC objects. See [ingestion](docs/runbooks/market_data_ingestion.md), [contracts](docs/data_contracts.md), [lake layout](docs/data_lake_design.md), [DVC](docs/dvc_architecture.md) and [recovery](docs/runbooks/data_recovery.md).

## Historical IEX release

The [historical runbook](docs/runbooks/historical_backfill.md) covers the initial run, resumption, incremental updates, S3 publication, DVC receipts and DuckDB examples. The December 13, 2026 audit covers January 2 through December 11. All ten symbols span 238 sessions. The release contains 919,348 observed minutes, 179,677 complete five-minute bars and 57,627 complete fifteen-minute bars. Open `reports/history/index.html` locally and see `reports/history/quality.json` for the 30 audited groups.
