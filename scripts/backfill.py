"""Controlled Phase 2 operations for the fixed IEX research watchlist."""

import argparse
import asyncio
import json
import subprocess
from datetime import UTC, datetime

from trading_platform.features.audit import REPORT, audit, progress
from trading_platform.features.history import (
    BASE,
    CONFIG,
    START,
    acquire,
    calendar,
    extend,
    inventory,
    settings,
    tags,
)
from trading_platform.features.offline import revision
from trading_platform.features.publish import publish, select_parts
from trading_platform.features.registry import load
from trading_platform.features.release import build_local
from trading_platform.market_data.events import Row, digest, encode
from trading_platform.storage.lake import S3, Lake, Local


def remote_parts(gold: bool) -> dict[str, Row]:
    """Read only digest-verified S3 commit markers for one publication family."""
    c = settings()
    if gold:
        c = c.model_copy(update={"manifest_prefix": "datalake/gold/feature_manifests"})
    return {p["key"]: p for p in Lake(c, S3(c)).parts()}


def snapshot() -> None:
    """Pin S3 keys, versions and digests in four local receipts without copying data."""
    c = settings()
    cfg = load(CONFIG)
    sessions = progress()
    dates = sorted({d["day"] for d in sessions})
    checks = json.loads((REPORT / "quality.json").read_text())
    if sum(r["rows"] for r in checks) != sum(r["features"] for r in sessions):
        raise ValueError("Outdated audit")
    market = remote_parts(False)
    gold = remote_parts(True)
    parts = select_parts("minutes") + select_parts("rollups") + select_parts("gold")
    counts = {}
    for p in parts:
        key = p["key"]
        entry = (gold if "/gold/" in key else market)[key]
        if entry["sha256"] != p["sha256"] or entry["rows"] != p["rows"]:
            raise ValueError("Remote commit mismatch")
        p["version"] = entry.get("version")
    receipts = BASE / "receipts" / dates[-1]
    for label, token in (
        ("ohlcv", "/bronze/"),
        ("silver", "/silver/"),
        ("technical", "/technical_indicators/"),
        ("ml", "/ml_features/"),
    ):
        selected = [p for p in parts if token in p["key"]]
        warm = sorted({tags(p)[0] for p in selected if tags(p)[0] < START})
        meta = {
            "dataset": label,
            "requested": [START, datetime.now(UTC).date()],
            "sessions": [dates[0], dates[-1]],
            "warmup": [
                min(tags(p)[0] for p in parts),
                max(tags(p)[0] for p in parts if tags(p)[0] < START),
            ],
            "includes_warmup": bool(warm),
            "symbols": c.symbols,
            "feed": "iex",
            "source": "alpaca",
            "bucket": c.bucket,
            "frames": [60] if label == "ohlcv" else cfg.frames,
            "adjustment": "raw",
            "schema": "1" if label in ("ohlcv", "silver") else cfg.schema_id,
            "version": cfg.version,
            "configuration": cfg.fingerprint,
            "revision": revision(),
            "rows": sum(p["rows"] for p in selected),
            "quality": checks,
            "objects": selected,
        }
        body = encode(meta).encode()
        key = f"{label}-{digest(body)}.json"
        Local(receipts).put(key, body)
        counts[label] = [
            key,
            len(selected),
            meta["rows"],
            sum((c.root / p["key"]).stat().st_size for p in selected),
        ]
    (REPORT / "snapshots.json").write_text(encode(counts))
    print(encode(counts))
    subprocess.run(["uv", "run", "dvc", "add", str(receipts)], check=True)


def main() -> None:
    """Resume missing daily sessions, build locally, audit or explicitly publish."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["plan", "download", "build", "validate", "publish", "snapshot"],
    )
    parser.add_argument("--network", action="store_true")
    parser.add_argument("--s3", action="store_true")
    parser.add_argument(
        "--sessions", type=int, help="Maximum missing sessions in this invocation"
    )
    args = parser.parse_args()
    if args.action in ("download", "publish", "snapshot") and not (
        args.network and args.s3
    ):
        parser.error("External operations require --network --s3")
    if args.action == "validate":
        audit()
    elif args.action == "build":
        build_local()
    elif args.action == "snapshot":
        snapshot()
    elif args.action == "publish":
        audit()
        for layer in ("minutes", "rollups", "gold"):
            publish(layer)
    else:
        c = settings()
        index = inventory(Lake(c, Local(c.root)))
        days = calendar(datetime.now(UTC))
        missing = [d for d in days if any((d, s) not in index for s in c.symbols)]
        print(
            encode(
                {
                    "latest": days[-1],
                    "missing_sessions": len(missing),
                    "latest_local": {
                        s: max((d for d, k in index if k == s), default=None)
                        for s in c.symbols
                    },
                }
            )
        )
        if args.action == "download":
            remote = remote_parts(False)
            if any(
                "/silver/bars_1m/origin=provider/" in k
                and "/feed=iex/" in k
                and tags(p) not in index
                for k, p in remote.items()
            ):
                raise ValueError("Restore missing committed Silver from S3 first")
            asyncio.run(acquire(missing[: args.sessions]))
            asyncio.run(extend())


if __name__ == "__main__":
    main()
