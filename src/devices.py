"""Simulates the IoT devices: sends the prepared sensor data, every message at its planned time.

One MQTT connection carries the messages of all simulated devices.

Usage: python src/devices.py RUN_FOLDER     (started by run.py)
"""
import csv
import sys
import time
from pathlib import Path

from common import QOS, Reading, connect, device_topic, encode_reading, wait_until
from settings import RunSettings, mark_ready
from workload import WorkloadRow, load_workload

CONFIRM_TIMEOUT_S = 5.0


def make_reading(row: WorkloadRow) -> Reading:
    """The timestamp is taken here, just before sending. Latency is measured from this moment."""
    return Reading(
        device_id=row.device_id, message_id=f"{row.device_id}-{row.seq:06d}", seq=row.seq,
        timestamp=time.time(), temperature=row.temperature, humidity=row.humidity, light=row.light,
    )


def run_devices(folder: Path) -> int:
    """Send all messages of the run. Returns how many the broker did not confirm."""
    settings = RunSettings.load(folder)
    rows = load_workload(settings.workload_file, settings.devices, settings.seconds)
    client = connect("devices", settings.port)
    mark_ready(folder, "devices")

    receipts = []
    with open(folder / "devices.csv", "w", newline="", encoding="utf-8") as file:
        log = csv.writer(file)
        log.writerow(("message_id", "device_id", "seq", "planned_at", "generated_at"))
        for row in rows:
            # Planned from the start time, not "sleep 1 second", so small delays never add up.
            planned_at = settings.start_at + row.send_offset
            wait_until(planned_at)
            reading = make_reading(row)
            receipts.append(client.publish(device_topic(row.device_id), encode_reading(reading), qos=QOS))
            log.writerow((reading.message_id, row.device_id, row.seq, planned_at, reading.timestamp))

    deadline = time.time() + CONFIRM_TIMEOUT_S
    for receipt in receipts:
        receipt.wait_for_publish(timeout=max(0.0, deadline - time.time()))
    unconfirmed = sum(not receipt.is_published() for receipt in receipts)
    client.disconnect()
    client.loop_stop()
    print(f"devices: {len(rows)} messages sent, {unconfirmed} not confirmed")
    return unconfirmed


if __name__ == "__main__":
    sys.exit(1 if run_devices(Path(sys.argv[1])) else 0)
