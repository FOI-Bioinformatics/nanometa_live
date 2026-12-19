"""Job functions for tests/test_background_job_reaping.py.

They live in a module of their own, with no heavy imports, because a spawned
worker process imports the module that defines its target.
"""

import subprocess
import sys
import time


def sleep_job(key, progress_key, seconds, context):
    """Stand in for a background callback that is still running."""
    time.sleep(seconds)


def job_with_a_subprocess(key, progress_key, pid_file, context):
    """Start a process of its own, record its pid, and keep running."""
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"])
    with open(pid_file, "w") as handle:
        handle.write(str(child.pid))
    time.sleep(120)


def write_worker_flag(path):
    """Record what the loader's worker check says inside a child process."""
    from nanometa_live.core.utils.loader_utils import _in_worker_process

    with open(path, "w") as handle:
        handle.write(str(_in_worker_process()))
