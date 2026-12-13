import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from trading_platform.cli import app
from trading_platform.core.exceptions import ConfigurationError
from trading_platform.core.settings import load_settings


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PLATFORM_MODE", raising=False)
    settings = load_settings()
    assert settings.mode == "offline"
    assert settings.starting_capital_usd == Decimal(1000)
    with pytest.raises(ValidationError):
        settings.__setattr__("mode", "paper")


def test_dotenv_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the CLI with only local paper credentials and a fake transport."""
    monkeypatch.chdir(tmp_path)
    for name in (
        "PLATFORM_KEY",
        "PLATFORM_SECRET",
        "PLATFORM_FEED",
        "ALPACA_API_KEY",
        "ALPACA_SECRET_KEY",
        "ALPACA_PAPER",
        "ALPACA_DATA_FEED",
    ):
        monkeypatch.delenv(name, raising=False)
    Path("config").mkdir()
    Path("config/market.yaml").write_text("feed: iex\n")
    Path(".env").write_text(
        "ALPACA_API_KEY=fixture-id\nALPACA_SECRET_KEY=fixture-secret\nALPACA_PAPER=true\nALPACA_DATA_FEED=iex\nUNRELATED=ignored\n"
    )
    fake = Mock()
    monkeypatch.setattr(httpx, "get", fake)
    runner = CliRunner()
    result = runner.invoke(app, ["--network", "connectivity", "check"])
    assert result.exit_code == 0
    assert fake.call_args.kwargs["headers"] == {
        "APCA-API-KEY-ID": "fixture-id",
        "APCA-API-SECRET-KEY": "fixture-secret",
    }
    assert "fixture" not in result.output
    assert "ALPACA_SECRET_KEY" not in os.environ
    monkeypatch.setenv("PLATFORM_KEY", "override")
    with pytest.raises(ConfigurationError):
        load_settings()
    monkeypatch.setenv("PLATFORM_SECRET", "override-secret")
    assert load_settings().credentials()[0].get_secret_value() == "override"
    monkeypatch.setenv("ALPACA_PAPER", "false")
    with pytest.raises(ConfigurationError):
        load_settings()
