"""The Deployment page from /v2 in a browser (plan 4f Task 10): the exit of plan 4f.

Every server is the end-to-end server of ``conftest.py`` (the API, the /v2
page and, with ``full_dash``, the application's Dash interface, in one
process), over an installation of the Preparation rig
(``tests/e2e/preparation_rig.py``): a fake Kraken2 database, two genomes
with their BLAST databases, the taxid mappings of the database in the
project, and the watchlist state file the watchlist service writes at boot.
The bundles are written by the real ``BundleManager`` (engine conda, no
pre-warm, unless a test holds a pre-warm on purpose). No request leaves the
machine: ``requests`` refuses and records every request (``rig.network``).

Besides the Preparation rig's fakes, ``DeployTools`` puts a fake
``nextflow`` and a fake ``kraken2`` first on ``PATH``: both answer their
version (so the tool versions of a bundle equal this machine's, and the
Nextflow floor holds), and ``nextflow run`` (a conda pre-warm scenario) can
be held at its start while it keeps a child process of its own, so a test
can cancel an export while a child process runs and then look for both
processes. ``NXF_PLUGINS_DIR`` names a plugin folder holding nf-schema, and
the configuration's ``pipeline_source`` is a local checkout naming that
plugin, so a bundle is complete and its verification reads "Safe to
import.".

Expected sentences come from Python (the modules that write them) or from
the server's answers; the page's fixed words are those of
``frontend/src/deployment/words.ts``.
"""

import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path

import pytest

from nanometa_live.core.utils.paths import CALLBACK_CACHE_RE

from .conftest import (
    _clear_process_state, _forget_watchlist_files, dialog_opened, new_context,
    outside_requests, serious_violations)
from .preparation_rig import Organism, PrepRig, wait_for

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
API = "/api/v1"
#: A refusal "at once": the answer to a start refused by the lock or by a
#: run. The answer takes one request; the bound leaves room for a loaded
#: machine.
REFUSAL_BOUND_S = 2.0
#: A Dash background worker is a spawned process that imports the
#: application before it reaches the lock.
DASH_WORKER_S = 60
#: An open Dash tab follows a change of the configuration service on
#: config.changed, or at the latest at its next polling tick (60 s idle).
DASH_FOLLOW_S = 75

LAN_PEER = ("192.168.1.9", 5555)

# The page's fixed words (frontend/src/deployment/words.ts).
PAGE = "Deployment"
EXPORT = "Export Bundle"
IMPORT = "Import Bundle"
VERIFY = "Verify Bundle (dry run)"
CANCEL = "Cancel"
SAVE_TO = "Save to"
FILENAME = "Filename"
BUNDLE_PATH = "Bundle Path"
SPECIES_DB = "Species DB"
PRE_WARM = ("Pre-warm conda environments before export (downloads ~5 GB and "
            "adds ~30 min) -- leave off on restricted internet; the field "
            "machine can build the environments itself on first run")
EXPORT_NOTICES = "Export notices"
IMPORT_NOTICES = "Import notices"
VERIFY_NOTICES = "Verification notices"
REPLACE_OFFER = "Replace it"
# frontend/src/configuration/words.ts
OFFLINE_ON = ("Offline mode is on: no network calls are made. It is switched "
              "with Offline in the header.")

BUILD_NAME = "E2E field kit"
FIELD_NAME = "E2E field machine before import"
ORGANISMS = [Organism("Francisella tularensis", 263),
             Organism("Yersinia pestis", 632)]

DEPLOY_CONTROL_ENV = "NANOMETA_E2E_DEPLOY"
HOLD_TIMEOUT_S = 120

#: ``nextflow`` and ``kraken2`` in one script, which dispatches on the name
#: it was run by. ``nextflow run`` records its pid and its child's in
#: ``runs/`` and, while ``hold`` exists, waits for ``release``.
_FAKE = r'''#!{python}
"""A fake tool written by tests/e2e/test_v2_deployment.py: no JVM, no network."""
import json
import os
import subprocess
import sys
import time

CONTROL = os.environ["{env}"]
TOOL = os.path.basename(sys.argv[0])
ARGS = sys.argv[1:]

if TOOL == "kraken2":
    print("Kraken version 2.1.6")
    sys.exit(0)
if ARGS[:1] in (["-version"], ["-v"], ["--version"]):
    print("")
    print("      N E X T F L O W")
    print("      version 26.10.8 build 5965")
    sys.exit(0)

# nextflow run ...: one conda pre-warm scenario.
held = os.path.exists(os.path.join(CONTROL, "hold"))
child = None
if held:
    # A process of the run's own, as a Nextflow launcher starts its JVM.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
runs = os.path.join(CONTROL, "runs")
os.makedirs(runs, exist_ok=True)
stamp = "{{}}.{{}}".format(time.time_ns(), os.getpid())
with open(os.path.join(runs, "." + stamp), "w") as handle:
    json.dump({{"pid": os.getpid(), "child": child.pid if child else None,
               "held": held}}, handle)
os.replace(os.path.join(runs, "." + stamp), os.path.join(runs, stamp))
if held:
    deadline = time.monotonic() + {timeout}
    while not os.path.exists(os.path.join(CONTROL, "release")):
        if time.monotonic() > deadline:
            break
        time.sleep(0.05)
    child.kill()
    child.wait()
sys.exit(1)
'''


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _load() -> float:
    return round(os.getloadavg()[0], 2)


