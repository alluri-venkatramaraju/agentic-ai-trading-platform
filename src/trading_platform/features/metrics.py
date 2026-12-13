"""Low-cardinality feature counters in the Phase 1 private Prometheus registry."""

from prometheus_client import Gauge

from trading_platform.market_data.health import Health


class Metrics(Health):
    """Track feature health without adding symbols or dataset IDs as labels."""

    def __init__(self) -> None:
        """Register timing, throughput, quality and operational measurements."""
        super().__init__()
        for key in (
            "indicator_seconds",
            "feature_seconds",
            "generated",
            "rejected",
            "ready",
            "warm",
            "age",
            "buffer",
            "missing",
            "batch_rate",
            "stream_rate",
            "persistence_failures",
            "differences",
        ):
            self.values[key] = Gauge("feature_" + key, key, registry=self.registry)
