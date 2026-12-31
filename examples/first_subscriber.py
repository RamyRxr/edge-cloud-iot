"""The smallest useful MQTT subscriber: prints every sensor message it receives.

Run it first, then run first_publisher.py in a second terminal. Stop it with Ctrl+C.
"""
import json
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode

BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
TOPIC = "iot/devices/+/telemetry"  # "+" matches any single device


def on_connect(client: mqtt.Client, userdata: Any, flags: mqtt.ConnectFlags,
               reason_code: ReasonCode, properties: Properties | None) -> None:
    """Called when the broker answers. Subscribing here also covers reconnections."""
    print(f"Connected: {reason_code}. Waiting for messages...", flush=True)
    client.subscribe(TOPIC, qos=1)


def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
    """Called once for every message."""
    reading = json.loads(message.payload)
    print(f"{message.topic}: {reading['temperature']} °C, {reading['humidity']} %", flush=True)


def main() -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER_HOST, BROKER_PORT)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


if __name__ == "__main__":
    main()
