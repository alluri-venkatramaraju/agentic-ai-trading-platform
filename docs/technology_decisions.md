# Technology matrix

| Decision | Rationale | Revisit |
|---|---|---|
| Python 3.12, uv, Pydantic | Typed offline configuration and reproducibility | Native compatibility on new targets |
| asyncio, alpaca-py | Network adapters and bounded queues | Measure backlog and reconnect recovery |
| Pandas, NumPy, PyArrow, DuckDB | Batch validation and Parquet queries | Benchmark on representative partitions |
| TA-Lib | Native Phase 2 reference and bounded calculation backend | Verify ARM64 support and warm-up semantics |
| SQLite | Local transactional journal | Measure writer contention before PostgreSQL |
| FastAPI and Streamlit | Read-only local supervision | Authenticate before remote access |
| Docker Compose, Prometheus, Grafana | Later repeatable local monitoring | Add as services become necessary |
| Redis, Kafka, Kubernetes and Terraform | Deferred operational overhead | Require a measured need and approval |

## Architecture records

- [Shared feature state](adr/013.md)

- [Modular monolith](adr/001.md)
- [Python and uv](adr/002.md)
- [Typed events](adr/003.md)
- [Persistence](adr/004.md)
- [Risk independence](adr/005.md)
- [Paper boundary](adr/006.md)
- [Shared features](adr/007.md)
- [Isolated AI](adr/008.md)
- [CPU-first evaluation](adr/009.md)
- [Read-only supervision](adr/010.md)
- [Offline research versioning](adr/011.md)
- [Market acquisition and publication](adr/012.md)

[Documentation home](index.md)
