"""Read-only opt-in probes. Never enable these flags in default CI."""

import os

import pytest
from typer.testing import CliRunner

from trading_platform.cli import app


@pytest.mark.parametrize("service", ["alpaca", "s3"])
def test_authorized_read(service: str) -> None:
    """Run a single CLI connectivity probe only with a service-specific opt-in."""
    if os.environ.get("APPROVED_PHASE1_PROBE") != service:
        pytest.skip("External service verification disabled")
    args = ["--network"]
    if service == "s3":
        args.append("--s3")
    result = CliRunner().invoke(app, [*args, "connectivity", "check"])
    assert result.exit_code == 0, "Read probe failed"
