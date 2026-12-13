---
name: broker-integration
description: "Use when changing simulated fills, paper transport, order state or recovery."
---

# Broker Integration

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include approved intents, client IDs and mocked state transitions. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Verify official SDK, supported order types and fractional-share restrictions.
2. Define broker interface and enforce paper endpoint allowlist.
3. Implement client order IDs, idempotency, order state transitions and partial fills.
4. Reconcile broker positions and orders at startup and after disconnects.
5. Handle ambiguous submission outcomes by querying order status before retrying.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- No live endpoints, live credentials or financial transactions.
- Validate exits too. Never retry blindly. Use local simulation in Phase 4 and mocked paper adapters from Phase 5 before authorized integration.

## Acceptance criteria

Reject non-paper destinations before network I/O and all unapproved orders including exits. Replaying partial fills after restart never duplicates exposure.

## Verification and deliverables

- Expected output: broker contract and recovery trace.
- Test endpoint and redirect rejection using fakes. Verify no dispatch on risk denial and no blind retry after an ambiguous timeout.

- Mock contract tests, restart recovery, duplicate prevention and opt-in paper integration tests.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
