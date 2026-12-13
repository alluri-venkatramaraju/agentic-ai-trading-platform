"""Verified cache and read-only analysis of published data."""

import json
import os
import subprocess
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from trading_platform.market_data.events import (
    SCHEMA,
    Event,
    Row,
    adapter,
    digest,
    encode,
)

from .lake import S3, Lake, Local
from .manifest import Artifact, Manifest, sha256


class Research:
    """Prune manifest partitions before fetching or scanning any Parquet.

    Resolve publication markers or a pinned receipt into a filtered set of
    immutable files. Remote files are cached beneath the configured local
    root.
    """

    def __init__(self, lake: Lake) -> None:
        """Attach the verified cache to a lake.

        Parameters
        ----------
        lake : Lake
            Publication service defining both storage destination and settings.
        """
        self.lake = lake
        self.c = lake.c
        self.cache = Local(self.c.root / "cache")

    def select(
        self,
        parts: list[Row],
        layer: str = "silver",
        width: int | None = None,
        origin: str | None = None,
    ) -> list[Row]:
        """Choose matching feed, symbol, dates and optional bar provenance.

        Parameters
        ----------
        parts : list[Row]
            Partition descriptors selected from verified commit markers or a
            receipt.
        layer : str
            Lake tier to select, normally silver or bronze.
        width : int | None
            Optional bar interval in seconds. Supported widths are 1, 60, 300 and
            900.
        origin : str | None
            Optional bar source filter, provider or local.

        Returns
        -------
        list[Row]
            Descriptors matching all configured and supplied partition filters.
        """
        selected = []
        for part in parts:
            key = part["key"]
            tags = dict(x.split("=", 1) for x in key.split("/") if "=" in x)
            if (
                not key.startswith(f"{self.c.prefix}/{layer}/")
                or tags["feed"] != self.c.feed
                or tags["symbol"] not in self.c.symbols
            ):
                continue
            day = date.fromisoformat(tags["date"])
            if self.c.start and day < self.c.start or self.c.end and day > self.c.end:
                continue
            if (
                width
                and "/bars_" + {1: "1s", 60: "1m", 300: "5m", 900: "15m"}[width] + "/"
                not in key
            ):
                continue
            if origin and tags.get("origin") != origin:
                continue
            selected.append(part)
        return selected

    def fetch(self, obj: Row) -> Path:
        """Verify digest and full physical schema before analysis.

        Use local files directly or populate the cache from an optional
        version-pinned request. Recheck the digest and Arrow schema even on
        cache hits.

        Parameters
        ----------
        obj : Row
            Partition descriptor containing key, SHA-256 and optional version.

        Returns
        -------
        Path
            Verified local file ready for DuckDB.

        Raises
        ------
        ValueError
            The key, checksum or physical schema fails validation.
        """
        key = obj["key"]
        store = self.lake.store
        if (
            not key.startswith(self.c.prefix + "/")
            or ".." in key.split("/")
            or not key.endswith(".parquet")
        ):
            raise ValueError("Invalid dataset key")
        if isinstance(store, Local):
            path = store.path(key)
        else:
            path = self.cache.path(key)
            if not path.exists():
                data = store.get(key, obj.get("version"))
                if digest(data) != obj["sha256"]:
                    raise ValueError("Remote checksum mismatch")
                self.cache.put(key, data)
        if sha256(path) != obj["sha256"] or not pq.read_schema(path).equals(SCHEMA):
            raise ValueError("Corrupt partition")
        return path

    def scan(
        self, parts: list[Row], quality: bool = False, export: Path | None = None
    ) -> Iterator[Row]:
        """Stream event rows or summarize input quality in DuckDB.

        Query each compatible Hive layout separately and combine columns by
        name. The normal view keeps the earliest visible instance per
        identity. Quality mode counts all input rows.

        Parameters
        ----------
        parts : list[Row]
            Partition descriptors selected from verified commit markers or a
            receipt.
        quality : bool
            Count rows by quality instead of returning deduplicated events.
        export : Path | None
            New Parquet output path. Export mode yields no rows.

        Yields
        ------
        Row
            One event row or quality count. Export mode writes a file instead.

        Raises
        ------
        FileExistsError
            The export destination already exists.
        """
        if not parts:
            if export:
                raise ValueError("Empty selection")
            return
        files = [str(self.fetch(p)) for p in parts]
        with duckdb.connect() as db:
            db.execute("SET TimeZone='UTC'")
            views = []
            for index, has_origin in enumerate((True, False)):
                group = [f for f in files if ("/origin=" in f) == has_origin]
                if group:
                    name = f"partition_{index}"
                    db.read_parquet(group, hive_partitioning=True).create_view(name)
                    views.append(f"SELECT * FROM {name}")
            db.sql(" UNION ALL BY NAME ".join(views)).create_view("market")
            sql = (
                "SELECT quality, count(*) AS records FROM market GROUP BY quality ORDER BY quality"
                if quality
                else "SELECT * EXCLUDE(date) FROM market QUALIFY row_number() OVER(PARTITION BY event_id ORDER BY available,ingested,raw)=1 ORDER BY available,timestamp,symbol,event_id"
            )
            if export:
                if export.exists():
                    raise FileExistsError("Export exists")
                db.sql(sql).write_parquet(str(export), compression="zstd")
                return
            cursor = db.execute(sql)
            names = [col[0] for col in cursor.description]
            while rows := cursor.fetchmany(4096):
                for row in rows:
                    yield dict(zip(names, row, strict=True))

    def events(self, parts: list[Row]) -> Iterator[tuple[datetime, Event]]:
        """Decode the same normalized models used by live ingestion.

        Parameters
        ----------
        parts : list[Row]
            Partition descriptors selected from verified commit markers or a
            receipt.

        Yields
        ------
        tuple[datetime, Event]
            Availability time and the reconstructed discriminated event model.
        """
        for row in self.scan(parts):
            yield (
                row.pop("available"),
                adapter.validate_python(
                    {k: v for k, v in row.items() if v is not None}
                ),
            )

    def snapshot(self, parts: list[Row], folder: Path, track: bool = False) -> Path:
        """Write a pinned research receipt and optionally track locally with DVC.

        Verify every partition and derive a stable receipt name. Optional DVC
        tracking covers the JSON receipt only. Retain the referenced Parquet
        independently.

        Parameters
        ----------
        parts : list[Row]
            Partition descriptors selected from verified commit markers or a
            receipt.
        folder : Path
            Local directory for content-identified JSON receipts.
        track : bool
            Run a local DVC add on the receipt without uploading objects.

        Returns
        -------
        Path
            Path to the verified, content-identified JSON receipt.
        """
        if not parts:
            raise ValueError("Empty selection")
        cloud = isinstance(self.lake.store, S3)
        objects = []
        symbols = set()
        days = []
        for part in parts:
            self.fetch(part)
            key = part["key"]
            tags = dict(x.split("=", 1) for x in key.split("/") if "=" in x)
            symbols.add(tags["symbol"])
            days.append(date.fromisoformat(tags["date"]))
            objects.append(
                Artifact(
                    uri=(f"s3://{self.c.bucket}/" if cloud else "") + key,
                    sha256=part["sha256"],
                    version_id=part.get("version"),
                )
            )
        manifest = Manifest(
            dataset_id="market",
            source="alpaca",
            feed=self.c.feed,
            schema_version="1",
            start=min(days),
            end=max(days),
            symbols=tuple(sorted(symbols)),
            objects=tuple(objects),
            quality=(("checksum", "pass"), ("schema", "pass")),
            created_at=datetime.now(UTC),
        )
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (manifest.snapshot_id + ".json")
        if path.exists():
            self.restore(path)
        else:
            Local(folder).put(path.name, encode(manifest.record()).encode())
        if track:
            subprocess.run(
                ["uv", "run", "dvc", "add", str(path)],
                check=True,
                capture_output=True,
                env=os.environ | {"DVC_NO_ANALYTICS": "1"},
            )
        return path

    def restore(self, path: Path) -> list[Row]:
        """Verify a snapshot against its filename and all pinned object hashes.

        Use the filename stem as expected identity. For trusted recovery
        obtain that name from a verified revision. Check every referenced
        object before returning.

        Parameters
        ----------
        path : Path
            Path named with the expected snapshot ID and .json extension.

        Returns
        -------
        list[Row]
            Verified partition descriptors suitable for selection or replay.

        Raises
        ------
        ValueError
            The receipt, selected source, bucket or object integrity check fails.
        """
        manifest = Manifest.from_record(json.loads(path.read_text()), path.stem)
        if manifest.feed != self.c.feed or manifest.source != "alpaca":
            raise ValueError("Feed mismatch")
        parts = []
        paths = {}
        for obj in manifest.objects:
            key = obj.uri
            if isinstance(self.lake.store, S3):
                req = obj.s3_request()
                if req["Bucket"] != self.c.bucket:
                    raise ValueError("Bucket mismatch")
                key = req["Key"]
            part = {"key": key, "version": obj.version_id, "sha256": obj.sha256}
            paths[obj.uri] = self.fetch(part)
            parts.append(part)
        manifest.verify_release(paths)
        return parts
