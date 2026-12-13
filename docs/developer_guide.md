# Developer guide

Use this guide to run Phase 1 locally and decide where to make a change. The [technical guide](technical_guide.md) explains the runtime sequence and recovery boundaries.

## Build and preview the documentation

Run `make docs-serve` and open <http://127.0.0.1:8000/>. The preview watches Markdown and Python sources. Run `make docs` for a strict static build in `site/`. Both targets use the locked docs dependency group.

Edit class and method docstrings in `src/trading_platform/`. The [Python API](#python-api) is generated at build time by mkdocstrings using static analysis and NumPy-style parsing. Existing modules pick up new documented public classes automatically. Add a module directive below when introducing a new module. Plain Markdown viewers show the directives.

Use fenced blocks with the language `mermaid` for diagrams. The Mermaid plugin loads its JavaScript in the browser from a CDN, so diagrams require browser access to that resource.

## Start at the repository root

Use Python 3.12 and uv. Install actionlint and Gitleaks for the full checks. The locked setup may download packages. The example below needs no accounts, credentials or external services.

```sh
make setup
uv run --locked trading --help
uv run --locked trading config check
uv run --locked trading connectivity check
```

With the default flags, connectivity checks local readiness only. Global options go before the command group. Command options follow the subcommand. Use `uv run --locked trading market-data download --help` to inspect the supported arguments without starting a download.

## Follow a single trade offline

Run this block from the root. It bypasses the provider and CLI configuration loader, uses a temporary local lake and removes its files on exit. It exercises normalization, durable staging, publication and verified reads.

```sh
uv run --locked python - <<'PY'
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from trading_platform.core.settings import Settings
from trading_platform.market_data.pipeline import Pipeline
from trading_platform.storage.lake import Lake, Local
from trading_platform.storage.research import Research

with TemporaryDirectory() as temp:
    root = Path(temp)
    settings = Settings(root=root / "lake", spool=root / "spool", symbols=("AAPL",))
    lake = Lake(settings, Local(settings.root))
    pipeline = Pipeline(lake)
    now = datetime(2025, 1, 6, 15, tzinfo=UTC)
    trade = {"T": "t", "S": "AAPL", "i": 1, "p": "101.25",
             "s": 2, "t": now.isoformat(), "c": ["@"]}
    records = pipeline.process([trade], now, live=False)
    pipeline.spool.append(records)
    assert pipeline.spool.flush() == 1
    reader = Research(lake)
    parts = reader.select(lake.parts())
    [(available, event)] = reader.events(parts)
    assert event.symbol == "AAPL"
    print(available.isoformat(), event.symbol, event.kind)
PY
```

The single returned event is the AAPL trade. An open aggregation window needs more event time or session finalization before it produces a bar. To inspect the intermediate results, set breakpoints at `append`, `flush` and `select` inside the temporary directory context.

## Choose the change location

| Change | Start here | Regression cases |
| --- | --- | --- |
| Flags or configuration | [CLI](developer_guide.md#trading_platform.cli) and [settings](developer_guide.md#trading_platform.core.settings) | Offline defaults, missing or partial credentials, rejected live mode |
| REST pages or subscriptions | [Alpaca adapter](developer_guide.md#trading_platform.market_data.alpaca) | Mock pagination, interruption, reconnect and missing data |
| Event fields | [Events](developer_guide.md#trading_platform.market_data.events) | Decimal precision, UTC timestamps, invalid rows and round-trip reads |
| Session rules or aggregation | [Quality and windows](developer_guide.md#trading_platform.market_data.quality) | Early close, repeated IDs, late trades and bucket boundaries |
| Concurrency or shutdown | [Pipeline](developer_guide.md#trading_platform.market_data.pipeline) and [health](developer_guide.md#trading_platform.market_data.health) | Backpressure, interrupted writes and final metrics |
| Publication | [Lake and spool](developer_guide.md#trading_platform.storage.lake) | Retry identical bytes, reject collisions, ignore incomplete batches |
| Research reads | [Research](developer_guide.md#trading_platform.storage.research) and [replay](developer_guide.md#trading_platform.market_data.replay) | Hash mismatch, ordering ties and future data visibility |

## Document and verify a change

Give each class a responsibility and describe the state it owns. For each method, document units, time zone, ordering, return meaning, failure conditions and durable side effects where relevant. Use NumPy sections such as `Parameters`, `Returns`, `Yields`, `Raises` and `Notes`. Skip empty sections. For Typer callbacks keep the first paragraph suitable for terminal help and separate internal detail with `\f`.

Add a focused automated regression test with synthetic rows, temporary paths and mocked transports. Run the following checks and record actual results, including skips and failures. Gitleaks scans local files, so keep its output redacted. If it stops the security target, run the dependency audit separately.

```sh
unset APPROVED_PHASE1_PROBE
make check
make security
uv run --locked pip-audit --skip-editable --progress-spinner off
```

Keep paper credentials out of fixtures, YAML, shell history and logs. Leave external probes disabled unless separately authorized. Research consumers should receive verified data only, without brokerage credentials, order tools or permission to change risk limits.

## Python API

Select a module from the table of contents or search by class name.

::: trading_platform.cli

::: trading_platform.core.exceptions

::: trading_platform.core.settings

::: trading_platform.market_data.alpaca

::: trading_platform.market_data.events

::: trading_platform.market_data.health

::: trading_platform.market_data.pipeline

::: trading_platform.market_data.quality

::: trading_platform.market_data.replay

::: trading_platform.storage.lake

::: trading_platform.storage.manifest

::: trading_platform.storage.research

## Feature API

See the [catalog](indicator_catalog.md) for units and the [runbook](runbooks/features.md) for examples.

::: trading_platform.features.batch

::: trading_platform.features.benchmark

::: trading_platform.features.commands

::: trading_platform.features.engine

::: trading_platform.features.formulas

::: trading_platform.features.gold

::: trading_platform.features.metrics

::: trading_platform.features.offline

::: trading_platform.features.registry

::: trading_platform.features.session

::: trading_platform.features.validation

## Historical research

[Backfill and recovery](runbooks/historical_backfill.md)

::: trading_platform.features.history

::: trading_platform.features.release

::: trading_platform.features.publish

::: trading_platform.features.audit
