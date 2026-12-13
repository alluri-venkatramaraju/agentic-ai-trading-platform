"""Read-only market data command line. Network operations require explicit switches."""

import asyncio
import signal
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import typer

from trading_platform.core.settings import Settings, load_settings
from trading_platform.features.commands import features, indicators
from trading_platform.market_data.alpaca import Historical
from trading_platform.market_data.events import encode
from trading_platform.market_data.health import Health
from trading_platform.market_data.pipeline import Pipeline
from trading_platform.market_data.quality import period
from trading_platform.market_data.replay import Replay
from trading_platform.storage.lake import S3, Lake, Local, Spool
from trading_platform.storage.research import Research

app = typer.Typer(pretty_exceptions_enable=False)
market = typer.Typer()
dataset = typer.Typer()
storage = typer.Typer()
config = typer.Typer()
connectivity = typer.Typer()
for name, sub in [
    ("indicators", indicators),
    ("features", features),
    ("market-data", market),
    ("storage", storage),
    ("dataset", dataset),
    ("config", config),
    ("connectivity", connectivity),
]:
    app.add_typer(sub, name=name)


@app.callback()
def setup(
    ctx: typer.Context,
    config_file: Path = Path("config/market.yaml"),
    s3: bool = False,
    network: bool = False,
    dry_run: bool = False,
    start: str | None = None,
    end: str | None = None,
    symbols: str | None = None,
) -> None:
    """Select local storage by default. Use network only after explicit authorization.
    \f

    Apply global CLI filters before selecting the storage backend. Dry runs
    print the plan and exit before any client is created.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    config_file : Path
        Path to the nonsecret market YAML file.
    s3 : bool
        Select the existing cloud bucket instead of the local root.
    network : bool
        Allow an explicitly authorized provider operation.
    dry_run : bool
        Print the selected period and stop before creating clients.
    start : str | None
        First exchange session date in ISO format.
    end : str | None
        Last exchange session date in ISO format.
    symbols : str | None
        Comma-separated watchlist override.
    """
    c = load_settings(config_file)
    extra = {
        k: v
        for k, v in {
            "start": start,
            "end": end,
            "symbols": symbols.split(",") if symbols else None,
        }.items()
        if v
    }
    if extra:
        c = Settings.model_validate(
            {**c.model_dump(), **extra, "key": c.key, "secret": c.secret}
        )
    if dry_run:
        typer.echo(
            encode(
                {
                    "feed": c.feed,
                    "symbols": c.symbols,
                    "period": period(c, datetime.now(UTC)),
                    "s3": s3,
                    "network": False,
                }
            )
        )
        raise typer.Exit()
    if s3 and (c.bucket != "trading-ai-agent-us-east-1" or c.region != "us-east-1"):
        raise typer.BadParameter("Unapproved bucket or region")
    if s3 and not network:
        raise typer.BadParameter("S3 requires --network")
    ctx.obj = (c, network, s3)


def destination(ctx: typer.Context) -> Lake:
    """Instantiate cloud access only when selected.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.

    Returns
    -------
    Lake
        A lake bound to the selected local or S3 adapter.
    """
    c, _, cloud = ctx.obj
    return Lake(c, S3(c) if cloud else Local(c.root))


@config.command("check")
def check(ctx: typer.Context) -> None:
    """Validate non-secret configuration.
    \f

    Print the selected feed, symbols, period and a Boolean for credential
    presence. This command cannot verify provider authentication.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    c = ctx.obj[0]
    typer.echo(
        encode(
            {
                "mode": c.mode,
                "feed": c.feed,
                "symbols": c.symbols,
                "range": period(c, datetime.now(UTC)),
                "credentials_present": bool(c.key and c.secret),
            }
        )
    )


@connectivity.command("check")
def connectivity_check(ctx: typer.Context) -> None:
    """Check local readiness or explicitly probe read-only market endpoints.
    \f

    Stay offline by default. With authorization, request one latest bar or
    check the S3 bucket region according to the global flags.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    c, network, cloud = ctx.obj
    if not network:
        typer.echo("offline: no remote probes")
        return
    if cloud:
        store = destination(ctx).store
        if isinstance(store, S3):
            head = store.client.head_bucket(Bucket=c.bucket)
            if (
                head["ResponseMetadata"]["HTTPHeaders"]["x-amz-bucket-region"]
                != c.region
            ):
                raise ValueError("Region mismatch")
    else:
        key, secret = c.credentials()
        httpx.get(
            "https://data.alpaca.markets/v2/stocks/bars/latest",
            params={"symbols": c.symbols[0], "feed": c.feed},
            headers={
                "APCA-API-KEY-ID": key.get_secret_value(),
                "APCA-API-SECRET-KEY": secret.get_secret_value(),
            },
            timeout=10,
        ).raise_for_status()
    typer.echo("read probe succeeded")


async def acquire(ctx: typer.Context, kind: str) -> None:
    """Use only the market-data transport.

    Build the acquisition pipeline only after the network gate passes.
    Streaming registers interruption handlers. Close the HTTP client when the
    task group ends.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    kind : str
        Either stream or a historical channel name.
    """
    if not ctx.obj[1]:
        raise typer.BadParameter("Acquisition requires --network")
    pipe = Pipeline(destination(ctx))
    loop = asyncio.get_running_loop()
    if kind == "stream":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, pipe.stop.set)
    async with httpx.AsyncClient(timeout=30) as client:
        await pipe.run(Historical(pipe.c, client), kind)


@market.command()
def download(ctx: typer.Context, kind: str = "bars") -> None:
    """Download bars by default. Trades and quotes are opt-in.
    \f

    Run read-only acquisition in a new event loop. One-minute provider bars
    are the default. Trades and quotes require explicit selection.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    kind : str
        Historical channel name, one of bars, trades or quotes.
    """
    if kind not in ("bars", "quotes", "trades"):
        raise typer.BadParameter("Unknown channel")
    asyncio.run(acquire(ctx, kind))


