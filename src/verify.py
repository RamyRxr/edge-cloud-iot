"""Checks the results a second time, on purpose without the code that calculated them.

It reads the raw list of messages of each run and uses only simple Python: no pandas, no
metrics.py, no network.py. If both ways agree, a mistake in the calculations is unlikely.

python src/verify.py            checks results/raw
python src/verify.py --pilot    checks results/pilot
"""
import argparse
import csv
import gzip
import json
import random
import statistics
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
NO_VALUE = (None, "")
CLOCK_TOLERANCE_S = 0.001
MAX_EXTRA_TIME_S = 0.005  # for the real way through the broker into the cloud program
RATE_WINDOW_S = 10

Row = dict[str, Any]


def read_messages(folder: Path) -> list[Row]:
    """All messages of a run. Times are seconds since the start of the measured window."""
    numbers = ("seq", "generated", "gateway", "decided", "event", "forwarded", "queued", "sent", "cloud", "size_bytes")
    with gzip.open(folder / "messages.csv.gz", "rt", encoding="utf-8") as file:
        return [{name: (None if value in NO_VALUE else float(value) if name in numbers else value)
                 for name, value in row.items()} for row in csv.DictReader(file)]


def expected_events(run: Row) -> set[str]:
    """Apply the event rule directly to the sensor data."""
    rule = run["event_rule"]
    with open(ROOT / "data" / "workloads" / f"seed_{run['seed']}.csv", encoding="utf-8") as file:
        return {f"{row['device_id']}-{int(row['seq']):06d}" for row in csv.DictReader(file)
                if float(row["temperature"]) > rule["temperature_above"]
                or float(row["humidity"]) > rule["humidity_above"]}


def most_waiting(messages: list[Row]) -> int:
    """Go through all moments in which a message starts or stops waiting. Counts from the start of the measurement."""
    waited = [row for row in messages if row["sent"] is not None and row["sent"] > row["queued"]]
    moments = sorted([(row["queued"], 1) for row in waited] + [(row["sent"], -1) for row in waited])
    waiting = most = 0
    for moment, change in moments:
        if moment >= 0:
            most = max(most, waiting, waiting + change)
        waiting += change
    return most


def recalculate(messages: list[Row], run: Row) -> dict[str, float]:
    measured = [row for row in messages if row["seq"] >= run["warmup_s"]]
    decided = [row for row in measured if row["decided"] is not None]
    end = run["duration_s"]
    return {
        "generated": len({row["message_id"] for row in measured}),
        "latency_mean_ms": 1000 * sum(row["decided"] - row["generated"] for row in decided) / len(decided),
        "latency_max_ms": 1000 * max(row["decided"] - row["generated"] for row in decided),
        "throughput_msg_s": sum(row["decided"] is not None and 0 <= row["decided"] < end for row in messages) / end,
        "delivery_ratio_pct": 100 * len(decided) / len(measured),
        "network_bytes": sum(row["size_bytes"] for row in messages if row["sent"] is not None and 0 <= row["sent"] < end),
        "largest_buffer": most_waiting(messages),
    }


def fastest_rate_bps(messages: list[Row]) -> float:
    """The most data that really arrived in the cloud within 10 seconds."""
    arrivals: dict[int, float] = {}
    for row in messages:
        if row["cloud"] is not None:
            window = int(row["cloud"] // RATE_WINDOW_S)
            arrivals[window] = arrivals.get(window, 0) + row["size_bytes"] * 8
    return max(arrivals.values(), default=0) / RATE_WINDOW_S


def check_network(messages: list[Row], run: Row) -> list[str]:
    sent = [row for row in messages if row["sent"] is not None]
    lost = {row["message_id"] for row in sent if row["status"] == "lost"}
    # Messages still waiting at the end of the run were neither delivered nor lost.
    planned = {row["message_id"] for row in sent if row["status"] != "undelivered"
               and random.Random(f"{run['seed']}:{row['message_id']}").random() < run["loss"]}
    # The time a message needed on top of its planned sending time and delay
    extra_times = [row["cloud"] - row["sent"] - row["size_bytes"] * 8 / run["bandwidth_bps"] - run["delay_ms"] / 1000
                   for row in sent if row["cloud"] is not None]
    largest_message = max((row["size_bytes"] for row in sent), default=0) * 8 / RATE_WINDOW_S
    checks = {
        "other messages were lost than planned": lost != planned,
        "a message reached the cloud earlier than planned": min(extra_times, default=0) < -CLOCK_TOLERANCE_S,
        "messages reached the cloud later than planned":
            statistics.median(extra_times or [0]) > MAX_EXTRA_TIME_S,
        "the bandwidth limit was exceeded":
            fastest_rate_bps(messages) > run["bandwidth_bps"] * 1.001 + largest_message,
    }
    if run["outage_s"]:
        begin, end = run["outage_s"]
        checks["a message was sent during the outage"] = any(begin <= row["sent"] < end for row in sent)
    return [problem for problem, is_present in checks.items() if is_present]


def check_run(folder: Path) -> list[str]:
    """All problems of one finished run."""
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    with open(folder / "metrics.csv", encoding="utf-8") as file:
        saved = next(csv.DictReader(file))
    messages = read_messages(folder)
    problems = [f"{name}: saved {saved[name]}, recalculated {value}"
                for name, value in recalculate(messages, run).items()
                if abs(float(saved[name]) - value) > 0.001 * max(1, abs(value))]
    events = expected_events(run)
    if any((row["message_id"] in events) != bool(row["event"]) for row in messages if row["decided"] is not None):
        problems.append("a decision was wrong")
    if len(messages) != run["devices"] * (run["warmup_s"] + run["duration_s"]):
        problems.append("messages are missing")
    return problems + check_network(messages, run)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the results with independent code")
    parser.add_argument("--pilot", action="store_true", help="check the rehearsal instead of the results")
    config = yaml.safe_load((ROOT / "config" / "scenarios.yaml").read_text(encoding="utf-8"))
    folder = ROOT / config["pilot_folder" if parser.parse_args().pilot else "results_folder"]

    runs = sorted(file.parent for file in folder.glob("*/metrics.csv"))
    problems = [f"{run.name}: {problem}" for run in runs for problem in check_run(run)]
    print(f"{len(runs)} runs checked, {len(problems)} problems")
    print("\n".join(problems))
    return 1 if problems or not runs else 0


if __name__ == "__main__":
    sys.exit(main())
