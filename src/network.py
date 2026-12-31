"""The simulated network between the gateway and the cloud.

It really holds back, delays and drops messages. All network effects are applied here and
nowhere else, so the delay is counted exactly once.
"""
import queue
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from common import wait_until

DELIVERED = "delivered"
LOST = "lost"
UNDELIVERED = "undelivered"  # still waiting or on its way when the run ended


@dataclass(frozen=True)
class LinkSettings:
    delay_s: float
    loss: float
    bandwidth_bps: int
    outage: tuple[float, float] | None  # clock times between which nothing can be sent
    seed: int


@dataclass(frozen=True)
class Transfer:
    """The planned trip of one message."""

    message_id: str
    size_bytes: int
    queued_at: float   # the gateway hands the message over
    sent_at: float     # the message starts using the link
    arrives_at: float  # sending time and delay are over
    lost: bool


@dataclass(frozen=True)
class LinkRecord:
    """What really happened to one message."""

    transfer: Transfer
    status: str
    delivered_at: float | None


class LinkPlanner:
    """Calculates when messages are sent and arrive. Pure arithmetic, so it is easy to test.

    The link sends one message at a time. A message waits until the previous one is sent and
    until an outage is over, needs size / bandwidth to be sent, and arrives one delay later.
    """

    def __init__(self, settings: LinkSettings) -> None:
        self._settings = settings
        self._free_at = 0.0

    def plan(self, message_id: str, size_bytes: int, now: float) -> Transfer:
        sent_at = self._after_outage(max(now, self._free_at))
        self._free_at = sent_at + size_bytes * 8 / self._settings.bandwidth_bps
        return Transfer(
            message_id=message_id, size_bytes=size_bytes, queued_at=now, sent_at=sent_at,
            arrives_at=self._free_at + self._settings.delay_s, lost=self._is_lost(message_id),
        )

    def _after_outage(self, moment: float) -> float:
        outage = self._settings.outage
        if outage is not None and outage[0] <= moment < outage[1]:
            return outage[1]
        return moment

    def _is_lost(self, message_id: str) -> bool:
        """Depends only on the seed and the message, so the same messages are lost in every architecture."""
        return random.Random(f"{self._settings.seed}:{message_id}").random() < self._settings.loss


class Link:
    """Carries messages to the cloud at their planned time, in its own thread."""

    def __init__(self, settings: LinkSettings, deliver: Callable[[bytes], None],
                 record: Callable[[LinkRecord], None], stop_at: float) -> None:
        self._planner = LinkPlanner(settings)
        self._deliver = deliver
        self._record = record
        self._stop_at = stop_at
        self._queue: queue.SimpleQueue[tuple[Transfer, bytes] | None] = queue.SimpleQueue()
        self._accepted = 0
        self._finished = 0
        self._thread = threading.Thread(target=self._run, name="link", daemon=True)
        self._thread.start()

    def send(self, message_id: str, payload: bytes, size_bytes: int) -> None:
        """Hand a message over. Returns at once, the message travels in the background."""
        transfer = self._planner.plan(message_id, size_bytes, time.time())
        self._accepted += 1
        self._queue.put((transfer, payload))

    @property
    def is_idle(self) -> bool:
        return self._accepted == self._finished

    def close(self) -> None:
        """Wait until every accepted message is delivered, lost or out of time."""
        self._queue.put(None)
        self._thread.join()

    def _run(self) -> None:
        # Messages arrive in the order in which they were sent, so a simple queue is enough.
        while (item := self._queue.get()) is not None:
            transfer, payload = item
            self._record(self._carry(transfer, payload))
            self._finished += 1

    def _carry(self, transfer: Transfer, payload: bytes) -> LinkRecord:
        if transfer.arrives_at > self._stop_at:
            return LinkRecord(transfer, UNDELIVERED, None)
        wait_until(transfer.arrives_at)
        if transfer.lost:
            return LinkRecord(transfer, LOST, None)
        delivered_at = time.time()
        self._deliver(payload)
        return LinkRecord(transfer, DELIVERED, delivered_at)
