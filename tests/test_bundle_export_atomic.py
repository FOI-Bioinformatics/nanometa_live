"""An exported bundle is complete or absent, and an export can be cancelled.

Plan 4f, Task 2 (spec decisions 4, 5 and 6; defects D1, D2, D4):

- the archive is written as ``.<name>.<random>.partial`` in the destination
  folder, fsynced and renamed over ``<name>`` only after ``tarfile`` closed
  it without error; any failure or cancel removes the partial file, so a
  file carrying a bundle's name is always a finished bundle;
- an existing destination file is refused (``BundleExists``) before any
  work unless ``replace`` is true;
- ``cancelled`` is asked between staging steps, per container image, per
  pre-warm scenario, per tar member and before the rename, and a running
  child process is ended through ``run_child`` (SIGTERM, then SIGKILL after
  ``CHILD_GRACE_S``).
"""

import ast
import errno
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow import bundle_children
from nanometa_live.core.workflow import bundle_manager as bundle_manager_module
from nanometa_live.core.workflow.bundle_children import run_child
from nanometa_live.core.workflow.bundle_manager import (
    BundleCancelled,
    BundleExists,
    BundleManager,
)

pytestmark = pytest.mark.unit

_POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="process groups and signals are POSIX"
)


@pytest.fixture(autouse=True)
def _no_tool_probes():
    """The completing env sweep spawns a real nextflow run and the manifest
    probes tool versions (a JVM start each); neither is under test here."""
    with patch.object(
        BundleManager, "_materialise_all_module_envs",
        return_value=(True, "ok", 0),
    ), patch.object(
        BundleManager, "_collect_tool_versions", return_value={},
    ), patch.object(
        BundleManager, "_detect_container_runtime", return_value=None,
    ):
        yield


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    genomes = home / "genomes"
    genomes.mkdir(parents=True, exist_ok=True)
    for i in range(6):
        (genomes / f"{i}.fasta").write_text(f">g{i}\nACGT\n")
    return home


def _leftovers(folder: Path):
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".partial"))


def _export(tmp_path, out, **kwargs):
    return BundleManager().export_bundle(
        str(out), config={"kraken_db": ""},
        nanometa_home=str(_home(tmp_path)), **kwargs,
    )


