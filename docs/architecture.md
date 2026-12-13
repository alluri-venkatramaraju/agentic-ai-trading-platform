# Target architecture

Phase 1 includes [read-only acquisition, storage and replay](market_data_architecture.md). Other runtime components below are future design. Start with an in-process event router and inject the clock, storage and network adapters. Strategies produce signals. Only the order manager can consume approved intents.

```mermaid
flowchart LR
  Feed[Alpaca feeds] --> Normalize
  Feed --> Adapter[Storage adapter] --> Bronze[(S3 bronze)]
  Bronze -->|Finalized snapshots| Store[(Parquet / DuckDB)]
  Store --> Replay
  Replay --> Bars
  Normalize --> Bars
  Bars --> Features --> Strategies --> Aggregate
  Features --> Models
  News --> Research --> Reports
  Models -. Expiring features .-> Aggregate
  Aggregate --> Risk --> Orders
  Orders --> Simulator
  Orders --> Paper
  Simulator --> Reconcile
  Paper --> Reconcile
  Reconcile --> Ledger[(SQLite)]
  Ledger --> Risk
  Ledger --> ReadAPI --> Dashboard
  ReadAPI --> Reports
  Reports --> Dot
  Orders --> Metrics
  Metrics --> Grafana
```

Every event carries identity, source, feed, schema version, mode, correlation ID, UTC event and receipt times and available sequence information. Replay orders ties deterministically and advances a virtual clock. Bounded queue overload marks data degraded and blocks new risk until gaps are resolved. Journal financial transitions durably before dispatch.

```mermaid
sequenceDiagram
  participant S as Strategy
  participant R as Risk
  participant L as Ledger
  participant B as Paper adapter
  S->>R: Expiring signal and feature snapshot
  R->>L: Check limits and reserve atomically
  alt denied
    L-->>R: Record reason
  else approved
    L-->>R: Durable intent and client ID
    R->>B: Dispatch via order manager
    B-->>L: Reconcile incremental fills
  end
```

On timeout retain reservations and query broker state by client ID before retry. On restart suspend entries until open orders, fills, cash and positions reconcile. On model outage disable dependent research signals while deterministic controls continue.

## Research persistence

[ADR 011](adr/011.md) defines S3 as the persistent lake. The continuous storage adapter writes directly to S3 bronze in bounded micro-batches. DuckDB and Parquet support local research. Only closed snapshots enter [offline DVC and MLflow workflows](dvc_architecture.md). Adapters have only been tested offline.

[Documentation home](index.md)
