"""Tests of the check that finds mistakes in the configuration file."""
from pathlib import Path
from typing import Any

import pytest
import yaml

from settings import CONFIG_FILE, load_config


def save_config_with(folder: Path, changes: dict[str, Any]) -> Path:
    """A copy of the real configuration in which some values of S7 are different."""
    config = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    scenarios = {**config["scenarios"], "S7": {**config["scenarios"]["S7"], **changes}}
    file = folder / "scenarios.yaml"
    file.write_text(yaml.safe_dump({**config, "scenarios": scenarios}), encoding="utf-8")
    return file


@pytest.mark.parametrize("changes", [
    {"loss": 5},                 # meant as 5%, but it would lose every message
    {"loss": "5%"},
    {"loss": None},
    {"devices": 200},            # there is sensor data for 100 devices
    {"devices": 0},
    {"devices": 10.5},
    {"delay_ms": -20},
    {"bandwidth_bps": 0},
    {"outage_s": [50, 20]},
    {"outage_s": [70, 80]},      # after the measured window, so it would have no effect
    {"outage_s": [20]},
    {"outage_s": 30},
    {"outage_s": "20-50"},
    {"outage_s": ["20", "50"]},
])
def test_a_wrong_value_stops_the_program_with_a_message(tmp_path: Path, changes: dict[str, Any]) -> None:
    file = save_config_with(tmp_path, changes)
    with pytest.raises(SystemExit) as stopped:
        load_config(file)
    message = str(stopped.value)
    assert str(file) in message
    assert f"S7: {next(iter(changes))}" in message


@pytest.mark.parametrize("changes", [
    {"devices": 1, "delay_ms": 0, "loss": 1, "bandwidth_bps": 1, "outage_s": [0, 0.5]},
    {"outage_s": [59, 90]},
    {"outage_s": None},          # no outage
    {"outage_s": []},
])
def test_other_correct_values_are_accepted(tmp_path: Path, changes: dict[str, Any]) -> None:
    assert load_config(save_config_with(tmp_path, changes))["scenarios"]["S7"].items() >= changes.items()