class DeployTools:
    """The fake ``nextflow`` and ``kraken2``, the plugin folder and the
    pipeline checkout of one test."""

    def __init__(self, root: Path, monkeypatch):
        self.root = root
        self.bin = root / "bin"
        self.control = root / "control"
        self.bin.mkdir(parents=True)
        self.control.mkdir(parents=True)
        script = _FAKE.format(python=sys.executable, env=DEPLOY_CONTROL_ENV,
                              timeout=HOLD_TIMEOUT_S)
        for tool in ("nextflow", "kraken2"):
            path = self.bin / tool
            path.write_text(script)
            path.chmod(0o755)
        self.plugins = root / "nxf_plugins"
        (self.plugins / "nf-schema-2.4.2" / "classes").mkdir(parents=True)
        (self.plugins / "nf-schema-2.4.2" / "classes" / "plugin.txt").write_text(
            "a cached plugin\n")
        self.pipeline = root / "pipeline"
        self.pipeline.mkdir()
        (self.pipeline / "main.nf").write_text("// a checkout: the fakes run nothing\n")
        (self.pipeline / "nextflow.config").write_text(
            "plugins {\n    id 'nf-schema@2.4.2'\n}\n")
        self._monkeypatch = monkeypatch

    def install(self) -> "DeployTools":
        """Put the fakes first on PATH (after any rig's own fakes)."""
        mp = self._monkeypatch
        mp.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        mp.setenv(DEPLOY_CONTROL_ENV, str(self.control))
        mp.setenv("NXF_PLUGINS_DIR", str(self.plugins))
        return self

    def hold(self) -> None:
        (self.control / "release").unlink(missing_ok=True)
        (self.control / "hold").write_text("")

    def release(self) -> None:
        (self.control / "hold").unlink(missing_ok=True)
        (self.control / "release").write_text("")

    def runs(self) -> list:
        folder = self.control / "runs"
        if not folder.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(folder.iterdir())
                if not p.name.startswith(".")]

    def held_runs(self) -> list:
        return [r for r in self.runs() if r["held"]]


def _alive(pid: int) -> bool:
    """Whether ``pid`` names a process that is running (a zombie is not)."""
    import psutil
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _fake_processes(tools: DeployTools) -> list:
    """Every process running a fake of ``tools`` or a child it started."""
    import psutil
    found = []
    pids = {r["pid"] for r in tools.runs()} | {
        r["child"] for r in tools.runs() if r["child"]}
    for proc in psutil.process_iter(["pid", "cmdline", "status"]):
        try:
            line = " ".join(proc.info["cmdline"] or [])
            if proc.info["status"] == psutil.STATUS_ZOMBIE:
                continue
            if str(tools.bin) in line or proc.info["pid"] in pids:
                found.append((proc.info["pid"], line))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


def _write_mappings(rig: PrepRig) -> Path:
    """The taxid mappings of the rig's database, where the app writes them
    (the project's mappings folder, named by the database hash)."""
    from nanometa_live.core.taxonomy import taxid_mapping
    db = str(rig.db)
    collection = taxid_mapping.TaxidMappingCollection(
        database_path=db, database_hash=taxid_mapping.get_database_hash(db))
    path = taxid_mapping.get_mapping_cache_path(db)
    collection.save(str(path))
    assert Path(path).is_relative_to(rig.project), path
    return Path(path)


@pytest.fixture
def deploy(tmp_path, monkeypatch, dataset_clear):
    """``deploy(name, analysis_name) -> PrepRig``: an installation with two
    genomes, its mappings and the fakes of this module, whose configuration
    names the pipeline checkout. Each call makes a new installation and
    points the process's data and project folders at it, as starting the
    application on it would."""
    tools = DeployTools(tmp_path / "deploy_tools", monkeypatch)
    made = []

    def make(name: str, analysis_name: str = BUILD_NAME) -> PrepRig:
        rig = PrepRig(tmp_path / name, dataset_clear.results_dir, list(ORGANISMS),
                      monkeypatch, extra={
                          "analysis_name": analysis_name,
                          "pipeline_source": str(tools.pipeline),
                          "pipeline_profile": "conda"})
        tools.install()               # first on PATH, after the rig's fakes
        for organism in ORGANISMS:
            rig.add_genome(organism.taxid, organism.name)
        _write_mappings(rig)
        rig.deploy = tools
        made.append(rig)
        return rig

    try:
        yield make
    finally:
        tools.release()               # a held fake ends at once
        for rig in made:
            rig.tools.release_all()
        PrepRig.forget()


@pytest.fixture
def offline_switches(monkeypatch):
    """The import's offline initialisation of the network clients is
    recorded and not run, so a test changes no process singleton that a
    later test reads (as the Configuration page's tests do)."""
    import nanometa_live.app.app as app_module
    switched: list = []
    monkeypatch.setattr(app_module, "_init_offline_mode",
                        lambda offline, genome_cache_dir=None: switched.append(offline))
    return switched


def _serve(live_server, rig: PrepRig, *, full_dash: bool = False):
    return live_server.with_config(rig.config, full_dash=full_dash)


def _move_to(live_server, server, rig_factory, name: str, analysis_name: str):
    """Stop ``server`` and start a server of a new installation, after
    forgetting what this process held, as starting the application on
    another machine would. Only what is on disk carries over."""
    server.stop()
    server._socket.close()
    _clear_process_state()
    _forget_watchlist_files()
    PrepRig.forget()
    rig = rig_factory(name, analysis_name)
    return rig, _serve(live_server, rig, full_dash=True)


