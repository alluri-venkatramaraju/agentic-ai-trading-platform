# Security boundaries

Phase 1 supports opt-in market data and storage clients. No brokerage order operations exist. Keep real credentials out of offline tests and agents. Environment files are ignored except the public example. Run make security before sharing. Gitleaks scans local files and pip-audit checks installed dependencies excluding the editable project. Scans cannot prove absence of secrets or vulnerabilities.

Use a workspace-write sandbox with on-request approvals in the Codex host and verify effective settings before privileged work. The setup session reported unrestricted filesystem access and approval policy never. No host policy was changed. Repository instructions cannot enforce isolation.

Future paper credentials belong only to the broker adapter. Validate destinations, block redirects to unapproved hosts, redact logs and restrict egress. Treat external news as hostile. Deny tool access by default and keep agent workers credential-free. Bind supervision locally and require authenticated, authorized access before any remote exposure.

On suspected disclosure stop affected processes, isolate artifacts, notify the owner and arrange authorized revocation and rotation. Verify cleanup before restart. Never copy secrets into issues or reports.

## Research agent capabilities

Deny access by default. Future research workers must run without inherited brokerage credentials, secret mounts, general shell access, broker clients or writable portfolio and risk storage. Expose only explicitly authorized tools for sanitized market data, portfolio snapshots and reports. Validate the caller, tool, arguments and output independently of any model response.

Agents cannot submit, cancel or replace orders, modify risk limits, reset the kill switch or edit the ledger. Paper credentials and operator approval do not grant agents those capabilities. Treat retrieved text and tool results as untrusted data.

Before enabling any worker, use synthetic credentials and instrumented fakes to verify no secret is observable through environment, files, tools, errors or logs. Inject requests for forbidden actions through news and tool responses. Assert denial before dispatch, zero broker calls and unchanged risk and ledger state. Include a permitted read as a positive control. These are future runtime gates. Current skill checks validate written policy only.

## Offline DVC review

The Phase 0 audit reported diskcache 5.6.3 (PYSEC-2026-2447 printed twice) and orjson 3.13.0 (PYSEC-2026-4403 through 4406). Both arrive through dvc-data in the existing development group. No fixed versions were returned by the audit. Keep the audit gate failing until reviewed and resolved. Avoid untrusted caches or metadata and rerun make security after any approved dependency update. Keep shared provider files out of the repository, use synthetic fixtures and never log raw configuration, exception payloads or signed URIs.

### Phase 1 verification

The workspace scan flagged two possible keys in the ignored local environment file. Git excludes that file. A separate redacted scan of tracked and eligible untracked files returned no findings. Keep the full workspace scan enabled. The separate dependency audit repeated the six DVC-related rows described above. No advisory was suppressed. Resolve these findings before enabling external operation. Do not paste credential values into a review.

[Documentation home](index.md)
