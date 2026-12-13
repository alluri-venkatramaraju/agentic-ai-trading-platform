# Delivery gates and skill invocation matrix

Phase 0 is implemented locally. Phase 1 read probes passed per operator report. Streaming and writes remain unverified. Phase 2 is authorized locally. Phase 3 is on hold.
See the [skills catalog](docs/skills_catalog.md) for ownership and handoffs.
For each phase invoke the lead and supporting skills. Add any other skills triggered by
[AGENTS.md](AGENTS.md) for the actual change. For example, a new feed dependency in
Phase 1 also triggers $devops-engineer. Reviewers check contracts without bringing
later implementation forward. Use mocks by default and report skipped checks.

| Phase | Scope | Lead | Supporting skills | Automated acceptance | Limit |
|---|---|---|---|---|---|
| 0 | Offline foundation | $platform-architect | $devops-engineer $testing-engineer $security-review $aws-cloud-architect $data-lake-engineer $finops-engineer $dvc-data-engineer | Locked setup, skill checks, safe settings, lint, typing and scans pass | Remote CI unverified |
| 1 | Market data ingestion, publication and replay | $market-data-engineer | $platform-architect $testing-engineer $security-review $aws-cloud-architect $data-lake-engineer $finops-engineer $dvc-data-engineer $devops-engineer $mlops-engineer | Repeat ordered replay with gaps, duplicates, late events and early closes | Offline fixtures first, feed access requires approval |
| 2 | Features | $technical-analysis | $market-data-engineer $testing-engineer $data-lake-engineer $dvc-data-engineer | Match reference values, warm-up, reset and replay parity | History limits availability |
| 3 | Signals and backtesting | $quantitative-strategy | $technical-analysis $backtesting-engineer $risk-management $testing-engineer $dvc-data-engineer | Compare frameworks, test chronological isolation, costs, latency and reproducibility | Research fills only |
| 4 | Risk and local simulation | $risk-management | $broker-integration $backtesting-engineer $testing-engineer $security-review | Test racing reservations, breaches, restart and partial fills | Local simulation only |
| 5 | Paper adapter and reconciliation | $broker-integration | $market-data-engineer $risk-management $security-review $testing-engineer | Mock reconnects, timeout, rejection, cancel and duplicate fills | Account access and paper orders require separate authorization |
| 6 | Pretrained models | $ml-model-engineer | $financial-research $backtesting-engineer $security-review $testing-engineer $dvc-data-engineer | Compare baselines, latency, memory, timeouts and stale predictions | Forecast uncertainty |
| 7 | Supervised ML and MLflow | $mlops-engineer | $ml-model-engineer $backtesting-engineer $security-review $testing-engineer $data-lake-engineer $finops-engineer $dvc-data-engineer | Reproduce splits, metrics and artifact recovery | Dataset drift |
| 8 | Research agents | $agent-development | $financial-research $risk-management $security-review $testing-engineer | Deny forbidden tools and injected instructions | Human review required |
| 9 | Dashboard and read-only reports | $agent-development | $platform-architect $security-review $testing-engineer | Reject mutations and reconcile balances | Dot connectivity unverified |
| 10 | Monitoring and hardening | $devops-engineer | $platform-architect $mlops-engineer $risk-management $security-review $testing-engineer $aws-cloud-architect $finops-engineer $dvc-data-engineer | Inject failures and verify alerts, restore and recovery | Deployment requires approval |

Run make check and make security before closing each phase. Document unresolved
risks and stop for approval. No phase permits live brokerage execution.

## Phase 1 milestone log

All milestones below have local implementation and automated checks. Real provider and cloud validation remain pending.

| Milestone | Evidence |
|---|---|
| 1.1 Configuration | Environment precedence, secret exclusion, offline and mocked probes |
| 1.2 Events | Typed contracts, timestamps, Arrow precision |
| 1.3 Historical | Mocked paging, rate limits, checkpoints and session resume |
| 1.4 Streaming | Subscription restoration, bounded queue, gap recovery, shutdown |
| 1.5 Quality | Invalid prices, crossed quotes, halt handling, duplicate and gap checks |
| 1.6 Aggregation | Watermark, OHLCV, provenance, DST, holiday and early-close fixtures |
| 1.7 Persistence | Temporary SQLite, local Parquet, fake S3 conditional writes and crash recovery |
| 1.8 Analytics | Pruning, DuckDB mixed partitions, quality counts and compaction export |
| 1.9 Snapshots | Pinned object integrity and isolated local DVC checkout |
| 1.10 Replay | Ordered visibility, clock control, accelerated and maximum speed |
| 1.11 Observability | JSON and Prometheus snapshots |
| 1.12 Acceptance | CLI, type checks, coverage and mock integration tests |

Open gates include the [security findings](docs/security.md), vendor entitlements, actual S3 region, isolation, permissions, retention and versioning. Read [architecture](docs/market_data_architecture.md) and [recovery procedures](docs/runbooks/data_recovery.md). The existing remote remains unchanged. Local Phase 2 authorization is recorded below.

### Phase 1 local acceptance

The final offline suite passed 74 tests with 2 external probes skipped. Package statement coverage reached 95.18% against an 85% target. Ruff, strict MyPy, workflow checks and all 18 skill registrations passed. The full workspace secret scan and dependency audit remain open. See [security](docs/security.md) and [benchmark scope](docs/market_data_architecture.md). This baseline predates Phase 2.

## Phase 2 local milestones

- 2.1 Native TA-Lib and shared CPU architecture. Offline gate passed (76 passed, 2 external probes skipped).
- 2.2 Typed configuration and extensible registry. Offline gate passed (77 passed, 2 external probes skipped).
- 2.3 Trend and momentum reference vectors. Offline gate passed (78 passed, 2 external probes skipped).
- 2.4 Volatility and volume primitives. Offline gate passed (79 passed, 2 external probes skipped).
- 2.5 Session features and IEX liquidity. Offline gate passed (80 passed, 2 external probes skipped).
- 2.6 Bounded event engine and latest-bar correction. Offline gate passed (81 passed, 2 external probes skipped).
- 2.7 Silver DuckDB replay and snapshot batch iterator. Offline gate passed (82 passed, 2 external probes skipped).
- 2.8 Causal multi-timeframe alignment. Offline gate passed (83 passed, 2 external probes skipped).
- 2.9 Validated feature contract and readiness gates. Offline gate passed (84 passed, 2 external probes skipped).
- 2.10 SQLite-backed immutable Gold Parquet and mocked S3. Offline gate passed (85 passed, 2 external probes skipped).
- 2.11 Four offline DVC stages and lineage checks. Offline gate passed (86 passed, 2 external probes skipped).
- 2.12 CLI, health, ten-symbol benchmark and feature coverage. Offline gate passed (94 passed, 2 external probes skipped).

See the [Phase 2 completion report](docs/phase2_report.md) for the synthetic benchmark, coverage, DVC evidence and open security and external gates. Phase 3 remains on hold.

### Phase 2 historical validation

On December 13, 2026, the local IEX audit validated 1,156,652 feature rows across three widths and ten symbols. Three sampled sessions reproduced 1,248 rows with zero differences. Gaps remain explicit. See the [operational runbook](docs/runbooks/historical_backfill.md). Phase 3 remains on hold.
