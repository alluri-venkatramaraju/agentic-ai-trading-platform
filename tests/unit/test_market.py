import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx
import pytest
from botocore.exceptions import ClientError
from pydantic import SecretStr
from typer.testing import CliRunner

from trading_platform.cli import app
from trading_platform.core.exceptions import ConfigurationError
from trading_platform.core.settings import Settings, load_settings
from trading_platform.market_data.alpaca import Historical, Stream
from trading_platform.market_data.events import (
    SCHEMA,
    BarEvent,
    MarketStatusEvent,
    QuoteEvent,
    Row,
    TradeEvent,
    parse,
)
from trading_platform.market_data.health import Health
from trading_platform.market_data.pipeline import Pipeline
from trading_platform.market_data.quality import Quality, Windows, period, session
from trading_platform.market_data.replay import Replay
from trading_platform.storage.lake import S3, Lake, Local, Spool
from trading_platform.storage.research import Research


def test_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_FEED", "sip")
    monkeypatch.setenv("PLATFORM_KEY", "mock-key")
    monkeypatch.setenv("PLATFORM_SECRET", "mock-secret")
    c = load_settings(Path("config/market.yaml"))
    assert (
        c.feed == "sip"
        and len(c.symbols) == 10
        and c.credentials()[0].get_secret_value() == "mock-key"
    )
    assert "mock" not in repr(c) + c.model_dump_json()
    f = tmp_path / "test.yaml"
    f.write_text("key: forbidden")
    with pytest.raises(ConfigurationError):
        load_settings(f)
    with pytest.raises(ValueError):
        Settings(prefix="dvc-remote")


NOW = datetime(2025, 1, 6, 15, tzinfo=UTC)


def trade(n: int = 0, p: int = 10) -> Row:
    return {
        "S": "AAA",
        "T": "t",
        "p": p,
        "s": 2,
        "t": (NOW + timedelta(seconds=n)).isoformat(),
        "i": n,
        "c": ["@"],
    }


def test_events() -> None:
    t = parse(trade(), "iex", NOW)
    assert isinstance(t, TradeEvent) and t.price == 10 and t.timestamp == NOW
    assert SCHEMA.field("price").type.scale == 9
    q = {"T": "q", "S": "AAA", "t": NOW.isoformat(), "bp": 1, "ap": 2, "bs": 3, "as": 4}
    assert isinstance(parse(q, "iex", NOW), QuoteEvent)
    for bad in [
        trade(p=0),
        trade() | {"s": -1},
        q | {"bp": 4},
        trade() | {"t": "2025-01-01T15:00:00"},
        trade() | {"T": "x"},
    ]:
        with pytest.raises(ValueError):
            parse(bad, "iex", NOW)
    assert isinstance(
        parse({"T": "s", "S": "AAA", "t": NOW.isoformat(), "sc": "H"}, "iex", NOW),
        MarketStatusEvent,
    )
    b = parse(
        {
            "T": "u",
            "S": "AAA",
            "t": NOW.isoformat(),
            "o": 1,
            "h": 2,
            "l": 1,
            "c": 1,
            "v": 5,
        },
        "iex",
        NOW,
    )
    assert isinstance(b, BarEvent) and b.revision == 1


def conf(**kw: object) -> Settings:
    return Settings.model_validate(
        {
            "key": SecretStr("fixture"),
            "secret": SecretStr("fixture"),
            "symbols": ["AAA"],
            "delay": 0.0001,
        }
        | kw
    )


@pytest.mark.asyncio
async def test_pages(tmp_path: Path) -> None:
    results = []
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        assert req.url.params["feed"] == "iex"
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        token = None if "page_token" in req.url.params else "next"
        return httpx.Response(
            200, json={"trades": {"AAA": [trade(len(calls))]}, "next_page_token": token}
        )

    async def receive(rows: list[Row]) -> None:
        if len(calls) == 3:
            raise OSError
        results.extend(rows)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        api = Historical(conf(), client)
        for i in range(3):
            try:
                await api.download(
                    NOW, NOW + timedelta(minutes=1), receive, "trades", tmp_path
                )
            except OSError:
                assert i == 0
    assert len(calls) == 4 and len(results) == 2 and api.failures == 1
    assert calls[-1].url.params["page_token"] == "next"


