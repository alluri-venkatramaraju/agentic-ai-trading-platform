# S3 research data lake

Use the existing bucket `trading-ai-agent-us-east-1` in `us-east-1`. Cloud ownership, IAM and actual region remain unverified. Phase 1 uses the following root-relative keys, superseding the original proposed project prefix. No new resources are created.

| Prefix | Contents |
|---|---|
| datalake/bronze/trades/, quotes/, bars/ | Provider payloads and quality status in separate sibling directories |
| datalake/bronze/statuses/, rejected/ | Status messages and malformed records |
| datalake/silver/validated_trades/, validated_quotes/, validated_statuses/ | Accepted events |
| datalake/silver/bars_1s/, bars_1m/, bars_5m/, bars_15m/ | Distinct origin=provider or origin=local partitions |
| manifests/commits/ | SHA-256 named commit markers with key, digest, version and count |
| dvc-remote/ | Existing offline DVC objects only |

For example, a closed provider minute partition uses `datalake/silver/bars_1m/origin=provider/source=alpaca/feed=iex/symbol=AAPL/date=2026-12-14/<sha256>/part-<sha256>.parquet`. Use ZSTD by default. Execution and mutable risk state never enter this store. Gold, MLflow, reports and audit publication remain future work.

## Continuous ingestion contract

The storage adapter is the only ingestion writer. Buffer bounded, validated micro-batches and write them directly to bronze using immutable keys and conditional creation. Never perform per-event DVC operations or stage live data in its cache. On conflict verify the existing digest, accept identical retries and quarantine mismatches under a new incident ID. On timeouts reconcile before retry. Surface backpressure and gaps without blocking the risk engine. Publish the manifest only after every object is verified. Offline DVC pipelines consume these closed snapshots. Implemented with mocked S3 and local storage. Verify the target namespace before any cloud operation.

Partition by provider, feed, event type, timeframe, exchange session date and release ID. Keep IEX and SIP separate. Coalesce small files after session close. Record corrections as new immutable releases. Publish manifests last after validation, quarantine failures and never version a continuously changing stream through DVC.

## Integrity and retention

The [manifest interface](developer_guide.md#trading_platform.storage.manifest) records dataset ID, schema version, inclusive session dates, UTC creation time, symbols, source, feed, named quality checks and per-object SHA-256 with version or immutable key. Local paths require a matching DVC revision for persistence. Feature releases require parent manifest IDs and feature version. Use the dataset checksum for byte comparison across mirrors. It hashes the canonical sorted list of file digests. Snapshot identity additionally binds ordered URI and version mappings, lineage and metadata, excluding creation time. Keep the original record immutable and protect its full serialized digest in the release receipt when auditing creation times.

Pin the transitive closure of every reproducible run, promoted model and retained backtest. Retain keys, versions, metadata, manifests, decryption access, environment locks and parents while any reference exists. Review references quarterly. Require an approved retirement record, a 90-day unreferenced grace period and a successful recovery drill before proposing any deletion. Data licensing may impose shorter limits. Resolve conflicts before ingest. Never assume S3 lifecycle honors Git references. Block use when automatic expiry could remove pinned versions.

## Isolation and cost

Use provider-chain credentials scoped to the job. Restrict ListBucket by exact prefix conditions and object permissions by resource ARN. Readers need scoped GetObject and GetObjectVersion. Separate publishers by prefix and restrict PutObject. Keep deletion and version deletion denied to research and DVC roles. Limit KMS use to the intended context. Require TLS, private access and compatible encryption. Verify denied sibling reads and writes with a policy review before activation. Never run [remote garbage collection](https://dvc.org/doc/command-reference/gc). Prefix separation alone cannot constrain a principal with bucket-wide rights.

Local Phase 1 testing adds zero AWS storage or requests. For future estimates multiply incremental GB-months across retained versions, DVC-only bytes, models, manifests and reports by regional class rates, then add requests, KMS, retrieval, transfer, replication and minimum-duration costs. Existing pinned source bytes incur no extra copy but can extend retention. At an illustrative assumed USD 0.023 per GB-month, 10 GB of new outputs plus 2 GB of retained changes costs USD 0.276 monthly for storage alone. At 100 GB retained changes it becomes USD 2.53 for 110 GB. These examples are assumptions, not a bucket quote. Check [regional pricing](https://aws.amazon.com/s3/pricing/) and obtain budget approval before usage. Prefer batch manifests, scoped reads, same-region processing and existing immutable references.

## Operational sizing and permissions

Read-only probes require bucket access for HeadBucket. Readers need prefix-restricted ListBucket for manifests/commits, GetObject on markers and data, and GetObjectVersion for versioned snapshots. Publishers require PutObject on datalake and manifests, plus GetObject to verify conflicts. No bucket creation, deletion or policy management. Require conditional writes and deny object deletion. Check [AWS conditional write behavior](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html) before activation. DuckDB consumes verified local Parquet fetched via boto3 with the provider chain. Repeated reads reuse cached files. Monitor local cache growth. Optional Glue or Athena discovery can be evaluated later if catalog scans become a measured bottleneck.

Illustration for 30 sessions, ten symbols, one provider minute partition per symbol and session per layer, plus one marker per session. About 630 PUTs at an assumed USD 0.005 per thousand is USD 0.00315. Reading 30 markers and 300 silver files at an assumed USD 0.0004 per thousand is USD 0.000132 before LIST, retries, transfer or encryption costs. Actual batching changes request counts. Storage is additional. No estimate includes paid data subscriptions.

[Documentation home](index.md)

## Phase 2 Gold publication

Reuse the existing adapter under `s3://trading-ai-agent-us-east-1/datalake/gold/` in us-east-1 or the same keys below the local lake root.

| Relative prefix | Content |
| --- | --- |
| technical_indicators/ | All feature records, including warm-up |
| ml_features/ | Ready records only, with no training step |
| feature_quality/ | Time, source origin, readiness and lineage without values |
| feature_manifests/commits/ | Digest-named JSON markers published after partition writes |

Data objects use `feature_version=v1/source=alpaca/feed=iex/timeframe=60/symbol=AAPL/date=2025-01-06/<sha256>/part-<sha256>.parquet`. Arrow columns include UTC clocks and a nullable float map. JSON preserves the complete contract including aligned values. Readers verify checksums and schema. The separate local snapshot pins technical object keys, checksums, storage versions and the parent identity.

A dedicated SQLite queue seals batches of up to 4,096 records by default, subject to the byte limit. Workers use conditional create and digest comparison. Grant readers only list and get for authorized input and commit prefixes. A separately authorized writer needs create and conflict verification only on Gold. No delete or DVC remote access is needed. No new infrastructure or cloud traffic was used for these tests. For budgeting, count up to three Parquet writes per populated partition per batch plus one marker per batch, then measure actual stored bytes, retries, reads and retention before approving a remote run.
