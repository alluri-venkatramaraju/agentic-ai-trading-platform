import subprocess
import sys


def test_import_without_runtime() -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-c", "import trading_platform.core.settings"],
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert result.stdout == result.stderr == b""
