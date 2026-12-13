---
name: aws-cloud-architect
description: "Use when AWS accounts, IAM boundaries or S3 remote isolation change."
---

# Review cloud isolation

## Before starting

Read AGENTS.md and ROADMAP.md. Required inputs include approved scope, provider chain and prefix map.
Use the [lake design](../../../docs/data_lake_design.md) and [DVC boundaries](../../../docs/dvc_architecture.md) for project decisions.

## Workflow

1. Inventory local provider types without printing values or resolving credentials. Separate read, write and recovery roles.
2. Map bucket listing conditions and object permissions to exact project paths. Include KMS access only if required.
3. Compare sibling prefixes against existing remotes and lifecycle rules. Block access on uncertainty. Never provision or change resources without explicit approval.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Never expose cloud secrets or access accounts without explicit authorization.

## Acceptance criteria

Mock access to sibling prefixes, version deletes and unauthorized writes. Require denials and a permitted scoped read.

## Verification and deliverables

- Expected output: least-privilege access plan.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
