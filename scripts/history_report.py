"""Build offline Plotly assets in day-sized chunks from verified local partitions."""

import json
from importlib import import_module
from pathlib import Path

import duckdb

from trading_platform.features.audit import REPORT
from trading_platform.features.history import CONFIG, settings
from trading_platform.features.registry import load


def build() -> None:
    """Export only chart fields. Load each symbol and interval independently."""
    c = settings()
    folder = REPORT / "charts"
    folder.mkdir(exist_ok=True, parents=True)
    (REPORT / "plotly.js").write_text(import_module("plotly.offline").get_plotlyjs())
    names = [
        "ema_9",
        "ema_21",
        "ema_50",
        "ema_200",
        "sma_20",
        "sma_50",
        "sma_200",
        "provider_session_vwap",
        "bar_vwap_approx",
        "bb_upper",
        "bb_lower",
        "or_5_high",
        "or_5_low",
        "or_15_high",
        "or_15_low",
        "or_30_high",
        "or_30_low",
        "rsi",
        "macd",
        "macd_signal",
        "macd_hist",
        "atr",
        "adx",
        "rvol",
    ]
    fields = ",".join(f"""round(f."values"['{name}'],6)""" for name in names)
    version = load(CONFIG).version
    with duckdb.connect() as db:
        db.execute(
            "SET threads=3;SET memory_limit='950MB';SET TimeZone='UTC';SET enable_progress_bar=false"
        )
        for s in c.symbols:
            for w in [60, 300, 900]:
                base = c.root / "datalake"
                gold = str(
                    base
                    / f"gold/technical_indicators/feature_version={version}/source=alpaca/feed=iex/timeframe={w}/symbol={s}/**/*.parquet"
                )
                silver = str(
                    base
                    / f"silver/bars_{w // 60}m/origin={'provider' if w == 60 else 'local'}/source=alpaca/feed=iex/symbol={s}/**/*.parquet"
                )
                db.read_parquet(gold).create_view("f", replace=True)
                db.read_parquet(silver).create_view("b", replace=True)
                rows = db.sql(
                    f"""select f.timestamp::date,strftime(f.timestamp,'%Y-%m-%d %H:%M'),b.open::double,b.high::double,b.low::double,b.close::double,b.volume::double,{fields},f.quality from f join b on f.timestamp=b.timestamp order by f.timestamp"""
                ).fetchall()
                by_day: dict[str, list[tuple[object, ...]]] = {}
                for day, *values in rows:
                    by_day.setdefault(str(day), []).append(tuple(values))
                for day, records in by_day.items():
                    (folder / f"{s}-{w}-{day}.js").write_text(
                        "deliver("
                        + json.dumps(records, allow_nan=False, separators=(",", ":"))
                        + ")"
                    )
            print(s, flush=True)
    template = Path("scripts/history.html").read_text()
    (REPORT / "index.html").write_text(
        template.replace("__FIELDS__", json.dumps(names)).replace(
            "__DAYS__", (REPORT / "sessions.json").read_text()
        )
    )


if __name__ == "__main__":
    build()
