"""Offline DVC stages. No cloud client, provider authentication or automatic pushes."""

import json
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from trading_platform.core.settings import Settings
from trading_platform.market_data.events import BarEvent, digest, encode
from trading_platform.storage.lake import Lake, Local
from trading_platform.storage.manifest import sha256

from .batch import Batch
from .engine import Feature
from .registry import load
from .validation import validate


class Plan(BaseModel):
    """Local parent receipt or bundled synthetic specification and explicit config dependencies."""

    model_config = ConfigDict(extra="forbid")
    input: Path
    root: Path
    symbols: tuple[str, ...]
    feed: Literal["iex", "sip"]
    config: Path
    indicators: Path


def synthetic(symbol: str, start: datetime, index: int, width: int) -> BarEvent:
    """Create a reproducible finalized candle without reading any market data.

    Parameters
    ----------
    symbol : str
        Watchlist symbol for this deterministic candle.
    start : datetime
        Session opening time in UTC.
    index : int
        Zero-based slot within the session.
    width : int
        Interval length in seconds.

    Returns
    -------
    BarEvent
        An IEX-labelled synthetic bar for offline testing.
    """
    t = start + timedelta(seconds=index * width)
    price = 100 + (index % 37) * 0.25
    return BarEvent.model_validate(
        {
            "symbol": symbol,
            "feed": "iex",
            "timestamp": t,
            "ingested": t + timedelta(seconds=width),
            "raw": "",
            "event_id": f"{symbol}-{t.isoformat()}-{width}",
            "open": price,
            "close": price + 0.25,
            "high": price + 1,
            "low": price - 1,
            "volume": 100 + index,
            "timeframe": width,
        }
    )


def revision() -> str | None:
    """Resolve local Git HEAD when the checkout has a commit."""
    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
        ).stdout.strip()
        or None
    )


def stage(name: str, folder: Path = Path("data/features_dvc")) -> None:
    """Execute one isolated stage and fail closed on changed inputs or invalid rows.

    Parameters
    ----------
    name : str
        One of input, generate, validate and manifest in dependency order.
    folder : Path
        Local DVC output directory. Dataset content stays outside Git.
    """
    plan = Plan.model_validate(
        yaml.safe_load(Path("params.yaml").read_text())["features"]
    )
    c = load(plan.config, plan.indicators)
    folder.mkdir(parents=True, exist_ok=True)
    receipt, output, quality, manifest = (
        folder / x
        for x in ("input.json", "rows.jsonl", "quality.json", "manifest.json")
    )
    if name in ("input", "generate"):
        with TemporaryDirectory() as tmp:
            fixture = plan.input == Path("config/feature_fixture.yaml")
            root = Path(tmp) if fixture else plan.root
            cfg = Settings(root=root, symbols=plan.symbols, feed=plan.feed)
            lake = Lake(cfg, Local(root))
            if fixture:
                spec = yaml.safe_load(plan.input.read_text())
                lake.publish(
                    [
                        (synthetic(s, spec["start"], i, spec["width"]), False)
                        for s in plan.symbols
                        for i in range(spec["bars"])
                    ]
                )
            batch = Batch(lake, c, None if fixture else plan.input)
            data = encode(
                {
                    "dataset": batch.engine.dataset,
                    "source": str(plan.input),
                    "source_sha256": sha256(plan.input),
                    "parts": sorted(p["sha256"] for p in batch.parts),
                    "config": c.fingerprint,
                    "version": c.version,
                }
            )
            if name == "input":
                receipt.write_text(data)
                return
            if data != receipt.read_text():
                raise ValueError("Changed parent")
            with output.open("w") as f:
                for row in batch.run():
                    f.write(row.model_dump_json() + "\n")
        return
    if name == "validate":

        def records() -> Iterator[Feature]:
            """Stream serialized rows through the strict Pydantic contract."""
            with output.open() as f:
                for line in f:
                    yield Feature.model_validate_json(line)

        quality.write_text(
            encode({"count": validate(records(), c), "sha256": sha256(output)})
        )
        return
    if name != "manifest":
        raise ValueError("Unknown stage")
    stats = json.loads(quality.read_text())
    if stats["sha256"] != sha256(output):
        raise ValueError("Changed features")
    parent = json.loads(receipt.read_text())
    manifest.write_text(
        encode(
            parent
            | stats
            | {
                "git": revision(),
                "id": digest(receipt.read_bytes() + quality.read_bytes()),
            }
        )
    )


if __name__ == "__main__":
    stage(sys.argv[1])