# --------------------------------------------------------------------------- #
# What the server holds
# --------------------------------------------------------------------------- #

def _job(server, job_id: str) -> dict:
    return server.get_json(f"{API}/jobs/{job_id}")


def _job_ended(server, job_id: str, timeout_s: float = 60) -> dict:
    def ended():
        job = _job(server, job_id)
        return job if job["state"] not in ("queued", "running") else None
    return wait_for(ended, timeout_s, f"job {job_id} to end")


def _detail(server, job_id: str) -> dict:
    return server.get_json(f"{API}/deployment/jobs/{job_id}")


def _token(context, server) -> dict:
    from nanometa_live.api.write_guard import cookie_name
    port = int(server.rsplit(":", 1)[1])
    token = {c["name"]: c["value"] for c in context.cookies()}[cookie_name(port)]
    return {"Origin": server.origin, "Cookie": f"{cookie_name(port)}={token}"}


def _manifest(bundle: Path) -> dict:
    with tarfile.open(bundle) as archive:
        member = next(m for m in archive.getmembers()
                      if m.name.rsplit("/", 1)[-1] == "manifest.json")
        return json.loads(archive.extractfile(member).read())


def _copy_database(rig: PrepRig, where: Path) -> Path:
    """The species database as an operator carries it to the field
    machine: the same files in another folder."""
    shutil.copytree(rig.db, where)
    return where


# --------------------------------------------------------------------------- #
# The /v2 page
# --------------------------------------------------------------------------- #

def _open(page, server):
    page.goto(server + "/v2/deployment")
    _expect()(page.get_by_role("heading", name=EXPORT)).to_be_visible()
    # The server's defaults have arrived. ``fill`` selects a field's text and
    # then types: a default that lands between the two is kept in front of the
    # typed path, and the export is refused (CI, 2026-12-24).
    _expect()(page.get_by_label(SAVE_TO, exact=True)).not_to_have_value("")


def _answer(page, method: str, part: str):
    return page.expect_response(lambda r: r.request.method == method
                                and f"{API}{part}" in r.url)


def _region(page, label: str, assertive: bool = False):
    return page.get_by_role("alert" if assertive else "status", name=label)


def _fill_export(page, folder: Path, filename: str, *, pre_warm: bool = False):
    page.get_by_label(SAVE_TO, exact=True).fill(str(folder))
    page.get_by_label(FILENAME, exact=True).fill(filename)
    if pre_warm:
        page.get_by_label(PRE_WARM, exact=True).check()


def _start_export(page) -> dict:
    with _answer(page, "POST", "/deployment/export") as answer:
        page.get_by_role("button", name=EXPORT, exact=True).click()
    assert answer.value.status == 202, answer.value.text()
    return answer.value.json()["job"]


# --------------------------------------------------------------------------- #
# Dash's Deployment tab
# --------------------------------------------------------------------------- #

def _open_dash(page, server, tab: str = ".tab-deployment", ready: str = "#export-bundle-btn"):
    # The welcome dialog is for a first visit (the local Store
    # ``welcome-shown``); these pages have seen it.
    page.add_init_script("try { localStorage.setItem('welcome-shown', 'true') } "
                         "catch (e) {}")
    page.goto(server + "/")
    # Dash renders its layout after its start-up callbacks: slow on a
    # loaded machine.
    page.locator(tab).click(timeout=DASH_WORKER_S * 1000)
    _expect()(page.locator(ready)).to_be_visible(timeout=DASH_WORKER_S * 1000)
    _expect()(page.locator(".modal.show")).to_have_count(0, timeout=DASH_WORKER_S * 1000)


def _dash_force_export(dash, folder: Path, filename: str) -> None:
    """Dash's export of an acknowledged incomplete bundle, with pre-warm.

    Dash's plain Export runs the readiness check in its background worker,
    a spawned process in which the rig's ``ReadyChecker`` is not in place:
    the real checker would probe docker, conda and the network there. The
    export an operator starts after acknowledging readiness warnings
    ("Export Incomplete Bundle") skips that check and reaches the same
    export (``_run_export``, under the installation's lock), so the tests
    take it: the force area, which the readiness worker shows for warnings,
    is shown, its acknowledgement ticked and its button clicked."""
    dash.locator("#bundle-export-directory").fill(str(folder))
    dash.locator("#bundle-export-filename").fill(filename)
    prewarm = dash.locator("#bundle-export-prewarm")
    if not prewarm.is_checked():
        prewarm.check()
    dash.evaluate("document.getElementById('export-force-area').style.display = 'block'")
    check = dash.locator("#export-force-check")
    if not check.is_checked():
        check.check()
    _expect()(dash.locator("#export-force-btn")).to_be_enabled(timeout=DASH_WORKER_S * 1000)
    dash.locator("#export-force-btn").click()


def _dash_body(page, act, wanted) -> str:
    """The body of the first Dash callback request ``wanted(body)`` accepts
    that ``act`` causes; that request is aborted, so it changes nothing."""
    held: list = []

    def handle(route):
        request = route.request
        try:
            body = json.loads(request.post_data or "{}")
        except ValueError:
            body = {}
        if request.method == "POST" and not held and wanted(body):
            held.append(request.post_data)
            route.abort()
        else:
            route.fallback()
    page.route("**/_dash-update-component", handle)
    try:
        act()
        deadline = time.monotonic() + 60
        while not held:
            if time.monotonic() > deadline:
                raise AssertionError("no such Dash request")
            page.wait_for_timeout(100)
    finally:
        page.unroute("**/_dash-update-component", handle)
    return held[0]


