---
name: ml-model-engineer
description: "Use when evaluating model checkpoints, prediction labels or inference behavior."
---

# Ml Model Engineer

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include artifact revision, license, horizon, dated splits and baseline. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Verify model IDs, licenses, package compatibility and CPU resource needs.
2. Define prediction horizon, labels, feature availability and naive baselines.
3. Evaluate pretrained models before fine-tuning; defer supervised training to Phase 7.
4. Use chronological splits with purge or embargo for overlapping labels; measure calibration and latency.
5. Compare incremental trading utility after costs; record local results in Phase 6 and use MLflow from Phase 7.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Never assume forecasting accuracy implies profitability.
- No large model downloads or paid compute without approval; no inference dependency in risk path.

## Acceptance criteria

Demonstrate leakage checks, baseline metrics and CPU measurements. Missing inference leaves risk decisions operational.

## Verification and deliverables

- Expected output: model card and baseline comparison.
- Record exact checkpoint, package compatibility and resource budget. Test stale inference fallback and hand approved artifacts to MLOps.

- Reproducible evaluation, baseline comparison, leakage checks and resource measurements.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
