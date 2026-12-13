"""Immutable feature batches, physically isolated from market commits."""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from itertools import batched

import pyarrow as pa
import pyarrow.parquet as pq

from trading_platform.market_data.events import Row, digest
from trading_platform.storage.lake import Lake, Spool

from .engine import Feature
from .registry import Config
from .validation import validate

SCHEMA = pa.schema(
    [
        ("timestamp", pa.timestamp("us", tz="UTC")),
        ("close", pa.timestamp("us", tz="UTC")),
        ("processed", pa.timestamp("us", tz="UTC")),
        ("origin", pa.string()),
        ("warm", pa.bool_()),
        ("values", pa.map_(pa.string(), pa.float64())),
        ("available", pa.timestamp("us", tz="UTC")),
        ("dataset", pa.string()),
        ("config_hash", pa.string()),
        ("revision", pa.int64()),
        ("quality", pa.string()),
        ("record", pa.string()),
    ]
)


class Gold(Spool):
    """Use one recoverable SQLite queue per storage destination and configuration."""

    def __init__(self, lake: Lake, c: Config) -> None:
        """Separate Gold markers and pending rows from Phase 1 publication.

        Parameters
        ----------
        lake : Lake
            Phase 1 store and selection settings. Remote operations require separate authorization.
        c : Config
            Validated feature settings and indicator periods for the run.
        """
        if lake.c.prefix != "datalake":
            raise ValueError("Unexpected lake root")
        self.config = c
        cfg = lake.c.model_copy(
            update={
                "batch": c.batch,
                "manifest_prefix": "datalake/gold/feature_manifests",
                "spool": lake.c.spool / "gold" / c.fingerprint,
            }
        )
        super().__init__(Lake(cfg, lake.store))

    def publish_payloads(self, payloads: list[bytes]) -> None:
        """Verify sealed records, then commit technical, ready-only and quality projections.

        Parameters
        ----------
        payloads : list[bytes]
            UTF-8 feature records sealed together by the SQLite worker.
        """
        rows = [Feature.model_validate_json(b) for b in payloads]
        validate(rows, self.config)
        groups: dict[str, list[Row]] = defaultdict(list)
        for item in rows:
            tags = f"feature_version={item.version}/source={item.source}/feed={item.feed}/timeframe={item.timeframe}/symbol={item.symbol}/date={item.timestamp.date()}"
            row: Row = {
                k: getattr(item, k)
                for k in (
                    "timestamp",
                    "close",
                    "processed",
                    "origin",
                    "warm",
                    "values",
                    "available",
                    "dataset",
                    "config_hash",
                    "revision",
                    "quality",
                )
            }
            row["record"] = item.model_dump_json()
            groups["gold/technical_indicators/" + tags].append(row)
            groups["gold/feature_quality/" + tags].append(
                row | {"record": None, "values": None}
            )
            if item.quality == "ready":
                groups["gold/ml_features/" + tags].append(row)
        self.lake.publish_groups(groups, SCHEMA)

    def save(self, rows: Iterable[Feature]) -> int:
        """Drain on a batch worker, outside the event callback, including interrupted work.

        Parameters
        ----------
        rows : Iterable[Feature]
            Feature records ordered by availability. Each symbol and width advances independently.

        Returns
        -------
        int
            Number of flushed rows, including recovered work.
        """
        if not self.config.persist:
            raise ValueError("Persistence disabled")
        count = self.flush()
        for group in batched(rows, self.config.batch):
            validate(group, self.config)
            self.enqueue([(x.model_dump_json().encode(),) for x in group])
            count += self.flush()
        return count

    def read(self, parts: list[Row] | None = None) -> Iterator[Feature]:
        """Check object hashes and filter by the requested version, experiment and watchlist.

        Parameters
        ----------
        parts : list[Row] | None
            Optional committed object descriptors with checksums and storage versions.

        Yields
        ------
        Feature
            Verified feature records from matching committed partitions.
        """
        fingerprint = self.config.fingerprint
        for part in self.lake.parts() if parts is None else parts:
            key = part["key"]
            if not key.startswith(
                f"datalake/gold/technical_indicators/feature_version={self.config.version}/"
            ) or ".." in key.split("/"):
                continue
            tags = dict(x.split("=", 1) for x in key.split("/") if "=" in x)
            if (
                tags["symbol"] not in self.c.symbols
                or tags["feed"] != self.c.feed
                or self.c.start
                and tags["date"] < str(self.c.start)
                or self.c.end
                and tags["date"] > str(self.c.end)
            ):
                continue
            data = self.lake.store.get(key, part.get("version"))
            if digest(data) != part["sha256"]:
                raise ValueError("Gold checksum mismatch")
            table = pq.read_table(pa.BufferReader(data))
            if not table.schema.equals(SCHEMA):
                raise ValueError("Gold schema mismatch")
            for x in table.to_pylist():
                if x["config_hash"] == fingerprint:
                    yield Feature.model_validate_json(x["record"])
