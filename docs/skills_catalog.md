# Engineering skills catalog

Find each skill in `.agents/skills/<skill-name>/SKILL.md` from the repository root.

The roadmap (`ROADMAP.md`) assigns lead and supporting skills. The root instructions (`AGENTS.md`) add mandatory triggers for the actual change. Phase numbers below list required assignments. Handoffs identify related specialists when their contracts change. They do not authorize new work or require recursive invocation.

| Skill | Responsibility | Inputs | Outputs | Conditional handoffs | Phases |
|---|---|---|---|---|---|
| [platform-architect](../.agents/skills/platform-architect/SKILL.md) | Define contracts and phase boundaries | approved scope, dependency graph and failure scenarios | ADR with dependency direction and failure ownership | $security-review | 0, 1, 9, 10 |
| [market-data-engineer](../.agents/skills/market-data-engineer/SKILL.md) | Normalize feeds and reconstruct event time | feed, session calendar, sample events and correction policy | ordered event fixtures and provenance manifest | $platform-architect | 1, 2, 5 |
| [technical-analysis](../.agents/skills/technical-analysis/SKILL.md) | Calculate point-in-time features | formula, timeframe, reset rules and reference vectors | versioned feature schema and reference vectors | $market-data-engineer | 2, 3 |
| [quantitative-strategy](../.agents/skills/quantitative-strategy/SKILL.md) | Generate deterministic signals | hypothesis, feature schema, parameters and frozen evaluation period | versioned signal contract and evaluation evidence | $technical-analysis $backtesting-engineer $risk-management | 3 |
| [backtesting-engineer](../.agents/skills/backtesting-engineer/SKILL.md) | Simulate historical fills and costs | manifest, frozen splits, fee model and benchmark | run manifest and cost-adjusted benchmark report | $market-data-engineer | 3, 4, 6, 7 |
| [ml-model-engineer](../.agents/skills/ml-model-engineer/SKILL.md) | Evaluate model behavior and compatibility | artifact revision, license, horizon, dated splits and baseline | model card and baseline comparison | $backtesting-engineer | 6, 7 |
| [financial-research](../.agents/skills/financial-research/SKILL.md) | Establish as-of evidence | as-of cutoff, timestamped sources and symbol mappings | cited research summary with uncertainty and expiry | $ml-model-engineer | 6, 8 |
| [risk-management](../.agents/skills/risk-management/SKILL.md) | Decide order admission | portfolio, pending intents, limits, quotes and session state | decision table with rejection codes and reservation invariants | $broker-integration | 3, 4, 5, 8, 10 |
| [broker-integration](../.agents/skills/broker-integration/SKILL.md) | Transport approved intents and reconcile fills | approved intents, client IDs and mocked state transitions | broker contract and recovery trace | $risk-management | 4, 5 |
| [agent-development](../.agents/skills/agent-development/SKILL.md) | Bound research tools and read-only dashboard access | tool allowlist, state schema and hostile fixtures | tool permission matrix and read-only response schemas | $security-review $financial-research | 8, 9 |
| [mlops-engineer](../.agents/skills/mlops-engineer/SKILL.md) | Track lineage and promotion | run manifest, artifact hashes and rollback target | versioned run manifest and rollback evidence | $ml-model-engineer | 1, 7, 10 |
| [security-review](../.agents/skills/security-review/SKILL.md) | Assess trust boundaries and denials | changed files, trust boundaries and authorization list | findings ranked by severity with residual risk | $testing-engineer | 0, 1, 4, 5, 6, 7, 8, 9, 10 |
| [testing-engineer](../.agents/skills/testing-engineer/SKILL.md) | Verify acceptance gates | acceptance gates, failure examples and deterministic fixtures | test-to-requirement mapping and results | $platform-architect | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| [devops-engineer](../.agents/skills/devops-engineer/SKILL.md) | Reproduce builds and operate local services | lockfile, target environment and failure scenarios | locked setup commands and recovery runbook | $security-review | 0, 1, 10 |
| [aws-cloud-architect](../.agents/skills/aws-cloud-architect/SKILL.md) | Review cloud isolation | approved scope, provider chain and prefix map | least-privilege access plan | $security-review | 0, 1, 10 |
| [data-lake-engineer](../.agents/skills/data-lake-engineer/SKILL.md) | Own immutable lake layout | feed, schema, quality contract and retention obligations | partition specification and integrity manifest | $market-data-engineer | 0, 1, 2, 7 |
| [finops-engineer](../.agents/skills/finops-engineer/SKILL.md) | Estimate incremental AWS spend | region, storage class, retention and workload estimates | cost model with assumptions and approval thresholds | $aws-cloud-architect | 0, 1, 7, 10 |
| [dvc-data-engineer](../.agents/skills/dvc-data-engineer/SKILL.md) | Version offline research releases | immutable sources, release manifest, parameters and isolated remote plan | DVC metadata, lineage and recovery evidence | $data-lake-engineer | 0, 1, 2, 3, 6, 7, 10 |

## Verification

Use the [report template](templates/verification_report.md) for evidence. All skills operate under the [paper-only policy](security.md). Run make validate-skills to check metadata, policy, links and phase assignments. Manual review is still needed to assess domain decisions and automatic selection.

[Documentation home](index.md)
