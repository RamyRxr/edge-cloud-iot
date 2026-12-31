"""Generates the sensor data. The same seed always gives exactly the same file.

The file is replayed for the three architectures, so they are compared on identical data.

Usage: python src/workload.py     writes one file per seed to data/workloads/
"""
import csv
import os
import random
from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from typing import Any

from common import Reading, detect
from settings import WORKLOAD_FOLDER, EventRule, load_config

SENSORS = ("temperature", "humidity", "light")


@dataclass(frozen=True)
class WorkloadRow:
    device_id: str
    seq: int
    send_offset: float  # seconds after the start of the run
    temperature: float
    humidity: float
    light: int


def generate_workload(config: dict[str, Any], seed: int, devices: int, seconds: int) -> list[WorkloadRow]:
    """One reading per second for every device, in sending order."""
    rows = [row for number in range(1, devices + 1) for row in _device_rows(config, seed, number, seconds)]
    return sorted(rows, key=lambda row: (row.send_offset, row.device_id))


def _device_rows(config: dict[str, Any], seed: int, number: int, seconds: int) -> list[WorkloadRow]:
    device_id = f"dev-{number:03d}"
    # Every device has its own generator, so adding devices never changes the data of the others.
    rng = random.Random(f"{seed}:{device_id}")
    phase = rng.randrange(1_000_000) / 1_000_000  # where in each second this device sends
    start = "hotspot_start" if number % config["hotspot_every"] == 0 else "normal_start"
    series = [_walk(rng, config[sensor], start, seconds) for sensor in SENSORS]
    return [
        WorkloadRow(device_id, seq, round(seq + phase, 6), round(temperature, 1), round(humidity, 1), round(light))
        for seq, (temperature, humidity, light) in enumerate(zip(*series))
    ]


def _walk(rng: random.Random, limits: dict[str, Any], start: str, seconds: int) -> list[float]:
    """A value that moves by small random steps and never leaves its range."""
    value = rng.uniform(*limits[start])
    values = []
    for _ in range(seconds):
        values.append(value)
        step = rng.uniform(-limits["max_step"], limits["max_step"])
        value = min(limits["max"], max(limits["min"], value + step))
    return values


def save_workload(path: Path, rows: Iterable[WorkloadRow]) -> None:
    """Written under another name and then renamed, so other programs never see half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(unfinished, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(field.name for field in fields(WorkloadRow))
        writer.writerows(astuple(row) for row in rows)
    os.replace(unfinished, path)


def load_workload(path: Path, devices: int, seconds: int | None = None) -> list[WorkloadRow]:
    """Read the rows of the first devices, and only the first seconds if given."""
    with open(path, newline="", encoding="utf-8") as file:
        rows = [
            WorkloadRow(line["device_id"], int(line["seq"]), float(line["send_offset"]),
                        float(line["temperature"]), float(line["humidity"]), int(line["light"]))
            for line in csv.DictReader(file)
        ]
    return [
        row for row in rows
        if int(row.device_id.removeprefix("dev-")) <= devices and (seconds is None or row.seq < seconds)
    ]


def write_workloads(config: dict[str, Any], seeds: Iterable[int]) -> None:
    """Write the file of every seed. Writing it again gives the same content."""
    seconds = round(config["run"]["warmup_s"] + config["run"]["duration_s"])
    for seed in seeds:
        rows = generate_workload(config["workload"], seed, config["workload"]["devices"], seconds)
        save_workload(WORKLOAD_FOLDER / f"seed_{seed}.csv", rows)


def main() -> None:
    config = load_config()
    rule = EventRule(**config["event_rule"])
    write_workloads(config, config["seeds"])
    for seed in config["seeds"]:
        rows = load_workload(WORKLOAD_FOLDER / f"seed_{seed}.csv", config["workload"]["devices"])
        readings = [Reading(row.device_id, "-", row.seq, 0, row.temperature, row.humidity) for row in rows]
        events = sum(detect(reading, rule) for reading in readings)
        print(f"seed {seed}: {len(rows)} readings, {events} events ({100 * events / len(rows):.1f}%)")


if __name__ == "__main__":
    main()
