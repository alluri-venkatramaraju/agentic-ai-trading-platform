# Market data ingestion runbook

See the [CLI user guide](../cli_user_guide.md) for complete download commands with symbols and dates.

1. From the repository root run `uv sync --locked`, `uv run trading config check` and `uv run trading connectivity check`. These CLI checks have no account access. The connectivity command without network only confirms offline mode.
2. Inspect the feed, completed sessions and watchlist using `uv run trading --dry-run market-data download`. Set ALPACA_API_KEY and ALPACA_SECRET_KEY together in the ignored project-root .env with ALPACA_PAPER=true. Exported credentials take priority. Run `uv run trading config check` and confirm credentials_present is true before an authorized read probe. Never pass secrets on the command line. A typed provider interface allows a future SSM implementation without provisioning anything.
3. Run the offline tests. Get approval for each external operation. See the README for separate connectivity checks. Do not use an unauthorized feed. The default historical request is bars. Opt in explicitly to trades or quotes. Tick volume and request counts can be large.
4. Keep one ingest or recovery process per spool. Observe storage status, the Prometheus text file and stderr JSON. Processing time is average seconds per input. Upload time is cumulative. Check gaps, late counts, queue and spool growth, reconnects and old freshness. An old health file does not imply the process is running.
5. Stop streaming with SIGINT or SIGTERM. The consumer drains accepted queue entries and flushes eligible closed intervals and pending records. Verify bronze quality and silver partition counts. On unexpected termination consult [recovery](data_recovery.md).

For provider sessions where status updates are unavailable, disable statuses explicitly in YAML and record the monitoring limitation. Extended operation and SIP require explicit research choices. No order or account endpoints exist.

Optional read-only test equivalents require explicit approval. Enable only the requested service for that command. Never set the flag in default CI.

```sh
APPROVED_PHASE1_PROBE=alpaca uv run pytest -q tests/integration/test_read_probes.py
APPROVED_PHASE1_PROBE=s3 uv run pytest -q tests/integration/test_read_probes.py
```

The Alpaca test calls latest bars for one configured symbol. The S3 test calls HeadBucket and compares the reported region. No PUT, DVC push or order operation is part of these tests. No subscription purchase is authorized. A read may incur standard request charges.

## Related guidance

See the process walkthrough (`technical_guide.md`) and security boundaries (`security.md`) before performing recovery or external reads.
