"""Structure of the CI and release workflows.

The workflows cannot be run from a checkout, so these tests parse the YAML and
assert the properties the release depends on: which actions are used, the
order of the frontend commands, that the release builds the frontend before
the wheel, and that no install runs package scripts. Every assertion names the
workflow and step it concerns.
"""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

pytestmark = pytest.mark.unit

WORKFLOWS = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows"
ALL_FILES = sorted(f.name for f in [*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])
FILES = ("tests.yml", "publish.yml", "dependency-health.yml")

FRONTEND_COMMANDS = (
    "npm ci --ignore-scripts",
    "npm run typecheck",
    "npm run lint",
    "npm run test",
    "npm run build",
    "npm run size",
    "npm run check:api",
)


def _load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def _job(name, job):
    jobs = _load(name)["jobs"]
    assert job in jobs, f"{name}: job '{job}' is missing (has {sorted(jobs)})"
    return jobs[job]


def _steps(name, job):
    return _job(name, job)["steps"]


def _run_text(step):
    return " && ".join(
        line.strip() for line in str(step.get("run", "")).splitlines()
        if line.strip() and not line.strip().startswith("#"))


def _index(name, job, needle):
    """Index of the first step of the job whose run text contains needle."""
    for i, step in enumerate(_steps(name, job)):
        if needle in _run_text(step):
            return i
    pytest.fail(f"{name}, job '{job}': no step runs '{needle}'")


def _command_indices(name, job, commands):
    return [_index(name, job, c) for c in commands]


@pytest.mark.parametrize("name", FILES)
def test_workflow_files_parse(name):
    assert isinstance(_load(name), dict), f"{name} is not a YAML mapping"


def test_only_github_owned_actions():
    assert set(FILES) <= set(ALL_FILES), f"workflow files not found: {ALL_FILES}"
    for name in ALL_FILES:
        for job, body in _load(name)["jobs"].items():
            for step in body.get("steps", []):
                uses = step.get("uses")
                if uses:
                    assert uses.startswith("actions/"), (
                        f"{name}, job '{job}': '{uses}' is not owned by GitHub; "
                        f"the repository refuses third-party actions")


def test_node_is_set_up_from_the_nvmrc_in_every_job_that_uses_npm():
    for name in FILES:
        for job, body in _load(name)["jobs"].items():
            steps = body.get("steps", [])
            if not any("npm " in _run_text(s) for s in steps):
                continue
            setups = [s for s in steps
                      if str(s.get("uses", "")).startswith("actions/setup-node@")]
            assert setups, f"{name}, job '{job}': npm is used without actions/setup-node"
            assert setups[0]["with"].get("node-version-file") == "frontend/.nvmrc", (
                f"{name}, job '{job}': setup-node must read frontend/.nvmrc")
            first_npm = next(i for i, s in enumerate(steps) if "npm " in _run_text(s))
            assert steps.index(setups[0]) < first_npm, (
                f"{name}, job '{job}': setup-node comes after the first npm step")


def test_installs_never_run_package_scripts():
    found = 0
    for name in FILES:
        for job, body in _load(name)["jobs"].items():
            for step in body.get("steps", []):
                for line in _run_text(step).split(" && "):
                    if re.search(r"\bnpm\b.*\b(ci|install|i)\b", line):
                        found += 1
                        assert re.search(r"\bci\b", line) and "--ignore-scripts" in line, (
                            f"{name}, job '{job}': '{line}' must be "
                            f"'npm ci ... --ignore-scripts'")
    assert found >= 4, f"expected npm installs in four places, found {found}"


def test_frontend_job_runs_its_commands_in_order():
    idx = _command_indices("tests.yml", "frontend", FRONTEND_COMMANDS)
    assert idx == sorted(idx) and len(set(idx)) == len(idx), (
        f"tests.yml, job 'frontend': commands {FRONTEND_COMMANDS} are not "
        f"one step each in this order (step indices {idx})")
    job = _job("tests.yml", "frontend")
    workdir = job.get("defaults", {}).get("run", {}).get("working-directory")
    assert workdir == "frontend", "tests.yml, job 'frontend': runs outside frontend/"


