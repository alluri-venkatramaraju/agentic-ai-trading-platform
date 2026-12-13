"""Create-only stores, durable buffering and manifest-last publication."""

import asyncio
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.exceptions import ClientError

from trading_platform.core.settings import Settings
from trading_platform.market_data.events import (
    SCHEMA,
    BarEvent,
    Event,
    Row,
    adapter,
    digest,
    encode,
)
from trading_platform.market_data.quality import NY


class Store(Protocol):
    """Define the shared create-only object storage contract.

    Backends must preserve identical retries and reject conflicting bytes.
    Publication depends on creating the JSON marker only after all referenced
    objects exist.
    """

    def put(self, key: str, data: bytes) -> str | None:
        """Return a non-null object version when provided.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        data : bytes
            Complete serialized bytes for one immutable object.

        Returns
        -------
        str | None
            Storage version identifier when available, otherwise None.
        """
        ...

    def get(self, key: str, version: str | None = None) -> bytes:
        """Read a specific object.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        version : str | None
            Optional S3 version identifier. Local stores ignore it.

        Returns
        -------
        bytes
            Original bytes of the requested object.
        """
        ...

    def keys(self, prefix: str) -> list[str]:
        """List publication markers.

        Parameters
        ----------
        prefix : str
            Directory or object prefix containing commit markers.

        Returns
        -------
        list[str]
            Sorted JSON marker keys under the specified prefix.
        """
        ...


class Local:
    """Use same-filesystem hard links for exclusive publication.

    Keys resolve beneath one filesystem root. Writes use temporary siblings so
    publication can use a hard link without crossing devices.
    """

    def __init__(self, root: Path) -> None:
        """Set the allowed root.

        Parameters
        ----------
        root : Path
            Base directory for all local keys, resolved to an absolute path.
        """
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        """Reject traversal and resolved symlink escapes.

        Parameters
        ----------
        key : str
            Object name relative to the store root.

        Returns
        -------
        Path
            Absolute location within the storage root.

        Raises
        ------
        ValueError
            A key resolves outside the configured root.
        """
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        return p

    def put(self, key: str, data: bytes) -> None:
        """Fail on conflicts with different bytes.

        Flush and sync a temporary sibling before linking it to the
        destination. An identical existing file counts as a successful retry.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        data : bytes
            Complete serialized bytes for one immutable object.

        Raises
        ------
        FileExistsError
            An existing destination contains different bytes.
        """
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            try:
                os.link(f.name, path)
            except FileExistsError:
                if path.read_bytes() != data:
                    raise

    def get(self, key: str, version: str | None = None) -> bytes:
        """Read immutable local bytes.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        version : str | None
            Optional S3 version identifier. Local stores ignore it.

        Returns
        -------
        bytes
            Original bytes of the requested object.
        """
        return self.path(key).read_bytes()

    def keys(self, prefix: str) -> list[str]:
        """Enumerate published JSON only.

        Parameters
        ----------
        prefix : str
            Directory or object prefix containing commit markers.

        Returns
        -------
        list[str]
            Sorted JSON marker keys under the specified prefix.
        """
        return sorted(
            str(p.relative_to(self.root)) for p in self.path(prefix).rglob("*.json")
        )


