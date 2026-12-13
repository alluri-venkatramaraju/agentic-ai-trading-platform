# Implementation sequence

Use phase gates (`ROADMAP.md`) and [architecture decisions](technology_decisions.md). Before each change inspect applicable instructions, invoke relevant skills, list affected paths and dependencies, and define tests, risks and unresolved choices. Write failing fixtures first. Run make check and make security, update docs and stop at the approved boundary.

| Location | Ownership |
|---|---|
| src/trading_platform/core | Settings, clocks and contracts |
| market_data, storage | Provider adapters, normalization, replay and persistence |
| indicators, strategies, backtesting | Features, signals and historical evaluation |
| risk, execution, portfolio | Independent admission, broker lifecycle and accounting |
| models, agents, mlops | Inference, research and experiment records |
| api, mcp_server, reporting, observability | Supervision and operational health |
| config, data, training, notebooks | Future inputs and offline research |
| dashboard, monitoring, infrastructure, reports | Future local services and outputs |
| tests, scripts, docs, .agents, .github, .vscode | Verification, workflows and guidance |

Only populated paths are versionable. Create other modules as needed. Phase 1 begins with offline fixtures and a deterministic clock. Resolve feed rights, correction policy and gap thresholds before acquiring data. Use mocks until separate account authorization.

## Skill integration

Use the [catalog](skills_catalog.md) to determine ownership, inputs and outputs.
The roadmap (`ROADMAP.md`) defines phase gates and `AGENTS.md`
adds change-specific reviews. Map each acceptance criterion to actual evidence using
the [verification template](templates/verification_report.md). Run make validate-skills
after changing a skill, routing or catalog entry.

Phase 1 now includes read-only streaming and the [market data CLI](runbooks/market_data_ingestion.md). The milestone log (`ROADMAP.md`) supersedes the original Phase 5 streaming schedule. Phase 2 adds [descriptive research features](feature_engineering.md). Execution remains disabled.

[Documentation home](index.md)
