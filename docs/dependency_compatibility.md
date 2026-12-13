# Compatibility record

Verified locally on macOS ARM64 with CPython 3.12.14 and uv 0.12.5. Python is constrained to 3.12.x. See uv.lock for exact resolutions. Locked sync builds the editable package. Tests exercise Pydantic settings and validation. PyYAML supports inventory checks. Ruff, MyPy, pytest, coverage, pre-commit and pip-audit are development tools. External checks use actionlint 1.7.12 and Gitleaks 8.30.1.

Linux CI is configured but unverified. Before expanding dependencies check alpaca-py constraints, NumPy and TA-Lib ARM64 wheels, LightGBM OpenMP, Qlib native extensions and PyTorch CPU/MPS behavior. Isolate incompatible research stacks. Record license, release, import smoke test and measured memory before adoption.

Phase 1 uses HTTPX and websockets for explicit Alpaca transport, boto3 for AWS, PyArrow for typed Parquet, exchange-calendars for XNYS, DuckDB for local analysis, Typer for commands and prometheus-client for health exports. NumPy and pandas resolve through calendar dependencies. Existing async, JSON and standard library retry logic cover the required use cases. No model frameworks or separate Alpaca trading SDK were installed. Strict MyPy checks project code with scoped missing-import overrides for libraries without type metadata.

[Documentation home](index.md)
