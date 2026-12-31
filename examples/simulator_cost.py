"""How much CPU does the network simulator need for itself?

The simulator runs inside the gateway program, so its cost is part of the measured CPU of the
gateway. This measures it alone: 100 messages per second that are delivered nowhere. The CPU use
of such small tasks varies a lot, so the measurement is repeated.

python examples/simulator_cost.py
"""
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from common import wait_until  # noqa: E402
from network import Link, LinkSettings  # noqa: E402

MESSAGES_PER_SECOND = 100
SECONDS = 5
REPETITIONS = 5
MESSAGE = b"x" * 158  # the average size in the experiments


def cpu_percent(send: Callable[[int], None]) -> float:
    """CPU of this program, in % of one core, while it calls send() at a steady rate."""
    start, cpu = time.time(), time.process_time()
    for number in range(MESSAGES_PER_SECOND * SECONDS):
        wait_until(start + number / MESSAGES_PER_SECOND)
        send(number)
    return 100 * (time.process_time() - cpu) / (time.time() - start)


def main() -> None:
    link = Link(LinkSettings(delay_s=0.02, loss=0.0, bandwidth_bps=1_000_000, outage=None, seed=101),
                deliver=lambda payload: None, record=lambda entry: None, stop_at=time.time() + 1000)
    costs = []
    for repetition in range(REPETITIONS):
        without = cpu_percent(lambda number: None)
        with_link = cpu_percent(lambda number: link.send(f"message-{repetition}-{number}", MESSAGE, len(MESSAGE)))
        costs.append(with_link - without)
    link.close()
    print(f"The simulator needs {statistics.mean(costs):.2f}% of one core on average "
          f"({min(costs):.2f}% to {max(costs):.2f}% in {REPETITIONS} measurements)")


if __name__ == "__main__":
    main()