def test_frontend_job_is_bounded():
    assert "timeout-minutes" in _job("tests.yml", "frontend"), (
        "tests.yml, job 'frontend': no timeout-minutes")


def test_e2e_job_builds_then_runs_the_browser_tests():
    job = "e2e"
    wanted = (
        "frontend ci --ignore-scripts",
        "frontend run build",
        'pip install -e ".[dev,e2e]"',
        "python -m playwright install --with-deps chromium",
        "NANOMETA_E2E=1 pytest tests/e2e -o addopts=\"\"",
    )
    idx = _command_indices("tests.yml", job, wanted)
    assert idx == sorted(idx), (
        f"tests.yml, job '{job}': steps are out of order {dict(zip(wanted, idx))}")
    setups = [s for s in _steps("tests.yml", job)
              if str(s.get("uses", "")).startswith("actions/setup-python@")]
    assert setups and str(setups[0]["with"]["python-version"]) == "3.12", (
        f"tests.yml, job '{job}': Python must be 3.12")
    timeout = _job("tests.yml", job).get("timeout-minutes")
    assert isinstance(timeout, int) and timeout > 0, (
        f"tests.yml, job '{job}': needs a job-level timeout-minutes")


def test_default_pytest_job_needs_no_node():
    for i, step in enumerate(_steps("tests.yml", "pytest")):
        assert "npm" not in _run_text(step) and "setup-node" not in str(step.get("uses", "")), (
            f"tests.yml, job 'pytest', step {i}: the default suite must run without Node")


def test_release_builds_the_frontend_before_the_wheel():
    build = _index("publish.yml", "build", "python -m build")
    install = _index("publish.yml", "build", "npm --prefix frontend ci --ignore-scripts")
    frontend = _index("publish.yml", "build", "npm --prefix frontend run build")
    assert install < frontend < build, (
        f"publish.yml, job 'build': frontend install {install}, build {frontend} "
        f"must come before 'python -m build' ({build})")


def test_release_starts_from_a_clean_build_directory():
    clean = _index("publish.yml", "build", "rm -rf build dist")
    assert clean < _index("publish.yml", "build", "python -m build"), (
        "publish.yml, job 'build': stale build/ and dist/ must be removed before the build")
    for step in _steps("publish.yml", "build"):
        assert "actions/cache" not in str(step.get("uses", "")), (
            "publish.yml, job 'build': a cache could restore a stale build/ directory")


def test_release_builds_the_wheel_from_the_sdist():
    """`python -m build` with no flag builds the wheel from the sdist, so the
    source tree's build/ is never consulted; --wheel would reuse it."""
    for step in _steps("publish.yml", "build"):
        for line in _run_text(step).splitlines():
            if "python -m build" in line:
                assert "--wheel" not in line and "--sdist" not in line and " -w" not in line, (
                    f"publish.yml, job 'build': {line.strip()!r} must not select one "
                    f"distribution; a wheel built from the source tree reuses build/lib")


def test_release_requires_the_frontend_in_the_wheel():
    build = _index("publish.yml", "build", "python -m build")
    check = _index(
        "publish.yml", "build",
        'NANOMETA_REQUIRE_FRONTEND=1 pytest tests/test_wheel_ships_assets.py -o addopts=""')
    assert check > build, (
        f"publish.yml, job 'build': the wheel check (step {check}) must follow 'python -m build' ({build})")


def test_release_lists_the_wheel_dist_entries():
    listing = _index("publish.yml", "build", "web/dist")
    assert listing > _index("publish.yml", "build", "python -m build"), (
        "publish.yml, job 'build': the web/dist listing must follow the build")


def test_release_keeps_its_existing_steps_in_order():
    names = [s.get("name") or s.get("uses") for s in _steps("publish.yml", "build")]
    order = ["Build", "The wheel carries the release tag", "actions/upload-artifact@v4"]
    positions = [names.index(n) for n in order]
    assert positions == sorted(positions), (
        f"publish.yml, job 'build': Build, tag check and upload are out of order: {names}")
    twine = _index("publish.yml", "build", "twine check dist/*")
    assert twine == names.index("Build"), "publish.yml: twine check must stay in the Build step"
    publish = [s.get("name", "") for s in _steps("publish.yml", "publish")]
    assert any("OIDC" in n for n in publish), "publish.yml, job 'publish': OIDC upload step is gone"


