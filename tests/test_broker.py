"""Tests of starting and stopping the broker, with small stand-in programs instead of Mosquitto."""
import socket
import sys
from pathlib import Path

import pytest

import broker

# The shell starts Python, because the first line of a program must not contain a path with spaces ("My Projects").
STUBBORN = """#!/bin/sh
exec "{python}" -c '
import signal, socket, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
server = socket.create_server(("127.0.0.1", {port}))
time.sleep(60)
'
"""


@pytest.fixture
def port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def use_program(monkeypatch: pytest.MonkeyPatch, folder: Path, text: str) -> None:
    program = folder / "stand-in"
    program.write_text(text)
    program.chmod(0o755)
    monkeypatch.setattr(broker, "find_broker", lambda: str(program))


def test_a_broker_that_refuses_to_stop_is_killed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, port: int) -> None:
    """Otherwise one stuck broker would block all following runs."""
    use_program(monkeypatch, tmp_path, STUBBORN.format(python=sys.executable, port=port))
    monkeypatch.setattr(broker, "STOP_TIMEOUT_S", 0.3)
    with broker.running_broker(port):
        assert broker.is_listening(port)
    assert not broker.is_listening(port)


def test_a_broker_that_does_not_start_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, port: int) -> None:
    use_program(monkeypatch, tmp_path, "#!/bin/sh\nexit 1\n")
    with pytest.raises(RuntimeError, match=str(port)), broker.running_broker(port):
        pass


def test_a_broker_that_already_runs_is_used_and_not_stopped(port: int) -> None:
    with socket.create_server(("127.0.0.1", port)):
        with broker.running_broker(port):
            pass
        assert broker.is_listening(port)
