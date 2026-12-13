# Recover a research release

1. Pause promotion and isolate the failed release. Preserve the last verified manifest and audit evidence. Do not alter the shared remote, bucket policies or existing working tree.
2. In a clean temporary checkout identify the approved run receipt, Git and DVC dataset revisions, environment lock, dvc.lock digest, trusted manifest ID, parent references and model digest. Stop on missing or inconsistent pointers.
3. Use cached fixtures by default. Any remote recovery requires explicit access and cost approval. Confirm the intended project prefix and read-only identity. Resolve exact S3 VersionIds or protected content-addressed keys. For DVC-generated objects use the recorded pointer revision and approved trading-storage cache via `uv run dvc`. Retrieve models exclusively from their MLflow references.
4. Parse the record with Manifest.from_record(record, trusted_id). Recursively check parent identities. Map URIs to independently chosen temporary files and call verify_release. Verify schema, feed, dates, quality and version metadata. Never accept the latest object as a replacement.
5. Reproduce only approved executable stages with frozen parameters in an isolated environment. Compare outputs and metrics to recorded tolerances. Record discrepancies, operator, time, commands and checksums with secrets redacted.
6. On missing versions, expired keys, failed quality or hash mismatches keep the release quarantined. Escalate to the storage owner for authorized restore. Do not delete, overwrite or promote. Release a verified replacement only after review.

Offline rehearsal from the repository root uses `uv run --locked pytest -q tests/unit/test_research_storage.py`. It exercises synthetic objects and temporary DVC configuration. Real S3 recovery remains a separate opt-in activity.

## Related guidance

See the process walkthrough (`technical_guide.md`) and security boundaries (`security.md`) before performing recovery or external reads.
