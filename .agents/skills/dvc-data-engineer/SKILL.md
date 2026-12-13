---
name: dvc-data-engineer
description: "Use when versioning research datasets, feature snapshots, training or backtest pipelines, S3 remotes or snapshot recovery."
---

# Version offline research releases

## Before starting

Read AGENTS.md and ROADMAP.md. Required inputs include immutable sources, release manifest, parameters and approved remote scope.
Use the [lake design](../../../docs/data_lake_design.md) and [DVC boundaries](../../../docs/dvc_architecture.md) for project decisions.

## Workflow

1. Use `uv run dvc` exclusively. Check version, S3 support, repository root and effective default against [the configuration example](../../../config/dvc.config.example). Confirm `trading-storage`, `s3://trading-ai-agent-us-east-1/dvc-remote` and `us-east-1` by comparison without logging raw config. Preserve the AWS provider chain. Stop on drift.
2. Verify S3 versioning, non-null version IDs and retention before version-aware no-download imports. Otherwise require verified immutable references. Track locally generated datasets with standard DVC metadata.
3. Declare only executable offline stages with explicit dependencies and parameters. Generate the lock through DVC. Link Git revision, checksums, feature parents and MLflow run IDs.
4. Pin research datasets, feature snapshots, chronological training splits and backtest inputs. Declare model training and backtesting as offline stages only when executable. Record MLflow model references without duplicate binaries. Continuous ingestion writes directly to S3 via the storage adapter. Keep DVC out of live processing, orders, positions and risk state.
5. Rehearse recovery in a temporary workspace using the [recovery runbook](../../../docs/runbooks/dataset_recovery.md). Stop on integrity or lineage mismatch.

## Constraints

- Paper trading and offline simulation only. Never enable live-money execution.
- Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.
- Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.
- Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.
- Use typed interfaces, configuration-driven behavior and minimal dependencies.
- Never create a bucket, overwrite remote datasets, change existing remotes or run remote garbage collection. Treat every cache as shared until verified.
- Never expose cloud secrets or access accounts without explicit authorization.

## Acceptance criteria

Test isolated configuration, mocked version reads, manifest hashes, dependency closure and reproducible restores without network access.

## Verification and deliverables

- Expected output: DVC metadata, lineage and recovery evidence.
- Run relevant automated tests, lint and type checks. Report commands, actual results and skipped or blocked checks using the [verification template](../../../docs/templates/verification_report.md).
- Update documentation and roadmap as appropriate. Report changed files, assumptions, failures and unresolved risks. Stop at the approved phase boundary.
