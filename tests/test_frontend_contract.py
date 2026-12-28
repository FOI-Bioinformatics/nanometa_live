"""Contract between the React app in frontend/ and the Python API."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import get_args

import pytest

from nanometa_live.viewmodels.run import RunState
from nanometa_live.viewmodels.verdict import VerdictState

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
OPENAPI = ROOT / "docs" / "api" / "openapi-v1.json"


EXCLUDED_PARTS = {"test", "catalogue", "node_modules"}


def _scanned(src: Path, root: Path) -> list[Path]:
    """Files the fence reads: not under a `test`/`catalogue` directory, not a
    `*.test.ts(x)` file, not the generated schema."""
    files = []
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if EXCLUDED_PARTS & set(rel.parts[:-1]):
            continue
        if re.search(r"\.test\.tsx?$", path.name) or path.name == "schema.d.ts":
            continue
        files.append(path)
    return files


def _source_files() -> list[Path]:
    return _scanned(FRONTEND / "src", FRONTEND)


def test_the_walk_skips_by_path_part_and_test_suffix_only(tmp_path):
    names = [
        "LatestBatch.tsx", "useLatestRun.ts", "Attestation.tsx",
        "shell/x.test.tsx", "test/setup.ts", "catalogue/entries.tsx",
        "api/schema.d.ts",
    ]
    for n in names:
        f = tmp_path / "src" / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    scanned = {p.relative_to(tmp_path / "src").as_posix() for p in _scanned(tmp_path / "src", tmp_path / "src")}
    assert scanned == {"LatestBatch.tsx", "useLatestRun.ts", "Attestation.tsx"}


def test_generated_types_cover_every_api_path():
    paths = json.loads(OPENAPI.read_text())["paths"]
    text = (FRONTEND / "src/api/schema.d.ts").read_text()
    assert all(f'"{p}"' in text for p in paths)


def test_no_state_literal_in_component_code():
    literals = set(get_args(VerdictState)) | set(get_args(RunState))
    assert literals, "state types must expose literals"
    offenders = [
        (f.relative_to(FRONTEND).as_posix(), lit)
        for f in _source_files()
        for lit in sorted(literals)
        if re.search(rf"\b{lit}\b", f.read_text())
    ]
    assert offenders == []


def test_the_run_control_is_inside_the_state_literal_fence():
    # The run control decides nothing from the run state: whether Start or
    # Stop is offered, and why not, is sent in /run/status ``controls``.
    run = FRONTEND / "src" / "run"
    scanned = {f.relative_to(FRONTEND).as_posix() for f in _source_files()}
    for name in ("RunControl.tsx", "StopDialog.tsx", "CollisionDialog.tsx",
                 "NoticeRegion.tsx", "words.ts"):
        assert (run / name).is_file(), name
        assert f"src/run/{name}" in scanned, name


def test_lock_file_is_committed_and_install_scripts_are_not_needed():
    lock = "frontend/package-lock.json"
    assert (ROOT / lock).exists()
    # check-ignore exits 1 when the path is not ignored, so it can be committed.
    ignored = subprocess.run(["git", "check-ignore", "-q", lock], cwd=ROOT)
    assert ignored.returncode == 1
    package = json.loads((FRONTEND / "package.json").read_text())
    lifecycle = {
        "preinstall", "install", "postinstall", "prepare", "prepublish",
        "prepublishOnly", "prepack", "postpack",
    }
    assert lifecycle.isdisjoint(package.get("scripts", {}))


def test_vite_writes_into_the_package():
    cfg = (FRONTEND / "vite.config.ts").read_text()
    assert "base: '/v2/'" in cfg
    assert "../nanometa_live/web/dist" in cfg
    assert "assetsDir: 'assets'" in cfg


# --- The event stream shared by Dash and React tabs ----------------------

ASSETS = ROOT / "nanometa_live" / "app" / "assets"
_STRING = r"'[^'\\]*'|\"[^\"\\]*\""


def _string_array(path: Path, pattern: str, name: str) -> list[str]:
    """The string literals of the array assigned to `name` in `path`.

    Fails when the assignment cannot be found, when it is empty, or when it
    holds anything but string literals, so that a refactor of either file
    cannot make the comparison pass on two empty lists.
    """
    match = re.search(pattern, path.read_text())
    assert match, f"no array assigned to {name} in {path.name}"
    body = match.group(1)
    rest = re.sub(_STRING, "", body)
    assert re.fullmatch(r"[\s,]*", rest), (
        f"{name} in {path.name} holds more than string literals: {rest!r}")
    items = [s[1:-1] for s in re.findall(_STRING, body)]
    assert items, f"{name} in {path.name} is empty"
    return items


def _ts_string_array(path: Path, name: str) -> list[str]:
    return _string_array(
        path, rf"export const {name}\s*=\s*\[([^\]]*)\]\s*as const", name)


def _js_string_array(path: Path, name: str) -> list[str]:
    return _string_array(path, rf"\bvar {name}\s*=\s*\[([^\]]*)\]", name)


def _string_constant(path: Path, pattern: str, name: str) -> str:
    match = re.search(pattern, path.read_text())
    assert match, f"no string assigned to {name} in {path.name}"
    return match.group(1)


def test_event_type_lists_agree():
    from nanometa_live.api.event_types import HUB_EVENT_TYPES

    ts = _ts_string_array(FRONTEND / "src/api/events.ts", "EVENT_TYPES")
    js = _js_string_array(ASSETS / "sse_client.js", "TYPES")
    assert len(ts) == len(set(ts)) and len(js) == len(set(js))
    assert set(ts) == set(js) == set(HUB_EVENT_TYPES)
    assert "config.changed" in ts
    assert "job.progress" in ts and "job.done" in ts
    assert "alerts.acknowledged" in ts


def test_stream_name_and_url_agree():
    events_ts = FRONTEND / "src/api/events.ts"
    client_js = ASSETS / "sse_client.js"
    ts_name = _string_constant(
        events_ts, r"export const STREAM_NAME\s*=\s*'([^']*)'", "STREAM_NAME")
    ts_url = _string_constant(
        events_ts, r"export const STREAM_URL\s*=\s*'([^']*)'", "STREAM_URL")
    js_name = _string_constant(client_js, r"\bvar NAME\s*=\s*'([^']*)'", "NAME")
    js_url = _string_constant(client_js, r"\bvar URL_PATH\s*=\s*'([^']*)'", "URL_PATH")
    assert ts_name == js_name == "nanometa-sse"
    assert ts_url == js_url == "/api/v1/events"
    assert ts_url in json.loads(OPENAPI.read_text())["paths"]


def test_the_array_reader_fails_loudly(tmp_path):
    import pytest

    f = tmp_path / "x.ts"
    f.write_text("export const OTHER = ['a'] as const\n")
    with pytest.raises(AssertionError, match="no array assigned"):
        _ts_string_array(f, "EVENT_TYPES")
    f.write_text("export const EVENT_TYPES = [] as const\n")
    with pytest.raises(AssertionError, match="is empty"):
        _ts_string_array(f, "EVENT_TYPES")
    f.write_text("export const EVENT_TYPES = [...BASE, 'a'] as const\n")
    with pytest.raises(AssertionError, match="more than string literals"):
        _ts_string_array(f, "EVENT_TYPES")


def test_only_the_catalogue_uses_the_fixed_connection_state():
    # FixedConnectionProvider never reports "lost" and never marks anything
    # stale: wrapping the live page in it would show held data as current.
    # It is defined in api/connection.ts and used by the catalogue (and tests).
    src = FRONTEND / "src"
    users = sorted(
        p.relative_to(src).as_posix()
        for p in src.rglob("*.ts*")
        if "FixedConnectionProvider" in p.read_text()
        and not re.search(r"\.test\.tsx?$", p.name)
    )
    allowed = {"api/connection.ts"}
    assert [u for u in users if u not in allowed
            and not u.startswith("catalogue/")] == []
    assert "catalogue/fixed.tsx" in users


def test_the_fixed_connection_fence_sees_a_new_user(tmp_path, monkeypatch):
    # The fence reads the source tree; a user outside the catalogue fails it.
    import shutil
    fake = tmp_path / "frontend"
    shutil.copytree(FRONTEND / "src", fake / "src",
                    ignore=shutil.ignore_patterns("node_modules"))
    (fake / "src" / "shell" / "Wrapped.tsx").write_text(
        "import { FixedConnectionProvider } from '../api/connection'\n")
    monkeypatch.setitem(globals(), "FRONTEND", fake)
    with pytest.raises(AssertionError):
        test_only_the_catalogue_uses_the_fixed_connection_state()


def _without_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|(?<=\s)//.*$", "", text)


def _rules_without_a_case_test(rules_dir: Path, src: Path) -> list[str]:
    """Shared-rule case files that no `*.test.ts(x)` file under `src` loads.

    The frontend tests load a case file by importing it through the
    `@fixtures` alias (`import cases from '@fixtures/rules.<name>.json'`; the
    case files are not in the index that `fixture()` reads). A file counts
    when a test file imports it by that name outside a comment.
    """
    tests = [_without_comments(p.read_text())
             for p in src.rglob("*.test.ts*") if p.is_file()]

    def loaded(name: str) -> bool:
        pattern = re.compile(r"""\bfrom\s+['"][^'"]*/""" + re.escape(name) + r"""['"]""")
        return any(pattern.search(text) for text in tests)

    return sorted(r.name for r in rules_dir.glob("rules.*.json")
                  if not loaded(r.name))


