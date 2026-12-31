"""Tests of the decisions made inside the gateway."""
import pytest

from common import EventRule, Reading, encode_reading
from gateway import ChangeFilter, CloudSender, EdgeProcessor
from settings import FilterRule

RULE = EventRule(temperature_above=35, humidity_above=80)


def reading(seq: int = 0, temperature: float = 25.0, humidity: float = 50.0, device: str = "dev-001") -> Reading:
    return Reading(device, f"{device}-{seq:06d}", seq, 1000.0 + seq, temperature, humidity)


def forwarded(readings: list[Reading], event: bool = False) -> list[bool]:
    change_filter = ChangeFilter(FilterRule(temperature_change=0.5, humidity_change=2))
    return [change_filter.should_forward(item, event) for item in readings]


def test_first_reading_of_every_device_is_forwarded() -> None:
    assert forwarded([reading(device="dev-001"), reading(device="dev-002")]) == [True, True]


@pytest.mark.parametrize(("second", "expected"), [
    ({"temperature": 25.4}, False),
    ({"temperature": 25.5}, True),
    ({"temperature": 24.5}, True),
    ({"humidity": 51.9}, False),
    ({"humidity": 52.0}, True),
])
def test_only_real_changes_are_forwarded(second: dict[str, float], expected: bool) -> None:
    assert forwarded([reading(0), reading(1, **second)]) == [True, expected]


def test_a_change_of_exactly_half_a_degree_survives_rounding_errors() -> None:
    # In floating point 23.3 - 22.8 is 0.49999999999999645, not 0.5
    assert forwarded([reading(0, temperature=22.8), reading(1, temperature=23.3)]) == [True, True]


def test_change_is_measured_from_the_last_forwarded_value() -> None:
    drift = [reading(seq, temperature=value) for seq, value in enumerate((25.0, 25.3, 25.6, 25.9))]
    assert forwarded(drift) == [True, False, True, False]


def test_events_are_always_forwarded() -> None:
    assert forwarded([reading(0), reading(1)], event=True) == [True, True]


def test_processor_decides_and_counts_bad_messages() -> None:
    processor = EdgeProcessor(RULE, change_filter=None)
    hot = processor.process(encode_reading(reading(0, temperature=36.0)))
    normal = processor.process(encode_reading(reading(1)))
    assert (hot.event, normal.event) == (True, False)
    assert processor.process(b"{broken") is None
    assert processor.process(b'{"device_id": "dev-001"}') is None
    assert processor.process(encode_reading(reading(0, temperature=36.0))) is None  # the same message again
    assert (processor.invalid, processor.duplicates) == (2, 1)


def test_edge_only_never_forwards_and_hybrid_selects() -> None:
    edge = EdgeProcessor(RULE, change_filter=None)
    hybrid = EdgeProcessor(RULE, ChangeFilter(FilterRule(0.5, 2)))
    messages = [encode_reading(reading(seq)) for seq in range(3)]
    assert [edge.process(message).forward for message in messages] == [False, False, False]
    assert [hybrid.process(message).forward for message in messages] == [True, False, False]


class FakeReceipt:
    """Plays the receipt that MQTT returns for a published message."""

    def __init__(self) -> None:
        self.is_confirmed = False
        self.was_waited_for = False

    def is_published(self) -> bool:
        return self.is_confirmed

    def wait_for_publish(self, timeout: float) -> None:
        self.was_waited_for = True


def test_confirmed_messages_are_forgotten() -> None:
    """Otherwise the gateway needs more and more memory, most of all in Cloud-only."""
    receipts = [FakeReceipt() for _ in range(3)]
    sender = CloudSender(publish=lambda payload: receipts[int(payload)])
    sender.send(b"0")
    sender.send(b"1")
    receipts[0].is_confirmed = True
    sender.send(b"2")
    sender.wait_until_confirmed(timeout_s=1)
    assert [receipt.was_waited_for for receipt in receipts] == [False, True, True]
    assert sender.sent == 3