def _clicked(component: str):
    def wanted(body) -> bool:
        for group in body.get("inputs") or []:
            for item in group if isinstance(group, list) else [group]:
                if (item.get("id") == component and item.get("property") == "n_clicks"
                        and item.get("value")):
                    return True
        return False
    return wanted


def _fired_by(prop: str):
    return lambda body: prop in (body.get("changedPropIds") or [])


# --------------------------------------------------------------------------- #
# 1. Export, verify and import from /v2
# --------------------------------------------------------------------------- #

def test_export_verify_import_round_trip_from_v2(live_server, context, deploy,
                                                 offline_switches, tmp_path):
    """A bundle exported from /v2 (conda, no pre-warm) carries the genomes,
    the mappings and the watchlist state with no export warning; on a
    second installation's server its verification reads "Safe to import.",
    and its import ends "Imported.". While the import holds the
    installation's lock, the run controls say why Start waits. After it,
    that server's open Dash tab and its /v2 Configuration page show the
    imported configuration with offline mode on, and the Preparation page
    states the index and mappings records of the import."""
    import threading

    from nanometa_live.api import deployment_jobs
    from nanometa_live.core.workflow.bundle_adoption import IMPORTED_RECORD
    from nanometa_live.viewmodels.run_control import IMPORT_RUNNING

    rig = deploy("build")
    server = _serve(live_server, rig)
    out = tmp_path / "bundles"
    out.mkdir()
    page = context.new_page()
    _open(page, server)

    # Export.
    _fill_export(page, out, "field_kit.tar.gz")
    clicked = time.monotonic()
    job = _start_export(page)
    done = _job_ended(server, job["id"], 120)
    export_s = time.monotonic() - clicked
    assert done["state"] == "done", done
    detail = _detail(server, job["id"])
    bundle = out / "field_kit.tar.gz"
    assert detail["path"] == str(bundle), detail
    assert detail["warnings"] == [], detail["warnings"]
    assert sorted(p.name for p in out.iterdir()) == ["field_kit.tar.gz"]
    region = _region(page, EXPORT_NOTICES)
    _expect()(region).to_contain_text(done["outcome_text"])
    _expect()(region).to_contain_text(str(bundle))
    manifest = _manifest(bundle)
    with tarfile.open(bundle) as archive:
        names = {m.name.removeprefix("./") for m in archive.getmembers()}
    for taxid in (263, 632):
        assert f"genomes/{taxid}.fasta" in names, sorted(names)
    assert any(n.startswith("mappings/") and n.endswith("_mappings.json") for n in names)
    assert "watchlist_state.yaml" in names, sorted(names)
    assert rig.holder() is None
    print(f"\nexport of the small installation: {export_s:.2f} s from the click "
          f"to the job's end (50 ms polling), "
          f"{bundle.stat().st_size} bytes (load {_load()})")

    # The field machine: another installation, with the database carried
    # across beside the bundle.
    field_db = _copy_database(rig, tmp_path / "carried" / "kraken_db")
    page.close()
    field, server = _move_to(live_server, server, deploy, "field", FIELD_NAME)
    assert field.data != rig.data

    # Its Dash tab is open on the Configuration tab and follows the service
    # (its first follow replaces the layout's offline copy with the
    # service's: offline off).
    dash = context.new_page()
    _open_dash(dash, server, ".tab-config", "#analysis-name-input")
    _expect()(dash.locator("#offline-mode-toggle")).not_to_be_checked(
        timeout=DASH_FOLLOW_S * 1000)
    _expect()(dash.locator("#analysis-name-input")).to_have_value(FIELD_NAME)

    page = context.new_page()
    _open(page, server)
    page.get_by_label(BUNDLE_PATH, exact=True).fill(str(bundle))
    page.get_by_label(SPECIES_DB, exact=True).fill(str(field_db))

    # Verify.
    with _answer(page, "POST", "/deployment/verify") as answer:
        page.get_by_role("button", name=VERIFY).click()
    assert answer.value.status == 202, answer.value.text()
    verify_id = answer.value.json()["job"]["id"]
    verified = _job_ended(server, verify_id)
    assert (verified["state"], verified["outcome_text"]) == ("done", "Safe to import."), (
        verified, _detail(server, verify_id))
    _expect()(_region(page, VERIFY_NOTICES)).to_contain_text("Safe to import.")
    assert field.holder() is None                  # a verify takes no lock

    # Import, held after its copy, under the lock, to read the run controls.
    holding, release = threading.Event(), threading.Event()
    adopt = deployment_jobs.adopt_imported_bundle

    def held_adopt(*args, **kwargs):
        holding.set()
        release.wait(60)
        return adopt(*args, **kwargs)
    deployment_jobs.adopt_imported_bundle = held_adopt
    switched_before = len(offline_switches)
    try:
        clicked = time.monotonic()
        with _answer(page, "POST", "/deployment/import") as answer:
            page.get_by_role("button", name=IMPORT, exact=True).click()
        assert answer.value.status == 202, answer.value.text()
        import_id = answer.value.json()["job"]["id"]
        assert holding.wait(60), "the import did not reach its adoption"
        held_at = time.monotonic()
        assert field.holder() == ("v2", "Import bundle"), field.holder()
        start = server.get_json(f"{API}/run/status")["controls"]["start"]
        assert (start["available"], start["reason"]) == (False, IMPORT_RUNNING), start
    finally:
        held_for = time.monotonic() - held_at if holding.is_set() else 0.0
        release.set()
        deployment_jobs.adopt_imported_bundle = adopt
    imported = _job_ended(server, import_id, 120)
    assert (imported["state"], imported["outcome_text"]) == ("done", "Imported."), (
        imported, _detail(server, import_id))
    import_s = time.monotonic() - clicked - held_for
    _expect()(_region(page, IMPORT_NOTICES)).to_contain_text("Imported.")
    assert field.holder() is None
    assert offline_switches[switched_before:] == [True]    # the adoption's
    assert (field.data / "config.yaml").is_file()
    print(f"import of the small installation: {import_s:.2f} s without the "
          f"{held_for:.2f} s it was held (load {_load()})")

    # The server holds the imported configuration, offline.
    view = server.get_json(f"{API}/config")["view"]
    assert server.get_json(f"{API}/run/status")["offline"] is True
    label = next(f["label"] for g in view["groups"] for f in g["fields"]
                 if f["key"] == "analysis_name")

    # Its open Dash tab follows.
    _expect()(dash.locator("#analysis-name-input")).to_have_value(
        BUILD_NAME, timeout=DASH_FOLLOW_S * 1000)
    _expect()(dash.locator("#offline-mode-toggle")).to_be_checked(
        timeout=DASH_FOLLOW_S * 1000)
    _expect()(dash.locator("#offline-mode-badge")).to_be_visible()

    # Its /v2 Configuration page.
    config_page = context.new_page()
    config_page.goto(server + "/v2/configuration")
    _expect()(config_page.get_by_label(label, exact=True)).to_have_value(BUILD_NAME)
    _expect()(config_page.get_by_text(OFFLINE_ON)).to_be_visible()
    _expect()(config_page.get_by_role("switch", name="Offline")).to_be_checked()

    # Its Preparation page: the index and the mappings came with the bundle.
    sentence = IMPORTED_RECORD.format(date=manifest["creation_date"])
    prep = context.new_page()
    prep.goto(server + "/v2/preparation")
    for stage in ("build_index", "generate_mappings"):
        _expect()(prep.locator(f"li#prep-stage-{stage}")).to_contain_text(sentence)
    assert rig.network == [] and field.network == []


