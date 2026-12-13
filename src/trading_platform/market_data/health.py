"""Local health snapshots and bounded JSON diagnostics."""

import json
import sys
import time
import uuid
from datetime import UTC, datetime

from prometheus_client import CollectorRegistry, Gauge, generate_latest

from .events import Row


class Health:
    """Expose low-cardinality process measurements without external services.

    Each acquisition or replay owns a registry and correlation ID. Names are
    fixed to avoid creating unbounded series from symbols or payloads.
    """

    def __init__(self) -> None:
        """Register all gauges and start a new correlation scope."""
        self.started = time.monotonic()
        self.id = uuid.uuid4().hex
        self.registry = CollectorRegistry()
        self.values = {
            name: Gauge("market_" + name, name, registry=self.registry)
            for name in [
                "received",
                "processed",
                "invalid",
                "duplicate",
                "late",
                "gap",
                "processing_seconds",
                "freshness_seconds",
                "connected",
                "reconnects",
                "queue_depth",
                "spool_bytes",
                "upload_seconds",
                "upload_failures",
                "uploaded_objects",
                "uploaded_bytes",
                "replay_per_second",
                "historical_failures",
            ]
        }

    def update(self, **values: float) -> None:
        """Sample current counts or durations.

        Replace current gauge readings. Callers supply cumulative values where
        the metric represents a total.

        Parameters
        ----------
        **values : float
            Named gauge readings in the units encoded by their metric names.
        """
        for name, value in values.items():
            self.values[name].set(value)

    def report(self) -> Row:
        """Return a credential-free local health view.

        Returns
        -------
        Row
            Correlation ID, UTC sample time and current metric values.
        """
        return {
            "correlation_id": self.id,
            "time": datetime.now(UTC).isoformat(),
            "metrics": {
                x.name: x.value
                for metric in self.registry.collect()
                for x in metric.samples
            },
        }

    def text(self) -> bytes:
        """Render Prometheus text format.

        Returns
        -------
        bytes
            Prometheus exposition bytes for the private registry.
        """
        return generate_latest(self.registry)

    def log(self) -> None:
        """Write a structured health record on stderr.

        Send only the report fields to stderr so machine consumers can parse
        stdout separately.
        """
        print(json.dumps(self.report()), file=sys.stderr)
