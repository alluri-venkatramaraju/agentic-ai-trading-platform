# Phase 1 market data

Phase 1 covers market data only. Execution, strategies, indicators, AI and account operations remain outside this domain. See [contracts](data_contracts.md), [ingestion](runbooks/market_data_ingestion.md) and [recovery](runbooks/data_recovery.md).

```mermaid
flowchart LR
    REST[Historical REST] --> Pages[Session pages]
    Socket[Stocks WebSocket] --> Queue[Bounded frames]
    Socket -. reconnect gap .-> REST
    Queue --> Quality[UTC normalization and checks]
    Pages --> Quality
    Quality --> Windows[Trade windows]
    Quality --> Journal[SQLite spool]
    Windows --> Journal
    Journal --> Worker[Batch writer]
    Worker --> Bronze[Bronze original payloads]
    Worker --> Silver[Silver validated events]
    Bronze --> Commit[Publish marker last]
    Silver --> Commit
    Commit --> Cache[Verified local Parquet]
    Cache --> DB[DuckDB]
    DB --> Replay[Availability ordered replay]
    Commit --> Receipt[Research manifest]
    Receipt --> DVC[Local DVC cache]
```

## Data sources and entitlements

The [Alpaca SDK](https://alpaca.markets/sdks/python/api_reference/data/stock/live.html) exposes trades, quotes, bars, updates and status subscriptions. HTTPX and websockets implement the documented [REST pagination](https://docs.alpaca.markets/reference/stockbars), [stream authentication](https://docs.alpaca.markets/docs/streaming-market-data) and [stock channels](https://docs.alpaca.markets/docs/real-time-stock-pricing-data) directly. This keeps page tokens, original fields and flow control visible without a second SDK retry loop. Use data endpoints only. A paper key is an operator prerequisite, not something a local check can certify.

[Alpaca plan limits](https://docs.alpaca.markets/docs/about-market-data-api) describe Basic equities coverage as IEX, 30 WebSocket symbols and 200 historical calls per minute with recent-data restrictions. SIP is consolidated. No automatic feed substitution or subscription purchase occurs. Individual entitlements and status channel availability are untested. Use the statuses setting to disable that channel when unsupported. A denied subscription terminates the command.

## Lifetime and failure boundaries

Historical ingestion defaults to 30 closed XNYS sessions. Requests are ascending by session and page, with at most 10,000 results per page and raw adjustment for bars. Bounded exponential jitter retries transport failures, 429 and server failures, respecting numeric Retry-After. Authorization failures fail closed. A page is acknowledged after spool persistence. A completed session leaves a null checkpoint. Interrupted trade sessions restart at session open to rebuild trade windows. Other channels resume from the last acknowledged token. Stored duplicates can exist across attempts. Silver queries collapse exact event identities. Revisions need distinct identities.

Streaming delivers groups through a bounded queue. There is no DVC or synchronous S3 request in the receiver. A quiet connection times out and reconnects with the same feed and subscriptions. A gap uses the last frame receipt and reconnect times. Historical recovery for trades, quotes and bars runs before continued frame processing, so lengthy recovery may itself cause a disconnect. The gap counter remains visible. No status, correction or exact tick completeness guarantee exists. Delayed ticks may remain in bronze. Rebuild missing intervals from independent evidence before research use.

The worker seals immutable batches in a local SQLite spool and publishes markers only after all writes. One active writer per spool is supported. Monitor disk usage independently of the configured pending payload cap. A stopped process can lose in-memory frames and unfinished windows. See [storage](data_lake_design.md). Health JSON goes to stderr and Prometheus text to the .prom path shown by storage status. Counters are process-local gauge snapshots. Freshness is the age of the latest event across symbols, not per-symbol completeness. Last sample files may survive a crash.

## Local verification

Tests exercise injected HTTP, WebSocket and S3 clients, temporary DVC tracking and checkout, calendar edges, retries, full queues, failed publication, data corruption and replay. They provide no proof of account entitlements, real S3 access, service quotas or sustained throughput. A single synthetic run on the development Mac used 10,000 trades over 100 seconds. Normalization and open-window processing took 0.378 s, spooling and local publishing 0.256 s and cached local scanning and maximum-speed replay 0.293 s for 10,095 events including finalized bars. This excludes unclosed windows, network, stdout and continuous load.

[Documentation home](index.md)
