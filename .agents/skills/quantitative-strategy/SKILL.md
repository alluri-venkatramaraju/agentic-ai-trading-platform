---
name: quantitative-strategy
description: "Use when changing VWAP, opening range, EMA crossover, momentum or mean-reversion signals."
---

# Quantitative Strategy

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include hypothesis, feature schema, parameters and frozen evaluation period. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Specify hypothesis, universe, entry/exit rules and holding horizon before testing.
2. Implement strategy interface returning timestamped, expiring signals and feature snapshots.
3. Define configurable parameters and compare against simple baselines.
4. Request backtesting and risk-management review before paper promotion.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- No direct broker calls; HOLD when inputs are invalid.
- Do not optimize against final holdout or claim guaranteed returns.

## Acceptance criteria

Identical snapshots yield identical expiring signals. Invalid inputs produce HOLD and no broker interaction.

## Verification and deliverables

- Expected output: versioned signal contract and evaluation evidence.
- Test ID, timestamp, symbol, strategy version, rationale, reference price, size, stop, target, expiry and snapshot. Leave fills and approval to their owners.

- Deterministic signal tests, documented assumptions and out-of-sample results.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
