"""Short experiments with the real programs and real brokers, all at the same time.

Every case has its own broker, so the cases cannot disturb each other.
"""
import math
import shutil
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import experiment
from broker import running_broker
from compare import compare_runs
from experiment import RESULT_FILE, RunPlan, execute
from network import LOST, LinkPlanner, LinkSettings
from settings import ROOT, load_config
from verify import check_run
from workload import write_workloads

pytestmark = pytest.mark.integration

WARMUP_S, DURATION_S = 1, 4
OUTAGE_S = (1.0, 2.5)
CASES = {
    "cloud": ("S1", "cloud"), "edge": ("S1", "edge"), "hybrid": ("S1", "hybrid"),
    "medium": ("S2", "edge"), "large": ("S3", "edge"),
    "delay": ("S4", "cloud"), "loss": ("S5", "cloud"), "bandwidth": ("S6", "cloud"),
    "outage": ("S7", "cloud"),
}
Results = dict[str, tuple[dict[str, Any], pd.DataFrame, Path]]


def short_config() -> dict[str, Any]:
    config = load_config()
    outage = {**config["scenarios"]["S7"], "outage_s": list(OUTAGE_S)}
    return {**config, "run": {"warmup_s": WARMUP_S, "duration_s": DURATION_S, "drain_s": 3},
            "scenarios": {**config["scenarios"], "S7": outage}}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory) -> Results:
    write_workloads(load_config(), [101])
    config = short_config()
    folders = {name: tmp_path_factory.mktemp(name) for name in CASES}

    def run_case(name: str) -> tuple[dict[str, Any], pd.DataFrame, Path]:
        folder = folders[name]
        for leftover in ("cloud.db", "cloud.db-journal", "messages.csv.gz", "metrics.csv"):
            (folder / leftover).write_text("from a run that was stopped")
        port = free_port()
        with running_broker(port):
            metrics = execute(config, RunPlan(*CASES[name], seed=101), port, folder, keep_files=True)
        return metrics, pd.read_csv(folder / "messages.csv.gz"), folder

    with pytest.MonkeyPatch.context() as patch, ThreadPoolExecutor(len(CASES)) as pool:
        patch.setattr(experiment, "MAX_LINK_LAG_MS", 50)  # so many programs at once may slow each other down
        return dict(zip(CASES, pool.map(run_case, CASES)))


@pytest.mark.parametrize(("case", "devices"), [("edge", 10), ("medium", 50), ("large", 100)])
def test_every_device_sends_one_message_per_second(results: Results, case: str, devices: int) -> None:
    metrics, messages, _ = results[case]
    assert metrics["generated"] == devices * DURATION_S
    assert messages["device_id"].nunique() == devices
    gaps = messages.sort_values(["device_id", "seq"]).groupby("device_id")["generated"].diff().dropna()
    assert gaps.between(0.9, 1.1).all()


def test_cloud_only_decides_in_the_cloud(results: Results) -> None:
    metrics, messages, folder = results["cloud"]
    assert metrics["delivery_ratio_pct"] == 100
    assert (messages["decided"] >= messages["cloud"]).all()
    assert pd.read_csv(folder / "gateway.csv")["decided_at"].isna().all()  # the gateway decided nothing
    assert 20 <= metrics["latency_mean_ms"] < 60


def test_edge_only_works_without_the_cloud(results: Results) -> None:
    metrics, messages, folder = results["edge"]
    assert not (folder / "cloud.db").exists()
    assert metrics["delivery_ratio_pct"] == 100
    assert metrics["network_bytes"] == 0 and messages["cloud"].isna().all()
    assert metrics["latency_mean_ms"] < 20


def test_hybrid_decides_locally_and_forwards_a_selection(results: Results) -> None:
    metrics, messages, _ = results["hybrid"]
    assert metrics["delivery_ratio_pct"] == 100
    assert metrics["latency_mean_ms"] < 20
    assert 0 < metrics["forwarded"] < metrics["generated"]
    assert metrics["network_bytes"] < results["cloud"][0]["network_bytes"]
    assert (messages.loc[messages["event"] == 1, "forwarded"] == 1).all()  # no event is filtered out


