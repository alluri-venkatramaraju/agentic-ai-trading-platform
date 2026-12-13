"""Coordinate bounded acquisition, normalization and independent disk draining."""

import asyncio
import time
from datetime import UTC, datetime, timedelta

from trading_platform.storage.lake import S3, Lake, Spool

from .alpaca import CHANNELS, Historical, Stream
from .events import Event, Row, TradeEvent
from .health import Health
from .quality import NY, Quality, Windows, period, session


class Pipeline:
    """Manage one acquisition session with durable handoff.

    One instance coordinates one historical or streaming run. The queue
    buffers batches, the lock protects normalization and finalization, and the
    spool owns durable records.
    """

    def __init__(self, lake: Lake) -> None:
        """Bind operational state to one destination and feed.

        Parameters
        ----------
        lake : Lake
            Publication service defining both storage destination and settings.
        """
        self.spool = Spool(lake)
        self.c = lake.c
        self.quality = Quality(lake.c)
        self.windows = Windows(lake.c)
        self.queue: asyncio.Queue[list[Row]] = asyncio.Queue(self.c.capacity)
        self.health = Health()
        self.total = 0
        self.elapsed = 0.0
        self.last: datetime | None = None
        self.stream = Stream(self.c)
        self.stop = asyncio.Event()
        self.lock = asyncio.Lock()

    def process(
        self, rows: list[Row], received: datetime, live: bool
    ) -> list[tuple[Event, bool]]:
        """Normalize wire rows and derive eligible trade windows.

        Update the quality counters, latest timestamp and window state. The
        output retains original events for bronze, including rejects. No disk
        or network write happens here.

        Parameters
        ----------
        rows : list[Row]
            One page or frame of provider mappings in arrival order.
        received : datetime
            Timezone-aware processing receipt time shared by this input.
        live : bool
            Use observation time for visibility and live freshness checks.

        Returns
        -------
        list[tuple[Event, bool]]
            Original normalized inputs and any closed local bars with their live
            flags.
        """
        started = time.monotonic()
        items: list[tuple[Event, bool]] = []
        for row in rows:
            e = self.quality.normalize(row, received, live)
            items.append((e, live))
            if e.kind != "quality":
                self.last = max(self.last or e.timestamp, e.timestamp)
            if isinstance(e, TradeEvent):
                for b in self.windows.push(e):
                    if live:
                        b = b.model_copy(update={"ingested": received})
                    items.append((b, live))
        self.total += len(rows)
        self.elapsed += time.monotonic() - started
        return items

    async def accept(self, rows: list[Row], live: bool = False) -> None:
        """Acknowledge only after durable spool insertion.

        Serialize updates with finish. Worker threads handle processing and
        SQLite writes. Completion acknowledges the local journal only.

        Parameters
        ----------
        rows : list[Row]
            One page or frame of provider mappings in arrival order.
        live : bool
            Use observation time for visibility and live freshness checks.
        """
        async with self.lock:
            items = await asyncio.to_thread(self.process, rows, datetime.now(UTC), live)
            await self.spool.write(items)

    async def finish(self, end: datetime, live: bool) -> None:
        """Flush completed windows without promoting partial intervals.

        Publish eligible windows to the spool under the processing lock and
        wake the writer even when no new bar closed.

        Parameters
        ----------
        end : datetime
            Event-time boundary through which intervals may be closed.
        live : bool
            Use observation time for visibility and live freshness checks.
        """
        async with self.lock:
            bars = self.windows.finish(end)
            if live:
                bars = [
                    b.model_copy(update={"ingested": datetime.now(UTC)}) for b in bars
                ]
            await self.spool.write([(b, live) for b in bars])
        self.spool.wake.set()

    async def sample(self, api: Historical) -> None:
        """Collect backlog, connection, storage and quality gauges.

        Freshness is the age of the newest observed event across all symbols.
        A negative sentinel indicates no observation. Include S3 totals only
        for cloud storage.

        Parameters
        ----------
        api : Historical
            Read-only historical adapter used for requests and retry accounting.
        """
        counts = self.quality.counts
        _, size = await asyncio.to_thread(self.spool.status)
        self.health.update(
            received=self.total,
            processed=self.total - counts["rejected"] - counts["duplicate"],
            invalid=counts["rejected"],
            duplicate=counts["duplicate"],
            late=counts["late"],
            gap=counts["gap"] + len(self.stream.gaps),
            processing_seconds=self.elapsed / max(self.total, 1),
            freshness_seconds=(datetime.now(UTC) - self.last).total_seconds()
            if self.last
            else -1,
            connected=float(self.stream.online),
            reconnects=self.stream.reconnects,
            queue_depth=self.queue.qsize(),
            spool_bytes=size,
            historical_failures=api.failures,
        )
        store = self.spool.lake.store
        if isinstance(store, S3):
            self.health.update(
                upload_seconds=store.seconds,
                upload_failures=store.failures,
                uploaded_objects=store.uploads,
                uploaded_bytes=store.upload_bytes,
            )
        if self.c.level in ("DEBUG", "INFO"):
            self.health.log()
        await asyncio.to_thread(self.save_health)

    def save_health(self) -> None:
        """Publish a local scrape file without credentials.

        Write the Prometheus text to a temporary sibling and replace the
        previous snapshot. Readers should check file age after a crash.
        """
        path = self.spool.path.with_suffix(".prom")
        temp = path.with_suffix(".prom.tmp")
        temp.write_bytes(self.health.text())
        temp.replace(path)

    async def historical(self, api: Historical, kind: str) -> None:
        """Checkpoint per session so consecutive overlapping runs reuse prior days.

        Iterate closed exchange sessions, requesting through one microsecond
        before close. The per-session completion callback flushes eligible
        bars and counts empty responses.

        Parameters
        ----------
        api : Historical
            Read-only historical adapter used for requests and retry accounting.
        kind : str
            Historical channel name, one of bars, trades or quotes.
        """
        start, end = period(self.c, datetime.now(UTC))
        day = start.astimezone(NY).date()
        checkpoints = self.spool.path.parent / self.spool.path.stem
        while day <= end.astimezone(NY).date():
            bounds = session(day, self.c.extended)
            if bounds:
                if bounds[1] > datetime.now(UTC):
                    raise ValueError("Historical sessions must be closed")

                before = self.total

                async def finish_day(
                    cutoff: datetime = bounds[1], baseline: int = before
                ) -> None:
                    """Count empty sessions and finalize eligible historical bars.

                    Parameters
                    ----------
                    cutoff : datetime
                        Exchange close captured for this session.
                    baseline : int
                        Record count before requesting the first page. An
                        unchanged count increments the gap metric.
                    """
                    if baseline == self.total:
                        self.quality.counts["gap"] += 1
                    await self.finish(cutoff, False)

                await api.download(
                    bounds[0],
                    bounds[1] - timedelta(microseconds=1),
                    self.accept,
                    kind,
                    checkpoints,
                    finish_day,
                )
            day += timedelta(days=1)

    async def realtime(self, api: Historical) -> None:
        """Drain on graceful stop and attempt bounded gap backfill.

        Run the socket and consumer together. A normal stop requests receiver
        shutdown, drains queued batches and finalizes only windows beyond the
        lateness allowance.

        Parameters
        ----------
        api : Historical
            Read-only historical adapter used for requests and retry accounting.
        """

        async def repair(a: datetime, b: datetime) -> None:
            """Attempt historical recovery across a connection gap.

            Attempt REST recovery for each supported channel. The gap remains
            observable when a channel is unavailable.

            Parameters
            ----------
            a : datetime
                Last successful frame receipt time.
            b : datetime
                Time when the replacement subscription was confirmed.
            """
            for channel in CHANNELS:
                try:
                    await api.download(a, b, self.queue.put, channel)
                except (ValueError, ConnectionError, KeyError):
                    self.quality.counts["gap"] += 1

        async def consume() -> None:
            """Process queued batches until the shutdown sentinel arrives.

            Acknowledge queue tasks in a finally block. An empty list
            terminates this consumer. Exceptions propagate to the task group.
            """
            while True:
                batch = await self.queue.get()
                try:
                    if not batch:
                        return
                    await self.accept(batch, True)
                finally:
                    self.queue.task_done()

        async with asyncio.TaskGroup() as tg:
            tg.create_task(consume())
            receiver = tg.create_task(self.stream.run(self.queue, repair))
            await self.stop.wait()
            self.stream.stop.set()
            await self.queue.join()
            receiver.cancel()
            await self.queue.put([])
        await self.finish(datetime.now(UTC) - timedelta(seconds=self.c.watermark), True)

    async def run(self, api: Historical, kind: str) -> None:
        """Supervise the writer and sample health until the final flush.

        Run the uploader and periodic monitoring alongside acquisition. Signal
        a final drain on success and sample health on exit. Task failures
        cancel sibling tasks.

        Parameters
        ----------
        api : Historical
            Read-only historical adapter used for requests and retry accounting.
        kind : str
            Use stream for WebSocket acquisition or a REST channel name.
        """

        async def pulse() -> None:
            """Refresh local health and flush closed sessions.

            Sample at most fifteen seconds apart. After session close and the
            lateness allowance, flush pending windows when the input queue is
            empty.
            """
            while True:
                await asyncio.sleep(min(15, self.c.flush))
                await self.sample(api)
                if kind == "stream":
                    now = datetime.now(UTC)
                    bounds = session(now.astimezone(NY).date(), self.c.extended)
                    if (
                        bounds
                        and bounds[1] + timedelta(seconds=self.c.watermark) <= now
                        and self.windows.pending
                        and self.queue.empty()
                    ):
                        await self.finish(bounds[1], True)

        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(self.spool.run())
                monitor = group.create_task(pulse())
                if kind == "stream":
                    await self.realtime(api)
                else:
                    await self.historical(api, kind)
                monitor.cancel()
                self.spool.close()
        finally:
            await self.sample(api)
