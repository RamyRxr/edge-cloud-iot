"""Tests of the memory measurement."""
import os
import subprocess
import sys
from types import SimpleNamespace

import psutil
import pytest

from memory import memory_mb


def test_memory_grows_with_the_data_of_a_program() -> None:
    this_program = psutil.Process()
    before = memory_mb(this_program)
    data = os.urandom(50_000_000)
    assert memory_mb(this_program) - before == pytest.approx(len(data) / 1e6, abs=5)


def test_other_systems_use_the_resident_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    process = SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=30_000_000))
    assert memory_mb(process) == 30


def test_a_program_that_has_ended_is_reported() -> None:
    program = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    process = psutil.Process(program.pid)
    program.communicate(b"\n")
    with pytest.raises(psutil.NoSuchProcess):
        memory_mb(process)
