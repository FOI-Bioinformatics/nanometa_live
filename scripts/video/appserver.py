"""Start the real application against a staged dataset, and stop it."""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator, Sequence

import yaml

from scripts.video import REPO_ROOT
from scripts.video.datasets import StagedDataset

BOOT_TIMEOUT_SECONDS = 90.0
#: Polling interval for recordings. The app's idle default is 60 s, which
#: would leave a staged step on screen for a minute before it is read.
POLL_SECONDS = 3


class RenderError(RuntimeError):
    """A recording that could not be made; the message is for the operator."""


def app_config(results: Path, watchlists: Sequence[str], data_dir: Path) -> dict:
    return {
        "results_output_directory": str(results),
        "watchlist": {
            "enabled": bool(watchlists),
            "builtin": list(watchlists),
            "custom": [],
        },
        # Off the network and out of the developer's real home.
        "offline_mode": True,
        "data_dir": str(data_dir),
        "update_interval_seconds": POLL_SECONDS,
        "idle_update_interval_seconds": POLL_SECONDS,
    }


def free_port() -> int:
    with contextlib.closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _serving(port: int) -> bool:
    with contextlib.closing(socket.socket()) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_until_serving(proc, port: int, log_path: Path,
                       timeout: float = BOOT_TIMEOUT_SECONDS) -> None:
    """Return once the app answers; raise with its log if it does not."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RenderError(
                f"the application exited during start-up (code "
                f"{proc.returncode}):\n{_tail(log_path)}"
            )
        if _serving(port):
            return
        time.sleep(0.5)
    raise RenderError(
        f"the application did not answer on port {port} within "
        f"{timeout:g} s:\n{_tail(log_path)}"
    )


def _tail(log_path: Path, chars: int = 3000) -> str:
    try:
        return log_path.read_text(errors="replace")[-chars:]
    except OSError:
        return "(no application log)"


@contextlib.contextmanager
def running_app(dataset: StagedDataset, watchlists: Sequence[str],
                work_dir: Path) -> Iterator[str]:
    """Run the app in viewer mode on ``dataset``; yields its base URL."""
    home = Path(work_dir) / f".app-{dataset.root.name}"
    home.mkdir(parents=True, exist_ok=True)
    config_path = home / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(app_config(dataset.root, watchlists, home / "data"))
    )
    port = free_port()
    log_path = home / "app.log"
    env = {**os.environ, "NANOMETA_DATA_DIR": str(home / "data"),
           "PYTHONPATH": str(REPO_ROOT)}
    with open(log_path, "w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "nanometa_live.app",
             "--config", str(config_path), "--main_dir", str(dataset.root),
             "--port", str(port)],
            stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(REPO_ROOT),
        )
        try:
            wait_until_serving(proc, port, log_path)
            yield f"http://127.0.0.1:{port}"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
