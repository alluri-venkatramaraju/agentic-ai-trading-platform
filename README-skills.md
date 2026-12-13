# Trading platform Codex skills

See the [catalog](docs/skills_catalog.md) for dependencies, inputs and deliverables. Use the [phase invocation matrix](ROADMAP.md) and [mandatory triggers](AGENTS.md). Read the relevant SKILL.md files before work. These skills guide development only. Run make validate-skills to check the inventory and policy.

- `platform-architect`: Design architecture, interfaces, ADRs and phase boundaries.
- `market-data-engineer`: Implement Alpaca historical data, WebSocket ingestion, OHLCV aggregation, storage and replay.
- `technical-analysis`: Implement technical indicators and point-in-time feature pipelines.
- `quantitative-strategy`: Develop deterministic VWAP, opening range, EMA crossover, momentum and mean-reversion research strategies.
- `backtesting-engineer`: Build historical simulation, walk-forward evaluation and strategy comparisons.
- `ml-model-engineer`: Evaluate Chronos-2, FinBERT, TimesFM and lightweight supervised models.
- `financial-research`: Analyze financial news, earnings, filings and market context for research.
- `risk-management`: Implement independent deterministic paper-trading risk controls.
- `broker-integration`: Implement local simulation and Alpaca paper broker adapters and reconciliation.
- `agent-development`: Evaluate LangGraph for research agents and read-only portfolio tools.
- `mlops-engineer`: Implement MLflow tracking, model registry, evaluation gates and monitoring.
- `security-review`: Review secrets, dependencies, network boundaries, agent permissions and trading safety.
- `testing-engineer`: Create deterministic unit, integration, contract and end-to-end tests.
- `devops-engineer`: Build local Docker deployment, CI, observability and operational runbooks.