# --------------------------------------------------------------------------- #
# 2. Cancel during a child process (Review Focus 1)
# --------------------------------------------------------------------------- #

def test_cancel_during_export_leaves_nothing(live_server, context, deploy,
                                            tmp_path, monkeypatch):
    """An export with the conda pre-warm, cancelled while the pre-warm's
    Nextflow run (held in the fake, with a child process of its own) runs:
    the job ends cancelled, neither process is left, no ``.partial`` file
    and no file under the bundle's name remain, and the staging folder is
    gone."""
    from nanometa_live.viewmodels.deployment_texts import EXPORT_CANCELLED
    rig = deploy("build")
    staging_root = tmp_path / "staging"
    staging_root.mkdir()
    # The export stages under the process's temporary folder: here, a
    # folder of its own, so what it leaves there can be seen.
    monkeypatch.setattr(tempfile, "tempdir", str(staging_root))
    server = _serve(live_server, rig)
    out = tmp_path / "bundles"
    out.mkdir()
    tools = rig.deploy
    tools.hold()
    page = context.new_page()
    _open(page, server)
    _fill_export(page, out, "cancelled.tar.gz", pre_warm=True)
    job = _start_export(page)

    run = wait_for(tools.held_runs, 60, "the pre-warm's Nextflow run to start")[0]
    assert _alive(run["pid"]) and _alive(run["child"]), run
    assert rig.holder() == ("v2", "Export bundle"), rig.holder()
    staged = [p.name for p in staging_root.iterdir()]
    assert staged, "the export stages nothing under the temporary folder"
    region = _region(page, EXPORT_NOTICES)
    _expect()(region.get_by_role("button", name=CANCEL)).to_be_visible()

    asked = time.monotonic()
    with _answer(page, "POST", f"/jobs/{job['id']}/cancel") as cancel:
        region.get_by_role("button", name=CANCEL).click()
    assert cancel.value.status == 202, cancel.value.text()
    ended = _job_ended(server, job["id"])
    to_end = time.monotonic() - asked
    wait_for(lambda: not _alive(run["pid"]) and not _alive(run["child"]), 30,
             "the pre-warm's processes to end")
    to_cleanup = time.monotonic() - asked
    assert (ended["state"], ended["outcome_text"]) == ("cancelled", EXPORT_CANCELLED), ended
    assert _fake_processes(tools) == []
    assert list(out.iterdir()) == []               # no .partial, no bundle
    assert list(staging_root.iterdir()) == []      # the staging folder is gone
    assert rig.holder() is None
    _expect()(_region(page, EXPORT_NOTICES)).to_contain_text(EXPORT_CANCELLED)
    print(f"\ncancel to the job's end {to_end:.2f} s, to the processes' end "
          f"{to_cleanup:.2f} s (load {_load()})")
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 3. No import during an analysis
# --------------------------------------------------------------------------- #

