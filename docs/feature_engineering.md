# Feature engineering

Phase 2 consumes finalized market observations. It produces descriptive research records and has no order or strategy interface.

```mermaid
flowchart TD
    A[Local or S3 Silver] --> B[Verify hashes and schema]
    B --> C[DuckDB availability order]
    C --> D[Engine.push]
    E[Normalized stream or replay] --> D
    D --> F[Session tape and bounded windows]
    F --> G[TA-Lib and NumPy registry]
    G --> H[As-of alignment and readiness]
    H --> I[Streaming JSON lines]
    H --> J[Batch SQLite spool]
    J --> K[Immutable Parquet and commit marker]
    K --> L[Gold inspection and snapshots]
```

## Calculation path

1. The [CLI](developer_guide.md#trading_platform.features.commands) loads typed YAML. Use `disabled` to remove registry outputs and `required` for mandatory scalar names. Set `origin` to provider or local for mixed Silver inputs. The default single-origin mode rejects ambiguous batch selections.
2. [Batch](developer_guide.md#trading_platform.features.batch) selects Silver by date, watchlist, feed, origin and configured widths. Pinned receipts verify every referenced object before selection. Thirty earlier calendar days are included by default for a requested start. A later start can require a longer history, particularly for 900-second bars.
3. [Engine](developer_guide.md#trading_platform.features.engine) updates ticks on arrival and emits only after candle closure. Its single-writer state holds one session tape per symbol, one deque per symbol and width, bounded duplicate IDs and bounded volume profiles. EOF drains the iterator without manufacturing an unfinished candle.
4. [Registry](developer_guide.md#trading_platform.features.registry) calculates the last scalar for each enabled definition on at most 512 bars. Native functions recompute this bounded window. EMA, Wilder smoothing, MACD and OBV can differ from calculations seeded at the beginning of an unlimited series. Use the same buffer, parent, input ordering and history in both modes.
5. Higher widths contribute only after readiness, within the same session and when already delivered. A 10:05 decision cannot include a 10:10 close. At equal timestamps the Phase 1 tie order determines visibility. Previous rows never change retrospectively.
6. The batch worker drains SQLite outside the event callback. Interactive streaming writes JSON lines and performs no cloud operations. [DVC](dvc_architecture.md) provides a separate reproducible local release path.

## Extend and verify

Add a pure scalar definition to `features/formulas.py` using `Indicator`, its minimum history, named inputs and a version. Expose parameters in the typed schema and YAML. Bump the feature version for semantic changes. Add a reference vector, an insufficient-history case and parity tests. Compare native values with absolute tolerance 1e-10 and relative tolerance 1e-9. Identical same-process replays must match exactly, including null locations. The benchmark compares serialized row SHA-256 values.

The private Health registry exports low-cardinality gauges for seconds per indicator pass and event, generated and rejected counts, latest readiness, warm-up, age, buffer fill, missing values, row rates, persistence failures and parity differences. CLI health goes to stderr. No symbol or credential labels are used.

See [operations](runbooks/features.md), [indicator definitions](indicator_catalog.md), [contracts](feature_data_contracts.md) and [ADR 013](adr/013.md).