def test_dependency_health_audits_the_frontend_production_dependencies():
    install = _index("dependency-health.yml", "dependency-health", "npm ci --ignore-scripts")
    audit = _index("dependency-health.yml", "dependency-health", "npm audit --omit=dev")
    assert install < audit, "dependency-health.yml: npm audit must follow npm ci"
    step = _steps("dependency-health.yml", "dependency-health")[audit]
    assert step.get("working-directory") == "frontend", (
        "dependency-health.yml, npm audit step: must run in frontend/")
    assert "|| true" not in _run_text(step), (
        "dependency-health.yml, npm audit step: findings must fail the run, as pip-audit does")


def test_e2e_job_cannot_pass_by_skipping():
    job = "e2e"
    steps = _steps("tests.yml", job)
    run = _index("tests.yml", job, "NANOMETA_E2E=1 pytest tests/e2e")
    text = _run_text(steps[run])
    assert " -rs" in text and "--junitxml=" in text, (
        f"tests.yml, job '{job}', step {run}: pytest needs -rs and --junitxml to report skips")
    guard = [i for i, st in enumerate(steps)
             if "junit" in _run_text(st) and "skipped" in _run_text(st)]
    assert guard and guard[0] > run, (
        f"tests.yml, job '{job}': no step after the tests fails on skipped tests (junit 'skipped')")
    assert "if" not in steps[guard[0]] or "success()" in str(steps[guard[0]]["if"]), (
        f"tests.yml, job '{job}', step {guard[0]}: the skip guard must run after a passing test step")


def test_e2e_job_keeps_the_frontend_dependencies_for_the_tests():
    job = "e2e"
    install = _index("tests.yml", job, "frontend ci --ignore-scripts")
    run = _index("tests.yml", job, "NANOMETA_E2E=1 pytest tests/e2e")
    assert install < run, f"tests.yml, job '{job}': npm ci must precede the browser tests (axe-core)"
    for i, step in enumerate(_steps("tests.yml", job)):
        assert "node_modules" not in _run_text(step), (
            f"tests.yml, job '{job}', step {i}: node_modules must stay for the tests")


def test_release_checks_the_wheel_it_uploads():
    job = "build"
    select = _index("publish.yml", job, "GITHUB_ENV")
    check = _index("publish.yml", job,
                   'NANOMETA_REQUIRE_FRONTEND=1 pytest tests/test_wheel_ships_assets.py')
    text = _run_text(_steps("publish.yml", job)[select])
    assert "NANOMETA_WHEEL" in text and "NANOMETA_SDIST" in text, (
        f"publish.yml, job '{job}', step {select}: must export NANOMETA_WHEEL and NANOMETA_SDIST")
    assert "exit 1" in text, (
        f"publish.yml, job '{job}', step {select}: must fail unless exactly one wheel exists")
    assert _index("publish.yml", job, "python -m build") < select < check, (
        f"publish.yml, job '{job}': select the artifacts after the build and before the check")


def test_release_checks_the_wheel_before_it_uploads_it():
    names = [s.get("name") or s.get("uses") for s in _steps("publish.yml", "build")]
    check = _index("publish.yml", "build", "NANOMETA_REQUIRE_FRONTEND=1 pytest")
    assert check < names.index("actions/upload-artifact@v4"), (
        "publish.yml, job 'build': the wheel check must come before the artifact upload")


def test_release_listing_is_not_cut_short_by_a_closed_pipe():
    step = _steps("publish.yml", "build")[_index("publish.yml", "build", "web/dist")]
    text = _run_text(step)
    assert not ("tee" in text and "grep -q" in text), (
        "publish.yml, listing step: 'grep -q' after 'tee' closes the pipe early; "
        "write the listing to a file, print it, then grep the file")