def test_an_import_is_refused_while_a_run_is_active(run_control_server, context,
                                                    tmp_path):
    """While an analysis runs (a real ``BackendManager`` with the fake
    workflow), the Deployment page states why an import waits and its
    Import Bundle button is disabled, and an import sent all the same is
    refused at once with the same sentence; no job starts and nothing is
    written to the installation."""
    from nanometa_live.viewmodels.deployment_texts import IMPORT_DURING_RUN
    server = run_control_server()
    wait_until_start = time.monotonic() + 20
    while not server.get_json(f"{API}/run/status")["controls"]["start"]["available"]:
        assert time.monotonic() < wait_until_start, "Start never became available"
        time.sleep(0.1)
    bundle = tmp_path / "carried" / "field_kit.tar.gz"
    bundle.parent.mkdir()
    bundle.write_bytes(b"\x1f\x8b not read: the import is refused first")
    database = tmp_path / "carried" / "kraken_db"
    database.mkdir()

    page = context.new_page()
    _open(page, server)
    headers = dict(_token(context, server), **{"Content-Type": "application/json"})
    started = context.request.post(server + f"{API}/run/start", headers=headers, data="{}")
    assert started.status == 202, started.text()
    wait_for(lambda: server.backend.get_status().get("running"), 30, "the run to start")

    page.reload()
    _expect()(page.get_by_text(IMPORT_DURING_RUN)).to_be_visible()
    page.get_by_label(BUNDLE_PATH, exact=True).fill(str(bundle))
    page.get_by_label(SPECIES_DB, exact=True).fill(str(database))
    _expect()(page.get_by_role("button", name=IMPORT, exact=True)).to_be_disabled()

    data_dir = Path(server.config["data_dir"])
    before = sorted(p.name for p in data_dir.iterdir()) if data_dir.is_dir() else []
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    asked = time.monotonic()
    refused = context.request.post(
        server + f"{API}/deployment/import", headers=headers,
        data=json.dumps({"bundle": str(bundle), "kraken_db": str(database), "force": False}))
    took = time.monotonic() - asked
    assert refused.status == 409, refused.text()
    assert (refused.json()["code"], refused.json()["detail"]) == ("running", IMPORT_DURING_RUN)
    assert took < REFUSAL_BOUND_S, took
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before
    after = sorted(p.name for p in data_dir.iterdir()) if data_dir.is_dir() else []
    assert after == before
    print(f"\nimport refused during a run: {took:.3f} s (load {_load()})")


# --------------------------------------------------------------------------- #
# 4. /v2 and Dash refuse each other's export
# --------------------------------------------------------------------------- #

def test_v2_and_dash_refuse_each_other_while_one_exports(live_server, context, deploy,
                                                         tmp_path):
    """Dash's export holds the installation's lock (its worker's pre-warm
    waits in the fake ``nextflow``): an export from /v2 is refused at once
    naming Dash, and no job starts. When the fake is let go, Dash's export
    ends with its bundle written (the pre-warm failed, which it states).
    Then the reverse: a /v2 export holds the lock and Dash's export is
    refused naming /v2 while the /v2 job still runs; the /v2 job is then
    cancelled and leaves no process."""
    from nanometa_live.core.workflow.bundle_import_marker import EXPORT_WHAT
    from nanometa_live.core.workflow.preparation_state import busy_sentence
    rig = deploy("build")
    server = _serve(live_server, rig, full_dash=True)
    tools = rig.deploy
    out = tmp_path / "bundles"
    out.mkdir()
    page, dash = context.new_page(), context.new_page()
    _open(page, server)
    _open_dash(dash, server)

    # Dash exports, /v2 is refused.
    tools.hold()
    _dash_force_export(dash, out, "dash_bundle.tar.gz")
    held = wait_for(rig.holder, DASH_WORKER_S, "Dash's export to hold the lock")
    assert held == ("dash", EXPORT_WHAT), held
    dash_run = wait_for(tools.held_runs, 60, "Dash's pre-warm to start")[0]
    sentence = busy_sentence("dash", EXPORT_WHAT)
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    _fill_export(page, out, "v2_bundle.tar.gz")
    asked = time.monotonic()
    with _answer(page, "POST", "/deployment/export") as answer:
        page.get_by_role("button", name=EXPORT, exact=True).click()
    took = time.monotonic() - asked
    assert answer.value.status == 409, answer.value.text()
    assert (answer.value.json()["code"], answer.value.json()["detail"]) == ("busy", sentence)
    assert took < REFUSAL_BOUND_S, took
    _expect()(_region(page, EXPORT_NOTICES, assertive=True)).to_contain_text(sentence)
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before
    print(f"\n/v2 export refused while Dash exports: {took:.3f} s (load {_load()})")

    # The fake is let go: every pre-warm run fails at once, and Dash's
    # export writes its bundle, stating that it may be incomplete.
    tools.release()
    _expect()(dash.locator("#export-result")).to_contain_text(
        "Bundle exported", timeout=DASH_WORKER_S * 1000)
    _expect()(dash.locator("#export-result")).to_contain_text("may be incomplete")
    wait_for(lambda: not _alive(dash_run["pid"]), 30, "Dash's pre-warm run to end")
    wait_for(lambda: rig.holder() is None, 30, "Dash's export to release the lock")
    assert sorted(p.name for p in out.iterdir()) == ["dash_bundle.tar.gz"]
    # The app's own background-callback cache (``cache/run-<pid>-<time>/``,
    # SQLite files Dash's workers write) is not part of the bundle.
    with tarfile.open(out / "dash_bundle.tar.gz") as archive:
        assert not [m.name for m in archive.getmembers()
                    if re.match(r"^(\./)?cache/run-\d+-\d+", m.name)]

    # /v2 exports, Dash is refused.
    tools.hold()
    page.reload()
    _expect()(page.get_by_role("heading", name=EXPORT)).to_be_visible()
    _fill_export(page, out, "v2_bundle.tar.gz", pre_warm=True)
    job = _start_export(page)
    v2_run = wait_for(lambda: [r for r in tools.held_runs() if r["pid"] != dash_run["pid"]],
                      60, "the /v2 pre-warm to start")[0]
    assert rig.holder() == ("v2", EXPORT_WHAT), rig.holder()
    sentence = busy_sentence("v2", EXPORT_WHAT)
    _dash_force_export(dash, out, "dash_bundle_2.tar.gz")
    _expect()(dash.locator("#export-result")).to_contain_text(
        sentence, timeout=DASH_WORKER_S * 1000)
    assert _job(server, job["id"])["state"] == "running"    # Dash did not wait for it
    assert rig.holder() == ("v2", EXPORT_WHAT)

    region = _region(page, EXPORT_NOTICES)
    with _answer(page, "POST", f"/jobs/{job['id']}/cancel") as cancel:
        region.get_by_role("button", name=CANCEL).click()
    assert cancel.value.status == 202, cancel.value.text()
    assert _job_ended(server, job["id"])["state"] == "cancelled"
    wait_for(lambda: not _alive(v2_run["pid"]) and not _alive(v2_run["child"]), 30,
             "the /v2 pre-warm's processes to end")
    assert rig.holder() is None
    assert sorted(p.name for p in out.iterdir()) == ["dash_bundle.tar.gz"]
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 5. A page from another computer
# --------------------------------------------------------------------------- #

