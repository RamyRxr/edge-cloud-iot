"""Tests of the runner: order of the runs, retries, and the checks that reject a bad run."""
import argparse
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import run
from experiment import (MAX_LINK_LAG_MS, MAX_SEND_LAG_MS, RESULT_FILE, RunFailed, RunPlan, find_problems,
                        link_lag_ms)
from settings import RunSettings, load_config, make_settings

ARCHITECTURES = ["cloud", "edge", "hybrid"]
OPTIONS = argparse.Namespace(port=1883, verbose=False, keep_files=False, force=False)
METRICS = {"latency_mean_ms": 1.0, "throughput_msg_s": 10.0, "delivery_ratio_pct": 100.0, "network_bytes": 0,
           "total_cpu_pct": 1.0}


@pytest.fixture(autouse=True)
def brokers(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Counts the brokers instead of starting them."""
    started = []

    @contextmanager
    def counting_broker(port: int) -> Iterator[None]:
        started.append(port)
        yield

    monkeypatch.setattr(run, "running_broker", counting_broker)
    return started


@pytest.fixture
def executed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the runs that were executed, without really executing them."""
    names = []

    def record(_config: Any, plan: RunPlan, *_: Any) -> dict[str, Any]:
        names.append(plan.name)
        return METRICS

    monkeypatch.setattr(run, "execute", record)
    return names


def test_all_combinations_are_planned_once() -> None:
    config = load_config()
    plans = run.plan_runs(list(config["scenarios"]), config["architectures"], config["seeds"])
    assert len(plans) == len(set(plans)) == 210


def test_each_repetition_starts_with_another_architecture() -> None:
    plans = run.plan_runs(["S1"], ARCHITECTURES, [101, 102, 103])
    assert [plan.architecture for plan in plans[::3]] == ["cloud", "edge", "hybrid"]


@pytest.mark.parametrize("error", [RunFailed("not ready"), KeyError("anything unexpected")])
def test_a_broken_run_is_repeated_and_never_stops_the_night(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception) -> None:
    attempts = []

    def broken(*_: Any) -> None:
        attempts.append(1)
        raise error

    monkeypatch.setattr(run, "execute", broken)
    assert run.run_with_retries({}, RunPlan("S1", "edge", 101), tmp_path, OPTIONS) is False
    assert len(attempts) == run.ATTEMPTS
    assert type(error).__name__ in (tmp_path / "error.txt").read_text()


def test_a_stop_request_is_not_repeated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    attempts = []

    def stopped(*_: Any) -> None:
        attempts.append(1)
        raise SystemExit(143)

    monkeypatch.setattr(run, "execute", stopped)
    with pytest.raises(SystemExit):
        run.run_with_retries({}, RunPlan("S1", "edge", 101), tmp_path, OPTIONS)
    assert len(attempts) == 1


@pytest.mark.parametrize(("arguments", "advice"), [
    (["--all"], "The same command continues with the others."),
    (["--all", "--force"], "Without --force, the same command continues with the others."),
])
def test_stopping_tells_how_to_continue(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                                        arguments: list[str], advice: str) -> None:
    def stopped(*_: Any) -> None:
        raise SystemExit(130)

    for name in ("handle_stop_signals", "write_workloads", "save_environment", "is_listening"):
        monkeypatch.setattr(run, name, lambda *_: None)
    monkeypatch.setattr(run, "run_all", stopped)
    monkeypatch.setattr("sys.argv", ["run.py", *arguments])
    with pytest.raises(SystemExit, match="130"):
        run.main()
    assert f"Stopped. Finished runs are saved. {advice}" in capsys.readouterr().out


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_every_way_to_stop_exits_cleanly(number: signal.Signals) -> None:
    """Ctrl+C, a kill command and a closed terminal."""
    before = {name: signal.getsignal(name) for name in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        signal.signal(number, lambda *_: None)  # without our handler, nothing happens and the test fails
        run.handle_stop_signals()
        with pytest.raises(SystemExit, match=str(128 + number)):
            signal.raise_signal(number)
    finally:
        for name, handler in before.items():
            signal.signal(name, handler)


def test_finished_runs_are_skipped(executed: list[str], tmp_path: Path) -> None:
    plans = run.plan_runs(["S1"], ["cloud", "edge"], [101])
    (tmp_path / "S1_cloud_seed101").mkdir()
    (tmp_path / "S1_cloud_seed101" / RESULT_FILE).touch()
    assert run.run_all({}, plans, tmp_path, OPTIONS) == (1, [])
    assert executed == ["S1_edge_seed101"]


def test_force_repeats_finished_runs(executed: list[str], tmp_path: Path) -> None:
    (tmp_path / "S1_edge_seed101").mkdir()
    (tmp_path / "S1_edge_seed101" / RESULT_FILE).touch()
    options = argparse.Namespace(**{**vars(OPTIONS), "force": True})
    assert run.run_all({}, [RunPlan("S1", "edge", 101)], tmp_path, options) == (0, [])
    assert executed == ["S1_edge_seed101"]


def test_every_run_has_its_own_broker(executed: list[str], brokers: list[int], tmp_path: Path) -> None:
    run.run_all({}, run.plan_runs(["S1"], ARCHITECTURES, [101]), tmp_path, OPTIONS)
    assert len(executed) == len(brokers) == 3


def settings() -> RunSettings:
    config = {**load_config(), "run": {"warmup_s": 0, "duration_s": 1, "drain_s": 1}}
    return make_settings(config, "S1", "edge", 101, port=1883, start_at=0.0)


def good_messages() -> pd.DataFrame:
    return pd.DataFrame({"message_id": [f"m{n}" for n in range(10)], "gateway": 0.1, "decided": 0.1,
                         "forwarded": 0, "status": None, "cloud": None})


def problems(**changes: Any) -> list[str]:
    """What the check says about a correct run with these changes."""
    on_time = pd.Series([0.1, 0.3])
    correct = {"messages": good_messages(), "counts": {"gateway": {"invalid": 0}}, "settings": settings(),
               "send_lag": on_time, "link_lag": on_time}
    return find_problems(**{**correct, **changes})


def test_a_correct_run_has_no_problems() -> None:
    assert problems() == []
    assert problems(messages=SENT) == []
    assert problems(link_lag=pd.Series(dtype=float)) == []  # Edge-only uses no network


SENT = good_messages().assign(forwarded=1, status="delivered", cloud=0.2)


@pytest.mark.parametrize(("change", "message"), [
    ({"messages": good_messages().iloc[1:]}, "9 messages generated instead of 10"),
    ({"messages": good_messages().assign(gateway=None)}, "the gateway missed messages"),
    ({"messages": good_messages().assign(decided=None)}, "the edge left messages undecided"),
    ({"messages": SENT.assign(status=None)}, "a forwarded message has no network record"),
    ({"messages": SENT.assign(cloud=None)}, "a delivered message never reached the cloud"),
    ({"counts": {"gateway": {"invalid": 1}}}, "invalid messages"),
    ({"send_lag": pd.Series([1.0, MAX_SEND_LAG_MS + 1])}, "messages were sent up to 251 ms late"),
    ({"link_lag": pd.Series([MAX_LINK_LAG_MS + 1.0] * 3)}, "the simulated network was 3.0 ms late on average"),
])
def test_bad_runs_are_rejected(change: dict[str, Any], message: str) -> None:
    assert problems(**change) == [message]


def test_only_delivered_messages_show_how_precise_the_network_was(tmp_path: Path) -> None:
    rows = ["message_id,arrives_at,delivered_at,status", "a,10.0,10.002,delivered", "b,11.0,,lost", "c,12.0,12.004,delivered"]
    (tmp_path / "link.csv").write_text("\n".join(rows))
    assert link_lag_ms(tmp_path).tolist() == pytest.approx([2.0, 4.0])
    (tmp_path / "link.csv").write_text(rows[0] + "\n")
    assert link_lag_ms(tmp_path).empty