@pytest.mark.asyncio
async def test_reconnect() -> None:
    ws = MagicMock()
    stream = Stream(conf(), lambda *a, **kw: ws)
    sock = ws.__aenter__.return_value
    sock.send = AsyncMock()
    auth = json.dumps([{"T": "success", "msg": "authenticated"}])
    sub = json.dumps([{"T": "subscription", **stream.subscriptions}])
    sock.recv = AsyncMock(
        side_effect=[
            auth,
            sub,
            OSError(),
            auth,
            sub,
            json.dumps([trade()]),
            json.dumps([{"T": "error"}]),
        ]
    )
    q: asyncio.Queue[list[Row]] = asyncio.Queue(1)
    await q.put([])
    repair = AsyncMock()
    task = asyncio.create_task(stream.run(q, repair))
    await asyncio.sleep(0.02)
    assert not task.done() and await q.get() == []
    assert await asyncio.wait_for(q.get(), 1) == [trade()]
    with pytest.raises(ValueError):
        await task
    assert stream.reconnects == 1 and sock.send.await_count == 4 and not stream.online
    repair.assert_awaited_once()


def test_quality() -> None:
    q = Quality(conf())
    assert [q.normalize(trade(t), NOW).quality for t in (10, 10, 9, 0)] == [
        "valid",
        "duplicate",
        "out_of_order",
        "late",
    ]
    assert q.normalize(trade(-61), NOW, True).quality == "stale"
    assert q.normalize(trade(p=-2), NOW).kind == "quality"
    halt = {"T": "s", "sc": "H", "S": "AAA", "t": NOW.isoformat()}
    q.normalize(halt, NOW)
    assert q.normalize(trade(12), NOW).quality == "rejected"
    q.normalize(halt | {"sc": "T"}, NOW)
    assert q.normalize(trade(12), NOW).quality == "valid"


def test_calendar() -> None:
    assert session(date(2025, 12, 25)) is None and session(date(2025, 1, 4)) is None
    a = session(date(2025, 3, 7))
    b = session(date(2025, 3, 10))
    short = session(date(2025, 11, 28))
    assert (
        a
        and b
        and short
        and a[0].hour == 14
        and b[0].hour == 13
        and short[1].hour == 18
    )
    assert period(conf(), NOW)[1].date() == date(2025, 1, 3)


def test_windows() -> None:
    c = conf()
    w = Windows(c)
    q = Quality(c)
    for t, p in [(2, 9), (1, 10), (3, 12)]:
        e = q.normalize(trade(t, p), NOW)
        assert isinstance(e, TradeEvent) and not w.push(e)
    bars = w.finish(NOW + timedelta(seconds=60))
    assert len(bars) == 4
    b = next(x for x in bars if x.timeframe == 60)
    assert [b.open, b.low, b.high, b.close, b.volume] == [10, 9, 12, 12, 6]
    assert [b.timeframe for b in w.finish(NOW + timedelta(seconds=900))] == [300, 900]
    assert not w.finish(NOW + timedelta(hours=1))


def lake(tmp: Path, **kw: object) -> Lake:
    c = conf(root=tmp / "data", spool=tmp / "spool", **kw)
    return Lake(c, Local(c.root))


@pytest.mark.asyncio
async def test_spool(tmp_path: Path) -> None:
    l = lake(tmp_path, batch=1)
    sp = Spool(l)
    items = [(parse(trade(), "iex", NOW), False)]
    await sp.write(items)
    assert sp.status()[0] == 1
    original = l.store.put

    def interrupted(key: str, data: bytes) -> str | None:
        if key.endswith("json"):
            raise OSError
        return original(key, data)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(l.store, "put", interrupted)
        with pytest.raises(OSError):
            sp.flush()
    assert l.parts() == []
    restarted = Spool(l)
    restarted.close()
    await restarted.run()
    assert len(l.parts()) == 2 and sp.status() == (0, 0)
    l.publish(items)
    assert len(l.parts()) == 2
    with pytest.raises(FileExistsError):
        l.store.put(l.parts()[0]["key"], b"x")
    with pytest.raises(OSError):
        Spool(lake(tmp_path, limit=1)).append(items)


