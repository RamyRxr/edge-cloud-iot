"""The edge gateway: receives the messages of all devices.

--mode cloud    only passes messages on, the cloud decides
--mode edge     validates, detects events and decides here, nothing goes to the cloud
--mode hybrid   decides here, then forwards events and real changes to the cloud

Usage: python src/gateway.py --mode MODE RUN_FOLDER     (started by run.py)
"""
import argparse
import csv
import hashlib
import json
import queue
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from paho.mqtt.client import MQTTMessageInfo

from common import (ALL_DEVICES_TOPIC, CLOUD_TOPIC, QOS, EventRule, InvalidMessage, Reading, connect, detect,
                    encode_reading, parse_reading)
from network import Link, LinkRecord, LinkSettings
from settings import FilterRule, RunSettings, mark_ready

MODES = ("cloud", "edge", "hybrid")
GRACE_S = 1.0  # after the last second of data, time for the last messages to come in
CONFIRM_TIMEOUT_S = 5.0
GATEWAY_COLUMNS = ("message_id", "gateway_at", "decided_at", "event", "forwarded")
LINK_COLUMNS = ("message_id", "size_bytes", "queued_at", "sent_at", "arrives_at", "delivered_at", "status")


class ChangeFilter:
    """Selects what Hybrid forwards: events, first readings and real changes.

    A change is measured from the last forwarded value of the device. Otherwise a slow drift
    of many small steps would never be reported.
    """

    def __init__(self, rule: FilterRule) -> None:
        self._rule = rule
        self._last_forwarded: dict[str, Reading] = {}

    def should_forward(self, reading: Reading, event: bool) -> bool:
        last = self._last_forwarded.get(reading.device_id)
        if last is not None and not event and not self._has_changed(last, reading):
            return False
        self._last_forwarded[reading.device_id] = reading
        return True

    def _has_changed(self, last: Reading, reading: Reading) -> bool:
        # round() removes floating-point noise: 23.3 - 22.8 would be 0.49999..., not 0.5
        temperature_change = round(abs(reading.temperature - last.temperature), 6)
        humidity_change = round(abs(reading.humidity - last.humidity), 6)
        return (temperature_change >= self._rule.temperature_change
                or humidity_change >= self._rule.humidity_change)


@dataclass(frozen=True)
class EdgeResult:
    reading: Reading
    event: bool
    decided_at: float
    forward: bool


class EdgeProcessor:
    """Validates, ignores duplicates, detects events and selects what to forward."""

    def __init__(self, rule: EventRule, change_filter: ChangeFilter | None) -> None:
        self._rule = rule
        self._filter = change_filter
        self._seen: set[str] = set()
        self.invalid = 0
        self.duplicates = 0

    def process(self, payload: bytes) -> EdgeResult | None:
        """The result for one message, or None if it is broken or was already processed."""
        try:
            reading = parse_reading(payload)
        except InvalidMessage:
            self.invalid += 1
            return None
        if reading.message_id in self._seen:
            self.duplicates += 1
            return None
        self._seen.add(reading.message_id)
        event = detect(reading, self._rule)
        decided_at = time.time()  # the application result is complete here
        forward = self._filter is not None and self._filter.should_forward(reading, event)
        return EdgeResult(reading, event, decided_at, forward)


def message_key(payload: bytes) -> str:
    """The ID the network simulator uses to choose lost messages. No decision depends on it."""
    try:
        return str(json.loads(payload)["message_id"])
    except (ValueError, KeyError, TypeError):
        return hashlib.sha256(payload).hexdigest()


def network_size(payload: bytes) -> int:
    """Bytes counted for one message: payload and topic, without MQTT and TCP headers."""
    return len(payload) + len(CLOUD_TOPIC)


Handler = Callable[[float, bytes], None]


def make_relay(link: Link, log: Any) -> Handler:
    """Cloud-only: pass every message on, unchanged and unchecked."""
    def relay(arrived_at: float, payload: bytes) -> None:
        message_id = message_key(payload)
        log.writerow((message_id, arrived_at, "", "", 1))
        link.send(message_id, payload, network_size(payload))
    return relay


