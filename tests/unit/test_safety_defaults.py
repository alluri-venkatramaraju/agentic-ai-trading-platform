import pytest
from pydantic import ValidationError

from trading_platform.core.exceptions import ConfigurationError
from trading_platform.core.settings import Settings, load_settings


@pytest.mark.parametrize("mode", ["live", "paper", "LIVE", "", "unknown"])
def test_reject_execution(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.setenv("PLATFORM_MODE", mode)
    with pytest.raises(ConfigurationError) as error:
        load_settings()
    assert mode == "" or mode not in str(error.value)


def test_extra_input() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"broker_url": "https://invalid.example"})