def test_a_lan_peer_changes_nothing(live_server, context, deploy, tmp_path):
    """Every Deployment write route, the cancel of a running export, the
    reads that name this machine's folders, and Dash's Export, Export
    Incomplete Bundle and Import (their gates and the export worker itself)
    are refused for a page from another computer; no bundle, lock, import
    marker or configuration file appears. The same Dash requests from this
    machine are not refused, so the refusal was the peer's."""
    from fastapi.testclient import TestClient

    from nanometa_live.api.write_guard import (
        DEPLOYMENT_READ_LOOPBACK_SENTENCE, LOOPBACK_SENTENCE)
    from nanometa_live.app.utils.config_follow import REMOTE_REFUSAL_TITLE
    rig = deploy("build")
    server = _serve(live_server, rig, full_dash=True)
    out = tmp_path / "bundles"
    out.mkdir()
    carried = tmp_path / "carried"
    carried.mkdir()
    bundle = carried / "field_kit.tar.gz"
    bundle.write_bytes(b"\x1f\x8b never read")
    page, dash = context.new_page(), context.new_page()
    _open(page, server)                             # the write cookie
    headers = _token(context, server)

    writes = [
        ("POST", "/deployment/export",
         {"json": {"folder": str(out), "filename": "peer.tar.gz", "engine": "conda"}}),
        ("POST", "/deployment/verify", {"json": {"bundle": str(bundle)}}),
        ("POST", "/deployment/import",
         {"json": {"bundle": str(bundle), "kraken_db": str(rig.db), "force": False}}),
    ]
    # Every Deployment write route the application registers is listed.
    paths = server.get_json(f"{API}/openapi.json")["paths"]
    registered = {(m.upper(), path) for path, item in paths.items()
                  if path.startswith(f"{API}/deployment")
                  for m in item if m not in ("get", "head")}
    assert registered == {(m, f"{API}{p}") for m, p, _ in writes}, registered

    # Dash's controls as this machine's page sends them: the gate of each
    # click, and the worker the Export gate starts.
    _open_dash(dash, server)
    export_gate = _dash_body(dash, lambda: dash.locator("#export-bundle-btn").click(),
                             _clicked("export-bundle-btn"))
    dash.evaluate("document.getElementById('export-force-area').style.display = 'block'")
    dash.locator("#export-force-check").check()
    force_gate = _dash_body(dash, lambda: dash.locator("#export-force-btn").click(),
                            _clicked("export-force-btn"))
    import_gate = _dash_body(dash, lambda: dash.locator("#import-bundle-btn").click(),
                             _clicked("import-bundle-btn"))
    worker = _dash_body(dash, lambda: dash.locator("#export-bundle-btn").click(),
                        _fired_by("export-bundle-request.data"))

    def installation():
        # The app's own background-callback caches (``cache/run-<pid>-<ts>/``)
        # change with every Dash request and are not the installation's data.
        def kept(p):
            parts = p.relative_to(rig.data).parts
            return not (len(parts) >= 2 and parts[0] == "cache"
                        and CALLBACK_CACHE_RE.match(parts[1]))
        return (sorted(str(p.relative_to(rig.data)) for p in rig.data.rglob("*")
                       if kept(p)),
                sorted(p.name for p in out.iterdir()))
    before = installation()
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    lan = TestClient(server.app, base_url=server.origin, client=LAN_PEER)
    for method, path, body in writes:
        refused = lan.request(method, API + path, headers=headers, **body)
        assert refused.status_code == 403, (method, path, refused.text)
        assert (refused.json()["code"], refused.json()["detail"]) == (
            "loopback", LOOPBACK_SENTENCE), (method, path)
    for path in ("/deployment/defaults", "/deployment/estimate?engine=conda",
                 "/deployment/jobs/anything"):
        refused = lan.get(API + path)
        assert refused.status_code == 403, (path, refused.text)
        assert refused.json()["detail"] == DEPLOYMENT_READ_LOOPBACK_SENTENCE, path
    assert lan.get(f"{API}/deployment").status_code == 200   # the view names no folder
    dash_headers = {"Origin": server.origin, "Content-Type": "application/json"}
    for body in (export_gate, force_gate, import_gate):
        refused = lan.post("/_dash-update-component", content=body, headers=dash_headers)
        assert refused.status_code == 200, refused.text
        assert REMOTE_REFUSAL_TITLE in refused.text, refused.text
        assert LOOPBACK_SENTENCE in refused.text, refused.text
    refused = lan.post("/_dash-update-component", content=worker, headers=dash_headers)
    # Refused where the job would start (``refuse_remote_job``): no process.
    assert refused.status_code == 204, (refused.status_code, refused.text)
    assert rig.holder() is None
    assert installation() == before
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before

    # The cancel of a running export is refused for the peer too.
    rig.deploy.hold()
    _fill_export(page, out, "held.tar.gz", pre_warm=True)
    job = _start_export(page)
    wait_for(rig.deploy.held_runs, 60, "the pre-warm to start")
    refused = lan.post(f"{API}/jobs/{job['id']}/cancel", headers=headers)
    assert refused.status_code == 403, refused.text
    assert _job(server, job["id"])["state"] == "running"
    local = TestClient(server.app, base_url=server.origin, client=("127.0.0.1", 50000))
    assert local.post(f"{API}/jobs/{job['id']}/cancel", headers=headers).status_code == 202
    assert _job_ended(server, job["id"])["state"] == "cancelled"

    # The same Dash gate requests from this machine are not refused.
    for body in (export_gate, force_gate, import_gate):
        answer = local.post("/_dash-update-component", content=body, headers=dash_headers)
        assert answer.status_code == 200, answer.text
        assert REMOTE_REFUSAL_TITLE not in answer.text, answer.text
    assert list(out.iterdir()) == []
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 6. Accessibility in both schemes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_deployment_page_has_no_axe_violations_in_both_schemes(
        live_server, browser, run_axe, deploy, tmp_path, scheme):
    """The page as it opens, with a written bundle's details, with the
    refusal of an existing file and its Replace offer, and with the
    bundle browser open."""
    from nanometa_live.viewmodels.deployment_texts import FILE_EXISTS
    rig = deploy("build")
    server = _serve(live_server, rig)
    out = tmp_path / "bundles"
    out.mkdir()
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", outside_requests(server.origin, outside))
        _open(page, server)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        _expect()(page.get_by_role("heading", name=IMPORT)).to_be_visible()
        found["page"] = run_axe(page)

        _fill_export(page, out, "kit.tar.gz")
        job = _start_export(page)
        assert _job_ended(server, job["id"], 120)["state"] == "done"
        _expect()(_region(page, EXPORT_NOTICES)).to_contain_text(str(out / "kit.tar.gz"))
        found["written"] = run_axe(page)

        with _answer(page, "POST", "/deployment/export") as answer:
            page.get_by_role("button", name=EXPORT, exact=True).click()
        assert answer.value.status == 409, answer.value.text()
        refusal = _region(page, EXPORT_NOTICES, assertive=True)
        _expect()(refusal).to_contain_text(FILE_EXISTS.format(name="kit.tar.gz"))
        _expect()(refusal.get_by_role("button", name=REPLACE_OFFER)).to_be_visible()
        found["exists"] = run_axe(page)

        page.get_by_role("button", name="Browse for the bundle .tar.gz file").click()
        dialog_opened(page)
        found["browser"] = run_axe(page)
    finally:
        context.close()
    assert {k: serious_violations(v) for k, v in found.items()} == {
        "page": [], "written": [], "exists": [], "browser": []}
    assert outside == []
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 7. Dash's tabs after the wizard's removal
# --------------------------------------------------------------------------- #

