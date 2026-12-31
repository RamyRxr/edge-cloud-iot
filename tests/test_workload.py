"""Tests of the generated sensor data."""
from pathlib import Path

import pytest

from settings import load_config
from workload import WorkloadRow, generate_workload, load_workload, save_workload

CONFIG = load_config()["workload"]
SECONDS = 70


@pytest.fixture(scope="module")
def rows() -> list[WorkloadRow]:
    return generate_workload(CONFIG, seed=101, devices=100, seconds=SECONDS)


def test_same_seed_gives_identical_files(tmp_path: Path) -> None:
    for name in ("first.csv", "second.csv"):
        save_workload(tmp_path / name, generate_workload(CONFIG, seed=101, devices=20, seconds=SECONDS))
    assert (tmp_path / "first.csv").read_bytes() == (tmp_path / "second.csv").read_bytes()


def test_other_seed_gives_other_data() -> None:
    assert generate_workload(CONFIG, 101, 5, SECONDS) != generate_workload(CONFIG, 102, 5, SECONDS)


def test_file_is_read_back_unchanged(tmp_path: Path, rows: list[WorkloadRow]) -> None:
    save_workload(tmp_path / "data.csv", rows)
    assert load_workload(tmp_path / "data.csv", devices=100) == rows


def test_small_scenarios_use_the_first_devices(tmp_path: Path, rows: list[WorkloadRow]) -> None:
    save_workload(tmp_path / "data.csv", rows)
    assert load_workload(tmp_path / "data.csv", devices=10) == generate_workload(CONFIG, 101, 10, SECONDS)


def test_every_device_sends_once_per_second(rows: list[WorkloadRow]) -> None:
    assert len(rows) == 100 * SECONDS
    assert len({(row.device_id, row.seq) for row in rows}) == len(rows)
    assert all(row.seq <= row.send_offset < row.seq + 1 for row in rows)


def test_rows_are_in_sending_order_and_spread_over_the_second(rows: list[WorkloadRow]) -> None:
    offsets = [row.send_offset for row in rows]
    assert offsets == sorted(offsets)
    first_second = [row.send_offset for row in rows if row.seq == 0]
    assert min(first_second) < 0.1 and max(first_second) > 0.9


def test_values_stay_in_range_and_move_slowly(rows: list[WorkloadRow]) -> None:
    rounding = 0.1001  # values are rounded to one decimal
    for field, name in (("temperature", "temperature"), ("humidity", "humidity")):
        limits = CONFIG[name]
        for number in range(1, 101):
            device = [getattr(row, field) for row in rows if row.device_id == f"dev-{number:03d}"]
            assert limits["min"] <= min(device) and max(device) <= limits["max"]
            assert all(abs(b - a) <= limits["max_step"] + rounding for a, b in zip(device, device[1:]))


def test_every_tenth_device_starts_close_to_the_limits(rows: list[WorkloadRow]) -> None:
    first = {row.device_id: row for row in rows if row.seq == 0}
    hotspots = {name for name, row in first.items() if row.temperature >= 32.9}
    assert hotspots == {f"dev-{number:03d}" for number in range(10, 101, 10)}


def test_a_file_in_use_is_never_half_written(tmp_path: Path, rows: list[WorkloadRow]) -> None:
    """Another program may read the file while it is written again."""
    path = tmp_path / "seed.csv"
    save_workload(path, rows)
    with open(path, encoding="utf-8") as reader:
        save_workload(path, rows[:10])
        assert len(reader.readlines()) == len(rows) + 1  # still sees the complete old file
    assert [file.name for file in tmp_path.iterdir()] == ["seed.csv"]
