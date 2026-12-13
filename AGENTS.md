# Agentic AI Trading Platform

## Project objective

Build a modular, event-driven AI-assisted intraday
stock trading research and paper-trading platform.

Initial simulated portfolio capital: USD 1000.

## Architecture principles

- Python 3.12.x with strict type annotations. 
- Document every new or changed class and method with NumPy-style docstrings. Explain inputs, outputs, side effects, failure modes and invariants where applicable.
- Keep API details in Python docstrings. Register new modules in the MkDocs developer guide and run `make docs` after documentation changes.
- Keep docs/developer_guide.md and docs/technical_guide.md current when workflows or process flow change.
- Modular monolith before microservices.
- Event-driven market data ingestion.
- Async I/O for network-bound operations.
- Configuration-driven trading strategies.
- Independent deterministic risk management.
- Broker-independent execution interfaces.
- Reproducible model and strategy evaluation.
- CPU-first model deployment.
- Paper trading only.
- Do not over engineer or create too many files Keep the design simple
- While creating the project make sure it is OOPS oriented and imports works for all the packages

## Mandatory skill usage

- Review cloud isolation: $aws-cloud-architect
- Own immutable lake layout: $data-lake-engineer
- Estimate incremental AWS spend: $finops-engineer
- Version offline research releases: $dvc-data-engineer

- Architecture changes: $platform-architect
- Market data changes: $market-data-engineer
- Indicator changes: $technical-analysis
- Strategy changes: $quantitative-strategy
- Backtesting changes: $backtesting-engineer
- ML model changes: $ml-model-engineer
- Risk changes: $risk-management
- Broker changes: $broker-integration
- Agent changes: $agent-development
- MLflow changes: $mlops-engineer
- Infrastructure changes: $devops-engineer
- Security-sensitive changes: $security-review
- Runtime code changes: $testing-engineer
- Financial sources, news and research claims: $financial-research

Use the [phase matrix](ROADMAP.md) for phase work. Add all matching
domain skills for cross-cutting changes. Read each local SKILL.md before work.
Apply only steps within approved scope. The roadmap governs sequencing,
and these safety rules apply in every phase. Skills grant no authorization.

## Phase invocation matrix

Read the lead and all supporting skills before phase implementation. The lead owns
the deliverable. Reviewers cover their domains within the approved scope.
Use the [catalog](docs/skills_catalog.md) for inputs and handoffs. Keep this table
aligned with ROADMAP.md. For a narrower review use the mandatory change triggers.

| Phase | Lead | Required support |
|---|---|---|
| 0 | $platform-architect | $devops-engineer $testing-engineer $security-review $aws-cloud-architect $data-lake-engineer $finops-engineer $dvc-data-engineer |
| 1 | $market-data-engineer | $platform-architect $testing-engineer $security-review $aws-cloud-architect $data-lake-engineer $finops-engineer $dvc-data-engineer $devops-engineer $mlops-engineer |
| 2 | $technical-analysis | $market-data-engineer $testing-engineer $data-lake-engineer $dvc-data-engineer |
| 3 | $quantitative-strategy | $technical-analysis $backtesting-engineer $risk-management $testing-engineer $dvc-data-engineer |
| 4 | $risk-management | $broker-integration $backtesting-engineer $testing-engineer $security-review |
| 5 | $broker-integration | $market-data-engineer $risk-management $security-review $testing-engineer |
| 6 | $ml-model-engineer | $financial-research $backtesting-engineer $security-review $testing-engineer $dvc-data-engineer |
| 7 | $mlops-engineer | $ml-model-engineer $backtesting-engineer $security-review $testing-engineer $data-lake-engineer $finops-engineer $dvc-data-engineer |
| 8 | $agent-development | $financial-research $risk-management $security-review $testing-engineer |
| 9 | $agent-development | $platform-architect $security-review $testing-engineer |
| 10 | $devops-engineer | $platform-architect $mlops-engineer $risk-management $security-review $testing-engineer $aws-cloud-architect $finops-engineer $dvc-data-engineer |

Map each acceptance gate to automated evidence and report actual results using
the [verification template](docs/templates/verification_report.md). Deny research
agents brokerage credentials, order operations and risk writes even in paper mode.

## Technology stack

Evaluate candidates in their assigned phase before adoption.

- Python
- uv
- Alpaca SDK
- TA-Lib
- Pandas and NumPy
- Pydantic
- FastAPI
- DuckDB and Parquet
- SQLite initially
- LangGraph
- MLflow
- FinBERT
- Chronos-2
- XGBoost
- Docker Compose
- Prometheus and Grafana
- Pytest, Ruff and MyPy

## Financial safety

- Paper trading is mandatory.
- Never connect to live brokerage endpoints.
- Never request or expose live trading credentials.
- No leverage, options or short selling.
- All orders must pass independent risk validation.
- Reject orders when market data is stale.
- Implement a kill switch.
- Never allow an LLM to bypass risk controls.
- Never allow agents to modify risk limits.

## Engineering standards

- No hardcoded secrets.
- No hardcoded environment-specific values.
- Use dependency injection.
- Use structured logging.
- Use UTC internally.
- Use exchange calendars for market sessions.
- Use Decimal where monetary precision is required.
- Validate external data.
- Handle API rate limits and disconnections.
- Ensure order idempotency and reconciliation.

## Verification

Before completing any implementation:

1. Run Ruff formatting and lint checks.
2. Run MyPy type checks.
3. Run relevant Pytest suites.
4. Run security checks where applicable.
5. Update documentation.
6. Report actual test results and unresolved issues.

## Development process

Read ROADMAP.md before beginning implementation.

Implement only the approved phase.

Record architectural decisions under docs/adr/.

Do not introduce unnecessary dependencies.

Do not commit, push, deploy or access external
accounts without authorization.

Offline by default. Never implement live execution or expose broker secrets to AI.
Strategies and research agents cannot submit orders. Validate every order,
including exits, independently. Keep cancellation available during a halt.
Separate explicit approval is required for paper submissions, deployments
and paid resources. Account access alone does not authorize orders.
Run make check and make security. Report blocked checks and stop at the phase gate.

## Data boundaries

Use `uv run dvc` for every DVC command. This repository is initialized with default remote `trading-storage` at `s3://trading-ai-agent-us-east-1/dvc-remote` in `us-east-1`. Use the existing AWS credential provider chain. Preserve the remote and all existing objects. Never create another bucket, run remote garbage collection, or store credentials in Git.

Continuous ingestion writes directly to S3 bronze via the storage adapter. DVC runs offline against finalized research datasets, feature snapshots, training inputs and backtests. Git owns metadata and MLflow owns model binaries. Keep DVC outside ingestion, execution, order, position and risk paths. See [DVC architecture](docs/dvc_architecture.md). Cloud reads, writes and paid operations require explicit approval. Use offline fixtures by default.