@market.command()
def stream(ctx: typer.Context) -> None:
    """Subscribe until interrupted.
    \f

    Start the asynchronous receiver and persistence tasks. Interrupting the
    process requests a queue drain and a final flush.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    asyncio.run(acquire(ctx, "stream"))


@market.command()
def query(
    ctx: typer.Context,
    width: int | None = None,
    origin: str | None = None,
    quality: bool = False,
    export: Path | None = None,
    snapshot: Path | None = None,
) -> None:
    """Query silver or summarize bronze quality. Export compacts into a new file.
    \f

    Select the current committed dataset or a pinned receipt. Quality queries
    scan bronze. Normal queries use silver and print JSON unless exporting.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    width : int | None
        Optional bar interval in seconds. Supported widths are 1, 60, 300 and 900.
    origin : str | None
        Optional bar source filter, provider or local.
    quality : bool
        Count rows by quality instead of returning deduplicated events.
    export : Path | None
        New Parquet output path. Export mode yields no rows.
    snapshot : Path | None
        Optional receipt path to use instead of listing current commits.
    """
    r = Research(destination(ctx))
    parts = r.select(
        r.restore(snapshot) if snapshot else r.lake.parts(),
        "bronze" if quality else "silver",
        width,
        origin,
    )
    if export and export.suffix != ".parquet":
        raise typer.BadParameter("Use a new .parquet path")
    for row in r.scan(parts, quality, export):
        typer.echo(encode(row))


@market.command()
def validate(ctx: typer.Context) -> None:
    """Check publication integrity and rejected inputs.
    \f

    Print bronze quality counts. Exit unsuccessfully on an empty selection or
    rejected, stale or gap rows. Separate gap metrics may also require review.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    r = Research(destination(ctx))
    parts = r.select(r.lake.parts(), "bronze")
    if not parts:
        raise ValueError("No published input")
    results = list(r.scan(parts, True))
    typer.echo(encode(results))
    if any(x["quality"] in ("rejected", "stale", "gap") for x in results):
        raise typer.Exit(1)


@market.command()
def replay(
    ctx: typer.Context,
    speed: float = 0,
    snapshot: Path | None = None,
    width: int | None = None,
    origin: str | None = None,
) -> None:
    """Emit ordered normalized events as JSON lines.
    \f

    Read silver rows in availability order. Write normalized events to stdout
    and emit a separate throughput report on stderr.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    speed : float
        Playback multiplier. Zero skips pacing and one preserves elapsed
        intervals.
    snapshot : Path | None
        Optional receipt path to use instead of listing current commits.
    width : int | None
        Optional bar interval in seconds. Supported widths are 1, 60, 300 and 900.
    origin : str | None
        Optional bar source filter, provider or local.
    """
    r = Research(destination(ctx))
    parts = r.select(
        r.restore(snapshot) if snapshot else r.lake.parts(), width=width, origin=origin
    )
    engine = Replay(speed)

    async def run() -> None:
        """Write one JSON record for each event delivered by the replay cursor."""
        async for event in engine.play(r.events(parts)):
            typer.echo(event.model_dump_json())

    h = Health()
    asyncio.run(run())
    h.update(
        replay_per_second=engine.count / max(time.monotonic() - h.started, 0.000001)
    )
    h.log()


@storage.command()
def status(ctx: typer.Context) -> None:
    """Show pending spool records and the latest local health sample.
    \f

    Print pending row count, payload bytes and the path to the Prometheus
    snapshot. Opening the spool may initialize the local SQLite journal.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    sp = Spool(destination(ctx))
    typer.echo(
        encode({"pending": sp.status(), "health": str(sp.path.with_suffix(".prom"))})
    )


@storage.command("flush")
@storage.command("recover")
def recover(ctx: typer.Context) -> None:
    """Recover sealed batches and drain the spool.
    \f

    Both flush and recover invoke this command. Signal shutdown before running
    the worker so it drains once and exits.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    """
    sp = Spool(destination(ctx))
    sp.close()
    asyncio.run(sp.run())
    typer.echo(encode({"pending": sp.status()}))


@dataset.command()
def snapshot(
    ctx: typer.Context, folder: Path = Path("snapshots"), track: bool = False
) -> None:
    """Pin committed objects and optionally add the receipt to local DVC.
    \f

    Build a receipt from the current silver selection. The optional local DVC
    operation does not push objects.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    folder : Path
        Local directory for content-identified JSON receipts.
    track : bool
        Run a local DVC add on the receipt without uploading objects.
    """
    r = Research(destination(ctx))
    typer.echo(str(r.snapshot(r.select(r.lake.parts()), folder, track)))


@dataset.command()
def verify(ctx: typer.Context, path: Path) -> None:
    """Verify a pinned release.
    \f

    Print the object count only after the receipt and referenced objects pass
    verification.

    Parameters
    ----------
    ctx : typer.Context
        Typer context holding settings, network permission and storage selection.
    path : Path
        Path named with the expected snapshot ID and .json extension.
    """
    typer.echo(encode({"verified": len(Research(destination(ctx)).restore(path))}))


def main() -> None:
    """Keep provider exception messages and credentials off the terminal.

    Dispatch the Typer application. Convert unexpected exceptions to exit
    status 1 and log only their type and a generic diagnostic.
    """
    try:
        app()
    except Exception as exc:  # noqa: BLE001 - sanitize provider errors at CLI boundary
        typer.echo(
            encode(
                {
                    "error": type(exc).__name__,
                    "message": "Check configuration, access and local health",
                }
            ),
            err=True,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
