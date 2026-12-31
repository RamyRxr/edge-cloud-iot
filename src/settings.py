"""Settings of all experiments (config/scenarios.yaml) and of one single run (run.json)."""
import json
from dataclasses import asdict, dataclass
from math import inf
from pathlib import Path
from typing import Any

import yaml

from common import EventRule

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config" / "scenarios.yaml"
WORKLOAD_FOLDER = ROOT / "data" / "workloads"
RUN_FILE = "run.json"


def load_config(path: Path = CONFIG_FILE) -> dict[str, Any]:
    with open(path, encoding="utf-8") as file:
        config = yaml.safe_load(file)
    if problems := find_problems(config):
        raise SystemExit("\n".join([f"Please correct {path}:", *problems]))
    return config


def find_problems(config: dict[str, Any]) -> list[str]:
    """Mistakes in the scenarios. Without this check, they would lead to wrong results or unclear errors."""
    devices, duration = config["workload"]["devices"], config["run"]["duration_s"]
    problems = []
    for name, scenario in config["scenarios"].items():
        value = scenario.get  # a missing value is None
        checks = [
            ("devices", value("devices") in range(1, devices + 1), f"a whole number from 1 to {devices}"),
            ("delay_ms", is_number(value("delay_ms"), 0), "0 or a larger number"),
            ("loss", is_number(value("loss"), 0, 1), "a number from 0 to 1, for example 0.05 for 5%"),
            ("bandwidth_bps", is_number(value("bandwidth_bps"), 1), "1 or a larger number"),
            ("outage_s", is_outage(value("outage_s"), duration), f"[start, end] with a start before second {duration}"),
        ]
        problems += [f"{name}: {key} is {value(key)!r}, but it must be {rule}"
                     for key, is_correct, rule in checks if not is_correct]
    return problems


def is_number(value: Any, lowest: float, highest: float = inf) -> bool:
    return isinstance(value, int | float) and lowest <= value <= highest


def is_outage(value: Any, duration: float) -> bool:
    """Nothing, or a start and an end in seconds. After the measured window, an outage would have no effect."""
    if not value:
        return True
    if not isinstance(value, list) or len(value) != 2 or not all(is_number(second, 0) for second in value):
        return False
    begin, end = value
    return begin < min(end, duration)


@dataclass(frozen=True)
class FilterRule:
    """How much a value must change before Hybrid forwards a normal reading."""

    temperature_change: float
    humidity_change: float


@dataclass(frozen=True)
class RunSettings:
    """Everything the programs need to know about one run. Clock times are seconds since 1970."""

    scenario: str
    architecture: str
    seed: int
    devices: int
    delay_ms: float
    loss: float
    bandwidth_bps: int
    outage_s: tuple[float, float] | None  # counted from the start of the measured window
    warmup_s: float
    duration_s: float
    drain_s: float
    port: int
    start_at: float  # clock time at which the warm-up starts
    event_rule: EventRule
    hybrid_filter: FilterRule

    @property
    def seconds(self) -> int:
        """Seconds of sensor data in the run, warm-up included."""
        return round(self.warmup_s + self.duration_s)

    @property
    def measure_from(self) -> float:
        return self.start_at + self.warmup_s

    @property
    def measure_to(self) -> float:
        return self.measure_from + self.duration_s

    @property
    def stop_at(self) -> float:
        """Messages that have not arrived at this moment count as not delivered."""
        return self.measure_to + self.drain_s

    @property
    def outage_clock(self) -> tuple[float, float] | None:
        if self.outage_s is None:
            return None
        begin, end = self.outage_s
        return self.measure_from + begin, self.measure_from + end

    @property
    def workload_file(self) -> Path:
        return WORKLOAD_FOLDER / f"seed_{self.seed}.csv"

    def save(self, folder: Path) -> None:
        (folder / RUN_FILE).write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> "RunSettings":
        data = json.loads((folder / RUN_FILE).read_text(encoding="utf-8"))
        outage = data["outage_s"]
        return cls(**{
            **data,
            "outage_s": tuple(outage) if outage else None,
            "event_rule": EventRule(**data["event_rule"]),
            "hybrid_filter": FilterRule(**data["hybrid_filter"]),
        })


def make_settings(config: dict[str, Any], scenario: str, architecture: str, seed: int,
                  port: int, start_at: float) -> RunSettings:
    """Combine the shared settings and one scenario of the configuration file."""
    network = config["scenarios"][scenario]
    outage = network.get("outage_s")
    return RunSettings(
        scenario=scenario, architecture=architecture, seed=seed, devices=network["devices"],
        delay_ms=network["delay_ms"], loss=network["loss"], bandwidth_bps=network["bandwidth_bps"],
        outage_s=tuple(outage) if outage else None, port=port, start_at=start_at,
        event_rule=EventRule(**config["event_rule"]), hybrid_filter=FilterRule(**config["hybrid_filter"]),
        **config["run"],
    )


def mark_ready(folder: Path, program: str) -> None:
    """Tell the runner that a program is connected and waiting."""
    (folder / f"{program}.ready").touch()
