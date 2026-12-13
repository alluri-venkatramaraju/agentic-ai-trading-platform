# Phase 2 completion report

## Executive summary

The local implementation passes the twelve Phase 2 engineering milestones. The approved scope is descriptive feature engineering for paper research. The same event engine produced byte-identical records for disk and in-memory inputs on the measured fixture. Real publication and streaming remain unverified. Phase 3 has not started.

Technical analysis led the work. Market data and quantitative strategy supplied causal data and calculation checks. Platform architecture, data lake, AWS and FinOps guided isolation and publication. DVC, MLOps, DevOps, security and testing covered lineage, build, permissions and verification. No trading policy, execution, model training or cloud infrastructure was added.

## Milestones

| Milestone | Local result | Passing suite at gate |
| --- | --- | ---: |
| 2.1 | Native TA-Lib wheel and [architecture](adr/013.md) | 76 |
| 2.2 | Typed configuration and registry | 77 |
| 2.3 | Trend and momentum vectors | 78 |
| 2.4 | Volatility, candles and volume | 79 |
| 2.5 | Session, opening ranges, liquidity and VWAP | 80 |
| 2.6 | Bounded streaming, deduplication, correction and shutdown | 81 |
| 2.7 | Local Silver, DuckDB, pinned receipt and incremental output | 82 |
| 2.8 | Point-in-time alignment | 83 |
| 2.9 | Readiness, schema and lineage validation | 84 |
| 2.10 | Gold persistence, local round trip and mock S3 retry | 85 |
| 2.11 | Four offline DVC stages | 86 |
| 2.12 | CLI, health, benchmarks, tests and documentation | 94 |

Every gate ran formatting, lint, strict type checking and offline tests. Each skipped two opt-in external probes. The operator reported earlier successful Alpaca and S3 reads. No Phase 1 blocker prevented offline implementation.

## Code and contracts

- New `src/trading_platform/features/` modules include registry, formulas, session, engine, batch, validation, gold, offline, metrics, benchmark, commands and package initialization. The [developer guide](developer_guide.md#feature-api) renders their Python documentation.
- Updated `src/trading_platform/cli.py` and `storage/lake.py` reuse the existing CLI, Parquet writer, sealed SQLite queue, storage adapters and marker protocol.
- Added `config/indicators.yaml`, `config/features.yaml`, `config/feature_fixture.yaml`, `params.yaml`, `dvc.yaml`, generated `dvc.lock` and `tests/unit/test_features.py`. Updated the uv project and lock, .dvcignore, Makefile, CI, README, ROADMAP, MkDocs navigation and guides.
- The [catalog](indicator_catalog.md) defines 56 registered scalar calculations plus the session, tape and liquidity fields. The [contract](feature_data_contracts.md) covers clocks, nulls, lineage, finalization, readiness and revisions. [Feature engineering](feature_engineering.md) documents the common computation path and tolerances.

## Verification evidence

| Check | Observed |
| --- | --- |
| `make check` | 94 passed, 2 skipped. Ruff, strict MyPy across 38 files, workflow checks and 18 skill validations passed |
| `make feature-coverage` | 19 tests passed. 760 of 792 statements covered, 95.96% against 85% |
| `make docs` | Strict build passed. The generated site includes the Python reference and Mermaid diagrams |
| Numerical checks | Nonmonotonic TA-Lib vectors and independent return, volatility, candle and volume expectations passed |
| Causality | Early delivery rejected, valid retry accepted, incomplete 5/15-minute bars excluded, stale snapshots expired, opening ranges withheld until complete |
| Replay and memory | Deterministic pinned replay, warm prefix resumption, 420 observations in a 201-bar window, parity across eviction and EOF closure passed |
| [Gold](data_lake_design.md) | Parquet round trip passed. Injected S3 failure retained a sealed row. Retry used conditional creation with the marker last |
| [DVC](dvc_architecture.md) | Two forced runs with run cache disabled produced identical lockfiles and manifests. Local status was up to date |
| Security | Full workspace secret scan and dependency audit remain open |

The default 220-row synthetic DVC release ID was `1231aefde1d1f925b17e61cde0f1016e92cde2468bad4ed786f31ceaee19d455`. The checkout had no Git HEAD, so the recorded Git revision is null. The release identifier hashes the parent receipt and quality record. No DVC push or remote garbage collection ran.

## CPU benchmark

Command used on macOS arm64 with Python 3.12.14 and TA-Lib 0.8.4.

```sh
uv run --locked trading features benchmark --bars 220
```

The default IEX watchlist was SPY, QQQ, NVDA, AAPL, MSFT, AMZN, META, AMD, TSLA and GOOGL. Each independent width used 220 synthetic finalized candles per symbol.

| Width | Rows | Indicator mean µs | Feature mean µs | Historical rows/s | Stream events/s | Batch CPU % | Stream CPU % | Peak MiB | Differences |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 minute | 2,200 | 244.4 | 267.1 | 3,054.1 | 3,501.4 | 103.3 | 100.0 | 221.5 | 0 |
| 5 minutes | 2,200 | 246.0 | 269.4 | 2,923.9 | 3,471.9 | 105.1 | 100.0 | 244.4 | 0 |
| 15 minutes | 2,200 | 243.6 | 267.0 | 2,933.1 | 3,504.6 | 110.2 | 100.0 | 261.9 | 0 |

Parity compared serialized row hashes for all 6,600 observations. Historical timing includes reading local verified Parquet and hashing output. Streaming includes event processing and hashing. Mean feature latency covers the event callback through row construction, before metrics export. CPU is process time divided by wall time and can exceed 100% with DuckDB threads. Peak RSS is the process high-water mark including fixtures and accumulated runs. These measurements exclude input generation, remote latency, provider traffic and Gold uploads. They do not establish live service capacity.

## Operations and open risks

```sh
uv run --locked trading indicators list
uv run --locked trading indicators describe ema_9
uv run --locked trading --symbols AAPL features --timeframe 60 generate
uv run --locked trading features validate PARENT
uv run --locked trading features query PARENT
uv run --locked trading features snapshot PARENT
uv run --locked trading market-data replay --speed 0 | uv run --locked trading features stream PARENT
```

Use matching local Silver and the returned dataset ID in place of PARENT. See the [runbook](runbooks/features.md) for configuration, recovery and delayed-event envelopes.

- **Credential handling** — Gitleaks found two generic API key matches in the ignored local .env. Values were not printed or changed. The scan stopped the make security target. Independent pip-audit reported six rows across diskcache 5.6.3 and orjson 3.13.0, with five distinct advisory IDs and no fixed version listed. Remediation is outstanding.
- **Data quality** — IEX is a single feed. Observed trade VWAP depends on complete eligible inputs. Sparse or missing slots suppress affected session outputs. A rolling seed changes recursive values after eviction. Late corrections beyond the latest candle require reconstruction. Use availability envelopes when historical timing cannot represent delayed delivery.
- **Operational limits** — Streaming is a normalized event consumer. It does not subscribe directly to Alpaca. Incremental output rebuilds from input history. DVC-managed receipts require matching local objects. Benchmarks use synthetic candles. Coverage does not establish vendor permissions or storage durability.
- **External verification pending** — Separately authorize provider streaming, actual Silver object access, Gold write/read/conditional retry, bucket isolation, versioning and retention checks, and DVC remote recovery. There was no new infrastructure or external service charge attributable to a cloud operation in this run.

## Phase 3 assessment

The local feature interfaces are available for review. Before relying on remote data, resolve the security findings, confirm feed coverage and validate publication and recovery in an approved environment. Phase 3 requires separate approval.
