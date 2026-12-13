"""Typer routes for descriptive research, with no provider operations."""

import json
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path

import typer

from trading_platform.market_data.events import adapter, digest, encode
from trading_platform.storage.lake import S3, Lake, Local, available

from .batch import Batch
from .benchmark import measure
from .engine import Engine, Feature
from .formulas import build
from .gold import Gold
from .offline import revision
from .registry import Config, load
from .validation import validate

features = typer.Typer()
indicators = typer.Typer()


@features.callback()
@indicators.callback()
def select(
    ctx: typer.Context,
    config: Path = Path("config/features.yaml"),
    indicators_file: Path = Path("config/indicators.yaml"),
    version: str | None = None,
    timeframe: int | None = None,
) -> None:
    """Choose a version, configuration and optional output width in seconds."""
    c = load(config, indicators_file)
    if version and version != c.version or timeframe and timeframe not in c.frames:
        raise typer.BadParameter("Unavailable version or frame")
    ctx.meta.update(config=c, width=timeframe)


@indicators.command("list")
def catalog(ctx: typer.Context) -> None:
    """Print all registered scalar names in configuration order."""
    typer.echo(encode(list(build(ctx.meta["config"]).items)))


@indicators.command()
def describe(ctx: typer.Context, name: str) -> None:
    """Show input fields, minimum history and output type."""
    c = ctx.meta["config"]
    item = build(c).items.get(name)
    if not item:
        raise typer.BadParameter("Unknown indicator")
    typer.echo(
        encode(
            {
                "name": name,
                "version": item.version,
                "fields": item.fields,
                "bars": item.history,
                "frames": item.frames,
                "output": "nullable float",
                "parameters": c.params.model_dump(),
            }
        )
    )


def lake(ctx: typer.Context) -> Lake:
    """Use only the root CLI's authorized destination, stripping data credentials."""
    settings, _, cloud = ctx.obj
    cfg = settings.model_copy(update={"key": None, "secret": None})
    return Lake(cfg, S3(cfg) if cloud else Local(cfg.root))


@features.command()
def generate(
    ctx: typer.Context,
    manifest: Path | None = None,
    after: datetime | None = None,
    publish: bool = False,
    history_days: int = typer.Option(30, min=0),
) -> None:
    """Replay verified Silver into local Gold. Cloud writes require --publish."""
    if after and after.tzinfo is None:
        raise typer.BadParameter("Specify a UTC offset")
    if ctx.obj[2] and not publish:
        raise typer.BadParameter("Explicit publication required")
    c: Config = ctx.meta["config"]
    dest = lake(ctx)
    batch = Batch(dest, c, manifest, history_days)
    width = ctx.meta["width"]
    try:
        count = Gold(dest, c).save(
            x for x in batch.run(after) if not width or x.timeframe == width
        )
    except Exception:
        batch.engine.metrics.values["persistence_failures"].inc()
        raise
    finally:
        batch.engine.metrics.log()
    typer.echo(
        encode(
            {"rows": count, "dataset": batch.engine.dataset, "config": c.fingerprint}
        )
    )


@features.command()
def stream(ctx: typer.Context, dataset: str) -> None:
    """Read historical Phase 1 JSON lines or available/event envelopes until EOF."""
    cfg = ctx.obj[0]
    engine = Engine(ctx.meta["config"], dataset, cfg.symbols, cfg.feed)
    try:
        for line in sys.stdin:
            data = json.loads(line)
            event = adapter.validate_python(data.get("event", data))
            at = (
                datetime.fromisoformat(data["available"])
                if "available" in data
                else available(event, False)
            )
            if (cfg.start and event.timestamp.date() < cfg.start) or (
                cfg.end and event.timestamp.date() > cfg.end
            ):
                continue
            row = engine.push(at, event)
            if row and (not ctx.meta["width"] or row.timeframe == ctx.meta["width"]):
                typer.echo(row.model_dump_json())
    finally:
        engine.close()
        engine.metrics.log()


def ordered(ctx: typer.Context, dataset: str) -> Iterator[Feature]:
    """Order committed batches in a temporary disk database and deduplicate exact retries."""
    gold = Gold(lake(ctx), ctx.meta["config"])
    with closing(sqlite3.connect("")) as db:
        db.execute(
            "CREATE TABLE records(at TEXT, stamp TEXT, revision INTEGER, payload TEXT UNIQUE)"
        )
        for row in gold.read():
            if row.dataset == dataset and (
                not ctx.meta["width"] or row.timeframe == ctx.meta["width"]
            ):
                db.execute(
                    "INSERT OR IGNORE INTO records VALUES(?,?,?,?)",
                    (
                        row.available.isoformat(),
                        row.timestamp.isoformat(),
                        row.revision,
                        row.model_dump_json(),
                    ),
                )
        for (data,) in db.execute(
            "SELECT payload FROM records ORDER BY at,stamp,revision,payload"
        ):
            yield Feature.model_validate_json(data)


@features.command()
def query(ctx: typer.Context, dataset: str, include_unready: bool = False) -> None:
    """Emit ready records from the chosen parent. Inspect warm-up only by explicit opt-in."""
    for row in ordered(ctx, dataset):
        if include_unready or row.quality == "ready":
            typer.echo(row.model_dump_json())


@features.command("validate")
def check(ctx: typer.Context, dataset: str) -> None:
    """Verify committed row contracts and ordering for one parent."""
    typer.echo(
        encode({"validated": validate(ordered(ctx, dataset), ctx.meta["config"])})
    )


@features.command()
def snapshot(
    ctx: typer.Context, dataset: str, folder: Path = Path("snapshots")
) -> None:
    """Write a local, immutable receipt for a verified feature selection."""
    c: Config = ctx.meta["config"]
    gold = Gold(lake(ctx), c)
    parts = sorted(gold.lake.parts(), key=lambda x: x["key"])
    selected = [
        p
        for p in parts
        if any(
            r.dataset == dataset
            and (not ctx.meta["width"] or r.timeframe == ctx.meta["width"])
            for r in gold.read([p])
        )
    ]
    if not selected:
        raise ValueError("No matching features")
    body = encode(
        {
            "parts": selected,
            "version": c.version,
            "config": c.fingerprint,
            "parent": dataset,
            "git": revision(),
        }
    ).encode()
    key = digest(body) + ".json"
    Local(folder).put(key, body)
    typer.echo(folder / key)


@features.command()
def benchmark(
    ctx: typer.Context, bars: int = typer.Option(220, min=1, max=1000)
) -> None:
    """Measure synthetic disk and event paths over the selected symbols."""
    c: Config = ctx.meta["config"]
    for width in (
        [ctx.meta["width"]] if ctx.meta["width"] else [f for f in c.frames if f != 1]
    ):
        result = measure(c, ctx.obj[0].symbols, width, bars)
        typer.echo(encode(result))
        if result["differences"]:
            raise typer.Exit(1)
