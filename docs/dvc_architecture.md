# Offline research versioning

The initialized project uses DVC 3.67.1 with dvc-s3 3.3.0 through uv. Its default remote `trading-storage` resolves to `s3://trading-ai-agent-us-east-1/dvc-remote` in `us-east-1`. The AWS credential provider chain supplies authentication. Local verification covers the effective remote, region and plugin. Bucket ownership, server-side region, access, contents, versioning and retention have not been checked. No other checkout supplies this project’s settings.

## Ownership

```mermaid
flowchart LR
  Feed[Market ingestion] --> Buffer[Storage adapter - bounded micro-batches]
  Feed --> Engine[In-process paper engine]
  Engine --> SQL[(SQLite journal)]
  Buffer -->|Direct create-only writes| Bronze[S3 bronze]
  Bronze -->|Finalized releases| Silver[S3 silver]
  Silver --> Gold[S3 gold]
  Bronze --> Pin[Immutable snapshot manifest]
  Silver --> Pin
  Gold --> Pin
  Git[Git code, parameters and metadata] --> Research[DVC offline pipeline]
  Pin --> Research
  Research --> Cache[S3 trading-storage / dvc-remote]
  Research --> Results[S3 backtests and reports]
  Research --> Runs[MLflow tracking and registry]
  Runs --> Artifacts[S3 MLflow models]
```

The lake owns durable market partitions. DuckDB reads local Parquet working sets. DVC tracks research inputs and generated snapshots, Git tracks source, sanitized configuration, .dvc pointers, dvc.yaml, params.yaml and generated dvc.lock. MLflow owns trained model binaries and evaluation artifacts. DVC tracks their immutable references and digest only. Failed cloud publishing cannot block quotes, order handling, reconciliation or risk controls. Transactional state never enters DVC.

## Remote access gate

1. Obtain separate approval for remote checks. Use the existing AWS provider chain in a scoped session. Verify expected owner, region, encryption access, prefix availability, market-data rights, lifecycle and bucket versioning with the owner. No listing or account access is required for local validation.
2. Check [S3 versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Versioning.html) status is Enabled and verify every pinned object has a non-null VersionId and can be read by version. Older objects may still be unversioned. Verify protection against noncurrent expiry and loss of decryption keys.
3. Preserve the configured remote. Use `uv run dvc` for all DVC operations. The example (`config/dvc.config.example`) is for temporary configuration tests. Never write credentials or signed URLs into metadata. Do not push, overwrite datasets or run remote garbage collection. Treat the cache as potentially shared. Before any authorized publishing, confirm prefix ownership and create-only controls. Block publishing if existing objects could be replaced.
4. Prefer [version-aware imports](https://dvc.org/doc/command-reference/import-url) for approved existing objects. The installed CLI exposes both flags. An illustrative future invocation is `uv run dvc import-url --version-aware --no-download s3://BUCKET/KEY data/snapshot`. It still requires remote metadata access. Verify captured revisions against the manifest on a small authorized sample before scaling. Do not infer a trustable SHA-256 from an ETag. Reuse a trusted publisher digest or defer release pending verified bytes.
5. If versioning is unavailable, require an independently protected immutable key containing the full SHA-256 as a path component. A digest path alone cannot prevent overwrite. Otherwise block publication. Never change bucket settings to unblock a run. Use standard DVC tracking for closed local datasets and declared pipeline outputs, without tracking the same output twice.

## Pipeline activation

The offline dependency inventory (`config/research_pipeline.example.yaml`) is a planning fixture. Phase 1 exposes executable CLI steps and local DVC snapshot tracking. No always-on DVC pipeline is activated. Phase 2 supplies dvc.yaml and params.yaml with a deterministic offline fixture. Declare code, manifests, environment lock, dependencies, parameters and unique outputs per stage. Generate dvc.lock from a successful controlled reproduction. Never fabricate it. Reject missing dependencies and undeclared data reads. Validate offline with frozen fixtures before remote use.

| Stage | Earliest phase | Inputs | Output and check |
|---|---|---|---|
| snapshot | 1 | finalized source partitions, feed and interval | immutable release with checksums |
| validate | 1 | snapshot | quality gate for gaps, duplicates and sessions |
| normalize | 1 | validated snapshot | silver UTC events with deterministic ties |
| indicators | 2 | normalized bars | completed-bar features with reset parity |
| features | 7 | indicators | ML matrix pinned to parent and transform version |
| split | 7 | features | chronological folds with label-horizon separation |
| train | 7 | training and validation partitions | MLflow model reference and digest |
| evaluate | 6 | normalized series and frozen pretrained revision | baseline comparison, add split and model references for supervised runs in Phase 7 |
| backtest | 3 | indicators and frozen strategy assumptions | costed research ledger, optional evaluated predictions later |
| report | 3 | backtest results | Markdown and JSON summaries linked to inputs |

Use explicit parameters for universe, feed, date bounds, schema, session, windows, seeds, chronological cutoffs, execution costs and version identifiers. The early backtest branch has no training dependency. Separate optional model-enabled stages when approved.

## Lineage contract

Every MLflow run must retain git_commit, dvc_dataset_revision, dvc_lock_sha256, manifest_id, feature_pipeline_version, strategy_version, model_version, risk_config_version, source and feed. Record the resolved Git revision of the dataset pointers and SHA-256 of the exact lock bytes consumed. Use explicit inapplicable markers only for components absent from the run. Record MLflow registry version after registration. Keep the run receipt outside the input lock to avoid circular hashes. Block promotion on missing lineage, dirty code, invalid quality or unverified artifacts. No Git commit exists at initial inspection.

See [lake layout](data_lake_design.md) and [recovery](runbooks/dataset_recovery.md).

## Phase 1 release workflow

Validate bronze, inspect gaps and select silver using the same feed and date filters as the intended research run. The snapshot command verifies each published object's Arrow schema and SHA-256. It writes snapshots/<manifest-id>.json. The optional --track flag executes local `uv run dvc add` on the receipt only, preserving existing remote data. A receipt pins immutable Parquet files. Local files must also be retained under the matching root. DVC checkout alone cannot reconstruct lost local Parquet. Recover the original files or use the approved immutable S3 release. Test verification against a trusted receipt name and Git revision. Do not treat checksum and schema passes as evidence that every market event arrived.

S3 version-aware imports stay disabled until the version and retention gates above are verified. No upload, automatic garbage collection or external integration is part of the tests.

[Documentation home](index.md)

## Phase 2 feature releases

```mermaid
flowchart LR
    A[Verified parent or synthetic Silver] --> B[validate_input]
    B --> C[generate_features]
    C --> D[validate_features]
    D --> E[feature_manifest]
```

Run `uv run dvc repro` and `uv run dvc status`. The default input is a deterministic 220-bar specification. The first two stages reconstruct a local temporary Silver lake. For local research set `features.input` in `params.yaml` to a verified Phase 1 JSON receipt and `features.root` to its restored local lake. Match symbols and feed. Restore the pinned Parquet files before a rebuild. A receipt does not contain the underlying data.

DVC tracks explicit input, parameter, YAML, package source and uv lock dependencies. Outputs in `data/features_dvc/` are input.json, rows.jsonl, quality.json and manifest.json. The final record contains the parent, source and object digests, version, configuration hash, row count, output digest and Git HEAD when available. A cached manifest retains the generating revision. Keep dvc.yaml, params.yaml and dvc.lock in version control. Do not commit generated data. No remote operations or model training are part of these stages.

Use a previous locked configuration and local DVC cache for rollback. Verify the parent and output hashes before resuming research. See [feature operations](runbooks/features.md).