def test_dash_deployment_and_preparation_tabs_render_without_errors(live_server, context,
                                                                     deploy):
    """Dash's Deployment tab and Watchlist & Preparation tab render with no
    callback answered 500, no console error, and no component of the
    removed Deploy Offline wizard (an id starting ``wizard-``)."""
    rig = deploy("build")
    server = _serve(live_server, rig, full_dash=True)
    failures, errors = [], []
    dash = context.new_page()
    dash.on("response", lambda r: failures.append((r.status, r.url))
            if "/_dash-update-component" in r.url and r.status >= 500 else None)
    dash.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    dash.on("pageerror", lambda e: errors.append(str(e)))
    _open_dash(dash, server)
    _expect()(dash.get_by_role("heading", name=PAGE)).to_be_visible()
    _expect()(dash.locator("#import-bundle-btn")).to_be_visible()
    _expect()(dash.locator("#verify-bundle-btn")).to_be_visible()
    dash.wait_for_timeout(2000)            # the tab's own callbacks answer
    deployment_wizard = dash.evaluate(
        "[...document.querySelectorAll('[id]')].filter(e => e.id.startsWith('wizard-')).length")

    dash.locator(".tab-watchlist").click()
    _expect()(dash.locator("#start-prep-btn")).to_be_visible(timeout=DASH_WORKER_S * 1000)
    dash.wait_for_timeout(2000)
    preparation_wizard = dash.evaluate(
        "[...document.querySelectorAll('[id]')].filter(e => e.id.startsWith('wizard-')).length")
    assert (deployment_wizard, preparation_wizard) == (0, 0)
    assert failures == []
    assert errors == []
    assert rig.network == []
