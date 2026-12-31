"""Tests of the comparison between a repeated run and the saved one."""
from pathlib import Path

import pandas as pd
import pytest

import compare
from compare import compare_runs, find_obstacle
from experiment import RESULT_FILE

NAN = float("nan")
LOST = "dev-001-000001"
Changes = dict[str, dict[str, float]]


def save_run(folder: Path, changes: Changes | None = None, count: int = 3, sensor_data: str = "a") -> Path:
    """A finished run of Cloud-only. Its second message was lost, so nobody decided about it."""
    arrived = {"event": 0, "forwarded": 1, "cloud": 0.021}
    lost = {"event": NAN, "forwarded": 1, "cloud": NAN}
    names = [f"dev-001-{number:06d}" for number in range(count)]
    rows = {name: {**(lost if name == LOST else arrived), **(changes or {}).get(name, {})} for name in names}
    folder.mkdir(parents=True)
    table = pd.DataFrame.from_dict(rows, orient="index").reindex(columns=["event", "forwarded", "cloud"])
    table.to_csv(folder / "messages.csv.gz", index_label="message_id")
    pd.DataFrame([{"workload_sha256": sensor_data}]).to_csv(folder / RESULT_FILE, index=False)
    return folder


def test_a_repeated_run_is_the_same_although_its_times_are_different(tmp_path: Path) -> None:
    saved = save_run(tmp_path / "saved")
    new = save_run(tmp_path / "new", {"dev-001-000000": {"cloud": 0.035}})
    same = compare_runs(new, saved)
    assert len(same) == 3 and same.all(axis=None)


def test_the_order_of_the_messages_does_not_matter(tmp_path: Path) -> None:
    saved, new = save_run(tmp_path / "saved"), save_run(tmp_path / "new")
    messages = pd.read_csv(new / "messages.csv.gz")
    messages.iloc[[1, 2, 0]].to_csv(new / "messages.csv.gz", index=False)
    assert compare_runs(new, saved).all(axis=None)


@pytest.mark.parametrize(("change", "question"), [
    ({"event": 1}, "event"), ({"forwarded": 0}, "forwarded"), ({"cloud": NAN}, "arrived")])
def test_another_result_is_found(tmp_path: Path, change: dict[str, float], question: str) -> None:
    saved = save_run(tmp_path / "saved")
    new = save_run(tmp_path / "new", {"dev-001-000002": change})
    same = compare_runs(new, saved)
    assert not same.loc["dev-001-000002", question]
    assert (~same).sum(axis=None) == 1


def test_a_message_that_was_lost_only_once_is_different(tmp_path: Path) -> None:
    saved = save_run(tmp_path / "saved")
    new = save_run(tmp_path / "new", {LOST: {"event": 0, "cloud": 0.021}})
    assert compare_runs(new, saved).loc[LOST].to_dict() == {"event": False, "forwarded": True, "arrived": False}


def test_a_short_run_is_compared_with_the_beginning_of_the_long_one(tmp_path: Path) -> None:
    same = compare_runs(save_run(tmp_path / "short", count=2), save_run(tmp_path / "long", count=5))
    assert list(same.index) == ["dev-001-000000", LOST] and same.all(axis=None)


def test_a_message_that_the_saved_run_does_not_have_is_different(tmp_path: Path) -> None:
    same = compare_runs(save_run(tmp_path / "long", count=3), save_run(tmp_path / "short", count=2))
    assert same.all(axis=1).to_dict() == {"dev-001-000000": True, LOST: True, "dev-001-000002": False}


def test_reasons_against_a_comparison(tmp_path: Path) -> None:
    saved = save_run(tmp_path / "saved")
    stopped = tmp_path / "stopped"
    stopped.mkdir()
    assert find_obstacle(save_run(tmp_path / "new"), saved) is None
    assert "itself" in str(find_obstacle(saved, tmp_path / "new" / ".." / "saved"))
    assert "stopped is missing or unfinished" in str(find_obstacle(stopped, saved))
    assert "nowhere is missing or unfinished" in str(find_obstacle(saved, tmp_path / "nowhere"))
    assert "sensor data" in str(find_obstacle(save_run(tmp_path / "other", sensor_data="b"), saved))


def start(monkeypatch: pytest.MonkeyPatch, *arguments: object) -> int:
    monkeypatch.setattr("sys.argv", ["compare.py", *map(str, arguments)])
    return compare.main()


def test_the_answer_for_one_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                capsys: pytest.CaptureFixture[str]) -> None:
    """It also says how many messages the saved run has, because a short run only repeats a part of it."""
    save_run(tmp_path / "raw" / "S1", count=5)
    monkeypatch.chdir(save_run(tmp_path / "quick" / "S1"))
    assert start(monkeypatch, ".", "--saved", tmp_path / "raw") == 0
    output = capsys.readouterr().out
    assert output.startswith("S1: 3 messages, compared with the 5 messages in ")
    assert output.count("3 of 3 the same") == 3 and "Different" not in output


def test_the_answer_for_several_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                     capsys: pytest.CaptureFixture[str]) -> None:
    """The folder of the results also contains a file about the computer. It is not a run."""
    for name in ("S1", "S2"):
        save_run(tmp_path / "raw" / name)
    save_run(tmp_path / "quick" / "S1")
    save_run(tmp_path / "quick" / "S2", {LOST: {"event": 0, "cloud": 0.021}})
    (tmp_path / "quick" / "environment.json").write_text("{}", encoding="utf-8")
    assert start(monkeypatch, *sorted((tmp_path / "quick").iterdir()), "--saved", tmp_path / "raw") == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "S1: 3 messages, 3 in the saved run, all the same"  # details only where something is different
    assert lines[1].startswith("S2: 3 messages, compared with") and lines[-2] == f"    Different: {LOST}"
    assert lines[-1] == "Runs compared: 2, not compared: 0. Messages: 6, with another result: 1"


def test_a_long_list_of_different_messages_is_shortened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    save_run(tmp_path / "raw" / "S1", count=1)
    assert start(monkeypatch, save_run(tmp_path / "quick" / "S1", count=8), "--saved", tmp_path / "raw") == 1
    last_line = capsys.readouterr().out.splitlines()[-1]
    assert last_line.count("dev-001-") == 5 and last_line.endswith(" and 2 more")


def test_a_run_that_was_not_compared_is_never_a_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    save_run(tmp_path / "raw" / "good")
    good, unknown = save_run(tmp_path / "quick" / "good"), save_run(tmp_path / "quick" / "unknown")
    assert start(monkeypatch, unknown, "--saved", tmp_path / "raw") == 1
    assert capsys.readouterr().out.startswith("unknown: not compared")
    assert start(monkeypatch, good, unknown, "--saved", tmp_path / "raw") == 1
    assert capsys.readouterr().out.endswith("compared: 1, not compared: 1. Messages: 3, with another result: 0\n")


def test_nothing_to_compare_is_not_a_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save_run(tmp_path / "raw" / "S1")
    assert start(monkeypatch, save_run(tmp_path / "quick" / "S1", count=0), "--saved", tmp_path / "raw") == 1
    assert start(monkeypatch, tmp_path / "quick" / "S1" / RESULT_FILE, "--saved", tmp_path / "raw") == 1


def test_the_saved_runs_of_the_report_are_the_default() -> None:
    assert compare.parse_arguments(["results/quick/S1"]).saved == compare.ROOT / "results" / "raw"
