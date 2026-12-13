"""Emit normalized IEX provider bar envelopes for the features stream command."""

import argparse
import asyncio
from datetime import UTC, datetime

from trading_platform.features.history import settings
from trading_platform.market_data.alpaca import Stream
from trading_platform.market_data.events import Row, encode
from trading_platform.market_data.quality import Quality
from trading_platform.storage.lake import available


async def run() -> None:
    """Subscribe only to minute bars, preserving receipt time and late revisions."""
    c = settings()
    receiver = Stream(c)
    receiver.subscriptions = {k: list(c.symbols) for k in ("bars", "updatedBars")}
    queue: asyncio.Queue[list[Row]] = asyncio.Queue(maxsize=32)
    quality = Quality(c)
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(receiver.run(queue))
        while True:
            rows = await queue.get()
            now = datetime.now(UTC)
            for row in rows:
                event = quality.normalize(row, now, live=True)
                if event.kind == "bar":
                    print(
                        encode(
                            {
                                "available": available(event, True),
                                "event": event.model_dump(mode="json"),
                            }
                        ),
                        flush=True,
                    )
            queue.task_done()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", action="store_true", required=True)
    parser.parse_args()
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001 - sanitize provider errors
        raise SystemExit(type(exc).__name__) from None