def test_the_case_test_check_names_a_rule_no_test_loads(tmp_path):
    rules = tmp_path / "rules"
    rules.mkdir()
    for name in ("rules.a.json", "rules.b.json"):
        (rules / name).write_text("{}")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.test.ts").write_text("import c from '@fixtures/rules.a.json'")
    (src / "b.ts").write_text("import c from '@fixtures/rules.b.json'")   # not a test file
    assert _rules_without_a_case_test(rules, src) == ["rules.b.json"]


def test_the_case_test_check_ignores_a_name_in_a_comment(tmp_path):
    rules = tmp_path / "rules"
    rules.mkdir()
    for name in ("rules.a.json", "rules.b.json", "rules.c.json"):
        (rules / name).write_text("{}")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.test.ts").write_text(
        "// uses rules.a.json\n/* import c from '@fixtures/rules.b.json' */\n"
        "import c from '@fixtures/rules.c.json'\n")
    assert _rules_without_a_case_test(rules, src) == ["rules.a.json", "rules.b.json"]


def test_shared_rules_have_a_case_test():
    rules_dir = ROOT / "tests" / "fixtures" / "api"
    assert list(rules_dir.glob("rules.*.json")), "no shared-rule case file found"
    assert _rules_without_a_case_test(rules_dir, FRONTEND / "src") == []
