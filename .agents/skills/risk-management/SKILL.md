---
name: risk-management
description: "Use when changing limits, reservations, kill switch or order validation."
---

# Risk Management

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include portfolio, pending intents, limits, quotes and session state. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Validate configuration and account mode; use Decimal for monetary calculations.
2. Check cash, exposure, pending orders, stale data, session and signal expiry.
3. Implement configurable simulated limits: $1000 capital, 0.5% planned trade risk, 1% daily loss threshold, 20% position allocation.
4. Reserve exposure atomically; monitor drawdown and enforce persistent kill switch.
5. Define cancellation, reconciliation and controlled recovery behavior.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Never permit leverage, shorts or options. Disable overnight holdings by default.
- Fail closed for new exposure; preserve cancellation and independently validated exits.
- Agents cannot modify limits; stop losses do not guarantee execution prices.

## Acceptance criteria

Concurrent approvals cannot exceed limits. Reject stale or expired orders and persist the halt across restart while allowing cancellation.

## Verification and deliverables

- Expected output: decision table with rejection codes and reservation invariants.
- Test denied entries and exits, duplicate reservations and safe cancellation. Confirm the transport cannot override a denial.

- Boundary, concurrency, restart, stale-data and kill-switch tests; audit rejection reasons.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
