"""Summarizes the runs: checks that nothing is missing, then writes tables and graphs.

python src/analyze.py            reads results/raw, writes results/summary and graphs
python src/analyze.py --pilot    reads results/pilot and writes everything into that folder
"""
import argparse
import math
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from charts import NAMES, draw_all
from experiment import RESULT_FILE, RunPlan
from run import plan_runs
from settings import ROOT, load_config

COMBINATION = ["scenario", "architecture"]
SERIES_COLUMNS = ["scenario", "architecture", "seed", "time", "value"]
NOT_METRICS = [*COMBINATION, "seed", "workload_sha256", "on_charger"]
TIME_STEP_S = 0.25
# Title, metric, decimals, divided by
TABLES = [
    ("Latency, average (ms)", "latency_mean_ms", 1, 1),
    ("Latency, 95th percentile (ms)", "latency_p95_ms", 1, 1),
    ("Throughput (messages per second)", "throughput_msg_s", 1, 1),
    ("Delivery ratio (%)", "delivery_ratio_pct", 2, 1),
    ("Detected events", "events", 1, 1),
    ("Data sent to the cloud (kB in 60 s)", "network_bytes", 1, 1000),
    ("Messages forwarded to the cloud", "forwarded", 0, 1),
    ("Forwarded messages that arrived (%)", "forwarded_delivery_pct", 2, 1),
    ("Age of a message when it reaches the cloud (ms)", "cloud_arrival_mean_ms", 1, 1),
    ("CPU of the gateway (%)", "gateway_cpu_pct", 2, 1),
    ("CPU of the cloud (%)", "cloud_cpu_pct", 2, 1),
    ("Memory of the gateway (MB)", "gateway_memory_mb", 1, 1),
    ("Memory of the cloud (MB)", "cloud_memory_mb", 1, 1),
    ("Most messages waiting in the gateway", "largest_buffer", 0, 1),
    ("Recovery time after the outage (s)", "recovery_s", 2, 1),
]


def load_runs(folder: Path) -> pd.DataFrame:
    files = sorted(folder.glob(f"*/{RESULT_FILE}"))
    if not files:
        raise FileNotFoundError(f"No finished runs in {folder}. Start them with src/run.py")
    return pd.concat([pd.read_csv(file) for file in files], ignore_index=True)


def find_gaps(runs: pd.DataFrame, plans: list[RunPlan]) -> list[str]:
    """Everything that would make the comparison incomplete or unfair."""
    found = Counter(zip(runs["scenario"], runs["architecture"], runs["seed"]))
    counts = {plan.name: found[(plan.scenario, plan.architecture, plan.seed)] for plan in plans}
    gaps = [f"{name}: {f'found {count} times' if count else 'missing'}" for name, count in counts.items() if count != 1]
    data_versions = runs.groupby(["scenario", "seed"])["workload_sha256"].nunique()
    gaps += [f"{scenario} seed {seed}: the architectures received different data"
             for (scenario, seed), versions in data_versions.items() if versions > 1]
    if not runs["on_charger"].all():
        gaps.append(f"{(~runs['on_charger'].astype(bool)).sum()} runs were made on battery")
    return gaps


def summarize(runs: pd.DataFrame) -> pd.DataFrame:
    """One line per scenario and architecture: average and sample standard deviation of every metric.

    "count" is the number of runs with a value. Recovery time, for example, only exists in S7.
    """
    metrics = [column for column in runs.columns if column not in NOT_METRICS]
    groups = runs.groupby(COMBINATION)
    statistics = groups[metrics].agg(["mean", "std", "count"])
    statistics.columns = [f"{metric}_{statistic}" for metric, statistic in statistics.columns]
    statistics.insert(0, "runs", groups.size())
    return statistics.reset_index()


def format_table(summary: pd.DataFrame, title: str, metric: str, decimals: int, divisor: float = 1) -> str:
    """A Markdown table for the report, so that no number has to be copied by hand."""
    def cell(row: pd.Series) -> str:
        mean, deviation = row[f"{metric}_mean"] / divisor, row[f"{metric}_std"] / divisor
        if pd.isna(mean):
            return "n/a"
        known, runs = row[f"{metric}_count"], row["runs"]
        return (f"{mean:.{decimals}f}" + ("" if pd.isna(deviation) else f" ± {deviation:.{decimals}f}")
                + ("" if known == runs else f" ({known} of {runs} runs)"))

    architectures = [name for name in NAMES if name in set(summary["architecture"])]
    cells = {(row["scenario"], row["architecture"]): cell(row) for _, row in summary.iterrows()}
    lines = [f"**{title}**", "", "| Scenario | " + " | ".join(NAMES[name] for name in architectures) + " |",
             "|---" * (len(architectures) + 1) + "|"]
    lines += [f"| {scenario} | " + " | ".join(cells.get((scenario, name), "missing") for name in architectures) + " |"
              for scenario in sorted(summary["scenario"].unique())]
    return "\n".join(lines) + "\n"


