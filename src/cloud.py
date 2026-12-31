"""The cloud service: a local program that plays the role of the cloud.

--mode cloud    detects events and decides, then stores the message
--mode hybrid   stores what the edge forwarded, together with the decision of the edge

Everything is saved in SQLite. The runner stops the service with SIGTERM.

Usage: python src/cloud.py --mode MODE RUN_FOLDER     (started by run.py)
"""
import argparse
import json
import queue
import signal
import sqlite3
import threading
import time
from pathlib import Path

from common import CLOUD_TOPIC, EventRule, InvalidMessage, Reading, connect, detect, parse_reading
from settings import RunSettings, mark_ready

COMMIT_EVERY_S = 1.0
REPORT_EVERY_S = 10.0
FORGOTTEN_AFTER_S = 30.0  # after the end of the run. The runner normally stops the cloud long before

TABLES = """
CREATE TABLE messages (
    message_id   TEXT PRIMARY KEY,
    device_id    TEXT NOT NULL,
    seq          INTEGER NOT NULL,
    generated_at REAL NOT NULL,
    received_at  REAL NOT NULL,
    decided_at   REAL,             -- empty in Hybrid: the edge decided
    temperature  REAL NOT NULL,
    humidity     REAL NOT NULL,
    light        REAL,
    event        INTEGER NOT NULL
);
CREATE TABLE events (
    message_id   TEXT PRIMARY KEY,
    device_id    TEXT NOT NULL,
    generated_at REAL NOT NULL,
    temperature  REAL NOT NULL,
    humidity     REAL NOT NULL
);
"""

# The "further analysis" of the cloud: one summary line per device.
DEVICE_STATS = """
CREATE TABLE device_stats AS
SELECT device_id, COUNT(*) AS messages, SUM(event) AS events,
       MIN(temperature) AS min_temperature, AVG(temperature) AS avg_temperature, MAX(temperature) AS max_temperature,
       MIN(humidity) AS min_humidity, AVG(humidity) AS avg_humidity, MAX(humidity) AS max_humidity
FROM messages GROUP BY device_id ORDER BY device_id
"""


class CloudStore:
    """The SQLite database of the cloud."""

    def __init__(self, path: Path) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.executescript(TABLES)

    def add(self, reading: Reading, received_at: float, decided_at: float | None, event: bool) -> bool:
        """Save a message, and its event if there is one. False means the message was already there."""
        cursor = self._connection.execute(
            "INSERT OR IGNORE INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reading.message_id, reading.device_id, reading.seq, reading.timestamp, received_at, decided_at,
             reading.temperature, reading.humidity, reading.light, int(event)),
        )
        is_new = cursor.rowcount == 1
        if is_new and event:
            self._connection.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                (reading.message_id, reading.device_id, reading.timestamp, reading.temperature, reading.humidity),
            )
        return is_new

    def commit(self) -> None:
        self._connection.commit()

    def close(self) -> None:
        self._connection.execute(DEVICE_STATS)
        self._connection.commit()
        self._connection.close()


class CloudProcessor:
    """Checks every message, decides if it is the job of the cloud, and stores the result."""

    def __init__(self, store: CloudStore, rule: EventRule, decides: bool) -> None:
        self._store = store
        self._rule = rule
        self._decides = decides
        self.stored = 0
        self.events = 0
        self.invalid = 0
        self.duplicates = 0

    def process(self, received_at: float, payload: bytes) -> None:
        try:
            reading = parse_reading(payload)
        except InvalidMessage:
            self.invalid += 1
            return
        if self._decides:
            event = detect(reading, self._rule)
            decided_at = time.time()  # the application result is complete here
        else:
            event, decided_at = bool(reading.event), None
        if self._store.add(reading, received_at, decided_at, event):
            self.stored += 1
            self.events += event
        else:
            self.duplicates += 1


def serve(inbox: queue.SimpleQueue, processor: CloudProcessor, store: CloudStore, stop: threading.Event,
          give_up_at: float) -> None:
    """Process messages until the runner asks to stop and the inbox is empty.

    If the runner was killed, nobody asks. Then the service ends by itself at the time "give_up_at".
    """
    next_commit = time.time() + COMMIT_EVERY_S
    next_report = time.time() + REPORT_EVERY_S
    while not (stop.is_set() and inbox.empty()) and time.time() < give_up_at:
        try:
            processor.process(*inbox.get(timeout=0.1))
        except queue.Empty:
            pass
        now = time.time()
        if now >= next_commit:  # saving to disk once per second is much cheaper than once per message
            store.commit()
            next_commit = now + COMMIT_EVERY_S
        if now >= next_report:
            print(f"cloud: {processor.stored} messages stored, {processor.events} events", flush=True)
            next_report = now + REPORT_EVERY_S


def run_cloud(folder: Path, mode: str) -> None:
    settings = RunSettings.load(folder)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda _signal, _frame: stop.set())
    inbox: queue.SimpleQueue[tuple[float, bytes]] = queue.SimpleQueue()
    store = CloudStore(folder / "cloud.db")
    processor = CloudProcessor(store, settings.event_rule, decides=mode == "cloud")
    client = connect("cloud", settings.port, CLOUD_TOPIC, lambda payload: inbox.put((time.time(), payload)))
    mark_ready(folder, "cloud")
    print(f"cloud: ready, mode {mode}", flush=True)

    serve(inbox, processor, store, stop, give_up_at=settings.stop_at + FORGOTTEN_AFTER_S)

    client.disconnect()
    client.loop_stop()
    store.close()
    counts = {"stored": processor.stored, "events": processor.events,
              "invalid": processor.invalid, "duplicates": processor.duplicates}
    (folder / "cloud_counts.json").write_text(json.dumps(counts), encoding="utf-8")
    print(f"cloud: {processor.stored} messages stored, {processor.events} events, "
          f"{processor.duplicates} duplicates, {processor.invalid} invalid", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Cloud service")
    parser.add_argument("--mode", choices=("cloud", "hybrid"), required=True)
    parser.add_argument("folder", type=Path)
    arguments = parser.parse_args()
    run_cloud(arguments.folder, arguments.mode)


if __name__ == "__main__":
    main()
