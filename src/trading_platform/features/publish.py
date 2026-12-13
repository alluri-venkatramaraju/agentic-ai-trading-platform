"""Explicit, create-only historical publication with checksummed commit markers."""

from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from time import monotonic

from trading_platform.market_data.events import Row, digest, encode
from trading_platform.storage.lake import S3, Lake, Local

from .gold import Gold
from .history import BASE, CONFIG, PILOT, START, settings, tags
from .registry import load


def select_parts(layer: str) -> list[Row]:
    """Limit the release to the selected IEX provider sessions and their derived outputs."""
    c = settings()
    local = Lake(c, Local(c.root))
    if layer == "gold":
        cfg = load(CONFIG)
        return sorted(
            [
                p
                for p in Gold(local, cfg).lake.parts()
                if f"/feature_version={cfg.version}/" in p["key"]
                and "/feed=iex/" in p["key"]
                and tags(p)[0] >= START
            ],
            key=lambda p: p["key"],
        )
    all_parts = local.parts()
    selected = {
        tags(p)
        for p in all_parts
        if "/silver/bars_1m/origin=provider/" in p["key"]
        and "/feed=iex/" in p["key"]
        and tags(p)[1] in c.symbols
        and tags(p)[0].year in (2025, 2026)
    }
    paths = (
        ("/bronze/bars/", "/silver/bars_1m/origin=provider/")
        if layer in ("minutes", "pilot")
        else ("/silver/bars_5m/origin=local/", "/silver/bars_15m/origin=local/")
    )
    return sorted(
        [
            p
            for p in all_parts
            if any(x in p["key"] for x in paths)
            and "/feed=iex/" in p["key"]
            and tags(p) in selected
            and (layer != "pilot" or tags(p)[0] in PILOT)
        ],
        key=lambda p: p["key"],
    )


def publish(layer: str) -> None:
    """Copy approved parts, verify SHA-256 and acknowledge only complete groups.

    Parameters
    ----------
    layer : str
        Pilot or minutes for provider inputs, rollups for derived bars, gold for features.
    """
    if layer not in ("pilot", "minutes", "rollups", "gold"):
        raise ValueError("Unknown publication")
    c = settings()
    parts = select_parts(layer)
    if not parts:
        raise ValueError("Empty release")
    store = S3(c)
    if (
        store.client.head_bucket(Bucket=c.bucket)["ResponseMetadata"]["HTTPHeaders"][
            "x-amz-bucket-region"
        ]
        != c.region
    ):
        raise ValueError("Unexpected region")
    root = Local(c.root)
    marker = "datalake/gold/feature_manifests" if layer == "gold" else "manifests"
    remote = Lake(c.model_copy(update={"manifest_prefix": marker}), store)
    previous = {x["key"]: x for x in remote.parts()}
    for p in parts:
        if p["key"] in previous and p["sha256"] != previous[p["key"]]["sha256"]:
            raise ValueError("Immutable conflict")
    queue = [p for p in parts if p["key"] not in previous]
    print("Selected", len(parts), "remaining", len(queue), flush=True)

    def send(p: Row) -> Row:
        """Require a content-addressed local file and server-side checksum verification."""
        key = p["key"]
        data = root.get(key)
        sha = digest(data)
        if sha != p["sha256"] or not key.endswith(f"/{sha}/part-{sha}.parquet"):
            raise ValueError("Digest mismatch")
        version = store.put(key, data)
        if layer == "pilot" and digest(store.get(key, version)) != sha:
            raise ValueError("Readback mismatch")
        return p | {"version": version}

    start = monotonic()
    with ThreadPoolExecutor(max_workers=16) as pool:
        for group in batched(queue, 500):
            entries = list(pool.map(send, group))
            body = encode(entries).encode()
            key = f"{marker}/commits/{digest(body)}.json"
            store.put(key, body)
            if store.get(key) != body:
                raise ValueError("Commit mismatch")
            print(
                store.uploads,
                store.upload_bytes,
                round(monotonic() - start, 2),
                key,
                flush=True,
            )
    Local(BASE / "publication").put(
        f"{layer}-{digest(encode(parts).encode())}.json",
        encode(
            {
                "objects": len(parts),
                "bytes": sum(root.path(p["key"]).stat().st_size for p in parts),
            }
        ).encode(),
    )
