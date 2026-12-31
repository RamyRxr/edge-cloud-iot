"""How late does this computer wake up a program that sleeps?

Compares one long sleep with wait_until() from src/common.py, which the project uses.

python examples/timer_precision.py
"""
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from common import wait_until  # noqa: E402

REPETITIONS = {0.020: 100, 0.200: 15}  # waiting time in seconds, how often


def sleep_once(moment: float) -> None:
    time.sleep(max(0.0, moment - time.time()))


def measure(wait: Callable[[float], None], seconds: float, repetitions: int) -> list[float]:
    """How many milliseconds too late each wait ended."""
    late = []
    for _ in range(repetitions):
        moment = time.time() + seconds
        wait(moment)
        late.append((time.time() - moment) * 1000)
    return late


if __name__ == "__main__":
    for seconds, repetitions in REPETITIONS.items():
        for name, wait in (("one long sleep", sleep_once), ("wait_until()", wait_until)):
            late = measure(wait, seconds, repetitions)
            print(f"wait of {seconds * 1000:3.0f} ms, {name:14}: {statistics.mean(late):5.2f} ms late on average, "
                  f"{max(late):5.2f} ms at most")
