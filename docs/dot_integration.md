# Read-only supervision

Generate Markdown and JSON snapshots with UTC as-of time, run ID, execution mode, feed, stale flags and reconciled balances. Redact identifiers and omit credentials. Reports remain usable without external integrations.

Proposed GET resources under /api/v1/ include portfolio/summary, portfolio/positions, performance/daily, strategies/metrics, risk/status, market/health, reports and system/health. Test that mutation methods fail and balances match the ledger. Serve read models without broker capabilities. Evaluate MCP only after confirming client support and access controls. Dot connectivity is unverified.

[Documentation home](index.md)
