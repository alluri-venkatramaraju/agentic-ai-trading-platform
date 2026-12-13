# Technical guide to the market data flow

Start with `trading`. Each invocation runs one command. Download and stream write data. Query, validation, snapshot and replay are separate commands that consume published data. No command starts a strategy or submits orders.

```mermaid
flowchart TD
    A["trading → main → setup"] --> B{"Command"}
    B -->|download| C["Historical.download · paginated REST"]
    B -->|stream| D["Stream.run · bounded queue"]
    D -->|consume| E["Pipeline.accept"]
    C -->|page| E
    E --> F["Pipeline.process → Quality.normalize → Windows.push"]
    F --> G["Spool.write → SQLite"]
    G -->|accepted page| H["Historical checkpoint"]
    G -->|flush| I["Lake.publish → Parquet parts"]
    I --> J["Commit marker"]
    B -->|read| K["Lake.parts → Research.select"]
    J --> K
    K --> L["Verified scan → query or replay"]
    K --> M["Snapshot receipt → optional DVC tracking"]
```

Phase 2 continues from the verified Silver reader into the [feature processing path](feature_engineering.md). Use the [feature runbook](runbooks/features.md) for local generation and replay.

## 1. Resolve configuration and choose a destination

The console entry point (`pyproject.toml`) calls [main](developer_guide.md#trading_platform.cli). Typer dispatches through the root callback `setup`. The [settings loader](developer_guide.md#trading_platform.core.settings) reads the selected YAML file, normally `config/market.yaml`, and looks for `.env` in the current working directory. It reads that file without exporting its contents. Paper mode is required.

For credentials, check the process environment first, then the local file. Within each source, prefer the platform pair over the Alpaca pair. Keep both values together. The recognized pairs are `PLATFORM_KEY` with `PLATFORM_SECRET` and `ALPACA_API_KEY` with `ALPACA_SECRET_KEY`. Run `trading config check` from the repository root to check presence without printing values. Presence alone cannot establish provider authorization.

The dry-run path exits before client creation. Local storage is the default. Provider access needs explicit network authorization. S3 selection also requires the S3 switch. The storage adapter uses the existing bucket and AWS credential chain. Continuous writes go through the adapter directly, with no DVC operation per tick or per batch.

## 2. Start acquisition

[CLI acquisition](developer_guide.md#trading_platform.cli) constructs a lake and [Pipeline](developer_guide.md#trading_platform.market_data.pipeline). The run coordinates acquisition with a background spool worker and periodic health sampling. Both input paths use the [provider adapter](developer_guide.md#trading_platform.market_data.alpaca).

| Stage | Historical download | Stream |
| --- | --- | --- |
| Select inputs | Default to one-minute bars across 30 completed XNYS sessions. Trades and quotes require explicit selection. | Subscribe to configured channels over the authenticated socket. |
| Receive | Request pages within each session, excluding the closing instant. Exchange calendars handle holidays and early closes. | Place batches on a bounded queue. A consumer drains them into the pipeline. |
| Interrupt | Resume from session checkpoints. Interrupted trade sessions restart to reconstruct aggregation state. | Attempt REST repair after a disconnect. Inspect gap counts because repair can be incomplete. |
| Finish | The session callback counts empty responses and finalizes eligible bars before marking completion. | On graceful shutdown, drain queued input and finish eligible windows. |

A **page checkpoint** records progress after the sink accepts a page. A **commit marker** identifies a complete batch visible to readers. A historical session can finish while its accepted data still waits in SQLite.

## 3. Normalize events and close windows

`Pipeline.accept` serializes access to shared state and delegates processing to a worker thread. [Event parsing](developer_guide.md#trading_platform.market_data.events) converts provider fields into typed events with UTC timestamps and decimal prices. [Quality checks](developer_guide.md#trading_platform.market_data.quality) classify records and track issues such as duplicates, stale input and out-of-order arrival.

Eligible trades feed session-aligned windows of 1, 60, 300 and 900 seconds. The watermark trails the latest observed event time by the configured lateness allowance. Empty intervals do not create synthetic bars.

For example, a trade at 15:00:00 UTC on January 6, 2025 opens the minute ending at 15:01:00. With five seconds of lateness, an eligible trade at 15:01:05 advances the watermark to 15:01:00. The earlier minute can close. The second trade belongs to the next minute. Provider bars and locally aggregated bars retain distinct origins.

## 4. Publish a recoverable batch

The [spool and lake](developer_guide.md#trading_platform.storage.lake) implement the write sequence.

1. Append pending records to SQLite. Size thresholds, time and session boundaries prompt draining.
2. Seal a batch before writing its objects. A retry can reuse the same pending records.
3. Partition records and write compressed Parquet. Bronze retains provider records for inspection. Silver includes valid and out-of-order records plus eligible late bar revisions. Locally calculated bars bypass bronze.
4. Derive object names from content hashes. Local exclusive publication and conditional S3 writes prevent replacement. Existing content must match for a retry to succeed.
5. Publish the commit marker with keys, hashes, versions and row counts. Delete sealed rows only after successful publication.

If a process stops between steps 3 and 5, individual files may exist without becoming queryable. Readers enumerate commits. They never infer a complete batch from the presence of a Parquet file.

## 5. Read, replay or pin a dataset

[Research](developer_guide.md#trading_platform.storage.research) filters committed parts, verifies fetched data and uses DuckDB to scan records. Replay uses the earliest available copy per event ID and deterministic ordering by availability, timestamp, symbol and ID. [Replay.play](developer_guide.md#trading_platform.market_data.replay) delivers events to a callback. The CLI emits JSON lines. Speed zero removes pacing and speed one follows modeled time.

Historical trades use event time. Historical bars become available at the end of their interval. For live events and revised bars, use the later of ingestion time and the event or bar closing time. This prevents a replay from seeing a revision before it arrived.

A dataset snapshot pins selected objects in a JSON receipt. Optional tracking runs `uv run dvc add` on the receipt locally. Keep the referenced objects available for future research, feature generation, training and backtests. Verification checks the pinned content. A receipt alone cannot restore deleted objects.

## 6. Diagnose missing results

| Symptom | First inspection | What it tells you |
| --- | --- | --- |
| Credentials required | Run `trading config check` from the root. Check key names and pair completeness without printing values. | Whether local configuration resolved credentials |
| Download completed but query is empty | Run `trading storage status` with the same configuration. Check the spool path, pending count and health sample age. | Whether publication is still pending |
| No pending rows but missing events | Check the selected destination, commit markers, query filters and bronze quality counts. | Whether selection or quality classification excluded the rows |
| Missing minute bar | Check trade eligibility, session boundaries and watermark progress. | Whether a nonempty interval can close |
| Integrity failure | Preserve the spool, receipt and object identifiers. Follow the [recovery runbook](runbooks/data_recovery.md). | Which immutable object needs investigation |

Storage recovery and flush share the same handler and can publish pending data. Confirm the intended destination before running either. For a disposable local reproduction, use the [developer walkthrough](developer_guide.md).

[Documentation home](index.md)