class S3:
    """Use the provider chain with no ACL or bucket mutation operations.

    Use a provider-chain session or an injected client. Limit writes to
    configured data and manifest prefixes. Track successful uploads and their
    total bytes separately from retries.
    """

    def __init__(self, c: Settings, client: Any = None) -> None:
        """Inject an offline stub or construct a scoped session.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        client : Any
            Optional boto3-compatible client. Tests supply a fake.
        """
        self.bucket = c.bucket
        self.client = client or boto3.Session(
            profile_name=c.profile, region_name=c.region
        ).client("s3")
        self.scopes = (c.prefix + "/", c.manifest_prefix + "/")
        self.failures = 0
        self.uploads = 0
        self.upload_bytes = 0
        self.seconds = 0.0

    def put(self, key: str, data: bytes) -> str | None:
        """Create only, verify conflicts against existing bytes.

        Send a SHA-256 checksum and a create-only precondition. On a
        precondition failure, compare existing bytes before acknowledging an
        earlier write.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        data : bytes
            Complete serialized bytes for one immutable object.

        Returns
        -------
        str | None
            Storage version identifier when available, otherwise None.

        Raises
        ------
        FileExistsError
            A pre-existing object differs from the proposed upload.
        """
        if not key.startswith(self.scopes) or ".." in key.split("/"):
            raise ValueError("Unauthorized prefix")
        start = time.monotonic()
        try:
            res = self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                IfNoneMatch="*",
                ChecksumSHA256=base64.b64encode(hashlib.sha256(data).digest()).decode(),
            )
            self.uploads += 1
            self.upload_bytes += len(data)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in ("PreconditionFailed", "412"):
                self.failures += 1
                raise
            res = self.client.get_object(Bucket=self.bucket, Key=key)
            if res["Body"].read() != data:
                raise FileExistsError("Immutable object conflict") from None
        finally:
            self.seconds += time.monotonic() - start
        v = res.get("VersionId")
        return str(v) if v and v != "null" else None

    def get(self, key: str, version: str | None = None) -> bytes:
        """Download one pinned object.

        Use VersionId when available. The research reader checks the
        downloaded digest before caching the bytes.

        Parameters
        ----------
        key : str
            Object name relative to the store root.
        version : str | None
            Optional S3 version identifier. Local stores ignore it.

        Returns
        -------
        bytes
            Original bytes of the requested object.
        """
        params = {"Bucket": self.bucket, "Key": key}
        if version:
            params["VersionId"] = version
        return bytes(self.client.get_object(**params)["Body"].read())

    def keys(self, prefix: str) -> list[str]:
        """Paginate marker listings under one prefix.

        Parameters
        ----------
        prefix : str
            Directory or object prefix containing commit markers.

        Returns
        -------
        list[str]
            Sorted JSON marker keys under the specified prefix.
        """
        pages = self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=prefix + "/"
        )
        return sorted(
            obj["Key"]
            for page in pages
            for obj in page.get("Contents", [])
            if obj["Key"].endswith(".json")
        )


def available(e: Event, live: bool) -> datetime:
    """Hide bars until close and late revisions until actual observation.

    Use event time for ordinary historical ticks and interval close for
    historical bars. Live events and revisions also wait until receipt.

    Parameters
    ----------
    e : Event
        Normalized event or finalized bar.
    live : bool
        Use observation time for visibility and live freshness checks.

    Returns
    -------
    datetime
        Earliest modeled time at which a reader may observe this row.
    """
    close = e.timestamp + timedelta(
        seconds=e.timeframe if isinstance(e, BarEvent) else 0
    )
    return (
        max(e.ingested, close)
        if live or isinstance(e, BarEvent) and e.revision
        else close
    )


def partition(e: Event, silver: bool) -> str:
    """Route by provenance, session date and stable schema.

    Use exchange-local date and Hive dimensions for source, feed and symbol.
    Validated bars include interval and provenance.

    Parameters
    ----------
    e : Event
        Normalized event or finalized bar.
    silver : bool
        Select validated output paths instead of original input paths.

    Returns
    -------
    str
        Relative tier and Hive partition path before the content hash.
    """
    kind = {
        "trade": "trades",
        "quote": "quotes",
        "bar": "bars",
        "status": "statuses",
        "quality": "rejected",
    }[e.kind]
    if silver:
        if isinstance(e, BarEvent):
            kind = (
                "bars_"
                + {1: "1s", 60: "1m", 300: "5m", 900: "15m"}[e.timeframe]
                + "/origin="
                + e.origin
            )
        else:
            kind = "validated_" + kind
    return f"{'silver' if silver else 'bronze'}/{kind}/source={e.source}/feed={e.feed}/symbol={e.symbol}/date={e.timestamp.astimezone(NY).date()}"


