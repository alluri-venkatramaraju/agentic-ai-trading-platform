---
name: finops-engineer
description: "Use when estimating storage, API requests, transfers or retention costs."
---

# Estimate incremental AWS spend

## Before starting

Read AGENTS.md and ROADMAP.md. Required inputs include region, storage class, retention and workload estimates.
Use the [lake design](../../../docs/data_lake_design.md) and [DVC boundaries](../../../docs/dvc_architecture.md) for project decisions.

## Workflow

1. Separate existing bytes from incremental current and retained versions. Include replicas and cache duplicates.
2. Estimate requests, retrieval, transfer, KMS and minimum duration charges using dated regional rates. Compare compacted and unbatched layouts.
3. Report sensitivity to churn. Never reduce protected retention or start paid operations without approval.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Never expose cloud secrets or access accounts without explicit authorization.

## Acceptance criteria

Recalculate zero-volume and high-churn scenarios and check units and rate provenance.

## Verification and deliverables

- Expected output: cost model with assumptions and approval thresholds.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
