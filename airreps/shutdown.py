"""Cooperative SIGINT handling for read-only checkpoint backup."""
import asyncio
from contextlib import contextmanager
import os
import signal


class StopRequest:
    def __init__(self):
        self.requested = False
        self.event = asyncio.Event()

    def request(self):
        self.requested = True
        self.event.set()

    async def wait(self, delay):
        if self.requested:
            return
        try:
            await asyncio.wait_for(self.event.wait(), delay)
        except TimeoutError:
            pass

    @contextmanager
    def signals(self):
        previous = signal.getsignal(signal.SIGINT)
        loop = asyncio.get_running_loop()

        def handler(signum, frame):
            if self.requested:
                # Restore ordinary asyncio cancellation on a second Ctrl+C.
                if callable(previous):
                    previous(signum, frame)
                else:
                    signal.default_int_handler(signum, frame)
                return
            # Set synchronously so a signal during checkpoint saves is seen
            # before the next group begins. Wake retry waits on the loop.
            self.requested = True
            loop.call_soon_threadsafe(self.event.set)
            try:
                os.write(2, b'\nStop requested: finishing current verified group, then disconnecting. Ctrl+C again cancels immediately.\n')
            except OSError:
                pass

        signal.signal(signal.SIGINT, handler)
        try:
            yield self
        finally:
            signal.signal(signal.SIGINT, previous)
