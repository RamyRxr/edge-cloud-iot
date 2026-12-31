"""Tests of the message format, the event rule and the precise wait."""
import json
import time

import pytest

import common
from common import EventRule, InvalidMessage, Reading, detect, encode_reading, parse_reading, wait_until

RULE = EventRule(temperature_above=35, humidity_above=80)
VALID = {
    "device_id": "dev-001", "message_id": "dev-001-000000", "seq": 0,
    "timestamp": 1000.5, "temperature": 25.0, "humidity": 50.0,
}


def reading(temperature: float = 25.0, humidity: float = 50.0) -> Reading:
    return Reading("dev-001", "dev-001-000000", 0, 1000.5, temperature, humidity)


@pytest.mark.parametrize(("temperature", "humidity", "expected"), [
    (25.0, 50.0, False),
    (35.0, 50.0, False),  # exactly on the limit is not an event
    (35.1, 50.0, True),
    (25.0, 80.0, False),  # exactly on the limit is not an event
    (25.0, 81.0, True),
    (36.0, 85.0, True),
])
def test_event_rule_at_its_limits(temperature: float, humidity: float, expected: bool) -> None:
    assert detect(reading(temperature, humidity), RULE) is expected


def test_encoded_reading_is_read_back_unchanged() -> None:
    original = Reading("dev-007", "dev-007-000042", 42, 1798000000.123, 36.4, 58.2, light=410, event=True)
    assert parse_reading(encode_reading(original)) == original


def test_optional_fields_are_left_out_when_empty() -> None:
    assert set(json.loads(encode_reading(reading()))) == set(VALID)


@pytest.mark.parametrize("payload", [
    b"not json",
    b"\xff\xfe",
    b"[1, 2, 3]",
    json.dumps({**VALID, "temperature": "hot"}).encode(),
    json.dumps({**VALID, "humidity": True}).encode(),
    json.dumps({**VALID, "temperature": float("nan")}).encode(),
    json.dumps({**VALID, "message_id": ""}).encode(),
])
def test_broken_messages_are_rejected(payload: bytes) -> None:
    with pytest.raises(InvalidMessage):
        parse_reading(payload)


@pytest.mark.parametrize("field", sorted(VALID))
def test_every_required_field_is_checked(field: str) -> None:
    incomplete = {name: value for name, value in VALID.items() if name != field}
    with pytest.raises(InvalidMessage, match=field):
        parse_reading(json.dumps(incomplete).encode())


class LateClock:
    """Wakes every sleeper as late as macOS did in the worst measurement: half of the time, at most 10 ms."""

    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds + min(seconds / 2, 0.010)


@pytest.mark.parametrize("seconds", [0.001, 0.010, 0.020, 0.200, 5.0])
def test_wait_until_is_precise_even_if_every_sleep_ends_late(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    clock = LateClock()
    monkeypatch.setattr(common, "time", clock)
    moment = clock.now + seconds
    wait_until(moment)
    assert 0 <= clock.now - moment < 0.0003


def test_wait_until_is_precise() -> None:
    lateness = []
    for _ in range(20):
        deadline = time.time() + 0.02
        wait_until(deadline)
        lateness.append(time.time() - deadline)
    assert min(lateness) >= 0
    assert sorted(lateness)[10] < 0.002  # the typical wait is less than 2 ms late


def test_wait_until_a_past_moment_returns_at_once() -> None:
    before = time.time()
    wait_until(before - 5)
    assert time.time() - before < 0.01