def test_s3() -> None:
    client = Mock()
    client.put_object.return_value = {"VersionId": "v"}
    store = S3(conf(), client)
    assert store.put("datalake/a", b"x") == "v"
    assert client.put_object.call_args.kwargs["IfNoneMatch"] == "*"
    client.put_object.side_effect = ClientError({"Error": {"Code": "412"}}, "PutObject")
    client.get_object.return_value = {"Body": Mock(read=lambda: b"x")}
    assert store.put("datalake/a", b"x") is None
    with pytest.raises(FileExistsError):
        store.put("datalake/a", b"y")
    with pytest.raises(ValueError):
        store.put("dvc-remote/a", b"x")


def test_query(tmp_path: Path) -> None:
    l = lake(tmp_path)
    e = parse(trade(), "iex", NOW)
    l.publish([(e, False), (e, False)])
    research = Research(l)
    parts = research.select(l.parts())
    assert list(research.events(parts)) == [(NOW, e)]
    assert list(research.scan(parts, quality=True)) == [
        {"quality": "valid", "records": 2}
    ]
    target = tmp_path / "export.parquet"
    list(research.scan(parts, export=target))
    assert target.stat().st_size > 0
    assert not research.select(parts, width=60)
    research.fetch(parts[0]).write_bytes(b"bad")
    with pytest.raises(ValueError):
        research.fetch(parts[0])


def test_snapshot_roundtrip(tmp_path: Path) -> None:
    l = lake(tmp_path)
    l.publish([(parse(trade(), "iex", NOW), False)])
    r = Research(l)
    parts = r.select(l.parts())
    path = r.snapshot(parts, tmp_path)
    assert r.snapshot(parts, tmp_path) == path
    assert list(r.events(r.restore(path))) == [(NOW, parse(trade(), "iex", NOW))]
    path.write_text(path.read_text().replace("AAA", "BBB"))
    with pytest.raises(ValueError):
        r.restore(path)


@pytest.mark.asyncio
async def test_replay(tmp_path: Path) -> None:
    l = lake(tmp_path)
    bar = parse(
        {
            "T": "b",
            "S": "AAA",
            "t": NOW.isoformat(),
            "o": 1,
            "h": 2,
            "l": 1,
            "c": 1,
            "v": 5,
        },
        "iex",
        NOW,
    )
    t = parse(trade(5), "iex", NOW)
    l.publish([(bar, False), (t, False)])
    r = Research(l)
    parts = r.select(l.parts())
    seen: list[datetime] = []
    replay = Replay(100000, seen.append)
    replay.pause()
    it = replay.play(r.events(parts))

    async def first() -> object:
        return await anext(it)

    task = asyncio.create_task(first())
    await asyncio.sleep(0.02)
    assert not task.done()
    replay.resume()
    assert await task == t
    assert await anext(it) == bar
    assert seen == [NOW + timedelta(seconds=5), NOW + timedelta(minutes=1)]
    assert [e async for e in Replay().play(r.events(parts))] == [t, bar]
    replay.stop()
    assert [e async for e in replay.play(iter([(seen[-1], bar)]))] == []


def test_health(capsys: pytest.CaptureFixture[str]) -> None:
    h = Health()
    h.update(received=5, invalid=1)
    h.log()
    assert b"market_received 5.0" in h.text()
    assert json.loads(capsys.readouterr().err)["metrics"]["market_invalid"] == 1


