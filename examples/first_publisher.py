"""The smallest useful MQTT publisher: sends three sensor messages as JSON."""
import json
import time

import paho.mqtt.client as mqtt

BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
DEVICE_ID = "dev-001"


def main() -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(BROKER_HOST, BROKER_PORT)
    client.loop_start()  # handles the network in the background

    for seq, temperature in enumerate((24.5, 24.8, 36.1)):
        message = {
            "device_id": DEVICE_ID,
            "message_id": f"{DEVICE_ID}-{seq:06d}",
            "timestamp": time.time(),
            "temperature": temperature,
            "humidity": 55.0,
        }
        receipt = client.publish(f"iot/devices/{DEVICE_ID}/telemetry", json.dumps(message), qos=1)
        receipt.wait_for_publish(timeout=5)  # QoS 1: wait until the broker confirms
        print(f"Sent {message['message_id']}, confirmed: {receipt.is_published()}")
        time.sleep(0.2)

    client.disconnect()
    client.loop_stop()


if __name__ == "__main__":
    main()
