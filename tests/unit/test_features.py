"""CPU reference vectors and point-in-time regression tests."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
import talib as ta
from typer.testing import CliRunner

from trading_platform.cli import app
from trading_platform.core.settings import Settings
from trading_platform.features.batch import Batch
from trading_platform.features.benchmark import fixture
from trading_platform.features.engine import Engine, Feature
from trading_platform.features.formulas import build
from trading_platform.features.gold import Gold
from trading_platform.features.offline import stage
from trading_platform.features.registry import Indicator, Registry, Values, load
from trading_platform.features.session import Intraday, Tape
from trading_platform.features.validation import validate
from trading_platform.market_data.events import BarEvent, QuoteEvent, TradeEvent, parse
from trading_platform.storage.lake import S3, Lake, Local
from trading_platform.storage.research import Research


def test_native() -> None:
    np.testing.assert_allclose(ta.SMA(np.arange(4.0), 2)[1:], [0.5, 1.5, 2.5])


def test_registry() -> None:
    c = load()
    assert c.fingerprint == load().fingerprint
    r = Registry(c)
    item = Indicator("custom", 2, ("close",), lambda a: 1.0)
    r.add(item)
    with pytest.raises(ValueError):
        r.add(item)


START = datetime(2025, 1, 6, 14, 30, tzinfo=UTC)


def bar(i: int, width: int = 60) -> BarEvent:
    t = START + timedelta(seconds=i * width)
    return BarEvent.model_validate(
        {
            "timestamp": t,
            "ingested": t + timedelta(seconds=width),
            "event_id": f"{width}-{i}",
            "symbol": "AAPL",
            "feed": "iex",
            "raw": "",
            "timeframe": width,
            "open": 100 + i,
            "high": 101 + i,
            "low": 99 + i,
            "close": 100 + i,
            "volume": i + 1,
        }
    )


def test_trend() -> None:
    r = build(load())
    rows = [bar(i) for i in range(201)]
    assert list(r.batch(rows[:8]))[-1]["ema_9"] is None
    v = r.calculate(rows)
    assert v["ema_9"] == 296 and v["sma_200"] == 200.5 and v["rsi"] == 100
    x = np.arange(100.0, 301.0)
    assert v["macd"] == ta.MACD(x)[0][-1]
    assert v["adx"] == ta.ADX(x + 1, x - 1, x)[-1]
    assert v["return_5"] == pytest.approx(300 / 295 - 1)


def test_volume() -> None:
    r = build(load())
    rows = [bar(i) for i in range(21)]
    v = r.calculate(rows)
    assert v["rvol"] == 2 and v["atr"] == 2 and v["obv"] == 231
    assert v["bb_upper"] == ta.BBANDS(np.arange(100.0, 121.0), 20)[0][-1]
    assert v["upper_wick"] == v["lower_wick"] == 1
    flat = [bar(0).model_copy(update={"volume": 0})] * 21
    assert r.calculate(flat)["percent_b"] is None and r.calculate(flat)["rvol"] is None


def test_session() -> None:
    tape = Tape()
    trade = parse({"T": "t", "S": "AAPL", "p": 105, "s": 2, "t": START}, "iex", START)
    quote = parse(
        {"T": "q", "S": "AAPL", "bp": 99, "ap": 101, "bs": 6, "as": 2, "t": START},
        "iex",
        START,
    )
    assert isinstance(trade, TradeEvent) and isinstance(quote, QuoteEvent)
    assert tape.update(trade) and tape.update(quote)
    assert tape.read(START, 1)["imbalance"] == 0.5
    v = tape.read(START + timedelta(seconds=2), 1)
    assert v["spread"] is None and v["trade_vwap"] == 105
    state = Intraday(load().model_copy(update={"history_days": 1}))
    for i in range(5):
        state.push(bar(i), START, START + timedelta(minutes=5), v)
        assert v["or_5_high"] == (105 if i == 4 else None)
    assert v["bar_vwap_approx"] != 105
    nxt = START + timedelta(days=1)
    w: Values = Tape().read(nxt, 10)
    state.push(
        bar(0).model_copy(update={"timestamp": nxt}), nxt, nxt + timedelta(hours=6), w
    )
    assert w["tod_rvol"] == 1 and w["prev_close"] == 104 and w["trade_vwap"] is None


def test_engine() -> None:
    engine = Engine(load(), "fixture", ("AAPL",))
    b = bar(0)
    assert engine.push(START, b) is None
    engine.reset()
    assert engine.push(b.ingested, b)
    assert engine.push(b.ingested, b) is None
    fix = b.model_copy(update={"revision": 1, "event_id": "fix", "volume": 2})
    row = engine.push(b.ingested, fix)
    assert row and row.revision == 1 and row.values["dollar_volume"] == 200
    assert engine.push(b.ingested, fix.model_copy(update={"event_id": "bad"})) is None
    engine.close()
    with pytest.raises(RuntimeError):
        engine.push(b.ingested, b)


def local(tmp_path: Path) -> Lake:
    c = Settings(root=tmp_path, spool=tmp_path / "spool", symbols=("AAPL",))
    return Lake(c, Local(tmp_path))


def test_batch(tmp_path: Path) -> None:
    lake = local(tmp_path)
    with pytest.raises(ValueError):
        Batch(lake, load())
    lake.publish([(bar(i), False) for i in reversed(range(20))])
    reader = Research(lake)
    manifest = reader.snapshot(reader.select(lake.parts()), tmp_path / "receipts")
    batch = Batch(lake, load(), manifest)
    rows = list(batch.run())
    assert list(batch.run(rows[5].available)) == rows[6:]
    engine = Engine(load(), manifest.stem, ("AAPL",))
    assert rows == [engine.push(bar(i).ingested, bar(i)) for i in range(20)]


def test_alignment() -> None:
    engine = Engine(
        load().model_copy(update={"warmup": 1, "required": ("range",)}),
        "fixture",
        ("AAPL",),
    )
    before = engine.push(bar(3).ingested, bar(3))
    assert before and before.aligned == {300: None, 900: None}
    five = bar(0, 300)
    assert engine.push(five.ingested, five)
    after = engine.push(bar(4).ingested, bar(4))
    assert after and after.aligned[300] and after.aligned[300]["range"] == 2
    assert before.aligned[300] is None and after.aligned[900] is None
    stale = engine.push(bar(9).ingested, bar(9))
    assert stale and stale.aligned[300] is None
    assert engine.push(five.ingested, bar(1, 300)) is None


def test_contract() -> None:
    c = load()
    engine = Engine(c, "fixture", ("AAPL",))
    row = engine.push(bar(0).ingested, bar(0))
    assert row and validate([row], c) == 1
    with pytest.raises(ValueError):
        row.consume("range")
    with pytest.raises(ValueError):
        validate([row, row], c)
    with pytest.raises(ValueError):
        validate([row], c.model_copy(update={"version": "v2"}))
    changes: list[dict[str, object]] = [
        {"available": START},
        {"values": {"rsi": 101.0}},
        {"values": {"x": np.inf}},
        {"unknown": 1},
    ]
    for change in changes:
        with pytest.raises(ValueError):
            Feature.model_validate(row.model_dump() | change)


def test_gold(tmp_path: Path) -> None:
    lake = local(tmp_path)
    c = load().model_copy(update={"warmup": 1, "required": ("range",)})
    gold = Gold(lake, c)
    row = Engine(c, "test", ("AAPL",)).push(bar(0).ingested, bar(0))
    assert row and row.consume("range") == 2
    assert gold.save([row]) == 1 and list(gold.read()) == [row]
    assert not lake.parts()
    client = Mock()
    client.put_object.side_effect = OSError()
    remote = Gold(Lake(lake.c, S3(lake.c, client)), c)
    with pytest.raises(OSError):
        remote.save([row])
    assert remote.status()[0] == 1
    client.put_object.side_effect = None
    client.put_object.return_value = {}
    assert remote.save([]) == 1
    calls = client.put_object.call_args_list
    assert all(a.kwargs["IfNoneMatch"] == "*" for a in calls)
    assert (
        calls[-1].kwargs["Key"].startswith("datalake/gold/feature_manifests/commits/")
    )


def test_offline_pipeline(tmp_path: Path) -> None:
    def run() -> bytes:
        for step in ("input", "generate", "validate", "manifest"):
            stage(step, tmp_path)
        return (tmp_path / "manifest.json").read_bytes()

    assert run() == run()
    (tmp_path / "rows.jsonl").write_text("changed")
    with pytest.raises(ValueError):
        stage("manifest", tmp_path)


def test_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_ROOT", str(tmp_path))
    monkeypatch.setenv("PLATFORM_SPOOL", str(tmp_path / "spool"))
    lake = local(tmp_path)
    lake.publish([(bar(i), False) for i in range(3)])

    def run(*args: str, stdin: str = "") -> str:
        result = CliRunner().invoke(app, ["--symbols", "AAPL", *args], input=stdin)
        assert result.exit_code == 0, str(type(result.exception))
        return result.stdout

    assert "ema_9" in run("indicators", "list")
    assert json.loads(run("indicators", "describe", "ema_9"))["bars"] == 9
    dataset = json.loads(run("features", "generate"))["dataset"]
    assert json.loads(run("features", "validate", dataset))["validated"] == 3
    assert len(run("features", "query", dataset, "--include-unready").splitlines()) == 3
    assert Path(
        run("features", "snapshot", dataset, "--folder", str(tmp_path / "pins")).strip()
    ).exists()
    assert (
        json.loads(
            run("features", "stream", "test", stdin=bar(0).model_dump_json() + "\n")
        )["warm"]
        is False
    )
    assert (
        json.loads(run("features", "--timeframe", "60", "benchmark", "--bars", "4"))[
            "differences"
        ]
        == 0
    )


def test_boundaries() -> None:
    c = load().model_copy(update={"buffer": 201})
    engine = Engine(c, "test", ("AAPL",))
    for b in fixture(("AAPL",), 60, 420):
        row = engine.push(b.ingested, b)
    assert len(engine.windows["AAPL", 60].bars) == 201
    assert row and row.warm and row.values["prev_close"] and row.values["or_30_high"]
    assert len(engine.seen) <= c.buffer * len(c.frames)
    assert b"feature_missing" in engine.metrics.text()
    strict = Engine(c.model_copy(update={"late": "raise"}), "test", ("AAPL",))
    with pytest.raises(ValueError):
        strict.push(START, bar(0))
    b = bar(0)
    assert strict.push(b.ingested, b)
    invalid = (
        strict.windows["AAPL", 60]
        .bars[0]
        .model_copy(
            update={"timestamp": START + timedelta(seconds=1), "event_id": "offgrid"}
        )
    )
    with pytest.raises(ValueError):
        strict.push(b.ingested + timedelta(seconds=2), invalid)


def test_ticks() -> None:
    engine = Engine(load(), "ticks", ("AAPL",))
    for i in (1, 2):
        t = START + timedelta(seconds=i)
        trade = parse({"T": "t", "S": "AAPL", "p": 100 + i, "s": i, "t": t}, "iex", t)
        assert engine.push(t, trade) is None
    assert engine.push(t, trade) is None
    first = engine.push(bar(0).ingested, bar(0))
    assert first and first.values["trade_vwap"] == pytest.approx(305 / 3)
    nxt = bar(0).model_copy(
        update={"timestamp": START + timedelta(days=1), "event_id": "next"}
    )
    second = engine.push(nxt.timestamp + timedelta(minutes=1), nxt)
    assert second and second.values["trade_vwap"] is None
    assert engine.push(nxt.timestamp + timedelta(minutes=2), bar(2)) is None


def test_feed_and_origin(tmp_path: Path) -> None:
    c = load()
    b = bar(0)
    lake = local(tmp_path)
    lake.publish(
        [
            (b, False),
            (b.model_copy(update={"event_id": "other", "origin": "local"}), False),
        ]
    )
    with pytest.raises(ValueError):
        Batch(lake, c)
    assert len(list(Batch(lake, c.model_copy(update={"origin": "local"})).run())) == 1
    engine = Engine(
        c.model_copy(
            update={"require_aligned": True, "required": ("range",), "warmup": 1}
        ),
        "fixture",
        ("AAPL",),
    )
    row = engine.push(b.ingested, b)
    assert row and row.quality == "missing"
    assert validate([row], engine.c) == 1
    with pytest.raises(ValueError):
        engine.push(b.ingested, b, b.timestamp)


def test_release_guards() -> None:
    c = load()
    row = Engine(c, "fixture", ("AAPL",)).push(bar(0).ingested, bar(0))
    assert row
    for bad in (
        row.values | {"mid": 1.0, "quote_age": 16.0},
        row.values | {"unknown": 1.0},
    ):
        with pytest.raises(ValueError):
            validate([row.model_copy(update={"values": bad})], c)
    with pytest.raises(ValueError):
        build(c.model_copy(update={"disabled": ("ema_9",)}))
    with pytest.raises(ValueError):
        validate([], c)


def test_parity_across_eviction() -> None:
    c = load().model_copy(update={"buffer": 201})
    events = list(fixture(("AAPL",), 60, 210))
    engine = Engine(c, "fixture", ("AAPL",))
    for b, expected in zip(events, build(c).batch(events), strict=True):
        result = engine.push(b.ingested, b)
        assert result and all(result.values[k] == v for k, v in expected.items())


def test_nonmonotonic_reference() -> None:
    c = load()
    bars = list(fixture(("AAPL",), 60, 220))
    v = build(c).calculate(bars)
    close = np.array([float(b.close) for b in bars])
    high, low = close + 0.75, close - 1.25
    for key, ref in {
        "ema_200": ta.EMA(close, 200),
        "rsi": ta.RSI(close, 14),
        "atr": ta.ATR(high, low, close, 14),
        "macd_hist": ta.MACD(close)[2],
        "adx": ta.ADX(high, low, close, 14),
        "stoch_rsi_d": ta.STOCHRSI(close)[1],
        "obv": ta.OBV(close, np.arange(100.0, 320.0)),
    }.items():
        assert v[key] == pytest.approx(ref[-1], abs=1e-10, rel=1e-9)
    assert v["realized_vol"] == pytest.approx(
        np.sqrt(np.sum(np.diff(np.log(close[-21:])) ** 2))
    )


def test_time_alignment_ready_policy() -> None:
    c = load().model_copy(
        update={"warmup": 1, "required": ("range",), "frames": (60, 300, 900)}
    )
    engine = Engine(c, "aligned", ("AAPL",))
    t = START + timedelta(minutes=15)
    assert engine.push(t, bar(0, 900))
    assert engine.push(t, bar(2, 300))
    now = engine.push(t, bar(14))
    assert now and now.consume("range", 900) == 2 and now.consume("range", 300) == 2
    future = bar(1, 900)
    assert engine.push(t, future) is None
    assert engine.push(future.ingested, future)
    assert now.aligned[900] and now.aligned[900]["session_open"] == 100


def test_history_rollup_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from trading_platform.features import audit, history, publish, release
    from trading_platform.features.offline import synthetic
    from trading_platform.features.registry import load
    from trading_platform.market_data.events import encode
    from trading_platform.market_data.quality import session

    c = Settings(root=tmp_path / "market", spool=tmp_path / "queue", symbols=("AAPL",))
    lake = Lake(c, Local(c.root))
    cfg = load(history.CONFIG).model_copy(update={"warmup": 1, "required": ("range",)})
    day = history.PILOT[0]
    bounds = session(day)
    assert bounds
    start = bounds[0]
    rows = [
        synthetic("AAPL", start, i, 60).model_copy(
            update={"raw": encode({"n": 1, "vw": 100 + i})}
        )
        for i in range(30)
    ]
    assert len(history.aggregate(rows[:2] + rows[3:], 900)) == 1
    combined = history.aggregate(rows[:5], 300)[0]
    assert combined.open == rows[0].open and combined.close == rows[4].close
    assert combined.volume == sum(b.volume for b in rows[:5])
    assert json.loads(combined.raw)["n"] == 5
    assert float(json.loads(combined.raw)["vw"]) == pytest.approx(
        sum((100 + i) ** 2 for i in range(5)) / 510
    )
    assert history.aggregate([], 300) == []
    assert history.calendar(start)[-1] < day
    lake.publish([(b, False) for b in rows])
    for module in (history, release, audit, publish):
        monkeypatch.setattr(module, "settings", lambda: c)
        monkeypatch.setattr(module, "BASE", tmp_path)
        monkeypatch.setattr(module, "load", lambda _: cfg)
    monkeypatch.setattr(audit, "calendar", lambda _: [day])
    monkeypatch.setattr(audit, "REPORT", tmp_path)
    monkeypatch.setattr(audit, "SAMPLE", ())
    parts = history.inventory(lake)[day, "AAPL"]
    task = ("AAPL", [(day, parts)], "fixture")
    assert release.materialize(task)["features"] == 38
    assert release.materialize(task)["skipped"] == 1
    assert len(publish.select_parts("minutes")) == 2
    assert len(publish.select_parts("rollups")) == 2
    assert len(publish.select_parts("gold")) == 9
    # Thirty minutes cannot supply the release's required EMA 200.
    with pytest.raises(ValueError, match="Output quality mismatch"):
        audit.audit()
    store = Mock()
    store.client.head_bucket.return_value = {
        "ResponseMetadata": {"HTTPHeaders": {"x-amz-bucket-region": "us-east-1"}}
    }
    store.keys.return_value = []
    remote = Local(tmp_path / "remote")
    store.put.side_effect = remote.put
    store.get.side_effect = remote.get
    store.uploads = store.upload_bytes = 0
    monkeypatch.setattr(publish, "S3", lambda _: store)
    publish.publish("pilot")
    assert len(remote.keys("manifests/commits")) == 1
    store.client.head_bucket.return_value["ResponseMetadata"]["HTTPHeaders"][
        "x-amz-bucket-region"
    ] = "other"
    with pytest.raises(ValueError):
        publish.publish("gold")


@pytest.mark.asyncio
async def test_missing_only_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from trading_platform.features import history

    c = Settings(root=tmp_path / "lake", spool=tmp_path / "spool", symbols=("AAPL",))
    monkeypatch.setattr(history, "settings", lambda: c)
    monkeypatch.setattr(history, "BASE", tmp_path)
    page = AsyncMock(
        return_value={
            "bars": {
                "AAPL": [
                    {
                        "t": "2026-01-02T14:30:00Z",
                        "o": 100,
                        "l": 99,
                        "h": 102,
                        "c": 101,
                        "v": 100,
                    }
                ]
            }
        }
    )
    monkeypatch.setattr("trading_platform.market_data.alpaca.Historical.page", page)
    await history.acquire([history.PILOT[0]])
    await history.acquire([history.PILOT[0]])
    assert page.await_count == 1
    assert page.await_args is not None
    assert page.await_args.args[1]["adjustment"] == "raw"
    with pytest.raises(ValueError):
        await history.acquire([datetime(2026, 1, 3).date()])