@pytest.mark.asyncio
async def test_pipeline(tmp_path: Path) -> None:
    day = NOW.date()
    l = lake(tmp_path, start=day, end=day)
    pipe = Pipeline(l)

    def response(req: httpx.Request) -> httpx.Response:
        assert req.url.params["timeframe"] == "1Min"
        return httpx.Response(
            200,
            json={
                "bars": {
                    "AAA": [
                        {
                            "t": NOW.isoformat(),
                            "o": 10,
                            "h": 12,
                            "l": 9,
                            "c": 10,
                            "v": 6,
                        }
                    ]
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        api = Historical(l.c, client)
        await pipe.run(api, "bars")
        again = Pipeline(l)
        await again.run(api, "bars")
    assert pipe.total == 1 and again.total == 0 and pipe.spool.status() == (0, 0)
    assert len(l.parts()) == 2
    assert pipe.spool.path.with_suffix(".prom").exists()


def test_cli(tmp_path: Path) -> None:
    runner = CliRunner()
    l = lake(tmp_path)
    l.publish([(parse(trade(), "iex", NOW), False)])
    f = tmp_path / "config.yaml"
    f.write_text(f"symbols: [AAA]\nroot: {l.c.root}\nspool: {l.c.spool}\n")

    def cmd(*args: str) -> str:
        result = runner.invoke(app, ["--config-file", str(f), *args])
        assert result.exit_code == 0, (args, result.output, type(result.exception))
        return result.stdout

    assert json.loads(cmd("config", "check"))["mode"] == "offline"
    assert "offline" in cmd("connectivity", "check")
    assert "false" in cmd("--dry-run", "market-data", "download")
    for name in ("query", "validate", "replay"):
        assert cmd("market-data", name)
    for name in ("flush", "recover", "status"):
        assert "pending" in cmd("storage", name)
    file = cmd("dataset", "snapshot", "--folder", str(tmp_path)).strip()
    assert "verified" in cmd("dataset", "verify", file)
    for name in ("stream", "download"):
        assert runner.invoke(app, ["market-data", name]).exit_code == 2


@pytest.mark.asyncio
async def test_stream_shutdown(tmp_path: Path) -> None:
    pipe = Pipeline(lake(tmp_path, flush=0.005))
    sock = MagicMock()
    ws = sock.__aenter__.return_value
    pipe.stream = Stream(pipe.c, lambda *a, **kw: sock)
    frames = iter(
        [
            [{"T": "success", "msg": "authenticated"}],
            [{"T": "subscription", **pipe.stream.subscriptions}],
            [trade()],
        ]
    )

    async def recv() -> str:
        frame = next(frames, None)
        if frame is None:
            await asyncio.sleep(0.05)
            pipe.stop.set()
            await asyncio.sleep(5)
        return json.dumps(frame)

    ws.recv = recv
    ws.send = AsyncMock()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(403))
    ) as client:
        await asyncio.wait_for(pipe.run(Historical(pipe.c, client), "stream"), 3)
    assert pipe.total == 1 and pipe.spool.status() == (0, 0)
    assert pipe.spool.lake.parts() and not pipe.stream.online


@pytest.mark.asyncio
async def test_retry_limit() -> None:
    for status, exc in [(403, ValueError), (503, ConnectionError)]:

        def handler(request: httpx.Request, code: int = status) -> httpx.Response:
            return httpx.Response(code)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            api = Historical(conf(retries=2), client)
            with pytest.raises(exc):
                await api.page("quotes", {})
            if status == 503:
                assert api.failures == 2


@pytest.mark.asyncio
async def test_outage(tmp_path: Path) -> None:
    client = Mock()
    client.put_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied"}}, "PutObject"
    )
    c = conf(spool=tmp_path, retries=2)
    store = S3(c, client)
    sp = Spool(Lake(c, store))
    await sp.write([(parse(trade(), "iex", NOW), False)])
    sp.close()
    with pytest.raises(ClientError):
        await sp.run()
    assert store.failures == 2 and sp.status()[0] == 1 and sp.error
    client.put_object.side_effect = None
    client.put_object.return_value = {}
    assert sp.flush() == 1


def test_cloud_cache(tmp_path: Path) -> None:
    c = conf(root=tmp_path)
    objects: dict[str, bytes] = {}
    client = Mock()

    def put(**kwargs: object) -> Row:
        assert kwargs["IfNoneMatch"] == "*"
        assert isinstance(kwargs["Body"], bytes)
        objects[str(kwargs["Key"])] = kwargs["Body"]
        return {"VersionId": "version-1"}

    def get(**kwargs: object) -> Row:
        key = str(kwargs["Key"])
        if key.endswith("parquet"):
            assert kwargs["VersionId"] == "version-1"
        return {"Body": Mock(read=lambda: objects[key])}

    client.put_object.side_effect = put
    client.get_object.side_effect = get
    l = Lake(c, S3(c, client))
    item = parse(trade(), "iex", NOW)
    key = l.publish([(item, False)])
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": key}]}
    ]
    r = Research(l)
    parts = r.select(l.parts())
    snap = r.snapshot(parts, tmp_path)
    before = client.get_object.call_count
    assert list(r.events(r.restore(snap))) == [(NOW, item)]
    assert client.get_object.call_count == before
    assert l.parts({key}) == []


