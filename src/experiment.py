"""Executes one run: starts the programs, watches them, checks the logs and calculates the metrics."""
import hashlib
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import psutil

from common import wait_until
from memory import memory_mb
from metrics import build_message_table, compute_metrics, read_cloud, read_counts, read_link
from network import DELIVERED
from settings import RunSettings, make_settings

SOURCE_FOLDER = Path(__file__).resolve().parent
STARTUP_S = 3.0      # time for all programs to start and connect
EXIT_TIMEOUT_S = 10.0
SETTLE_S = 0.5       # after the gateway stopped, time for the last messages to reach the cloud
MAX_SEND_LAG_MS = 250  # normal is a few ms. More means the computer froze or slept
MAX_LINK_LAG_MS = 2    # average. Normal is 0.2 ms, and the shortest simulated delay is 20 ms
WATCHED = ("gateway", "cloud")
RESULT_FILE = "metrics.csv"  # written last: a run is complete when this file exists
OUTPUT_FILES = ("messages.csv.gz", "resources.csv", RESULT_FILE)
WORKING_FILES = ("devices.csv", "gateway.csv", "link.csv", "cloud.db", "cloud.db-journal",
                 "gateway_counts.json", "cloud_counts.json", "devices.ready", "gateway.ready", "cloud.ready", "devices.log", "gateway.log", "cloud.log")

Programs = dict[str, subprocess.Popen]


class RunFailed(RuntimeError):
    """The run did not work as planned, its numbers must not be used."""


@dataclass(frozen=True)
class RunPlan:
    scenario: str
    architecture: str
    seed: int

    @property
    def name(self) -> str:
        return f"{self.scenario}_{self.architecture}_seed{self.seed}"