class Lake:
    """Commit groups of immutable Parquet partitions by one marker.

    Partition events, serialize the shared Arrow schema and publish a
    digest-named marker. Readers discover batches through these markers.
    """

    def __init__(self, c: Settings, store: Store) -> None:
        """Bind a single destination.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        store : Store
            Local or S3 implementation of the immutable object interface.
        """
        self.c = c
        self.store = store

    def publish(self, items: list[tuple[Event, bool]]) -> str:
        """Publish originals to bronze and eligible normalized rows to silver.

        Retain original inputs in bronze and eligible events in silver.
        Locally aggregated bars bypass bronze. A failed write may leave
        unreferenced parts, which readers ignore.

        Parameters
        ----------
        items : list[tuple[Event, bool]]
            Ordered pairs of events and flags indicating live observation.

        Returns
        -------
        str
            Relative key of the newly committed or identical existing marker.
        """
        groups: dict[str, list[Row]] = defaultdict(list)
        for e, live in items:
            row = e.model_dump() | {"available": available(e, live)}
            if not isinstance(e, BarEvent) or e.origin != "local":
                groups[partition(e, False)].append(row)
            if (
                e.quality in ("valid", "out_of_order")
                or isinstance(e, BarEvent)
                and e.revision
                and e.quality == "late"
            ):
                groups[partition(e, True)].append(row)
        return self.publish_groups(groups, SCHEMA)

    def publish_groups(self, groups: dict[str, list[Row]], schema: pa.Schema) -> str:
        """Write validated Parquet groups and publish their digest marker last.

        Parameters
        ----------
        groups : dict
            Relative partition paths mapped to records in stable batch order.
        schema : pyarrow.Schema
            Explicit physical schema shared by all groups in this commit.
        """
        parts = []
        for group, rows in sorted(groups.items()):
            table = pa.Table.from_pylist(rows, schema=schema)
            table.validate(full=True)
            stream = pa.BufferOutputStream()
            pq.write_table(table, stream, compression=self.c.compression)
            data = stream.getvalue().to_pybytes()
            sha = digest(data)
            key = f"{self.c.prefix}/{group}/{sha}/part-{sha}.parquet"
            version = self.store.put(key, data)
            parts.append(
                {"key": key, "sha256": sha, "version": version, "rows": len(rows)}
            )
        body = encode(parts).encode()
        marker = f"{self.c.manifest_prefix}/commits/{digest(body)}.json"
        self.store.put(marker, body)
        return marker

    def parts(self, after: set[str] | None = None) -> list[Row]:
        """Read only complete, digest-checked marker sets.

        Verify marker content against the filename before accepting partition
        keys. Collapse repeated references by key. File checksums are checked
        later during fetch.

        Parameters
        ----------
        after : set[str] | None
            Previously consumed marker keys to skip during incremental reads.

        Returns
        -------
        list[Row]
            Unique object descriptors from the selected commits.
        """
        result: dict[str, Row] = {}
        for key in self.store.keys(self.c.manifest_prefix + "/commits"):
            if after and key in after:
                continue
            data = self.store.get(key)
            if key.split("/")[-1] != digest(data) + ".json":
                raise ValueError("Invalid commit")
            for obj in json.loads(data):
                if not obj["key"].startswith(self.c.prefix + "/") or ".." in obj[
                    "key"
                ].split("/"):
                    raise ValueError("Invalid key")
                result[obj["key"]] = obj
        return list(result.values())


