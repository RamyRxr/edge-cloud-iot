"""Finds and starts the Mosquitto broker with the settings of the project."""
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from common import BROKER_HOST
from settings import ROOT

BROKER_CONFIG = ROOT / "config" / "mosquitto.conf"
DEFAULT_PORT = 1883
START_TIMEOUT_S = 5.0
STOP_TIMEOUT_S = 5.0
# Homebrew and some Linux systems install the broker outside the normal search path.
EXTRA_FOLDERS = ("/opt/homebrew/sbin", "/usr/local/sbin", "/usr/sbin")


def find_broker() -> str:
    names = ["mosquitto", *(f"{folder}/mosquitto" for folder in EXTRA_FOLDERS)]
    for name in names:
        if (path := shutil.which(name)) is not None:
            return path
    raise FileNotFoundError("Mosquitto is not installed, see the README")


def is_listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((BROKER_HOST, port)) == 0


def config_for_port(port: int, folder: Path) -> Path:
    """The project settings, with another port if needed."""
    if port == DEFAULT_PORT:
        return BROKER_CONFIG
    text = BROKER_CONFIG.read_text(encoding="utf-8")
    path = folder / "mosquitto.conf"
    path.write_text(text.replace(f"listener {DEFAULT_PORT} ", f"listener {port} "), encoding="utf-8")
    return path


@contextmanager
def running_broker(port: int = DEFAULT_PORT) -> Iterator[None]:
    """Use the broker that already listens on this port, or start one and stop it afterwards."""
    if is_listening(port):
        yield
        return
    with tempfile.TemporaryDirectory() as folder:
        process = subprocess.Popen([find_broker(), "-c", str(config_for_port(port, Path(folder)))],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.time() + START_TIMEOUT_S
            while not is_listening(port):
                if process.poll() is not None or time.time() > deadline:
                    raise RuntimeError(f"The broker did not start on port {port}")
                time.sleep(0.05)
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=STOP_TIMEOUT_S)
            except subprocess.TimeoutExpired:  # must never block the runs that follow
                process.kill()
                process.wait()
