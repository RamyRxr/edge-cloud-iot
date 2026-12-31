"""Shared by every program: message format, event rule, MQTT connection and precise waiting."""
import json
import math
import os
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

BROKER_HOST = "127.0.0.1"
ALL_DEVICES_TOPIC = "iot/devices/+/telemetry"
CLOUD_TOPIC = "iot/cloud/telemetry"
QOS = 1  # "at least once", the same in every experiment
MAX_UNCONFIRMED = 1000  # messages that may wait for their confirmation at the same time
CONNECT_TIMEOUT_S = 5.0


class InvalidMessage(ValueError):
    """The message is not valid JSON or a field is missing or wrong."""


@dataclass(frozen=True)
class EventRule:
    temperature_above: float
    humidity_above: float


@dataclass(frozen=True)
class Reading:
    """One measurement of one device."""

    device_id: str
    message_id: str
    seq: int
    timestamp: float
    temperature: float
    humidity: float
    light: float | None = None
    event: bool | None = None  # set by the edge on messages forwarded in Hybrid mode


NUMBER = (int, float)
REQUIRED_FIELDS = {
    "device_id": str, "message_id": str, "seq": int,
    "timestamp": NUMBER, "temperature": NUMBER, "humidity": NUMBER,
}
OPTIONAL_FIELDS = {"light": NUMBER, "event": bool}


def device_topic(device_id: str) -> str:
    return f"iot/devices/{device_id}/telemetry"


def detect(reading: Reading, rule: EventRule) -> bool:
    """The only event rule of the project. The gateway and the cloud both call this function."""
    return reading.temperature > rule.temperature_above or reading.humidity > rule.humidity_above


def encode_reading(reading: Reading) -> bytes:
    """Turn a reading into compact JSON. Empty optional fields are left out."""
    fields = {name: value for name, value in vars(reading).items() if value is not None}
    return json.dumps(fields, separators=(",", ":")).encode()


def parse_reading(payload: bytes) -> Reading:
    """Read and check one message. Raises InvalidMessage with the reason."""
    try:
        data = json.loads(payload)
    except ValueError as error:  # also covers text that is not UTF-8
        raise InvalidMessage(f"not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise InvalidMessage("not a JSON object")
    for field, kind in REQUIRED_FIELDS.items():
        if field not in data:
            raise InvalidMessage(f"missing field: {field}")
        if not _is_valid(data[field], kind):
            raise InvalidMessage(f"wrong value in field: {field}")
    for field, kind in OPTIONAL_FIELDS.items():
        if data.get(field) is not None and not _is_valid(data[field], kind):
            raise InvalidMessage(f"wrong value in field: {field}")
    return Reading(**{field: data.get(field) for field in (*REQUIRED_FIELDS, *OPTIONAL_FIELDS)})


def _is_valid(value: Any, kind: type | tuple[type, ...]) -> bool:
    if isinstance(value, bool):  # Python counts True as the number 1, we do not
        return kind is bool
    if isinstance(value, str):
        return kind is str and value != ""
    try:
        return isinstance(value, kind) and math.isfinite(value)
    except OverflowError:  # an integer too large to be a measurement
        return False


def wait_until(moment: float) -> None:
    """Sleep until a clock time (seconds since 1970).

    macOS wakes programs late to save power, sometimes by half of the time they wanted to sleep.
    Sleeping only half of the time left, again and again, can therefore never miss the moment by much.
    """
    while (left := moment - time.time()) > 0:
        time.sleep(left if left < 0.0005 else left / 2)


def connect(name: str, port: int, topic: str | None = None,
            on_payload: Callable[[bytes], None] | None = None) -> mqtt.Client:
    """Connect to the broker and subscribe to the topic, if given. Returns when both are done."""
    ready = threading.Event()

    def on_socket_open(client: mqtt.Client, userdata: Any, sock: socket.socket) -> None:
        # Send small messages at once. By default TCP may hold them back to group them.
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def on_connect(client: mqtt.Client, userdata: Any, flags: mqtt.ConnectFlags,
                   reason_code: ReasonCode, properties: Properties | None) -> None:
        if reason_code.is_failure:
            print(f"{name}: the broker refused the connection ({reason_code})", file=sys.stderr, flush=True)
        elif topic is None:
            ready.set()
        else:
            client.subscribe(topic, qos=QOS)

    def on_subscribe(client: mqtt.Client, userdata: Any, mid: int,
                     reason_codes: list[ReasonCode], properties: Properties | None) -> None:
        ready.set()

    def on_disconnect(client: mqtt.Client, userdata: Any, flags: mqtt.DisconnectFlags,
                      reason_code: ReasonCode, properties: Properties | None) -> None:
        if reason_code.is_failure:
            print(f"{name}: lost the connection to the broker ({reason_code})", file=sys.stderr, flush=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{name}-{os.getpid()}")
    client.max_inflight_messages_set(MAX_UNCONFIRMED)
    client.max_queued_messages_set(0)  # 0 = no limit
    client.on_socket_open = on_socket_open
    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_disconnect = on_disconnect
    if on_payload is not None:
        client.on_message = lambda _client, _userdata, message: on_payload(message.payload)
    client.connect(BROKER_HOST, port)
    client.loop_start()  # network traffic runs in a background thread
    if not ready.wait(CONNECT_TIMEOUT_S):
        raise ConnectionError(f"{name}: no answer from the broker on port {port}")
    return client
