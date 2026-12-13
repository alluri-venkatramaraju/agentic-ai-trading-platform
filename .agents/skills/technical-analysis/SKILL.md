---
name: technical-analysis
description: "Use when changing indicator formulas, warm-up or point-in-time features."
---

# Technical Analysis

## Before starting

Read root and applicable nested AGENTS.md, ROADMAP.md, architecture and relevant ADRs. Inspect existing code and Git status. Confirm the approved phase, inputs and acceptance criteria. Reuse existing interfaces; report blockers before proceeding.

Required inputs include formula, timeframe, reset rules and reference vectors. Apply only steps in the approved phase of ROADMAP.md.

## Workflow

1. Define indicator formulas, parameters, warm-up periods and bar timeframes.
2. Implement TA-Lib or verified equivalent for EMA, RSI, MACD, SMA, ATR, ADX, Bollinger Bands and OBV.
3. Implement session VWAP, relative volume, opening range, bid-ask spread, returns and realized volatility features.
4. Share feature definitions between replay and streaming; version feature schemas.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Use completed bars for closed-bar strategies; never backfill future information.
- Reset session features using exchange calendar; represent unavailable values explicitly.

## Acceptance criteria

Batch and incremental values agree within declared tolerances. Session resets and warm-up never expose future values.

## Verification and deliverables

- Expected output: versioned feature schema and reference vectors.
- Specify absolute and relative tolerances per feature. Compare incremental and batch results across zero volume and session resets.

- Reference-value tests, warm-up tests, session reset and offline/online parity.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