def test_all_architectures_find_the_same_events(results: Results) -> None:
    events = [results[name][1].set_index("message_id")["event"].to_dict() for name in ("cloud", "edge", "hybrid")]
    assert sum(events[0].values()) > 0
    assert events[0] == events[1] == events[2]


def test_high_latency_is_measured_once(results: Results) -> None:
    assert 200 <= results["delay"][0]["latency_mean_ms"] < 240


def test_exactly_the_planned_messages_are_lost(results: Results) -> None:
    metrics, messages, _ = results["loss"]
    planner = LinkPlanner(LinkSettings(0.02, 0.05, 1_000_000, None, seed=101))
    planned = {message_id for message_id in messages["message_id"] if planner.plan(message_id, 1, 0).lost}
    assert set(messages.loc[messages["status"] == LOST, "message_id"]) == planned
    assert messages.set_index("message_id").loc[sorted(planned), "decided"].isna().all()
    assert 90 < metrics["delivery_ratio_pct"] < 99


def test_bandwidth_limit_is_respected(results: Results) -> None:
    metrics, messages, _ = results["bandwidth"]
    largest_message = messages["size_bytes"].max()
    assert 0.9 * 64_000 / 8 * DURATION_S <= metrics["network_bytes"] <= 64_000 / 8 * DURATION_S + largest_message
    assert metrics["delivery_ratio_pct"] < 100  # the link is too slow for all messages


def test_nothing_arrives_during_the_outage_and_everything_after(results: Results) -> None:
    metrics, messages, _ = results["outage"]
    already_on_the_way = 0.05
    assert not messages["cloud"].between(OUTAGE_S[0] + already_on_the_way, OUTAGE_S[1]).any()
    assert metrics["delivery_ratio_pct"] == 100
    assert metrics["largest_buffer"] == pytest.approx(150, abs=15)  # 1.5 s x 100 messages per second
    assert 0 < metrics["recovery_s"] < 2


def test_resources_are_measured(results: Results) -> None:
    cloud, edge = results["cloud"][0], results["edge"][0]
    assert cloud["cloud_memory_mb"] > 5 and cloud["gateway_memory_mb"] > 5
    assert edge["cloud_memory_mb"] == 0 and math.isnan(edge["recovery_s"])


@pytest.mark.parametrize("case", CASES)
def test_the_independent_check_agrees(results: Results, case: str) -> None:
    assert check_run(results[case][2]) == []


@pytest.mark.parametrize(("column", "value"), [("latency_mean_ms", 1.0), ("network_bytes", 5)])
def test_the_independent_check_finds_wrong_numbers(results: Results, tmp_path: Path, column: str, value: float) -> None:
    folder = shutil.copytree(results["cloud"][2], tmp_path / "changed")
    pd.read_csv(folder / "metrics.csv").assign(**{column: value}).to_csv(folder / "metrics.csv", index=False)
    assert column in " ".join(check_run(folder))


def test_the_independent_check_finds_wrong_decisions(results: Results, tmp_path: Path) -> None:
    folder = shutil.copytree(results["edge"][2], tmp_path / "changed")
    messages = pd.read_csv(folder / "messages.csv.gz")
    messages.assign(event=1 - messages["event"]).to_csv(folder / "messages.csv.gz", index=False)
    assert "a decision was wrong" in check_run(folder)


def test_the_independent_check_finds_a_slow_network(results: Results, tmp_path: Path) -> None:
    folder = shutil.copytree(results["delay"][2], tmp_path / "changed")
    messages = pd.read_csv(folder / "messages.csv.gz")
    messages.assign(cloud=messages["cloud"] + 0.02).to_csv(folder / "messages.csv.gz", index=False)
    assert "messages reached the cloud later than planned" in check_run(folder)


@pytest.mark.parametrize("case", [name for name in CASES if name != "bandwidth"])
def test_a_repeated_run_has_the_same_result_as_the_saved_one(results: Results, case: str) -> None:
    """Not S6: there, messages are still waiting when a short run ends, but the long run delivers them."""
    saved = ROOT / "results" / "raw" / RunPlan(*CASES[case], seed=101).name
    if not (saved / RESULT_FILE).exists():
        pytest.skip("the saved runs are not in results/raw at the moment, see README.md")
    _, messages, folder = results[case]
    same = compare_runs(folder, saved)
    assert len(same) == len(messages) and same.all(axis=None)
