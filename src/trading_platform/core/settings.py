"""Frozen settings with process environment overrides."""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, ClassVar, Literal, Protocol, Self

import yaml
from dotenv import dotenv_values
from pydantic import Field, PositiveFloat, PositiveInt, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

from .exceptions import ConfigurationError


class SecretProvider(Protocol):
    """Optional injection point for a future SSM implementation.

    Implement this protocol to supply a paper key pair without coupling the
    data transport to a particular secret store.
    """

    def credentials(self) -> tuple[SecretStr, SecretStr]:
        """Return paper data credentials.

        Returns
        -------
        tuple[SecretStr, SecretStr]
            Paper API key and secret, in that order.
        """
        ...


class Settings(BaseSettings):
    """Configure offline or explicitly authorized market data operations.

    A frozen configuration for one run. Mode remains offline even when the CLI
    separately authorizes market data access. The key and secret fields are
    excluded from representations and model dumps.
    """

    model_config = SettingsConfigDict(
        env_prefix="PLATFORM_", frozen=True, extra="forbid", hide_input_in_errors=True
    )
    mode: Literal["offline"] = "offline"
    starting_capital_usd: ClassVar[Decimal] = Decimal("1000.00")
    region: str = "us-east-1"
    bucket: str = "trading-ai-agent-us-east-1"
    profile: str | None = None
    prefix: str = Field(default="datalake", pattern="^[a-zA-Z0-9_-]+$")
    manifest_prefix: str = Field(default="manifests", pattern="^[a-zA-Z0-9_-]+$")
    remote: str = "trading-storage"
    feed: Literal["iex", "sip"] = "iex"
    symbols: tuple[Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9.-]{0,14}$")], ...] = (
        "SPY",
        "QQQ",
        "NVDA",
        "AAPL",
        "MSFT",
        "AMZN",
        "META",
        "AMD",
        "TSLA",
        "GOOGL",
    )
    windows: tuple[Literal[1, 60, 300, 900], ...] = (1, 60, 300, 900)
    start: date | None = None
    end: date | None = None
    extended: bool = False
    statuses: bool = True
    watermark: PositiveFloat = 5
    stale: PositiveFloat = 60
    capacity: PositiveInt = 10000
    retries: PositiveInt = 5
    delay: PositiveFloat = 1
    compression: Literal["zstd", "snappy"] = "zstd"
    batch: PositiveInt = 100000
    target: PositiveInt = 64000000
    flush: PositiveFloat = 300
    spool: Path = Path("data/spool")
    limit: PositiveInt = 10000000000
    root: Path = Path("data/local")
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    secret: SecretStr | None = Field(default=None, exclude=True, repr=False)

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        """Reject ambiguous ranges and unsafe destinations.

        Enforce unique, nonempty symbols and intervals, ordered dates and
        separate publication prefixes. Reserve the DVC namespace for offline
        artifacts.

        Returns
        -------
        Self
            The validated settings instance.

        Raises
        ------
        ValueError
            Selections, date bounds or namespace constraints are invalid.
        """
        if (
            not self.symbols
            or not self.windows
            or len(set(self.windows)) != len(self.windows)
            or len(set(self.symbols)) != len(self.symbols)
            or (self.start and self.end and self.start > self.end)
            or self.prefix == self.manifest_prefix
            or "dvc-remote" in (self.prefix, self.manifest_prefix)
        ):
            raise ValueError("Invalid dataset settings")
        return self

    def credentials(self) -> tuple[SecretStr, SecretStr]:
        """Resolve secrets only for authorized calls.

        Both values must be present. Unwrap them only when constructing a
        provider request.

        Returns
        -------
        tuple[SecretStr, SecretStr]
            Paper API key and secret, in that order.

        Raises
        ------
        ConfigurationError
            The key or secret is missing.
        """
        if not self.key or not self.secret:
            raise ConfigurationError("Paper data credentials required")
        return self.key, self.secret


def load_settings(path: Path | None = None) -> Settings:
    """Load YAML and allowlisted paper settings without exporting file secrets.

    Resolve the working directory's .env without exporting values. Prefer
    complete process pairs to file pairs and never combine half-pairs.
    PLATFORM_FEED overrides ALPACA_DATA_FEED and YAML.

    Parameters
    ----------
    path : Path | None
        Optional YAML file. The local .env is resolved from the working directory.

    Returns
    -------
    Settings
        Frozen application settings with redacted credential fields.

    Raises
    ------
    ConfigurationError
        Configuration fails validation, reading fails or paper mode is disabled.
    """
    try:
        values = yaml.safe_load(path.read_text()) if path else {}
        if not isinstance(values, dict) or {"key", "secret"} & values.keys():
            raise ValueError
        if any(not isinstance(k, str) for k in values):
            raise ValueError
        local = dotenv_values(Path(".env"), interpolate=False)
        paper = os.getenv("ALPACA_PAPER", local.get("ALPACA_PAPER", "true"))
        if not paper or paper.strip().lower() not in {"true", "1", "yes", "on"}:
            raise ConfigurationError("ALPACA_PAPER must be true")
        # Never combine halves of different credential pairs.
        credentials: dict[str, SecretStr] = {}
        for source in (os.environ, local):
            for first, second in (
                ("PLATFORM_KEY", "PLATFORM_SECRET"),
                ("ALPACA_API_KEY", "ALPACA_SECRET_KEY"),
            ):
                if first not in source and second not in source:
                    continue
                key, secret = source.get(first), source.get(second)
                if not key or not secret or not key.strip() or not secret.strip():
                    raise ConfigurationError("Incomplete paper credentials")
                credentials = {
                    "key": SecretStr(key.strip()),
                    "secret": SecretStr(secret.strip()),
                }
                break
            if credentials:
                break
        feed = os.getenv("ALPACA_DATA_FEED", local.get("ALPACA_DATA_FEED"))
        if feed:
            values["feed"] = feed.strip().lower()
        return Settings(
            key=credentials.get("key"),
            secret=credentials.get("secret"),
            **{
                k: v
                for k, v in values.items()
                if isinstance(k, str) and "PLATFORM_" + k.upper() not in os.environ
            },
        )
    except (ValueError, SettingsError, yaml.YAMLError, OSError):
        raise ConfigurationError("Invalid platform configuration") from None
