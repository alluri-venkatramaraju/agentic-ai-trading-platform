# Data recovery

1. Stop the producer. Preserve its spool, checkpoint directory and logs. Check `uv run trading storage status` with the original destination and feed. Do not run two drainers. The spool identity includes destination, feed and publication prefixes.
2. A full queue backpressures the socket. At the disk limit or exhausted upload retries the command fails, leaving durable rows for recovery. Free unrelated space or extend local capacity. Do not discard pending rows. Check independently for frames lost before local acknowledgement.
3. Run `uv run trading storage recover` for local storage. The same command with global --network --s3 can write previously pending objects and requires separate approval. Sealed groups retain their membership until a marker is committed. Same bytes are accepted on retry. Different bytes at the same key stop publication. Uncommitted objects are excluded from analysis. Never remove them automatically.
4. Verify checksums and quality. Re-run an approved historical request with the same settings to resume. For expired tokens or lost open windows use a separate clean spool and release root to rebuild affected sessions. Compare counts and identities before selecting a replacement. Changes to aggregation parameters require a distinct release.
5. Recover a pinned research release using the [dataset runbook](dataset_recovery.md). Do not replace a missing version with latest. Never run remote garbage collection.

## Related guidance

See the process walkthrough (`technical_guide.md`) and security boundaries (`security.md`) before performing recovery or external reads.