class Spool:
    """Buffer normalized records until a complete batch is published.

    A SQLite journal separates input acknowledgement from Parquet publication.
    Use one writer per destination and feed. In-memory windows are outside the
    journal.
    """

    def __init__(self, lake: Lake) -> None:
        """Isolate queues by destination and feed.

        Parameters
        ----------
        lake : Lake
            Publication service defining both storage destination and settings.
        """
        self.lake = lake
        c = self.c = lake.c
        c.spool.mkdir(parents=True, exist_ok=True)
        target = c.bucket if isinstance(lake.store, S3) else str(c.root.resolve())
        self.path = c.spool / (
            digest(encode([target, c.prefix, c.manifest_prefix, c.feed]).encode())
            + ".sqlite"
        )
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY, payload BLOB, sealed INTEGER DEFAULT 0)"
            )
            db.executescript("""
            CREATE TABLE IF NOT EXISTS usage (singleton INTEGER PRIMARY KEY, n INTEGER, bytes INTEGER);
            INSERT OR IGNORE INTO usage SELECT 1, count(*),coalesce(sum(length(payload)),0) FROM pending;
            CREATE TRIGGER IF NOT EXISTS record_write AFTER INSERT ON pending BEGIN
              UPDATE usage SET n=n+1, bytes=bytes+length(NEW.payload);
            END;
            CREATE TRIGGER IF NOT EXISTS record_drain AFTER DELETE ON pending BEGIN
              UPDATE usage SET n=n-1, bytes=bytes-length(OLD.payload);
            END;
            """)
        self.wake = asyncio.Event()
        self.stop = asyncio.Event()
        self.error = False

    def status(self) -> tuple[int, int]:
        """Return unacknowledged count and payload bytes.

        Returns
        -------
        tuple[int, int]
            Pending row count and serialized payload bytes, excluding database
            overhead.
        """
        with closing(sqlite3.connect(self.path)) as db:
            n, size = db.execute("SELECT n,bytes FROM usage").fetchone()
            return n, size

    def append(self, items: list[tuple[Event, bool]]) -> bool:
        """Durably enqueue before acknowledgment or raise on exhaustion.

        Take a SQLite write lock, enforce the payload budget and check
        available disk space. The transaction stores a live flag followed by
        each serialized event.

        Parameters
        ----------
        items : list[tuple[Event, bool]]
            Ordered pairs of events and flags indicating live observation.

        Returns
        -------
        bool
            True when the accumulated row count or byte size requests a flush.

        Raises
        ------
        OSError
            The configured budget or free disk check prevents acceptance.
        """
        payloads = [
            (bytes([live]) + e.model_dump_json().encode(),) for e, live in items
        ]
        return self.enqueue(payloads)

    def enqueue(self, payloads: list[tuple[bytes]]) -> bool:
        """Atomically stage encoded rows, returning whether the batch limit was reached."""
        size = sum(len(b) for (b,) in payloads)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count, used = db.execute("SELECT n,bytes FROM usage").fetchone()
            if (
                used + size > self.c.limit
                or shutil.disk_usage(self.path.parent).free < size * 2
            ):
                raise OSError("Local spool full")
            db.executemany("INSERT INTO pending(payload) VALUES (?)", payloads)
        return bool(
            count + len(payloads) >= self.c.batch or used + size >= self.c.target
        )

    def publish_payloads(self, payloads: list[bytes]) -> None:
        """Decode a sealed market batch. A failure leaves its rows pending for retry."""
        self.lake.publish(
            [(adapter.validate_json(b[1:]), bool(b[0])) for b in payloads]
        )

    def flush(self) -> int:
        """Resume the exact sealed batch after crashes or ambiguous writes.

        Seal a bounded group before network I/O. Delete acknowledged rows only
        after marker publication. A failed group keeps its membership for the
        next attempt.

        Returns
        -------
        int
            Number of records acknowledged during this drain.
        """
        total = 0
        # Bound each cycle to the backlog at entry. Concurrent arrivals can batch.
        remaining, _ = self.status()
        while remaining:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM pending WHERE sealed=1 LIMIT 1"
                ).fetchone():
                    ids = []
                    size = 0
                    for i, n in db.execute(
                        "SELECT id,length(payload) FROM pending ORDER BY id LIMIT ?",
                        (min(remaining, self.c.batch),),
                    ):
                        ids.append(i)
                        size += n
                        if size >= self.c.target:
                            break
                    if not ids:
                        return total
                    db.execute("UPDATE pending SET sealed=1 WHERE id<=?", (ids[-1],))
                rows = db.execute(
                    "SELECT id,payload FROM pending WHERE sealed=1 ORDER BY id"
                ).fetchall()
            self.publish_payloads([b for _, b in rows])
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute(
                    "DELETE FROM pending WHERE sealed=1 AND id<=?", (rows[-1][0],)
                )
            total += len(rows)
            remaining = max(0, remaining - len(rows))
        return total

    async def write(self, items: list[tuple[Event, bool]]) -> None:
        """Submit a batch without blocking ingestion.

        Offload SQLite work to a thread. Wake the uploader when either the row
        or byte target is reached.

        Parameters
        ----------
        items : list[tuple[Event, bool]]
            Ordered pairs of events and flags indicating live observation.
        """
        if not items:
            return
        if await asyncio.to_thread(self.append, items):
            self.wake.set()

    async def run(self) -> None:
        """Flush periodically and retain failed batches for recovery.

        Wait for a timer or explicit wake, retry failed drains with capped
        backoff, and propagate the final error while leaving pending rows
        recoverable.
        """
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), self.c.flush)
            except TimeoutError:
                pass
            self.wake.clear()
            for attempt in range(self.c.retries):
                try:
                    await asyncio.to_thread(self.flush)
                    self.error = False
                    break
                except Exception:
                    self.error = True
                    if attempt + 1 == self.c.retries:
                        raise
                    await asyncio.sleep(min(60, self.c.delay * 2**attempt))
            if self.stop.is_set() and not self.wake.is_set():
                return

    def close(self) -> None:
        """Request a final drain.

        Signal the worker to drain and exit. Await run to observe completion
        or a publication failure.
        """
        self.stop.set()
        self.wake.set()
