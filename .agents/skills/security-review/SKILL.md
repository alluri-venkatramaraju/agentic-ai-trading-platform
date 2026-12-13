---
name: security-review
description: "Use when reviewing secrets, endpoint policy, dependency risks or privileged tool access."
---

# Security Review

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include changed files, trust boundaries and authorization list. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Inventory trust boundaries and sensitive assets; inspect diffs for credential exposure.
2. Verify paper-only endpoints, least privilege, authentication and input validation.
3. Run available dependency and secret scans; review model licenses and supply chain.
4. Test prompt injection, unauthorized tool access and unsafe configuration changes.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Do not print secrets or upload private data.
- Block live trading paths and unauthorized paid services; report findings by severity.

## Acceptance criteria

Record scan results and residual risks. Verify denied live destinations and unauthorized actions with offline examples.

## Verification and deliverables

- Expected output: findings ranked by severity with residual risk.
- Use synthetic secrets to test redaction and denial before dispatch. Distinguish scan exclusions from passing checks.

- Threat model, findings with remediation, actual scan results and residual risks.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
