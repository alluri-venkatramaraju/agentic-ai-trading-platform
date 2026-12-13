RUN = uv run --locked
.PHONY: setup format lint typecheck test coverage security validate-skills check clean
setup:
	uv sync --locked
format:
	$(RUN) ruff format .
lint:
	$(RUN) ruff format --check .
	$(RUN) ruff check .
typecheck:
	$(RUN) mypy src tests scripts
test:
	$(RUN) pytest -q
coverage:
	$(RUN) pytest --cov=trading_platform --cov-report=term-missing
security:
	gitleaks dir --redact --no-banner .
	$(RUN) pip-audit --skip-editable --progress-spinner off
validate-skills:
	$(RUN) python scripts/validate_skills.py
check: lint typecheck test validate-skills
	$(RUN) pre-commit validate-config
	actionlint
clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage

.PHONY: docs docs-serve
docs:
	$(RUN) --group docs mkdocs build --strict
docs-serve:
	$(RUN) --group docs mkdocs serve

.PHONY: feature-coverage
feature-coverage:
	$(RUN) pytest -q tests/unit/test_features.py --cov=trading_platform.features --cov-report=term-missing --cov-fail-under=85
