"""Paced historical playback by information availability."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import datetime

from .events import Event


class Replay:
    """Play a single availability-ordered event cursor.

    The cursor exposes the last delivered time and count. Create a fresh
    instance to replay again after stopping.
    """

    def __init__(
        self, speed: float = 0, clock: Callable[[datetime], None] | None = None
    ) -> None:
        """Select maximum speed at zero or a positive time multiplier.

        Parameters
        ----------
        speed : float
            Playback multiplier. Zero skips pacing and one preserves elapsed
            intervals.
        clock : Callable[[datetime], None] | None
            Synchronous callback accepting each simulated availability timestamp.

        Raises
        ------
        ValueError
            The playback multiplier is negative.
        """
        if speed < 0:
            raise ValueError("Invalid speed")
        self.speed = speed
        self.clock = clock
        self.time: datetime | None = None
        self.running = asyncio.Event()
        self.running.set()
        self.stopped = asyncio.Event()
        self.count = 0

    def pause(self) -> None:
        """Suspend delivery at the current event boundary.

        Clear the delivery gate. The source may already have produced the next
        item, but the simulated clock cannot advance past the gate.
        """
        self.running.clear()

    def resume(self) -> None:
        """Continue without resetting the cursor.

        Release the pause gate without rewinding the source or resetting
        elapsed simulation time.
        """
        self.running.set()

    def stop(self) -> None:
        """Wake blocked consumers and end delivery.

        Wake paused or sleeping playback. Subsequent items are withheld and
        the stopped flag stays set.
        """
        self.stopped.set()
        self.running.set()

    async def play(
        self, source: Iterator[tuple[datetime, Event]]
    ) -> AsyncIterator[Event]:
        """Advance simulated time before exposing each visible event.

        Use the supplied availability times, without reordering the source.
        Invoke the clock before yielding so consumers observe the correct
        simulation time.

        Parameters
        ----------
        source : Iterator[tuple[datetime, Event]]
            Ordered pairs of availability timestamp and normalized event.

        Yields
        ------
        Event
            The next event after advancing the injected clock.

        Raises
        ------
        ValueError
            An availability timestamp moves backward.
        """
        for stamp, event in source:
            await self.running.wait()
            if self.time and stamp < self.time:
                raise ValueError("Replay time regression")
            if self.time and self.speed:
                try:
                    await asyncio.wait_for(
                        self.stopped.wait(),
                        (stamp - self.time).total_seconds() / self.speed,
                    )
                except TimeoutError:
                    pass
            else:
                await asyncio.sleep(0)
            await self.running.wait()
            if self.stopped.is_set():
                return
            self.time = stamp
            if self.clock:
                self.clock(stamp)
            self.count += 1
            yield event