def make_tables(summary: pd.DataFrame, gaps: list[str], tables: list[tuple] = TABLES) -> str:
    """All tables as one text. Problems come first, so that nobody can overlook them."""
    note = "Average ± standard deviation of all repetitions. Created by `src/analyze.py`.\n"
    warning = "\n".join(["**These results are not complete:**", "", *(f"- {gap}" for gap in gaps), ""])
    return "\n".join([note, *([warning] if gaps else []), *(format_table(summary, *table) for table in tables)])


def waiting_over_time(messages: pd.DataFrame, times: Iterable[float]) -> pd.Series:
    """How many messages waited in the gateway at each moment. A message that is just leaving still counts."""
    waited = messages[messages["sent"] > messages["queued"]]
    return pd.Series([((waited["queued"] <= time) & (waited["sent"] >= time)).sum() for time in times])


def latency_per_second(messages: pd.DataFrame, duration_s: int) -> pd.Series:
    """The median latency of the messages generated in each second, in seconds.

    A message without a decision counts as infinitely late. So there is no value for a second
    in which most messages never received a decision.
    """
    measured = messages[messages["generated"] >= 0]
    latency = (measured["decided"] - measured["generated"]).fillna(math.inf)
    medians = latency.groupby(measured["generated"].astype(int)).median()
    return medians.where(medians < math.inf).reindex(range(duration_s))


def series_of_all_runs(folder: Path, scenarios: list[str], times: list[float],
                       calculate: Callable[[pd.DataFrame], pd.Series]) -> pd.DataFrame:
    """Calculate one line over time for every finished run of these scenarios."""
    parts = []
    for run_folder in sorted(file.parent for file in folder.glob(f"*/{RESULT_FILE}")):
        scenario, architecture, seed = run_folder.name.split("_")
        if scenario in scenarios:
            values = calculate(pd.read_csv(run_folder / "messages.csv.gz"))
            parts.append(pd.DataFrame({"scenario": scenario, "architecture": architecture, "seed": seed,
                                       "time": times, "value": values.to_numpy()}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=SERIES_COLUMNS)


def draw_graphs(summary: pd.DataFrame, runs_folder: Path, config: dict[str, Any], folder: Path) -> list[str]:
    duration_s, drain_s = config["run"]["duration_s"], config["run"]["drain_s"]
    moments = [step * TIME_STEP_S for step in range(int((duration_s + drain_s) / TIME_STEP_S) + 1)]
    waiting = series_of_all_runs(runs_folder, ["S7"], moments, lambda messages: waiting_over_time(messages, moments))
    latency = series_of_all_runs(runs_folder, ["S6", "S7"], list(range(duration_s)),
                                 lambda messages: latency_per_second(messages, duration_s))
    return draw_all(summary, waiting, latency, tuple(config["scenarios"]["S7"]["outage_s"]), folder)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize the runs and draw the graphs")
    parser.add_argument("--pilot", action="store_true", help="use the rehearsal instead of the results")
    options = parser.parse_args()
    config = load_config()
    runs_folder = ROOT / config["pilot_folder" if options.pilot else "results_folder"]
    summary_folder = runs_folder / "summary" if options.pilot else ROOT / "results" / "summary"
    graphs_folder = runs_folder / "graphs" if options.pilot else ROOT / "graphs"
    seeds = config["seeds"][:1] if options.pilot else config["seeds"]

    runs = load_runs(runs_folder)
    gaps = find_gaps(runs, plan_runs(list(config["scenarios"]), config["architectures"], seeds))
    for gap in gaps:
        print(f"PROBLEM: {gap}")
    summary = summarize(runs)
    summary_folder.mkdir(parents=True, exist_ok=True)
    runs.to_csv(summary_folder / "all_runs.csv", index=False)
    summary.to_csv(summary_folder / "summary.csv", index=False)
    (summary_folder / "tables.md").write_text(make_tables(summary, gaps), encoding="utf-8")
    graphs = draw_graphs(summary, runs_folder, config, graphs_folder)

    print(f"{len(runs)} runs summarized in {summary_folder}")
    print(f"{len(graphs)} graphs saved in {graphs_folder}")
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