def execute(config: dict[str, Any], plan: RunPlan, port: int, folder: Path,
            verbose: bool = False, keep_files: bool = False) -> dict[str, Any]:
    """Do one run in an empty folder and return its metrics."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in (*WORKING_FILES, *OUTPUT_FILES):
        (folder / name).unlink(missing_ok=True)  # leftovers of an interrupted run
    settings = make_settings(config, plan.scenario, plan.architecture, plan.seed, port, time.time() + STARTUP_S)
    settings.save(folder)

    programs: Programs = {}
    try:
        for name in program_names(settings.architecture):
            programs[name] = start_program(name, settings.architecture, folder, verbose)
        wait_for_ready(programs, folder, settings)
        samples = sample_resources(programs, settings)
        wait_for_end(programs, settings)
    finally:
        for process in programs.values():
            if process.poll() is None:
                process.kill()

    metrics = evaluate(settings, folder, samples)
    if not keep_files:
        for name in WORKING_FILES:
            (folder / name).unlink(missing_ok=True)
    return metrics


def program_names(architecture: str) -> tuple[str, ...]:
    """Edge-only runs without the cloud, to prove that it does not need it."""
    return ("gateway", "devices") if architecture == "edge" else ("cloud", "gateway", "devices")


def start_program(name: str, mode: str, folder: Path, verbose: bool) -> subprocess.Popen:
    arguments = [] if name == "devices" else ["--mode", mode]
    command = [sys.executable, str(SOURCE_FOLDER / f"{name}.py"), *arguments, str(folder)]
    if verbose:
        return subprocess.Popen(command)
    with open(folder / f"{name}.log", "w", encoding="utf-8") as log:
        return subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)


def check_programs(programs: Programs) -> None:
    broken = [name for name, process in programs.items() if process.poll() not in (None, 0)]
    if broken:
        raise RunFailed(f"stopped with an error: {', '.join(broken)}")


def wait_for_ready(programs: Programs, folder: Path, settings: RunSettings) -> None:
    while missing := [name for name in programs if not (folder / f"{name}.ready").exists()]:
        check_programs(programs)
        if time.time() >= settings.start_at:
            raise RunFailed(f"not ready in time: {', '.join(missing)}")
        time.sleep(0.05)


def sample_resources(programs: Programs, settings: RunSettings) -> pd.DataFrame:
    """CPU and memory of the gateway and the cloud, once per second inside the measured window."""
    watched = {name: psutil.Process(programs[name].pid) for name in WATCHED if name in programs}
    wait_until(settings.measure_from)
    for process in watched.values():
        process.cpu_percent()  # the first reading has nothing to compare with, so it is ignored
    samples = []
    for second in range(1, round(settings.duration_s) + 1):
        wait_until(settings.measure_from + second)
        check_programs(programs)
        samples.append({"second": second} | {
            key: value for name, process in watched.items() for key, value in (
                (f"{name}_cpu_pct", process.cpu_percent()), (f"{name}_memory_mb", memory_mb(process)))
        })
    columns = ["second", *(f"{name}_{unit}" for name in WATCHED for unit in ("cpu_pct", "memory_mb"))]
    return pd.DataFrame(samples, columns=columns)


def wait_for_end(programs: Programs, settings: RunSettings) -> None:
    """The devices stop first, then the gateway when its work is done, then the cloud."""
    try:
        programs["devices"].wait(timeout=EXIT_TIMEOUT_S)
        programs["gateway"].wait(timeout=settings.stop_at - time.time() + EXIT_TIMEOUT_S)
        if "cloud" in programs:
            time.sleep(SETTLE_S)
            programs["cloud"].terminate()
            programs["cloud"].wait(timeout=EXIT_TIMEOUT_S)
    except subprocess.TimeoutExpired as error:
        raise RunFailed(f"did not stop in time: {error.cmd[1]}") from error
    check_programs(programs)


def evaluate(settings: RunSettings, folder: Path, samples: pd.DataFrame) -> dict[str, Any]:
    """Check the logs, then save the table of all messages, the resource samples and the metrics."""
    cloud = read_cloud(folder, settings)
    link = read_link(folder, settings, cloud)
    messages = build_message_table(folder, settings, link, cloud)
    counts = {name: read_counts(folder, name) for name in WATCHED if (folder / f"{name}_counts.json").exists()}
    send_lag, link_lag = send_lag_ms(folder), link_lag_ms(folder)
    if problems := find_problems(messages, counts, settings, send_lag, link_lag):
        raise RunFailed("; ".join(problems))

    decision_point = "cloud" if settings.architecture == "cloud" else "gateway"
    battery = psutil.sensors_battery()
    metrics = {
        "scenario": settings.scenario, "architecture": settings.architecture, "seed": settings.seed,
        **compute_metrics(messages, link, samples, settings, counts[decision_point]["duplicates"]),
        # Not results, but evidence that the run was fair:
        "send_lag_mean_ms": send_lag.mean(), "send_lag_max_ms": send_lag.max(),
        "link_lag_mean_ms": link_lag.mean(), "link_lag_max_ms": link_lag.max(),
        "workload_sha256": hashlib.sha256(settings.workload_file.read_bytes()).hexdigest()[:16],
        "on_charger": battery is None or bool(battery.power_plugged),
    }
    messages.to_csv(folder / "messages.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    samples.round(3).to_csv(folder / "resources.csv", index=False)
    # Written under another name first: a half-written file must never look like a finished run.
    unfinished = folder / f"{RESULT_FILE}.tmp"
    pd.DataFrame([metrics]).to_csv(unfinished, index=False)
    os.replace(unfinished, folder / RESULT_FILE)
    return metrics


def send_lag_ms(folder: Path) -> pd.Series:
    """How late the simulator sent each message, compared with its plan."""
    devices = pd.read_csv(folder / "devices.csv")
    return (devices["generated_at"] - devices["planned_at"]) * 1000


def link_lag_ms(folder: Path) -> pd.Series:
    """How late the simulated network delivered each message, compared with its plan."""
    link = pd.read_csv(folder / "link.csv", usecols=["arrives_at", "delivered_at"], dtype=float)
    return ((link["delivered_at"] - link["arrives_at"]) * 1000).dropna()  # lost messages were never delivered


def find_problems(messages: pd.DataFrame, counts: dict[str, dict[str, int]], settings: RunSettings,
                  send_lag: pd.Series, link_lag: pd.Series) -> list[str]:
    """Everything that must be true in a correct run, whatever the network does."""
    expected = settings.devices * settings.seconds
    forwarded = messages[messages["forwarded"] == 1]
    checks = {
        f"{len(messages)} messages generated instead of {expected}": len(messages) != expected,
        "the gateway missed messages": messages["gateway"].isna().any(),
        "a forwarded message has no network record": forwarded["status"].isna().any(),
        "a delivered message never reached the cloud":
            messages.loc[messages["status"] == DELIVERED, "cloud"].isna().any(),
        "the edge left messages undecided": settings.architecture != "cloud" and messages["decided"].isna().any(),
        f"messages were sent up to {send_lag.max():.0f} ms late": send_lag.max() > MAX_SEND_LAG_MS,
        f"the simulated network was {link_lag.mean():.1f} ms late on average": link_lag.mean() > MAX_LINK_LAG_MS,
        "invalid messages": any(count["invalid"] for count in counts.values()),
    }
    return [problem for problem, is_present in checks.items() if is_present]