def test_the_archive_appears_only_when_complete(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    original_add = tarfile.TarFile.add
    calls = {"n": 0}

    def failing_add(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("simulated failure while writing")
        return original_add(self, *args, **kwargs)

    with patch.object(tarfile.TarFile, "add", failing_add):
        with pytest.raises(RuntimeError, match="simulated failure"):
            _export(tmp_path, out)

    assert not out.exists()
    assert _leftovers(dest) == []

    # Without the fault the archive appears under its name and is whole.
    result = _export(tmp_path, out)
    assert result.path == out
    with tarfile.open(out, "r:gz") as tar:
        names = tar.getnames()
    assert "manifest.json" in names
    assert _leftovers(dest) == []


def test_an_existing_bundle_is_refused_unless_replace(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    out.write_bytes(b"an older bundle")
    messages = []

    with patch.object(BundleManager, "_collect_tool_versions") as versions:
        with pytest.raises(BundleExists) as excinfo:
            _export(tmp_path, out, progress_cb=messages.append)
    assert excinfo.value.path == out
    assert str(excinfo.value) == (
        f"A file named bundle.tar.gz already exists in {dest}. "
        "Choose another name or replace it."
    )
    # Refused before any work: no staging message, no manifest built.
    assert messages == []
    versions.assert_not_called()
    assert out.read_bytes() == b"an older bundle"

    result = _export(tmp_path, out, replace=True)
    assert result.path == out
    assert tarfile.is_tarfile(str(out))
    assert _leftovers(dest) == []



def test_a_name_collision_of_the_partial_file_removes_nothing(tmp_path):
    """The partial name is random; should it name a file already there (a
    concurrent export drawing the same name), that file is not this
    export's to remove."""
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    other = dest / ".bundle.tar.gz.00000000.partial"
    other.write_bytes(b"another export's partial file")
    with patch.object(bundle_manager_module.secrets, "token_hex",
                      return_value="00000000"):
        with pytest.raises(FileExistsError):
            _export(tmp_path, out)
    assert other.read_bytes() == b"another export's partial file"
    assert not out.exists()

def test_a_full_disk_keeps_the_existing_bundle(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    out.write_bytes(b"the bundle that worked")

    def full_disk(self, *args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    with patch.object(tarfile.TarFile, "add", full_disk):
        with pytest.raises(OSError) as excinfo:
            _export(tmp_path, out, replace=True)
    assert excinfo.value.errno == errno.ENOSPC
    assert out.read_bytes() == b"the bundle that worked"
    assert _leftovers(dest) == []


def test_cancel_between_steps_raises_and_leaves_nothing(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    messages = []

    with patch.object(tarfile.TarFile, "add") as add:
        with pytest.raises(BundleCancelled):
            _export(tmp_path, out, progress_cb=messages.append,
                    cancelled=lambda: bool(messages))
    assert messages and messages[0].startswith("Staging data directories")
    add.assert_not_called()
    assert not out.exists()
    assert _leftovers(dest) == []


def test_cancel_is_checked_while_the_archive_is_written(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    original_addfile = tarfile.TarFile.addfile
    written = {"n": 0}

    def counting_addfile(self, *args, **kwargs):
        written["n"] += 1
        return original_addfile(self, *args, **kwargs)

    with patch.object(tarfile.TarFile, "addfile", counting_addfile):
        with pytest.raises(BundleCancelled):
            _export(tmp_path, out, cancelled=lambda: written["n"] >= 3)
    # The cancel was seen at the next member, not at the end of the archive.
    assert written["n"] == 3
    assert not out.exists()
    assert _leftovers(dest) == []


def test_cancel_before_the_rename_leaves_nothing(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    out = dest / "bundle.tar.gz"
    messages = []
    state = {"closed": False}
    original_close = tarfile.TarFile.close

    def noting_close(self):
        original_close(self)
        state["closed"] = True

    with patch.object(tarfile.TarFile, "close", noting_close):
        with pytest.raises(BundleCancelled):
            _export(tmp_path, out, progress_cb=messages.append,
                    cancelled=lambda: state["closed"])
    assert not out.exists()
    assert _leftovers(dest) == []


@_POSIX_ONLY
def test_cancel_ends_the_running_child_and_leaves_nothing(tmp_path):
    start = time.monotonic()
    with pytest.raises(BundleCancelled):
        run_child(["sleep", "60"], timeout=120, capture_output=True,
                  cancelled=lambda: time.monotonic() - start > 1)
    # The cancel is asked for after 1 s and answered within one poll.
    assert time.monotonic() - start < 2.0

    # A child that ignores SIGTERM is killed after the grace period, and
    # so is the grandchild that holds its output pipe open (it inherits the
    # ignored SIGTERM).
    pid_file = tmp_path / "pid"
    sleep_pid_file = tmp_path / "sleep_pid"
    script = (f"echo $$ > {pid_file}; trap '' TERM; "
              f"sleep 60 & echo $! > {sleep_pid_file}; wait")
    with patch.object(bundle_children, "CHILD_GRACE_S", 0.5):
        start = time.monotonic()
        with pytest.raises(BundleCancelled):
            run_child(["sh", "-c", script], timeout=120, capture_output=True,
                      cancelled=lambda: time.monotonic() - start > 1)
        elapsed = time.monotonic() - start
    assert elapsed < 3.5
    for pid in (int(pid_file.read_text()), int(sleep_pid_file.read_text())):
        assert _gone(pid), f"process {pid} outlived the cancel"


def _gone(pid: int, wait_s: float = 3.0) -> bool:
    """True once ``pid`` no longer exists (an orphan is reaped by init a
    moment after it dies, so allow for that)."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


@_POSIX_ONLY
def test_run_child_always_starts_its_own_session():
    with pytest.raises(ValueError):
        run_child(["true"], timeout=10, start_new_session=False)
    done = run_child(
        [sys.executable, "-c", "import os; print(os.getsid(0))"],
        timeout=30, capture_output=True, text=True, check=True)
    assert int(done.stdout) != os.getsid(0)


def test_run_child_takes_input_as_subprocess_run_does():
    done = run_child(["cat"], timeout=10, input="sample data\n",
                     capture_output=True, text=True, check=True)
    assert done.stdout == "sample data\n"
    with pytest.raises(ValueError):
        run_child(["cat"], timeout=10, input="x", stdin=subprocess.DEVNULL)


def test_a_cancel_before_the_start_starts_nothing(tmp_path):
    marker = tmp_path / "ran"
    with pytest.raises(BundleCancelled):
        run_child(["touch", str(marker)], timeout=10, cancelled=lambda: True)
    assert not marker.exists()


def test_run_child_behaves_like_subprocess_run(tmp_path):
    done = run_child(["sh", "-c", "echo out; echo err >&2; exit 3"],
                     timeout=10, capture_output=True, text=True)
    assert isinstance(done, subprocess.CompletedProcess)
    assert done.returncode == 3
    assert done.stdout == "out\n"
    assert done.stderr == "err\n"
    assert done.args == ["sh", "-c", "echo out; echo err >&2; exit 3"]

    with pytest.raises(subprocess.CalledProcessError) as failed:
        run_child(["sh", "-c", "exit 2"], timeout=10, check=True,
                  capture_output=True)
    assert failed.value.returncode == 2

    ok = run_child(["sh", "-c", "pwd"], timeout=10, capture_output=True,
                   text=True, cwd=str(tmp_path), check=True)
    assert Path(ok.stdout.strip()).resolve() == tmp_path.resolve()

    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_child(["sleep", "30"], timeout=0.6, capture_output=True)
    assert time.monotonic() - start < 3

    with pytest.raises(FileNotFoundError):
        run_child(["no-such-command-nanometa"], timeout=5)


# The export's child processes that can run for minutes to an hour: each
# must go through run_child so that a cancel ends it. Version probes (short,
# no cancel) may keep subprocess.run.
_CHILD_SITES = (
    "_pull_one_docker_image",
    "_pull_one_singularity_image",
    "_run_env_materialise_workflow",
    "_run_pre_warm_scenario",
)


def test_every_child_process_of_the_export_goes_through_run_child():
    source = Path(BundleManager.__module__.replace(".", "/") + ".py")
    path = Path(__file__).resolve().parent.parent / source
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in _CHILD_SITES:
            calls = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
            names = {ast.unparse(c.func) for c in calls}
            found[node.name] = names
    assert set(found) == set(_CHILD_SITES)
    for name, called in found.items():
        assert not {n for n in called
                    if n.endswith("subprocess.run") or n.endswith("Popen")
                    or n in ("run", "sp.run")}, (
            f"{name} starts a child process without run_child: {called}")
        assert "run_child" in called, f"{name} does not call run_child"
        # The cancel reaches the child.
        node = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == name)
        child_calls = [c for c in ast.walk(node) if isinstance(c, ast.Call)
                       and ast.unparse(c.func) == "run_child"]
        assert all(any(k.arg == "cancelled" for k in c.keywords)
                   for c in child_calls), f"{name} does not pass cancelled"


def test_dash_states_an_existing_bundle(tmp_path):
    from nanometa_live.app.tabs.preparation_helpers import _run_export

    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "bundle.tar.gz").write_bytes(b"an older bundle")
    alert = _run_export({"kraken_db": ""}, filename="bundle.tar.gz",
                        directory=str(dest), pre_warm=False)
    assert alert.color == "danger"
    assert alert.children == (
        f"A file named bundle.tar.gz already exists in {dest}. "
        "Choose another name or replace it."
    )
    assert (dest / "bundle.tar.gz").read_bytes() == b"an older bundle"


def test_the_command_line_states_an_existing_bundle(tmp_path, capsys,
                                                   monkeypatch):
    from nanometa_live.cli import prepare as cli

    monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
    cfg = tmp_path / "config.yaml"
    cfg.write_text("analysis_name: t\nkraken_db: ''\n")
    out = tmp_path / "bundle.tar.gz"
    out.write_bytes(b"an older bundle")

    class Args:
        config = str(cfg)
        db = None
        project = str(tmp_path / "project")
        pre_warm = False
        no_pre_warm = True
        containerization = "conda"
        pipeline = None
        target_platform = None
        home = str(tmp_path / "home")
        output = str(out)

    with pytest.raises(SystemExit) as exc:
        cli._export(Args())
    assert exc.value.code == 1
    # The command line offers the replace it can do (--replace).
    assert (f"A file named bundle.tar.gz already exists in {tmp_path}. "
            "Choose another name or use --replace to replace it."
            ) in capsys.readouterr().err
    assert out.read_bytes() == b"an older bundle"


def test_a_verify_can_be_cancelled_and_leaves_nothing(tmp_path):
    """verify_bundle asks ``cancelled`` per extracted member and before its
    checks (plan 4f, Task 7): a cancel raises BundleCancelled and only the
    temporary extraction folder, which is removed, was written."""
    out = tmp_path / "bundle.tar.gz"
    _export(tmp_path, out)
    before = sorted(p.name for p in tmp_path.iterdir())
    asked = []

    def cancelled():
        asked.append(1)
        return len(asked) > 2

    with pytest.raises(BundleCancelled):
        BundleManager().verify_bundle(str(out), cancelled=cancelled)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    report = BundleManager().verify_bundle(str(out))
    assert "manifest" in report