def make_decider(processor: EdgeProcessor, link: Link | None, log: Any) -> Handler:
    """Edge-only and Hybrid: decide here. Hybrid also forwards selected messages."""
    def decide(arrived_at: float, payload: bytes) -> None:
        result = processor.process(payload)
        if result is None:
            return
        message_id = result.reading.message_id
        log.writerow((message_id, arrived_at, result.decided_at, int(result.event), int(result.forward)))
        if link is not None and result.forward:
            marked = encode_reading(replace(result.reading, event=result.event))
            link.send(message_id, marked, network_size(marked))
    return decide


def serve(settings: RunSettings, inbox: queue.SimpleQueue, handle: Handler, link: Link | None) -> int:
    """Handle messages until all work is done or the run is over. Returns the number of messages."""
    received = 0
    while True:
        now = time.time()
        is_done = now >= settings.measure_to + GRACE_S and inbox.empty() and (link is None or link.is_idle)
        if is_done or now >= settings.stop_at:
            return received
        try:
            arrived_at, payload = inbox.get(timeout=0.1)
        except queue.Empty:
            continue
        received += 1
        handle(arrived_at, payload)


class CloudSender:
    """Publishes messages for the cloud. Remembers only those that the broker has not confirmed yet."""

    def __init__(self, publish: Callable[[bytes], MQTTMessageInfo]) -> None:
        self._publish = publish
        self._unconfirmed: deque[MQTTMessageInfo] = deque()
        self.sent = 0

    def send(self, payload: bytes) -> None:
        while self._unconfirmed and self._unconfirmed[0].is_published():
            self._unconfirmed.popleft()
        self._unconfirmed.append(self._publish(payload))
        self.sent += 1

    def wait_until_confirmed(self, timeout_s: float) -> None:
        for receipt in self._unconfirmed:
            receipt.wait_for_publish(timeout=timeout_s)


def link_settings(settings: RunSettings) -> LinkSettings:
    return LinkSettings(
        delay_s=settings.delay_ms / 1000, loss=settings.loss, bandwidth_bps=settings.bandwidth_bps,
        outage=settings.outage_clock, seed=settings.seed,
    )


def run_gateway(folder: Path, mode: str) -> None:
    settings = RunSettings.load(folder)
    inbox: queue.SimpleQueue[tuple[float, bytes]] = queue.SimpleQueue()
    processor = EdgeProcessor(settings.event_rule,
                              ChangeFilter(settings.hybrid_filter) if mode == "hybrid" else None)
    with (open(folder / "gateway.csv", "w", newline="", encoding="utf-8") as gateway_file,
          open(folder / "link.csv", "w", newline="", encoding="utf-8") as link_file):
        log, link_log = csv.writer(gateway_file), csv.writer(link_file)
        log.writerow(GATEWAY_COLUMNS)
        link_log.writerow(LINK_COLUMNS)

        def record(entry: LinkRecord) -> None:
            trip = entry.transfer
            link_log.writerow((trip.message_id, trip.size_bytes, trip.queued_at, trip.sent_at,
                               trip.arrives_at, entry.delivered_at or "", entry.status))

        # MQTT only puts messages into the inbox. The work happens below, so MQTT never waits.
        client = connect("gateway", settings.port, ALL_DEVICES_TOPIC,
                         lambda payload: inbox.put((time.time(), payload)))
        sender = CloudSender(lambda payload: client.publish(CLOUD_TOPIC, payload, qos=QOS))
        link = None
        if mode != "edge":
            link = Link(link_settings(settings), record=record, stop_at=settings.stop_at, deliver=sender.send)
        handle = make_relay(link, log) if mode == "cloud" else make_decider(processor, link, log)
        mark_ready(folder, "gateway")
        print(f"gateway: ready, mode {mode}", flush=True)

        received = serve(settings, inbox, handle, link)
        if link is not None:
            link.close()

    sender.wait_until_confirmed(CONFIRM_TIMEOUT_S)
    client.disconnect()
    client.loop_stop()
    counts = {"received": received, "invalid": processor.invalid, "duplicates": processor.duplicates}
    (folder / "gateway_counts.json").write_text(json.dumps(counts), encoding="utf-8")
    print(f"gateway: {received} messages received, {sender.sent} delivered to the cloud", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Edge gateway")
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("folder", type=Path)
    arguments = parser.parse_args()
    run_gateway(arguments.folder, arguments.mode)


if __name__ == "__main__":
    main()
