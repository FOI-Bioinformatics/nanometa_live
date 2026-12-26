"""Start the real application against a staged dataset, and stop it."""
from __future__ import annotations

import contextlib
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator, Optional, Sequence

import yaml

from scripts.video import REPO_ROOT
from scripts.video.datasets import RECIPES, StagedDataset

BOOT_TIMEOUT_SECONDS = 90.0
#: Polling interval for recordings. The app's idle default is 60 s, which
#: would leave a staged step on screen for a minute before it is read. Five
#: is the lowest value the Configuration form accepts: with anything lower
#: the form refuses to Apply, and a recording of that form shows an error.
POLL_SECONDS = 5


class RenderError(RuntimeError):
    """A recording that could not be made; the message is for the operator."""


def app_config(results: Optional[Path], watchlists: Sequence[str],
               data_dir: Path) -> dict:
    """The app's config for a recording; ``results=None`` for a state with
    nothing analysed yet."""
    config = {} if results is None else {"results_output_directory": str(results)}
    return {
        **config,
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


def fresh_home(work_dir: Path, name: str) -> Path:
    """An empty home folder for one app instance, replacing any earlier one."""
    home = Path(work_dir) / f".app-{name}"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    return home


def app_env(home: Path) -> dict:
    """Environment for a recording's app: everything it writes stays in
    ``home``, including what it would put under ``~``."""
    return {
        **os.environ,
        "HOME": str(home),
        "NANOMETA_DATA_DIR": str(home / "data"),
        "NANOMETA_PROJECT_DIR": str(home / "project"),
        "PYTHONPATH": str(REPO_ROOT),
    }


@contextlib.contextmanager
def running_app(dataset: StagedDataset, watchlists: Sequence[str],
                work_dir: Path) -> Iterator[str]:
    """Run the app on ``dataset``; yields its base URL.

    A dataset with results is opened in viewer mode. One without (a
    ``viewer=False`` recipe) gets the app as a first-time user meets it.
    """
    home = fresh_home(work_dir, dataset.root.name)
    config_path = home / "config.yaml"
    viewer = RECIPES[dataset.name].viewer
    config_path.write_text(yaml.safe_dump(
        app_config(dataset.root if viewer else None, watchlists, home / "data")))
    command = [sys.executable, "-m", "nanometa_live.app",
               "--config", str(config_path), "--port", "0"]
    if viewer:
        command += ["--main_dir", str(dataset.root)]
    port = free_port()
    log_path = home / "app.log"
    env = app_env(home)
    with open(log_path, "w") as log:
        command[command.index("--port") + 1] = str(port)
        proc = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT, env=env,
            cwd=str(REPO_ROOT),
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