def test_quality_and_origin(tmp_path: Path) -> None:
    l = lake(tmp_path, windows=[1])
    p = Pipeline(l)
    entries = p.process([trade(0), trade(7), trade(1)], NOW, False)
    l.publish(entries)
    parts = Research(l).select(l.parts(), width=1, origin="local")
    assert len(parts) == 1 and p.quality.counts["late"] == 1
    assert p.windows.excluded == 1
    b = {
        "T": "b",
        "S": "AAA",
        "t": NOW.isoformat(),
        "o": 1,
        "h": 1,
        "l": 1,
        "c": 1,
        "v": 0,
    }
    p.quality.normalize(b, NOW)
    p.quality.normalize(b | {"t": (NOW + timedelta(minutes=4)).isoformat()}, NOW)
    assert p.quality.counts["gap"] == 1
    assert session(NOW.date(), True) != session(NOW.date())


def test_local_dvc_tracking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import subprocess
    import sys

    import yaml

    l = lake(tmp_path)
    l.publish([(parse(trade(), "iex", NOW), False)])
    r = Research(l)
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith(("AWS_", "ALPACA_", "PLATFORM_", "UV_", "DVC_")):
            monkeypatch.delenv(key)
    for key, value in {
        "HOME": str(tmp_path),
        "UV_NO_PROJECT": "1",
        "UV_OFFLINE": "1",
        "DVC_NO_ANALYTICS": "1",
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    }.items():
        monkeypatch.setenv(key, value)
    subprocess.run(
        ["uv", "run", "dvc", "init", "--no-scm"], check=True, capture_output=True
    )
    path = r.snapshot(r.select(l.parts()), Path("snapshots"), True)
    pointer = yaml.safe_load(Path(str(path) + ".dvc").read_text())
    assert pointer["outs"][0]["path"] == path.name
    path.unlink()
    subprocess.run(["uv", "run", "dvc", "checkout"], check=True, capture_output=True)
    assert r.restore(path)


def test_network_switches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runner = CliRunner()
    monkeypatch.setenv("PLATFORM_SPOOL", str(tmp_path))
    assert runner.invoke(app, ["--s3", "connectivity", "check"]).exit_code == 2
    monkeypatch.setenv("PLATFORM_KEY", "not-a-key")
    monkeypatch.setenv("PLATFORM_SECRET", "not-a-password")
    response = Mock()
    fake = Mock(return_value=response)
    monkeypatch.setattr(httpx, "get", fake)
    probe = runner.invoke(app, ["--network", "connectivity", "check"])
    assert probe.exit_code == 0 and "not-a-password" not in probe.output
    response.raise_for_status.assert_called_once()
    client = Mock()
    client.head_bucket.return_value = {
        "ResponseMetadata": {"HTTPHeaders": {"x-amz-bucket-region": "us-east-1"}}
    }
    session_mock = Mock()
    session_mock.return_value.client.return_value = client
    monkeypatch.setattr("trading_platform.storage.lake.boto3.Session", session_mock)
    assert (
        runner.invoke(app, ["--network", "--s3", "connectivity", "check"]).exit_code
        == 0
    )
    client.head_bucket.assert_called_once()
    assert not client.put_object.called
    call = AsyncMock()
    monkeypatch.setattr(Pipeline, "run", call)
    assert (
        runner.invoke(
            app, ["--network", "market-data", "download", "--kind", "bars"]
        ).exit_code
        == 0
    )
    call.assert_awaited_once()


@pytest.mark.asyncio
async def test_gap_repair(tmp_path: Path) -> None:
    pipe = Pipeline(lake(tmp_path))
    socket = MagicMock()
    ws = socket.__aenter__.return_value
    ws.send = AsyncMock()
    pipe.stream = Stream(pipe.c, lambda *a, **kw: socket)
    subscription = [{"T": "subscription", **pipe.stream.subscriptions}]
    frames = iter([subscription, [], subscription])

    async def recv() -> str:
        frame = next(frames, None)
        if frame is None:
            pipe.stop.set()
            await asyncio.sleep(5)
        if frame == []:
            raise OSError
        return json.dumps(frame)

    ws.recv = recv
    channels = []

    def respond(req: httpx.Request) -> httpx.Response:
        name = req.url.path.split("/")[-1]
        channels.append(name)
        if name == "quotes":
            return httpx.Response(403)
        return httpx.Response(200, json={name: {}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        await asyncio.wait_for(pipe.run(Historical(pipe.c, client), "stream"), 3)
    assert channels == ["trades", "quotes", "bars"] and pipe.quality.counts["gap"] == 1
    assert len(pipe.stream.gaps) == 1
