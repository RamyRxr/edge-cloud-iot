"""Tests of the cloud service: storage and decisions."""
import queue
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from cloud import CloudProcessor, CloudStore, serve
from common import EventRule, Reading, encode_reading

RULE = EventRule(temperature_above=35, humidity_above=80)


def message(seq: int, temperature: float = 25.0, event: bool | None = None) -> bytes:
    return encode_reading(Reading("dev-001", f"dev-001-{seq:06d}", seq, 1000.0 + seq, temperature, 50.0, event=event))


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "cloud.db"


def query(database: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def test_cloud_only_decides_and_stores_messages_and_events(database: Path) -> None:
    store = CloudStore(database)
    processor = CloudProcessor(store, RULE, decides=True)
    for seq, temperature in enumerate((25.0, 36.0, 24.0)):
        processor.process(received_at=2000.0 + seq, payload=message(seq, temperature))
    store.close()
    assert query(database, "SELECT seq, event FROM messages ORDER BY seq") == [(0, 0), (1, 1), (2, 0)]
    assert query(database, "SELECT message_id FROM events") == [("dev-001-000001",)]
    assert query(database, "SELECT COUNT(*) FROM messages WHERE decided_at >= received_at") == [(3,)]


def test_hybrid_keeps_the_decision_of_the_edge(database: Path) -> None:
    store = CloudStore(database)
    processor = CloudProcessor(store, RULE, decides=False)
    processor.process(2000.0, message(0, temperature=36.0, event=True))
    processor.process(2001.0, message(1, temperature=25.0, event=False))
    store.close()
    assert query(database, "SELECT seq, event, decided_at FROM messages ORDER BY seq") == [(0, 1, None), (1, 0, None)]
    assert query(database, "SELECT COUNT(*) FROM events") == [(1,)]


def test_duplicates_are_stored_once_and_counted(database: Path) -> None:
    store = CloudStore(database)
    processor = CloudProcessor(store, RULE, decides=True)
    for _ in range(3):
        processor.process(2000.0, message(0, temperature=36.0))
    processor.process(2001.0, b"broken")
    store.close()
    assert query(database, "SELECT COUNT(*) FROM messages") == [(1,)]
    assert query(database, "SELECT COUNT(*) FROM events") == [(1,)]
    assert (processor.stored, processor.duplicates, processor.invalid) == (1, 2, 1)


def test_statistics_per_device_are_calculated_at_the_end(database: Path) -> None:
    store = CloudStore(database)
    processor = CloudProcessor(store, RULE, decides=True)
    for seq, temperature in enumerate((20.0, 30.0, 40.0)):
        processor.process(2000.0, message(seq, temperature))
    store.close()
    assert query(database, "SELECT device_id, messages, events, min_temperature, avg_temperature, max_temperature "
                           "FROM device_stats") == [("dev-001", 3, 1, 20.0, 30.0, 40.0)]


def test_a_forgotten_cloud_program_ends_by_itself(database: Path) -> None:
    """If the runner is killed, nobody is left to tell the cloud to stop."""
    store = CloudStore(database)
    inbox: queue.SimpleQueue[tuple[float, bytes]] = queue.SimpleQueue()
    inbox.put((2000.0, message(0)))
    started = time.time()
    serve(inbox, CloudProcessor(store, RULE, decides=True), store, threading.Event(), give_up_at=started + 0.2)
    store.close()
    assert time.time() - started < 2
    assert query(database, "SELECT COUNT(*) FROM messages") == [(1,)]
