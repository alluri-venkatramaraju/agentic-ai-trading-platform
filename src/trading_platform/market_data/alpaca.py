"""Alpaca read-only adapters with explicit feed selection."""

import asyncio
import json
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from trading_platform.core.settings import SecretProvider, Settings

from .events import Row, digest, encode

type Sink = Callable[[list[Row]], Awaitable[None]]
CHANNELS = {"trades": "t", "quotes": "q", "bars": "b"}


class Historical:
    """Page through an explicit time range, checkpointing after durable acceptance.

    The caller owns the asynchronous HTTP session. Failures count retriable
    attempts. Each request explicitly specifies the feed.
    """

    def __init__(
        self,
        c: Settings,
        client: httpx.AsyncClient,
        provider: SecretProvider | None = None,
    ) -> None:
        """Inject an HTTP client and optional paper secret provider.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        client : httpx.AsyncClient
            HTTP client owned and closed by the caller.
        provider : SecretProvider | None
            Optional credential resolver. Defaults to the settings object.
        """
        self.c = c
        self.client = client
        self.provider = provider or c
        self.failures = 0

    async def page(self, kind: str, params: dict[str, str]) -> Row:
        """Retry transient failures with jitter and a bounded attempt count.

        Retry transport failures, throttling and server errors. Honor numeric
        Retry-After values. Other client errors abort without changing feeds.

        Parameters
        ----------
        kind : str
            Historical channel name, one of bars, trades or quotes.
        params : dict[str, str]
            Query fields including time bounds, feed and optional page token.

        Returns
        -------
        Row
            Decoded provider payload including the next-page token if supplied.

        Raises
        ------
        ConnectionError
            Transient failures exhaust the configured retry budget.
        """
        key, secret = self.provider.credentials()
        for attempt in range(self.c.retries):
            wait = random.uniform(0, min(60, self.c.delay * 2**attempt))
            try:
                response = await self.client.get(
                    "https://data.alpaca.markets/v2/stocks/" + kind,
                    params=params,
                    headers={
                        "APCA-API-KEY-ID": key.get_secret_value(),
                        "APCA-API-SECRET-KEY": secret.get_secret_value(),
                    },
                    follow_redirects=False,
                )
                if response.status_code == 200:
                    return dict(json.loads(response.content, parse_float=Decimal))
                if response.status_code != 429 and response.status_code < 500:
                    raise ValueError(f"Market data denied ({response.status_code})")
                if response.headers.get("Retry-After", "").isdigit():
                    wait = max(wait, float(response.headers["Retry-After"]))
            except httpx.TransportError:
                pass
            self.failures += 1
            if attempt + 1 < self.c.retries:
                await asyncio.sleep(wait)
        raise ConnectionError("Historical retry limit reached")

    async def download(
        self,
        start: datetime,
        end: datetime,
        sink: Sink,
        kind: str = "bars",
        checkpoints: Path | None = None,
        complete: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Deliver each page once per completed checkpoint, with at-least-once recovery.

        A null checkpoint marks a finished request. Interrupted trade
        aggregation with a completion callback replays the session to
        reconstruct windows. Other requests resume using the saved token.

        Parameters
        ----------
        start : datetime
            Aware lower bound sent to the historical endpoint.
        end : datetime
            Aware upper bound sent to the historical endpoint.
        sink : Sink
            Coroutine that takes a page and returns after accepting its rows.
        kind : str
            Historical channel name, one of bars, trades or quotes.
        checkpoints : Path | None
            Directory for per-request progress. None disables resumability.
        complete : Callable[[], Awaitable[None]] | None
            Optional end-of-request callback before the final checkpoint.

        Raises
        ------
        ValueError
            The request is invalid or a pagination token repeats.
        """
        if (
            kind not in CHANNELS
            or start.tzinfo is None
            or end.tzinfo is None
            or start >= end
        ):
            raise ValueError("Invalid request")
        params = {
            "symbols": ",".join(self.c.symbols),
            "feed": self.c.feed,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "sort": "asc",
            "limit": "10000",
        }
        if kind == "bars":
            params.update(timeframe="1Min", adjustment="raw")
        file = None
        if checkpoints:
            checkpoints.mkdir(parents=True, exist_ok=True)
            file = checkpoints / (digest(encode([kind, params]).encode()) + ".json")
            if file.exists():
                token = json.loads(file.read_text())
                if token is None:
                    return
                if kind != "trades" or complete is None:
                    params["page_token"] = token
        seen = set()
        while True:
            page = await self.page(kind, params)
            groups = page[kind] or {}
            rows = [
                dict(r, S=s, T=CHANNELS[kind])
                for s, series in groups.items()
                for r in series
            ]
            if rows:
                await sink(rows)
            token = page.get("next_page_token")
            if token and token in seen:
                raise ValueError("Pagination cycle")
            seen.add(token)
            if not token and complete:
                await complete()
            if file:
                temp = file.with_suffix(".tmp")
                temp.write_text(encode(token))
                temp.replace(file)
            if not token:
                return
            params["page_token"] = token


class Stream:
    """Receive frames separately from bounded downstream processing.

    State belongs to one subscription lifecycle. Online becomes true after all
    requested symbols are confirmed. Gaps record interruptions even when
    repair was attempted.
    """

    def __init__(self, c: Settings, open_socket: Callable[..., Any] = connect) -> None:
        """Retain a testable websocket factory.

        Parameters
        ----------
        c : Settings
            Validated settings shared by this operation.
        open_socket : Callable[..., Any]
            Async connection factory, replaceable with a test double.
        """
        self.c = c
        self.open_socket = open_socket
        self.online = False
        self.reconnects = 0
        self.gaps: list[tuple[datetime, datetime]] = []
        self.last = datetime.now(UTC)
        self.stop = asyncio.Event()
        self.subscriptions = {k: list(c.symbols) for k in [*CHANNELS, "updatedBars"]}
        if c.statuses:
            self.subscriptions["statuses"] = list(c.symbols)

    async def run(
        self,
        queue: asyncio.Queue[list[Row]],
        repair: Callable[[datetime, datetime], Awaitable[None]] | None = None,
    ) -> None:
        """Authenticate, restore subscriptions and report unresolved interruptions.

        Authenticate on each connection and verify subscription coverage.
        Await repair before resuming consumption. A disconnect can still leave
        missing ticks or statuses.

        Parameters
        ----------
        queue : asyncio.Queue[list[Row]]
            Bounded queue of frame batches. A full queue suspends the producer.
        repair : Callable[[datetime, datetime], Awaitable[None]] | None
            Optional asynchronous callback receiving the gap boundaries.

        Raises
        ------
        ValueError
            The provider rejects the request or confirms incomplete coverage.
        """
        key, secret = self.c.credentials()
        attempt = 0
        while not self.stop.is_set():
            try:
                async with self.open_socket(
                    "wss://stream.data.alpaca.markets/v2/" + self.c.feed, max_queue=8
                ) as socket:
                    await socket.send(
                        encode(
                            {
                                "action": "auth",
                                "key": key.get_secret_value(),
                                "secret": secret.get_secret_value(),
                            }
                        )
                    )
                    while not self.stop.is_set():
                        frames = json.loads(
                            await asyncio.wait_for(socket.recv(), timeout=self.c.stale),
                            parse_float=Decimal,
                        )
                        batch = []
                        for msg in frames:
                            if msg["T"] == "error":
                                raise ValueError("Stream subscription denied")
                            if msg.get("msg") == "authenticated":
                                await socket.send(
                                    encode(
                                        {"action": "subscribe", **self.subscriptions}
                                    )
                                )
                            elif msg["T"] == "subscription":
                                if any(
                                    set(msg.get(k, [])) != set(v)
                                    for k, v in self.subscriptions.items()
                                ):
                                    raise ValueError("Incomplete subscription")
                                self.online = True
                                if self.reconnects:
                                    gap = (self.last, datetime.now(UTC))
                                    self.gaps.append(gap)
                                    if repair:
                                        await repair(*gap)
                            elif msg["T"] != "success":
                                batch.append(msg)
                        if batch:
                            self.last = datetime.now(UTC)
                            attempt = 0
                            await queue.put(batch)
            except (TimeoutError, ConnectionClosed, OSError):
                self.online = False
                attempt += 1
                if attempt > self.c.retries:
                    raise
                self.reconnects += 1
                await asyncio.sleep(
                    random.uniform(0, min(60, self.c.delay * 2**attempt))
                )
            finally:
                self.online = False
