"""
Nextflow workflow manager for Nanometa Live.

This module provides a clean interface to the nanometanf Nextflow pipeline,
handling configuration, execution, and monitoring. It replaces the Snakemake
workflow manager while maintaining a compatible interface.
"""

import csv
import os
import json
import shutil
import signal
import time
import glob
import logging
import subprocess
import threading
import re
import yaml
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

from nanometa_live.core.config.parameter_mapping import (
    create_nextflow_params,
    create_nextflow_config,
    pop_launch_warnings,
    validate_nanometanf_params
)
from nanometa_live.core.utils import task_names
from nanometa_live.core.workflow.pipeline_compat import check_pipeline_compatibility


def _mtime_or_zero(path: str) -> float:
    """File mtime, or 0.0 when the file vanished between glob and stat."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def parse_pipeline_source(
    source: str, default_repo: str = "foi-bioinformatics/nanometanf",
) -> Tuple[str, Optional[str]]:
    """Translate a ``pipeline_source`` config value into what ``nextflow run``
    takes: ``(project, revision)``.

    ``remote:<branch>`` and the bare ``master`` / ``dev`` forms name the
    upstream repository plus a ``-r`` revision; ``local:<path>`` and bare
    paths are the project with no revision. Every launcher must go through
    this: the on-demand validator placed the config value in argv verbatim,
    so a default install ran ``nextflow run remote:dev``, which is not a
    project name, and on-demand validation failed on every default install
    (field audit 2026-10-28, H4).
    """
    source = (source or "").strip()

    if source.startswith("remote:"):
        # Remote repository with branch specification
        branch = source.split(":", 1)[1] if ":" in source else "master"
        return default_repo, branch or "master"

    if source.startswith("local:"):
        # Local filesystem path with explicit prefix - strip the prefix
        local_path = source.split(":", 1)[1]
        if not os.path.isdir(local_path):
            logging.warning(
                f"Local pipeline path '{local_path}' not found. "
                f"Attempting to use anyway."
            )
        return local_path, None

    if os.path.isdir(source):
        # Local filesystem path (no prefix)
        return source, None

    if source in ("master", "dev"):
        return default_repo, source

    # Assume it's a local path (may not exist yet)
    logging.warning(
        f"Pipeline source '{source}' not found as directory. "
        f"Treating as local path."
    )
    return source, None


class NextflowManager:
    """Manages Nextflow pipeline execution and monitoring for nanometanf."""

    # Default remote repository
    DEFAULT_REMOTE_REPO = "foi-bioinformatics/nanometanf"

    def __init__(self, data_dir: str, pipeline_source: str = "remote:dev"):
        """
        Initialize the Nextflow manager.

        Args:
            data_dir: Base directory for storing data, logs, and work files
            pipeline_source: Pipeline source specification. Options:
                - "remote:dev" - GitHub repo, dev branch (default; active development)
                - "remote:master" - GitHub repo, master branch (legacy default branch)
                - "local:/path/to/nanometanf" - Local filesystem path
                - "/path/to/nanometanf" - Local filesystem path (no prefix)
            Note: the upstream FOI-Bioinformatics/nanometanf repository
            does not have a "main" branch; use "remote:dev" or
            "remote:master" instead.
        """
        self.data_dir = data_dir
        self.log_dir = os.path.join(data_dir, "logs")
        self.work_dir = os.path.join(data_dir, "work")
        self.params_file_path = None
        self.config_file_path = None
        self.execution_lock = threading.Lock()
        self.running = False
        self.process = None
        self.monitor_thread = None

        # Pipeline source configuration
        self.pipeline_source = pipeline_source

        # Run configuration stored by setup() for use in _run_workflow()
        self._run_config: Optional[Dict[str, Any]] = None

        self._last_trace_status = {}
        # Wall-clock time of the most recent launch. GENERATE_SNAPSHOT_STATS
        # files older than this belong to a previous run in the same outdir
        # (Continue, or an Archive that left them behind) and must not be
        # counted as this run's processed files (round-4 audit, H36:
        # "Files processed: 105 / 63").
        self._launched_at: Optional[float] = None
        # Trace-parser drift detection: log an unrecognised status value or a
        # missing-column header only once each, not on every poll.
        self._trace_unknown_statuses: set = set()
        self._trace_header_warned = False
        # This run's execution trace: start() points it at the run's
        # pipeline_info/ (see _run_trace_path); the data-dir default is the fallback.
        self.trace_path = self._default_trace_path()

        # Status dictionary matching SnakemakeManager interface
        self.status = {
            "running": False,
            "processes_complete": 0,
            "processes_running": 0,
            "processes_failed": 0,
            "total_processes": 0,
            "files_processed": 0,
            "current_batch": 0,
            "last_updated": None,
            "errors": [],
            "nextflow_pid": None,
            # Nextflow's own exit code, set when the process ends. None while
            # running. It is the authority on whether the RUN succeeded: with
            # errorStrategy 'ignore' (conf/error_isolation.config) individual
            # tasks may be FAILED in the trace while the run completes and
            # exits 0.
            "exit_code": None,
            # Labels of tasks the trace reports as FAILED/ABORTED, e.g.
            # "FLYE (barcode16)", so an isolated failure can be named.
            "failed_tasks": [],
            # Stage-level tracking for dashboard display
            "stages": [],  # List of {"name": str, "status": str, "count": int, "duration": str}
            "current_stage": None,  # Name of the currently active stage
            "stage_progress": {}  # {"STAGE_NAME": {"completed": N, "running": N, "failed": N}}
        }

        # Create directory structure
        os.makedirs(self.log_dir, exist_ok=True)
        os.makedirs(self.work_dir, exist_ok=True)

        logging.info(f"NextflowManager initialized with data_dir: {data_dir}")
        logging.info(f"Pipeline source: {pipeline_source}")

    def _check_docker_available(self) -> Tuple[bool, str]:
        """
        Check if Docker is available and running.

        Returns:
            Tuple of (available: bool, message: str)
        """
        try:
            result = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode != 0:
                # Docker is installed but daemon may not be running
                if "Cannot connect to the Docker daemon" in result.stderr:
                    return False, "Docker daemon is not running. Please start Docker Desktop."
                elif "permission denied" in result.stderr.lower():
                    return False, "Docker permission denied. Add your user to the docker group."
                else:
                    return False, f"Docker error: {result.stderr.strip()[:100]}"
            return True, "Docker is available"
        except FileNotFoundError:
            return False, "Docker not found. Please install Docker Desktop."
        except subprocess.TimeoutExpired:
            return False, "Docker check timed out. Docker may be unresponsive."
        except (subprocess.CalledProcessError, PermissionError, OSError) as e:
            logging.exception("Docker availability check failed")
            return False, f"Error checking Docker: {e}"

    def _check_singularity_available(self) -> Tuple[bool, str]:
        """
        Check if Singularity/Apptainer is available.

        Supports both Singularity and Apptainer (the renamed community fork).

        Returns:
            Tuple of (available: bool, message: str)
        """
        # Try singularity first, then apptainer
        for cmd in ["singularity", "apptainer"]:
            try:
                result = subprocess.run(
                    [cmd, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if result.returncode == 0:
                    version = result.stdout.strip()
                    logging.info(f"Found container runtime: {version}")
                    return True, f"{cmd.capitalize()} is available ({version})"
            except FileNotFoundError:
                continue
            except subprocess.TimeoutExpired:
                return False, f"{cmd.capitalize()} check timed out."
            except (subprocess.CalledProcessError, PermissionError, OSError):
                logging.exception(f"Error checking {cmd}")
                continue

        return False, (
            "Neither Singularity nor Apptainer found. "
            "Please install Singularity or Apptainer for containerized execution."
        )

    def _check_conda_available(self) -> Tuple[bool, str]:
        """
        Check if Conda is available for the conda profile.

        Returns:
            Tuple of (available: bool, message: str)
        """
        try:
            result = subprocess.run(
                ["conda", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                version = result.stdout.strip()
                return True, f"Conda is available ({version})"
            return False, "Conda returned an error"
        except FileNotFoundError:
            return False, "Conda not found. Please install Conda/Miniconda/Miniforge."
        except subprocess.TimeoutExpired:
            return False, "Conda check timed out."
        except (subprocess.CalledProcessError, PermissionError, OSError) as e:
            logging.exception("Conda availability check failed")
            return False, f"Error checking Conda: {e}"

    @staticmethod
    def _purge_broken_conda_envs(
        work_dir: Optional[str] = None, *, conda_dir: Optional[str] = None
    ) -> list:
        """Remove half-built conda env dirs.

        Sweeps ``<work_dir>/conda`` (Nextflow's default cache) or, with
        ``conda_dir``, an explicit cache such as a bundle-restored
        ``NXF_CONDA_CACHEDIR``. A successful build leaves a
        ``conda-meta/history`` file (written last by conda) AND a
        non-empty ``bin/``; anything less activates fine and then fails
        exit-127 ("command not found") on first use.

        A directory counts as an env candidate when its name starts with
        ``env-`` OR it contains a ``conda-meta/`` directory -- Nextflow
        names an env from environment.yml's ``name:`` key when declared,
        so an ``env-`` prefix filter misses those. Directories with
        neither trait are user data and stay untouched.

        Returns the list of paths removed (empty if everything was
        clean or the conda cache directory does not exist yet).
        """
        from nanometa_live.core.workflow.conda_cache_utils import (
            is_complete_conda_env,
        )

        conda_cache = conda_dir or os.path.join(work_dir, "conda")
        if not os.path.isdir(conda_cache):
            return []
        removed = []
        for name in sorted(os.listdir(conda_cache)):
            env_path = os.path.join(conda_cache, name)
            if not os.path.isdir(env_path):
                continue
            is_candidate = name.startswith("env-") or os.path.isdir(
                os.path.join(env_path, "conda-meta")
            )
            if not is_candidate:
                continue
            if is_complete_conda_env(Path(env_path)):
                # Fully-built env; leave it alone.
                continue
            try:
                shutil.rmtree(env_path)
                removed.append(env_path)
            except OSError as e:
                logging.warning(
                    "Could not remove half-built conda env %s: %s",
                    env_path, e,
                )
        return removed

    def _sweep_conda_caches(self) -> list:
        """Purge half-built envs from EVERY cache this run can hit.

        With ``nxf_conda_cachedir`` configured (a bundle-restored cache),
        Nextflow never touches ``<work_dir>/conda`` -- so the cache
        actually in play must be swept too, or the purge guards nothing
        (2026-08-27 audit, conda finding 5).
        """
        removed = self._purge_broken_conda_envs(self.work_dir)
        cachedir = (getattr(self, "_run_config", None) or {}).get(
            "nxf_conda_cachedir", ""
        )
        if cachedir and os.path.isdir(cachedir):
            removed += self._purge_broken_conda_envs(conda_dir=cachedir)
            stripped = self._strip_appledouble_files(conda_dir=cachedir)
            if stripped:
                logging.warning(
                    "Stripped %d macOS AppleDouble file(s) from the bundled "
                    "conda cache %s.",
                    stripped,
                    cachedir,
                )
        return removed

    @staticmethod
    def _strip_appledouble_files(
        work_dir: Optional[str] = None, *, conda_dir: Optional[str] = None
    ) -> int:
        """Delete macOS AppleDouble ``._*`` sidecars under ``<work_dir>/conda``.

        macOS writes ``._<name>`` files carrying resource-fork/xattr data; when
        they land in a conda env's ``conda-meta/`` (observed from Spotlight or
        cloud-sync activity even on APFS), ``conda env create`` treats the env
        as corrupt (``corrupted file: ._<pkg>.json``) and fails. They are always
        safe to remove. Returns the count deleted. ``conda_dir`` sweeps an
        explicit cache (a bundle-restored NXF_CONDA_CACHEDIR) instead of
        ``<work_dir>/conda``.
        """
        conda_cache = conda_dir or os.path.join(work_dir, "conda")
        if not os.path.isdir(conda_cache):
            return 0
        removed = 0
        for root, _dirs, files in os.walk(conda_cache):
            for fname in files:
                if fname.startswith("._"):
                    try:
                        os.remove(os.path.join(root, fname))
                        removed += 1
                    except OSError:
                        pass
        return removed

    def _parse_pipeline_source(self) -> Tuple[str, Optional[str]]:
        """
        Parse the pipeline source configuration.

        Returns:
            Tuple of (pipeline_path, revision) where:
            - pipeline_path: GitHub repo name or local filesystem path
            - revision: Git branch/tag (e.g., 'master', 'dev') or None for local
        """
        return parse_pipeline_source(self.pipeline_source, self.DEFAULT_REMOTE_REPO)

    def set_pipeline_source(self, source: str) -> None:
        """
        Update the pipeline source configuration.

        Args:
            source: Pipeline source specification:
                - "remote:master" - GitHub repo with master branch (stable)
                - "remote:dev" - GitHub repo with dev branch (development)
                - "/path/to/local" - Local filesystem path
        """
        self.pipeline_source = source
        logging.info(f"Pipeline source updated to: {source}")

    def validate_pipeline_source(self, config: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        """
        Validate that the configured pipeline source is resolvable.

        For local paths: check the directory exists and contains main.nf.
        For remote specs: check the GitHub branch resolves via ls-remote.
        In offline mode, remote sources are rejected immediately without
        any network call.

        Args:
            config: Optional configuration dict. When offline_mode is set
                and the source is remote, returns failure without a network
                call.

        Returns:
            Tuple of (ok: bool, message: str). A failure message describes
            what to fix (e.g., "branch 'master' not found on origin;
            try 'remote:dev' or a local path").
        """
        # Offline guard: reject remote sources before any network attempt.
        if config and config.get("offline_mode"):
            source = self.pipeline_source
            is_remote = (
                source.startswith("remote:")
                or source.startswith("https://")
                or source.startswith("git@")
                or source in ("master", "main", "dev")
            )
            if is_remote:
                return False, (
                    "Cannot use remote pipeline_source in offline mode. "
                    "Set pipeline_source to a local path in config.yaml."
                )

        pipeline_path, revision = self._parse_pipeline_source()

        # Local path: verify directory has a Nextflow entrypoint
        if revision is None:
            p = Path(pipeline_path)
            if not p.is_dir():
                return False, (
                    f"Pipeline source '{self.pipeline_source}' is not a "
                    f"readable directory. Set pipeline_source in config.yaml "
                    f"to a valid local path or a 'remote:<branch>' spec."
                )
            if not (p / "main.nf").exists():
                return False, (
                    f"Pipeline directory '{p}' does not contain main.nf; "
                    f"this does not look like a Nextflow pipeline checkout."
                )
            return True, f"Local pipeline at {p}"

        # Remote path: try to resolve the branch via git ls-remote.
        # This is network-dependent; a failure is not fatal here -- the
        # startup validator treats "couldn't reach GitHub" as a warning, but
        # a reachable-remote-with-missing-branch as a fatal misconfig.
        remote_url = f"https://github.com/{pipeline_path}.git"
        try:
            result = subprocess.run(
                ["git", "ls-remote", "--heads", remote_url, revision],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except FileNotFoundError:
            return True, (
                f"git not available to validate remote '{remote_url}' "
                f"branch '{revision}'; skipping pre-flight check."
            )
        except subprocess.TimeoutExpired:
            return True, (
                f"git ls-remote timed out while validating "
                f"remote:{revision}; skipping pre-flight check."
            )
        except (subprocess.CalledProcessError, PermissionError, OSError) as exc:  # pragma: no cover - defensive
            logging.exception(
                "Could not validate remote:%s via git ls-remote", revision,
            )
            return True, (
                f"Could not validate remote:{revision} ({exc}); "
                f"skipping pre-flight check."
            )

        if result.returncode != 0:
            # Network or auth error -- don't hard-fail on first run.
            return True, (
                f"git ls-remote returned non-zero for {remote_url}; "
                f"skipping pre-flight check. stderr: {result.stderr.strip()}"
            )

        if not result.stdout.strip():
            return False, (
                f"Branch '{revision}' not found on {pipeline_path}. "
                f"Set pipeline_source to an existing branch "
                f"(e.g. 'remote:dev' or 'remote:master') or to a local path."
            )

        return True, f"Remote pipeline at {pipeline_path} (revision: {revision})"

    def setup(self, config_path: str) -> Tuple[bool, str]:
        """
        Set up the Nextflow pipeline with configuration.

        Args:
            config_path: Path to Nanometa Live configuration file (YAML or JSON)

        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            logging.info(f"Setting up Nextflow pipeline with config: {config_path}")

            # Load configuration
            with open(config_path, 'r') as f:
                if config_path.endswith('.yaml') or config_path.endswith('.yml'):
                    config = yaml.safe_load(f)
                else:
                    config = json.load(f)

            # Store a copy of the run config for env injection in _run_workflow()
            self._run_config = dict(config)

            # The pipeline must declare every parameter this release sends;
            # an older checkout fails at Start with an nf-schema message that
            # names a parameter rather than a version. Refuse by name here.
            verdict = check_pipeline_compatibility(self.pipeline_source, config=config)
            if verdict.status == "too_old":
                logging.error(verdict.message)
                return False, verdict.message

            # Convert to nanometanf parameters
            params = create_nextflow_params(config)
            # Conditions the operator must see at Start (validation silently
            # off, ...); BackendManager.start folds them into its message.
            # create_nextflow_params() clears the shared launch-warning list
            # as its first statement, so the compatibility verdict above is
            # appended AFTER that clear rather than added to it beforehand.
            self.launch_warnings = pop_launch_warnings()
            if verdict.status == "unknown" and verdict.message not in self.launch_warnings:
                self.launch_warnings.append(verdict.message)
            custom_config = create_nextflow_config(config)

            # Validate parameters
            valid, message = validate_nanometanf_params(params)
            if not valid:
                logging.error(f"Parameter validation failed: {message}")
                return False, f"Parameter validation failed: {message}"

            # Write params file
            params_path = os.path.join(self.log_dir, "params.json")
            with open(params_path, 'w') as f:
                json.dump(params, f, indent=2)
            self.params_file_path = params_path
            logging.info(f"Wrote parameters to: {params_path}")

            # Write custom config
            config_path = os.path.join(self.log_dir, "custom.config")
            with open(config_path, 'w') as f:
                f.write(custom_config)
            self.config_file_path = config_path
            logging.info(f"Wrote custom config to: {config_path}")

            # Validate nextflow installation
            try:
                result = subprocess.run(
                    ["nextflow", "-version"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )

                if result.returncode != 0:
                    # A non-zero exit is not "not found": the binary ran and
                    # failed, most often for want of a Java runtime (audit
                    # round 5, A17). Say what it said.
                    detail = (result.stderr or result.stdout or "").strip().splitlines()
                    tail = detail[-1][:200] if detail else f"exit code {result.returncode}"
                    return False, (
                        "Nextflow is installed but 'nextflow -version' failed: "
                        f"{tail}. Activate the environment that provides its "
                        "Java runtime, or reinstall Nextflow.")

                version_output = result.stdout
                logging.info(f"Nextflow version: {version_output.strip()}")

            except FileNotFoundError:
                return False, "Nextflow not found in PATH. Please install Nextflow."
            except subprocess.TimeoutExpired:
                return False, "Nextflow version check timed out"

            return True, "Nextflow pipeline setup successful"

        except FileNotFoundError as e:
            logging.error(f"Configuration file not found: {e}")
            return False, f"Configuration file not found: {config_path}"
        except json.JSONDecodeError as e:
            logging.error(f"Invalid JSON configuration: {e}")
            return False, f"Invalid JSON configuration: {e}"
        except (PermissionError, OSError, UnicodeDecodeError) as e:
            logging.exception("File I/O error during Nextflow setup")
            return False, f"Setup error: {e}"
        except (ValueError, KeyError, TypeError) as e:
            logging.exception("Invalid configuration during Nextflow setup")
            return False, f"Setup error: {e}"
        except yaml.YAMLError as e:
            logging.exception("Invalid YAML configuration")
            return False, f"Invalid YAML configuration: {e}"

    def start(
        self,
        profile: str = "docker",
        resume: bool = False
    ) -> Tuple[bool, str]:
        """
        Start the Nextflow pipeline execution.

        Args:
            profile: Nextflow profile to use (docker, singularity, conda)
            resume: Whether to resume from previous run

        Returns:
            Tuple of (success: bool, message: str)
        """
        with self.execution_lock:
            if self.running:
                return False, "Pipeline is already running"

            if not self.params_file_path or not self.config_file_path:
                return False, "Pipeline not set up. Call setup() first."

            try:
                logging.info(f"Starting Nextflow pipeline with profile: {profile}")

                # Drop the previous run's artifacts before this one starts.
                self.reset_run_artifacts()

                # Check container runtime availability based on profile.
                # Only the first component decides the engine ("conda,server"
                # is a supported comma-form), and "apptainer" is a synonym
                # for singularity -- it previously fell through to the docker
                # branch and failed with a docker-daemon message on hosts
                # that only have apptainer (2026-08-17 reaudit).
                engine = profile.split(",", 1)[0].strip()
                if engine == "docker":
                    docker_check = self._check_docker_available()
                    if not docker_check[0]:
                        return False, docker_check[1]
                    logging.info(docker_check[1])

                elif engine in ("singularity", "apptainer"):
                    singularity_check = self._check_singularity_available()
                    if not singularity_check[0]:
                        return False, singularity_check[1]
                    logging.info(singularity_check[1])

                elif engine == "conda":
                    conda_check = self._check_conda_available()
                    if not conda_check[0]:
                        return False, conda_check[1]
                    logging.info(conda_check[1])
                    # Sweep half-built conda env dirs from a previously
                    # interrupted run. Nextflow's conda cache treats the
                    # presence of an env directory as "already built" and
                    # will silently activate an empty env, producing a
                    # downstream "command not found" failure such as
                    # `multiqc: command not found`. Removing the partial
                    # dir forces a clean rebuild on this run.
                    purged = self._sweep_conda_caches()
                    if purged:
                        logging.warning(
                            "Purged %d incomplete conda env(s) from prior "
                            "interrupted run: %s",
                            len(purged),
                            ", ".join(os.path.basename(p) for p in purged),
                        )
                    # Strip macOS AppleDouble (._*) sidecars from the conda
                    # cache. On some volumes (Spotlight/cloud-sync churn) these
                    # appear inside env conda-meta/ dirs; conda then reports the
                    # env as "corrupted file: ._<pkg>.json" and aborts trying to
                    # recreate an env that already has a history marker -- so the
                    # half-built-env purge above does not catch it. Removing them
                    # lets the pre-built env activate cleanly.
                    stripped = self._strip_appledouble_files(self.work_dir)
                    if stripped:
                        logging.warning(
                            "Stripped %d macOS AppleDouble file(s) from the "
                            "conda cache before launch.", stripped,
                        )

                # Parse pipeline source configuration
                pipeline_path, revision = self._parse_pipeline_source()
                logging.info(
                    f"Pipeline source: {pipeline_path}"
                    + (f" (revision: {revision})" if revision else " (local)")
                )

                # Build command
                cmd = ["nextflow", "run", pipeline_path]

                # Add revision flag for remote repositories
                if revision:
                    cmd.extend(["-r", revision])

                # Add common flags. The trace is the status poller's source,
                # so the GUI names its path -- but under the run's own
                # pipeline_info/, where nanometanf's config puts the report,
                # the timeline and (when nobody overrides it) the trace. The
                # old flags moved all three into the data dir's logs/: a
                # CLI flag replaces the config's target, it does not copy it,
                # so the Reports tab's three Nextflow entries never existed
                # on a GUI run and the export never carried them (audit
                # 2026-11-06, finding 23). -with-report / -with-timeline are
                # not sent at all: the pipeline's config writes them.
                self.trace_path = self._run_trace_path()
                cmd.extend([
                    "-params-file", self.params_file_path,
                    "-c", self.config_file_path,
                    "-profile", profile,
                    "-work-dir", self.work_dir,
                    "-with-trace", self.trace_path,
                ])

                if resume:
                    cmd.append("-resume")
                    logging.info("Resume mode enabled")

                logging.info(f"Command: {' '.join(cmd)}")

                # Mark running BEFORE the launch thread exists. The thread's
                # ``finally`` clears these flags when it ends; a launch that
                # failed before Popen (unwritable log, missing offline conda
                # cache) could end before this method set them, and the
                # manager then read as running with no process until an
                # operator Stop recorded the run as stopped by operator
                # (audit 2026-11-06, finding 6: 197 of 200 launches).
                self.running = True
                self._launched_at = time.time()
                self.status["running"] = True
                self.status["last_updated"] = time.time()

                # Start workflow in background thread
                threading.Thread(
                    target=self._run_workflow,
                    args=(cmd, self._run_config),
                    daemon=True
                ).start()

                return True, f"Nextflow pipeline started with profile: {profile}"

            except (OSError, RuntimeError, ValueError) as e:
                logging.exception("Error starting Nextflow pipeline")
                return False, f"Start error: {e}"

    def stop(self) -> Tuple[bool, str]:
        """
        Stop the Nextflow pipeline execution.

        Returns:
            Tuple of (success: bool, message: str)
        """
        with self.execution_lock:
            if not self.running:
                return False, "Pipeline is not running"

            try:
                logging.info("Stopping Nextflow pipeline...")
                self._user_stopped = True

                # No live process to signal: either Stop raced the start
                # window (self.process not yet assigned by the launch thread)
                # or the process already exited on its own (crash, OOM kill)
                # before the status poll reconciled. Falling through with
                # ``message`` unbound raised UnboundLocalError here, which is
                # not in the except tuple below -- self.running was already
                # False, so a Stop retry short-circuited on "not running"
                # while the caller's status stayed running forever.
                message = "Pipeline was not running; state reconciled"

                if self.process and self.process.poll() is None:
                    # Terminate the entire process group (Nextflow + child processes
                    # such as Docker, Kraken2, etc.) so nothing is left running.
                    try:
                        pgid = os.getpgid(self.process.pid)
                        os.killpg(pgid, signal.SIGTERM)
                        logging.info(
                            f"Sent SIGTERM to process group {pgid}"
                        )
                    except (ProcessLookupError, PermissionError):
                        # Process group already gone; fall back to direct terminate
                        self.process.terminate()
                        logging.info("Sent SIGTERM to Nextflow process")

                    try:
                        self.process.wait(timeout=30)
                        message = "Pipeline stopped gracefully"
                        logging.info(message)
                    except subprocess.TimeoutExpired:
                        # Force kill the process group if still alive
                        try:
                            os.killpg(os.getpgid(self.process.pid), signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            self.process.kill()
                        self.process.wait()
                        message = "Pipeline forcefully stopped (timeout)"
                        logging.warning(message)

                # Update status
                self.running = False
                self.status["running"] = False
                self.status["last_updated"] = time.time()

                return True, message

            except (subprocess.TimeoutExpired, ProcessLookupError, PermissionError, OSError) as e:
                logging.exception("Error stopping Nextflow pipeline")
                return False, f"Stop error: {e}"

    def get_status(self) -> Dict[str, Any]:
        """
        Get current pipeline execution status.

        Returns:
            Dictionary with status information
        """
        return self.status.copy()

    @staticmethod
    def _build_nextflow_env(config: Optional[Dict[str, Any]]) -> Dict[str, str]:
        """
        Build the subprocess environment for a Nextflow run.

        Starts from the current process environment and injects offline-mode
        variables when the corresponding config keys are set.

        Args:
            config: Run configuration dict (may be None).

        Returns:
            A copy of os.environ augmented with any offline-mode variables.
        """
        env = os.environ.copy()
        if not config:
            return env

        if config.get("offline_mode"):
            # The Nextflow bash launcher checks `NXF_OFFLINE == true` (string
            # equality, lowercase) to skip its self-update curl probe. The
            # JVM side accepts boolean-ish values, so "true" satisfies both.
            env["NXF_OFFLINE"] = "true"
            env["NXF_DISABLE_CHECK_LATEST"] = "true"
            logging.info("Offline mode active: NXF_OFFLINE=true and NXF_DISABLE_CHECK_LATEST=true injected.")

        cachedir = config.get("nxf_conda_cachedir", "")
        if cachedir:
            abs_cachedir = os.path.abspath(cachedir)
            if os.path.isdir(abs_cachedir):
                env["NXF_CONDA_CACHEDIR"] = abs_cachedir
                logging.info(f"NXF_CONDA_CACHEDIR set to: {abs_cachedir}")
            elif config.get("offline_mode"):
                # Offline, a configured cache that is not there means the
                # run WILL attempt a network solve and fail cryptically
                # mid-pipeline. Refuse to launch with the actionable
                # message instead.
                raise RuntimeError(
                    f"Offline mode is on but the pre-warmed conda cache "
                    f"'{cachedir}' does not exist. Re-import the deployment "
                    "bundle (or correct nxf_conda_cachedir in config.yaml) "
                    "before starting analysis; without the cache every "
                    "pipeline process would try to build its environment "
                    "from the network."
                )
            else:
                logging.warning(
                    f"nxf_conda_cachedir '{cachedir}' is not an existing directory; "
                    f"NXF_CONDA_CACHEDIR will not be set."
                )

        plugins_dir = config.get("nxf_plugins_dir", "")
        if plugins_dir:
            abs_plugins_dir = os.path.abspath(plugins_dir)
            if os.path.isdir(abs_plugins_dir):
                # NXF_PLUGINS_PATH is the load path that suppresses Nextflow's
                # registry.nextflow.io probe (Nextflow >= 25.x). NXF_PLUGINS_DIR
                # is the install target and does not stop the probe; we set
                # both so legacy versions still resolve plugins from the cache.
                env["NXF_PLUGINS_PATH"] = abs_plugins_dir
                env["NXF_PLUGINS_DIR"] = abs_plugins_dir
                logging.info(f"NXF_PLUGINS_PATH and NXF_PLUGINS_DIR set to: {abs_plugins_dir}")
            else:
                logging.warning(
                    f"nxf_plugins_dir '{plugins_dir}' is not an existing directory; "
                    f"NXF_PLUGINS_PATH/NXF_PLUGINS_DIR will not be set."
                )

        sing_cachedir = config.get("nxf_singularity_cachedir", "")
        if sing_cachedir:
            abs_sing = os.path.abspath(sing_cachedir)
            if os.path.isdir(abs_sing):
                # NXF_SINGULARITY_CACHEDIR is where Nextflow looks for a
                # pre-pulled ``<simpleName>.img`` before pulling from a
                # registry; NXF_SINGULARITY_LIBRARYDIR is the read-only
                # library it consults first. Pointing both at the bundled
                # images (named by BundleManager._singularity_cache_name to
                # match Nextflow's convention) lets an air-gapped run reuse
                # them instead of hitting the registry, which fails offline.
                env["NXF_SINGULARITY_CACHEDIR"] = abs_sing
                env["NXF_SINGULARITY_LIBRARYDIR"] = abs_sing
                logging.info(
                    "NXF_SINGULARITY_CACHEDIR and NXF_SINGULARITY_LIBRARYDIR "
                    f"set to: {abs_sing}"
                )
            else:
                logging.warning(
                    f"nxf_singularity_cachedir '{sing_cachedir}' is not an "
                    "existing directory; NXF_SINGULARITY_CACHEDIR will not be set."
                )

        # NXF_HOME and NXF_TEMP. Nextflow writes plugin metadata, the
        # history file, and ~/.nextflow.log under NXF_HOME (default
        # ~/.nextflow). On a field machine where ~ is read-only or a
        # network share, those writes fail with NoSuchFileException
        # and surface as opaque "tmp folder" errors. Anchor both to
        # the results_output_directory when it is set so all Nextflow
        # state lands on the writable working filesystem.
        results_dir = config.get("results_output_directory", "")
        if results_dir:
            abs_results = os.path.abspath(results_dir)
            try:
                os.makedirs(abs_results, exist_ok=True)
            except OSError as exc:
                logging.warning(
                    f"Could not create results_output_directory "
                    f"'{abs_results}' for NXF_HOME/NXF_TEMP: {exc}"
                )
            else:
                nxf_home = os.path.join(abs_results, ".nextflow")
                nxf_temp = os.path.join(abs_results, ".nextflow_tmp")
                # Only set NXF_HOME if the calling environment did not
                # already pick one (operator override wins).
                if not env.get("NXF_HOME"):
                    env["NXF_HOME"] = nxf_home
                    logging.info(f"NXF_HOME set to: {nxf_home}")
                    NextflowManager._seed_nextflow_home(nxf_home)
                if not env.get("NXF_TEMP"):
                    env["NXF_TEMP"] = nxf_temp
                    logging.info(f"NXF_TEMP set to: {nxf_temp}")

        return env

    # What the get.nextflow.io launcher caches under NXF_HOME and fetches
    # from the network when absent: the runtime jar for the launcher's
    # version (framework/<version>/) and its dependency cache (capsule/).
    # framework/ and capsule/ are the launcher's runtime jar (field audit
    # 2026-10-28, H6); plugins/ is the nf-schema plugin cache, which a
    # fresh NXF_HOME otherwise refills from registry.nextflow.io on every
    # Start (2026-10-29, nf-schema 3.0.0). Offline mode points Nextflow at
    # the bundle's plugins through NXF_PLUGINS_PATH regardless.
    _NXF_HOME_SEED_DIRS = ("framework", "capsule", "plugins")

    @staticmethod
    def _default_nextflow_home() -> Path:
        return Path(os.path.expanduser("~")) / ".nextflow"

    @classmethod
    def _seed_nextflow_home(cls, nxf_home: str) -> List[str]:
        """Point a fresh per-run NXF_HOME at the launcher's cached runtime.

        Every run gets its own NXF_HOME under the results folder (so a
        read-only home directory cannot break a launch). The get.nextflow.io
        launcher keeps its runtime jar under ``$NXF_HOME/framework/<ver>/``
        and downloads it when the directory is empty -- which a fresh
        results folder always is -- so an air-gapped field machine failed at
        the first Start into a new folder before any process ran, and
        ``NXF_OFFLINE`` does not stop that fetch (field audit 2026-10-28,
        H6). The bioconda launcher ships its jar beside the script and never
        looks here, so for it that part is a no-op. ``plugins/`` is linked
        for every launcher: the nf-schema plugin nanometanf pins lives there,
        and a fresh home would download it again on each Start (or fail to,
        offline). Returns the names it linked.
        """
        linked: List[str] = []
        source = cls._default_nextflow_home()
        if not source.is_dir():
            return linked
        try:
            os.makedirs(nxf_home, exist_ok=True)
        except OSError:
            return linked
        for name in cls._NXF_HOME_SEED_DIRS:
            src = source / name
            dst = Path(nxf_home) / name
            if not src.is_dir() or os.path.lexists(dst):
                continue
            try:
                os.symlink(str(src), str(dst))
                linked.append(name)
            except OSError as exc:
                logging.debug(f"Could not seed {dst} from {src}: {exc}")
        if linked:
            logging.info(
                f"Seeded NXF_HOME {nxf_home} from {source}: {', '.join(linked)}"
            )
        return linked

    def _run_workflow(self, cmd: List[str], config: Optional[Dict[str, Any]] = None) -> None:
        """
        Execute the Nextflow command in subprocess.

        Args:
            cmd: Nextflow command as list of arguments
            config: Run configuration dict used to build the subprocess
                environment (offline-mode variables, conda cache dir, etc.)
        """
        self._user_stopped = False
        try:
            log_file = os.path.join(self.log_dir, "nextflow.log")
            logging.info(f"Nextflow output will be logged to: {log_file}")

            env = self._build_nextflow_env(config)

            with open(log_file, "w") as log:
                self.process = subprocess.Popen(
                    cmd,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    cwd=self.data_dir,
                    start_new_session=True,
                    env=env,
                )

                self.status["nextflow_pid"] = self.process.pid
                logging.info(f"Nextflow started with PID: {self.process.pid}")

                # Start monitoring thread
                self.monitor_thread = threading.Thread(
                    target=self._monitor_status,
                    daemon=True
                )
                self.monitor_thread.start()

                # Wait for completion
                exit_code = self.process.wait()
                # The monitor thread may be mid-sleep; count the last tasks
                # here too so the exit status and the task counts the
                # backend reads together are from the same final trace.
                self.status.update(self._parse_trace_file(force=True))
                # Record it before any error handling: BackendManager uses it
                # to tell an isolated (ignored) task failure from a run
                # failure -- Nextflow exits 0 for the former.
                self.status["exit_code"] = exit_code

                if exit_code != 0:
                    if getattr(self, '_user_stopped', False):
                        # User-initiated stop: non-zero exit is expected
                        logging.info(f"Nextflow stopped by user (exit code {exit_code})")
                    else:
                        # Actual pipeline failure
                        error_details = self._extract_error_from_log(log_file)
                        error_msg = f"Nextflow exited with code {exit_code}"
                        if error_details:
                            error_msg = f"{error_msg}: {error_details}"
                        self.status["errors"].append(error_msg)
                        logging.error(error_msg)
                else:
                    logging.info("Nextflow completed successfully")

        except Exception as e:
            # Background thread top-of-loop: keep broad catch so a single
            # unexpected failure cannot leave the manager flagged as running
            # forever. logger.exception() preserves the stack trace.
            error_msg = f"Error in Nextflow workflow: {e}"
            logging.exception(error_msg)
            self.status["errors"].append(str(e))

        finally:
            # Update status on completion
            self.running = False
            self.status["running"] = False
            self.status["last_updated"] = time.time()
            logging.info("Nextflow workflow execution finished")

    def _default_trace_path(self) -> str:
        """The fixed data-dir trace path, used when no run outdir is known."""
        return os.path.join(self.log_dir, "trace.txt")

    def _params_outdir(self) -> Optional[str]:
        """The ``outdir`` the written params file sends, or None."""
        if not self.params_file_path:
            return None
        try:
            with open(self.params_file_path, "r") as f:
                return json.load(f).get("outdir") or None
        except (OSError, ValueError, AttributeError):
            return None

    def _run_trace_path(self) -> str:
        """This launch's trace file: ``<outdir>/pipeline_info/execution_trace_<ts>.txt``.

        The name follows nanometanf's own ``trace_report_suffix`` convention
        so the Reports tab's ``pipeline_info/execution_trace*.txt`` glob and
        the export's pipeline_info copy pick it up. Each run gets its own
        file, so the stale-trace problem ``reset_run_artifacts`` guards
        against on the fixed path cannot arise here. Falls back to the
        data-dir path when the params carry no outdir or the directory
        cannot be created.
        """
        outdir = self._params_outdir()
        if not outdir:
            return self._default_trace_path()
        info_dir = os.path.join(outdir, "pipeline_info")
        try:
            os.makedirs(info_dir, exist_ok=True)
        except OSError as exc:
            logging.warning("Could not create %s for the trace: %s", info_dir, exc)
            return self._default_trace_path()
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        return os.path.join(info_dir, f"execution_trace_{stamp}.txt")

    def reset_run_artifacts(self) -> None:
        """Clear the previous run's trace and status counters.

        Nextflow writes the trace to a fixed path and only replaces it once
        the new run emits its first task. Until then the monitor thread reads
        the PREVIOUS run's completed trace -- stable and old, so the
        "file is being written" guard does not catch it -- and the dashboard
        attributes that run's totals, failures included, to the run just
        started (observed live: "46 complete, 1 failed" carried across two
        runs for about a minute). Same family as the loader-cache and
        output-collision bleeds: a fresh run must never present an earlier
        run's result as its own.
        """
        # A run under pipeline_info/ has a timestamped trace of its own and
        # leaves the previous run's in place as a result artifact; only the
        # fixed data-dir path can serve a stale trace and is cleared.
        trace_path = self._default_trace_path()
        try:
            if os.path.exists(trace_path):
                os.remove(trace_path)
        except OSError as exc:
            logging.warning("Could not clear the previous trace file: %s", exc)
        self.trace_path = trace_path

        self._last_trace_status = {}
        self.status.update({
            "processes_complete": 0,
            "processes_running": 0,
            "processes_failed": 0,
            "total_processes": 0,
            "stages": [],
            "current_stage": None,
            "stage_progress": {},
            "exit_code": None,
            "failed_tasks": [],
            # The previous run's errors end with it; whatever this launch
            # records from here on is this run's.
            "errors": [],
        })

    def _monitor_status(self) -> None:
        """
        Monitor pipeline execution status via trace file and batch stats.

        Polls every 5 seconds while running.
        """
        logging.info("Nextflow trace monitor started")
        trace_path = self.trace_path

        while self.running and self.process:
            try:
                # Check if process is still running
                if self.process.poll() is not None:
                    logging.info("Nextflow process has terminated")
                    # Nothing writes the trace any more: read it one last
                    # time, past the stability window.
                    self.status.update(self._parse_trace_file(force=True))
                    self.running = False
                    break

                # Parse trace file if it exists
                if os.path.exists(trace_path):
                    trace_status = self._parse_trace_file()
                    self.status.update(trace_status)

                # Parse real-time batch statistics
                realtime_stats = self._parse_realtime_stats()
                self.status.update(realtime_stats)

                # Update timestamp
                self.status["last_updated"] = time.time()

                # Sleep before next poll
                time.sleep(5)

            except Exception:
                # Background polling loop: keep broad catch so a transient
                # parse error does not kill the monitor thread. logger.exception()
                # preserves the stack trace for diagnosis.
                logging.exception("Error in status monitoring")
                time.sleep(5)

        logging.info("Nextflow trace monitor stopped")

    def _parse_trace_file(self, force: bool = False) -> Dict[str, Any]:
        """
        Parse Nextflow trace file for process execution status.

        ``force`` reads the file even inside its 1 s stability window: the
        final read after Nextflow exits, when nothing can be writing it any
        more. Without it the tasks that finished in the last poll window
        (the final aggregator, a last isolated failure) were never counted
        and a run could render Complete over an uncounted failure (field
        audit 2026-10-28, M2).

        Returns:
            Dictionary with process counts and stage-level information
        """
        trace_path = self.trace_path

        try:
            if not os.path.exists(trace_path):
                return {}

            # Check file stability — avoid reading while Nextflow is writing
            try:
                stat = os.stat(trace_path)
                age = time.time() - stat.st_mtime
                if age < 1.0 and not force:
                    return self._last_trace_status or {}
            except OSError:
                return {}

            with open(trace_path, 'r') as f:
                lines = f.readlines()

            if len(lines) <= 1:  # Only header or empty
                return {}

            # Parse header to find column indices
            header = lines[0].strip().split('\t')
            col_indices = {col: idx for idx, col in enumerate(header)}

            name_col = col_indices.get('name')
            status_col = col_indices.get('status')
            if name_col is None or status_col is None:
                # Format drift: the trace header changed and our column lookup no
                # longer applies. Warn ONCE (not every poll) and keep showing the
                # last-known status rather than resetting the GUI to empty.
                if not self._trace_header_warned:
                    logging.warning(
                        "Nextflow trace header missing required columns "
                        "(name, status); got %s. Pipeline status may be stale -- "
                        "the trace format may have changed.", header
                    )
                    self._trace_header_warned = True
                return self._last_trace_status or {}

            name_idx = name_col
            status_idx = status_col

            # Parse process status (skip header)
            completed = 0
            running = 0
            failed = 0

            # Track per-stage statistics
            stage_progress = {}  # {"STAGE_NAME": {"completed": N, "running": N, "failed": N}}
            current_stage = None
            # Labels of failed tasks ("FLYE (barcode16)") so the caller can
            # name an isolated per-sample failure instead of reporting a bare
            # count.
            failed_tasks = []

            for line in lines[1:]:
                parts = line.strip().split('\t')
                if len(parts) <= max(name_idx, status_idx):
                    continue

                # Extract process name (format: "PIPELINE:SUBWORKFLOW:PROCESS (sample)")
                full_name = parts[name_idx] if name_idx < len(parts) else ""
                status = parts[status_idx] if status_idx < len(parts) else ""

                process_name = task_names.process_name(full_name)

                # Initialize stage tracking if needed
                if process_name and process_name not in stage_progress:
                    stage_progress[process_name] = {
                        "completed": 0,
                        "running": 0,
                        "failed": 0,
                        "total": 0
                    }

                # Count status. CACHED is a -resume cache hit -- a successful,
                # finished task -- so it counts as completed (omitting it
                # undercounts resumed runs). Validate against the known Nextflow
                # trace statuses; an unrecognised value means format drift, so
                # log it ONCE per distinct value rather than silently dropping it.
                if status in ("COMPLETED", "CACHED"):
                    completed += 1
                    if process_name:
                        stage_progress[process_name]["completed"] += 1
                        stage_progress[process_name]["total"] += 1
                elif status in ("RUNNING", "SUBMITTED"):
                    running += 1
                    if process_name:
                        stage_progress[process_name]["running"] += 1
                        stage_progress[process_name]["total"] += 1
                        current_stage = process_name  # Track currently running stage
                elif status in ("FAILED", "ABORTED"):
                    failed += 1
                    label = task_names.task_label(full_name)
                    if label and label not in failed_tasks:
                        failed_tasks.append(label)
                    if process_name:
                        stage_progress[process_name]["failed"] += 1
                        stage_progress[process_name]["total"] += 1
                elif status in ("NEW", "PENDING", "RETRY", ""):
                    # Not-yet-run / transient states: legitimately uncounted.
                    pass
                elif status not in self._trace_unknown_statuses:
                    self._trace_unknown_statuses.add(status)
                    logging.warning(
                        "Nextflow trace: unrecognised task status %r (not counted). "
                        "The trace format may have changed.", status
                    )

            total = completed + running + failed

            # Build stages list for display (ordered by appearance in trace)
            stages = []
            for stage_name, counts in stage_progress.items():
                if counts["running"] > 0:
                    stage_status = "running"
                elif counts["failed"] > 0:
                    stage_status = "failed"
                elif counts["completed"] > 0 and counts["completed"] == counts["total"]:
                    stage_status = "completed"
                else:
                    stage_status = "pending"

                stages.append({
                    "name": stage_name,
                    "status": stage_status,
                    "completed": counts["completed"],
                    "running": counts["running"],
                    "failed": counts["failed"],
                    "total": counts["total"]
                })

            result = {
                "processes_complete": completed,
                "processes_running": running,
                "processes_failed": failed,
                "total_processes": total,
                "stages": stages,
                "current_stage": current_stage,
                "stage_progress": stage_progress,
                "failed_tasks": failed_tasks,
            }
            self._last_trace_status = result
            return result

        except (FileNotFoundError, PermissionError, OSError, UnicodeDecodeError, ValueError, IndexError):
            logging.exception("Error parsing trace file")
            return self._last_trace_status or {}

    def _parse_realtime_stats(self) -> Dict[str, Any]:
        """
        Parse nanometanf real-time batch statistics.

        Parses the snapshot JSON files generated by GENERATE_SNAPSHOT_STATS module.
        Output files are named: batch_<timestamp>_snapshot.json

        Returns:
            Dictionary with batch processing stats
        """
        try:
            # Get outdir from params
            if not self.params_file_path:
                return {}

            with open(self.params_file_path, 'r') as f:
                params = json.load(f)

            outdir = params.get("outdir", "")
            ledger = self._ledger_files_processed(outdir)
            stats = self._snapshot_stats(outdir)
            if ledger is not None:
                stats["files_processed"] = ledger
            return stats

        except (json.JSONDecodeError, FileNotFoundError, PermissionError, OSError, UnicodeDecodeError):
            logging.exception("Error parsing realtime stats")
            return {}

    def _ledger_files_processed(self, outdir: str) -> Optional[int]:
        """Input files this run has classified, from nanometanf's ledger.

        ``pipeline_info/processed_inputs.tsv`` gains one line per input file
        whose batch reached its per-batch report. The snapshot statistics
        come from a later, lower-priority step: on a 96-barcode real-time
        run the first snapshot was written 7.5 min after Start, when 67
        barcodes already had reports, and with confirmation testing on none
        was written in 42 min, so a stopped run read "0 files processed"
        over 85 classified files (2026-12-16). Lines finished before this
        launch (a Continue keeps the previous run's) are not counted. None
        when there is no ledger or it cannot be read.
        """
        path = os.path.join(outdir, "pipeline_info", "processed_inputs.tsv")
        cutoff = (datetime.fromtimestamp(self._launched_at - 1.0)
                  if self._launched_at is not None else None)
        files = set()
        try:
            with open(path, newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle, delimiter="\t"):
                    source = row.get("source_file")
                    if not source:
                        continue
                    if cutoff is not None:
                        try:
                            done = datetime.fromisoformat(
                                (row.get("completed_at") or "").strip())
                        except ValueError:
                            continue
                        if done.tzinfo is not None:
                            done = done.astimezone().replace(tzinfo=None)
                        if done < cutoff:
                            continue
                    files.add(source)
        except (OSError, UnicodeDecodeError, csv.Error):
            return None
        return len(files)

    def _snapshot_stats(self, outdir: str) -> Dict[str, Any]:
        """Files and batches counted from the real-time snapshot statistics."""
        try:
            stats_dir = os.path.join(outdir, "realtime_batch_stats")

            if not os.path.isdir(stats_dir):
                return {}

            # Find all batch snapshot files (format: batch_<timestamp>_snapshot.json)
            batch_files = glob.glob(os.path.join(stats_dir, "*_snapshot.json"))
            # Only this run's snapshots. A Continue into a populated outdir
            # re-emits every input file, and before realtime_batch_stats/ was
            # archived alongside the other result folders an Archive left the
            # previous run's snapshots in place; either way the header counted
            # them against the current inbox (round-4 audit, H36).
            if self._launched_at is not None:
                cutoff = self._launched_at - 1.0
                batch_files = [f for f in batch_files if _mtime_or_zero(f) >= cutoff]

            if not batch_files:
                return {}

            # Sort by file modification time (most recent last)
            batch_files.sort(key=lambda x: os.path.getmtime(x))

            # Count total files and batches
            total_files = 0
            batch_count = len(batch_files)

            for batch_file in batch_files:
                try:
                    with open(batch_file, 'r') as f:
                        batch_data = json.load(f)

                    # Extract file count from the snapshot structure
                    # GENERATE_SNAPSHOT_STATS outputs: { "file_statistics": { "file_count": N } }
                    file_stats = batch_data.get("file_statistics", {})
                    file_count = file_stats.get("file_count", 0)

                    # Fallback to batch_info.file_count if file_statistics not present
                    if file_count == 0:
                        batch_info = batch_data.get("batch_info", {})
                        file_count = batch_info.get("file_count", 0)

                    # Legacy support: check for files_in_batch
                    if file_count == 0:
                        file_count = batch_data.get("files_in_batch", 0)

                    total_files += file_count

                except (json.JSONDecodeError, FileNotFoundError, PermissionError, OSError, UnicodeDecodeError):
                    logging.exception(f"Error parsing batch file {batch_file}")
                    continue

            return {
                "files_processed": total_files,
                "current_batch": batch_count
            }

        except (json.JSONDecodeError, FileNotFoundError, PermissionError, OSError, UnicodeDecodeError):
            logging.exception("Error parsing realtime stats")
            return {}

    def _extract_error_from_log(self, log_file: str, max_lines: int = 50) -> str:
        """
        Extract error information from the Nextflow log file.

        Looks for common Nextflow error patterns and returns a concise
        error message for display to the user.

        Args:
            log_file: Path to the nextflow.log file
            max_lines: Maximum number of lines to read from the end of the file

        Returns:
            Extracted error message or empty string if no specific error found
        """
        try:
            if not os.path.exists(log_file):
                return ""

            # Read the last N lines of the log file
            with open(log_file, 'r') as f:
                lines = f.readlines()

            # Get last max_lines lines
            tail_lines = lines[-max_lines:] if len(lines) > max_lines else lines

            # Common Nextflow error patterns to look for (in priority order)
            error_patterns = [
                # Parameter validation errors (high priority)
                (r"Validation of pipeline parameters failed", "Parameter validation failed"),
                (r"is less than", "Parameter value too low"),
                (r"is greater than", "Parameter value too high"),
                (r"Required parameter is missing", "Required parameter missing"),
                # Parameter/config errors
                (r"Unknown config attribute", "Configuration error"),
                (r"Not a valid project name", "Invalid project/repository name"),
                (r"Cannot find revision", "Invalid branch or revision"),
                (r"No such file", "File not found"),
                (r"Missing required parameter", "Missing required parameter"),
                # nf-schema: "--chopper_minlength (abc): Value is [string]
                # but should be [integer]" (wording checked on 3.0.0).
                (r"Value is \[\w+\] but should be \[\w+\]", "Parameter has the wrong type"),
                (r"Invalid value for", "Invalid parameter value"),
                # Docker/container errors
                (r"docker.*not found", "Docker not found or not running"),
                (r"singularity.*not found", "Singularity not found"),
                (r"Cannot pull container", "Failed to pull container image"),
                (r"Unable to pull", "Failed to pull container image"),
                # The local executor refuses a task whose memory request is
                # above physical RAM and aborts the run; a Kraken2 request
                # sized from a database larger than the laptop produced
                # exactly this, and the header showed the last log line
                # instead (field audit 2026-10-28, H1).
                (r"exceeds available memory", "Task needs more memory than this machine has"),
                (r"exceeds available CPUs", "Task needs more CPUs than this machine has"),
                # Process errors
                (r"Error executing process", "Process execution failed"),
                (r"Command exit status", "Command failed"),
                (r"Pipeline completed with errors", "Pipeline failed"),
                # Connection/network errors
                (r"Unable to access", "Unable to access resource"),
                (r"Connection refused", "Connection refused"),
                # General errors (lower priority)
                (r"ERROR ~", None),  # Nextflow error message format
            ]

            # Search for error patterns in the log
            error_lines = []
            for line in tail_lines:
                line_stripped = line.strip()

                # Skip empty lines
                if not line_stripped:
                    continue

                # Check for error patterns
                for pattern, error_type in error_patterns:
                    if re.search(pattern, line_stripped, re.IGNORECASE):
                        # Clean up the line
                        clean_line = line_stripped
                        # Remove ANSI color codes if present
                        clean_line = re.sub(r'\x1b\[[0-9;]*m', '', clean_line)
                        # Remove timestamp prefix if present
                        clean_line = re.sub(r'^\[\d{4}-\d{2}-\d{2}.*?\]\s*', '', clean_line)
                        # Remove leading special chars
                        clean_line = re.sub(r'^[\s\-\*\>]+', '', clean_line)

                        if clean_line and clean_line not in error_lines:
                            error_lines.append(clean_line)
                            # Capture "Caused by:" context from following lines
                            line_idx = tail_lines.index(line)
                            for offset in range(1, 4):
                                if line_idx + offset < len(tail_lines):
                                    ctx = tail_lines[line_idx + offset].strip()
                                    ctx = re.sub(r'\x1b\[[0-9;]*m', '', ctx)
                                    if ctx and ('Caused by' in ctx or 'Command error' in ctx or ctx.startswith('>')):
                                        error_lines.append(ctx)
                        break

            # Return the most relevant error lines (up to 3)
            if error_lines:
                # Prioritize lines with "ERROR" or specific error messages
                priority_errors = [ln for ln in error_lines if 'ERROR' in ln.upper()]
                if priority_errors:
                    return "; ".join(priority_errors[:2])
                return "; ".join(error_lines[:2])

            # If no specific error pattern found, return last few non-empty lines
            non_empty_lines = [ln.strip() for ln in tail_lines if ln.strip()]
            if non_empty_lines:
                return non_empty_lines[-1][:200]  # Last line, truncated

            return ""

        except (FileNotFoundError, PermissionError, OSError, UnicodeDecodeError):
            logging.exception("Error extracting error from log")
            return ""


