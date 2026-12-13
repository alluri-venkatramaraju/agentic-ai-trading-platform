# Agentic AI Intraday Trading Platform

Phase 1 collects, validates, stores and replays market data. Start with the local walkthrough to follow a synthetic trade from ingestion through publication.

!!! note "Paper trading only"
    External reads require explicit authorization. The current implementation provides no order execution. Diagrams in the [target architecture](architecture.md) also describe future components.

Phase 2 adds [technical features](feature_engineering.md) and a [local reproducibility workflow](runbooks/features.md).

## Choose a starting point

| Goal | Read |
| --- | --- |
| Download, replay and generate features from the terminal | [CLI user guide](cli_user_guide.md) |
| Run a local example or inspect a Python class | [Developer guide and Python API](developer_guide.md) |
| Trace the CLI, checkpoints and commit markers | [Technical walkthrough](technical_guide.md) |
| Understand lake storage and reproducible research | [Data lake](data_lake_design.md) and [DVC](dvc_architecture.md) |
| Diagnose missing data | [Ingestion](runbooks/market_data_ingestion.md) and [recovery](runbooks/data_recovery.md) |
| Review planned work | [Implementation plan](implementation_plan.md) and [technology decisions](technology_decisions.md) |
