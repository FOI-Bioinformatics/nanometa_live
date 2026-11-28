"""Fence for the parity checklists under docs/parity/.

The checking logic is in functions here so each rule can be run on small texts
that break it, as well as on the real folder.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARITY_DIR = ROOT / "docs" / "parity"

COLUMNS = [
    "ID",
    "What the operator sees or relies on",
    "Dash source",
    "Status",
    "Evidence",
]
FIXED_STATUSES = {
    "ported",
    "ported with correction",
    "added in React",
    "left out: plan 3b",
    "left out: Phase 4",
    "open",
}
TESTED_STATUSES = {"ported", "ported with correction", "added in React"}
PAGE_STATES = {"in progress", "complete"}


def is_valid_status(status):
    if status in FIXED_STATUSES:
        return True
    return status.startswith("not ported: ") and bool(status[len("not ported: "):].strip())


def checklist_files(folder):
    """Checklists are the Markdown files that are neither README nor inventory notes."""
    return sorted(
        p
        for p in Path(folder).glob("*.md")
        if p.name != "README.md" and not p.name.startswith("inventory-")
    )


def parse_checklist(text):
    """Return (front_matter dict, rows). Fenced code blocks are skipped."""
    front = {}
    lines = text.split("\n")
    i = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                break
            if ":" in lines[i]:
                k, v = lines[i].split(":", 1)
                front[k.strip()] = v.strip()
        body = lines[i + 1:]
    else:
        body = lines
    rows = []
    in_fence = False
    in_table = False
    for line in body:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        s = line.strip()
        if not s.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and cells[0] == "ID":
            in_table = True
            rows.append({"header": cells})
            continue
        if not in_table or all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            continue
        rows.append({"cells": cells})
    return front, rows


def data_rows(rows):
    return [r["cells"] for r in rows if "cells" in r]


def check_structure(front, rows):
    problems = []
    for key in ("page", "dash_tab", "state"):
        if not front.get(key):
            problems.append(f"front matter lacks {key}")
    if front.get("state") and front["state"] not in PAGE_STATES:
        problems.append(f"unknown state {front['state']!r}")
    headers = [r["header"] for r in rows if "header" in r]
    if len(headers) != 1 or headers[0] != COLUMNS:
        problems.append(f"table header must be exactly {COLUMNS}")
    for cells in data_rows(rows):
        if len(cells) != len(COLUMNS):
            problems.append(f"row {cells[0] if cells else '?'} has {len(cells)} cells")
    if not data_rows(rows):
        problems.append("no data rows")
    return problems


def check_statuses(rows):
    return [
        f"{c[0]}: unknown status {c[3]!r}"
        for c in data_rows(rows)
        if len(c) == len(COLUMNS) and not is_valid_status(c[3])
    ]


def check_evidence_text(status, evidence):
    if status in TESTED_STATUSES:
        return []
    if status == "open":
        return []
    return [] if evidence.strip() and evidence.strip() != "-" else ["evidence must be a sentence"]


def find_missing_test(root, ref):
    """Return a problem string, or None when the named test exists."""
    ref = ref.strip()
    m = re.fullmatch(r"(\S+\.tsx?)\s*>\s*\"(.+)\"", ref)
    if m:
        path, title = m.groups()
        f = root / path
        if not f.is_file():
            return f"{ref}: file {path} does not exist"
        src = f.read_text(encoding="utf-8")
        if not re.search(r"\b(?:test|it)(?:\.\w+)?\(\s*[\"'`]" + re.escape(title), src):
            return f"{ref}: no test titled {title!r} in {path}"
        return None
    m = re.fullmatch(r"(\S+\.py)::(\w+(?:::\w+)?)", ref)
    if m:
        path, name = m.groups()
        f = root / path
        if not f.is_file():
            return f"{ref}: file {path} does not exist"
        src = f.read_text(encoding="utf-8")
        parts = name.split("::")
        if len(parts) == 2 and not re.search(rf"^class {parts[0]}\b", src, re.M):
            return f"{ref}: class {parts[0]} not found in {path}"
        if not re.search(rf"^\s*(?:async )?def {parts[-1]}\b", src, re.M):
            return f"{ref}: test {parts[-1]} not found in {path}"
        return None
    return f"{ref}: not path::test_name or path > \"title\""


def check_evidence(rows, root):
    problems = []
    for c in data_rows(rows):
        if len(c) != len(COLUMNS):
            continue
        id_, _, _, status, evidence = c
        if status in TESTED_STATUSES:
            refs = [r for r in evidence.split(";") if r.strip()]
            if not refs:
                problems.append(f"{id_}: {status} row names no test")
            for ref in refs:
                p = find_missing_test(root, ref)
                if p:
                    problems.append(f"{id_}: {p}")
        else:
            problems += [f"{id_}: {p}" for p in check_evidence_text(status, evidence)]
    return problems


def check_finished(front, rows):
    if front.get("state") != "complete":
        return []
    return [f"{c[0]}: open row on a complete page" for c in data_rows(rows) if len(c) > 3 and c[3] == "open"]


def check_ids(rows):
    ids = [c[0] for c in data_rows(rows)]
    problems = []
    if len(set(ids)) != len(ids):
        problems.append(f"duplicate ids: {sorted({i for i in ids if ids.count(i) > 1})}")
    prefixes = {i.rsplit("-", 1)[0] for i in ids}
    if len(prefixes) > 1:
        problems.append(f"more than one prefix: {sorted(prefixes)}")
    expected = [f"{next(iter(prefixes), '')}-{n:02d}" for n in range(1, len(ids) + 1)]
    if len(prefixes) == 1 and ids != expected:
        problems.append("ids are not sequential from 01")
    return problems


# ---- helpers for building small checklists ----------------------------------

def make_text(rows, state="in progress"):
    head = f"---\npage: Test\ndash_tab: x\nstate: {state}\n---\n\n"
    table = "| " + " | ".join(COLUMNS) + " |\n|---|---|---|---|---|\n"
    for r in rows:
        table += "| " + " | ".join(r) + " |\n"
    return head + table


def row(n, status="open", evidence="-", prefix="TST"):
    return (f"{prefix}-{n:02d}", "Something is shown.", "file.py, fn", status, evidence)


def load(text):
    return parse_checklist(text)


# ---- the real folder ---------------------------------------------------------

def real_checklists():
    files = checklist_files(PARITY_DIR)
    assert files, "docs/parity has no checklist"
    return [(f, *parse_checklist(f.read_text(encoding="utf-8"))) for f in files]


def test_every_checklist_row_has_a_known_status():
    for f, front, rows in real_checklists():
        assert check_structure(front, rows) == [], f.name
        assert check_statuses(rows) == [], f.name
        assert check_evidence(rows, ROOT) == [], f.name


def test_ported_rows_name_tests_that_exist():
    for f, _front, rows in real_checklists():
        assert check_evidence(rows, ROOT) == [], f.name


def test_no_row_is_open_on_a_finished_page():
    for f, front, rows in real_checklists():
        assert check_finished(front, rows) == [], f.name


def test_ids_are_unique_and_sequential_per_page():
    for f, _front, rows in real_checklists():
        assert check_ids(rows) == [], f.name


def test_readme_and_inventories_are_not_checklists():
    names = [p.name for p in checklist_files(PARITY_DIR)]
    assert "README.md" not in names
    assert not any(n.startswith("inventory-") for n in names)


# ---- the checks must be able to fail ----------------------------------------

def test_a_bad_status_is_refused():
    front, rows = load(make_text([row(1, "done")]))
    assert check_statuses(rows) == ["TST-01: unknown status 'done'"]
    front, rows = load(make_text([row(1, "not ported: ")]))
    assert check_statuses(rows)
    front, rows = load(make_text([row(1, "not ported: dissolves", "A sentence.")]))
    assert check_statuses(rows) == []


def test_a_left_out_row_needs_a_sentence():
    _f, rows = load(make_text([row(1, "left out: Phase 4", "-")]))
    assert check_evidence(rows, ROOT)
    _f, rows = load(make_text([row(1, "left out: Phase 4", "Needs writes.")]))
    assert check_evidence(rows, ROOT) == []


def test_a_ported_row_naming_a_missing_test_is_refused(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(
        "class TestK:\n    def test_in_class(self):\n        pass\n\ndef test_here():\n    pass\n"
    )
    (tmp_path / "web.test.tsx").write_text('test("shows the title", () => {});\n// "not a test"\n')
    good = "tests/test_a.py::test_here; tests/test_a.py::TestK::test_in_class; web.test.tsx > \"shows the title\""
    _f, rows = load(make_text([row(1, "ported", good)]))
    assert check_evidence(rows, tmp_path) == []
    for bad in (
        "tests/test_a.py::test_missing",
        "tests/test_gone.py::test_here",
        "tests/test_a.py::TestOther::test_in_class",
        "web.test.tsx > \"not a test\"",
        "gone.test.tsx > \"shows the title\"",
        "just words",
        "",
    ):
        _f, rows = load(make_text([row(1, "ported with correction", bad)]))
        assert check_evidence(rows, tmp_path), bad


def test_an_open_row_in_a_complete_file_is_refused():
    front, rows = load(make_text([row(1), row(2, "left out: plan 3b", "Later.")], state="complete"))
    assert check_finished(front, rows) == ["TST-01: open row on a complete page"]
    front, rows = load(make_text([row(1)], state="in progress"))
    assert check_finished(front, rows) == []


def test_duplicate_and_non_sequential_ids_are_refused():
    _f, rows = load(make_text([row(1), row(1)]))
    assert check_ids(rows)
    _f, rows = load(make_text([row(1), row(3)]))
    assert check_ids(rows)
    _f, rows = load(make_text([row(1), row(2), row(3)]))
    assert check_ids(rows) == []


def test_front_matter_and_header_are_required():
    front, rows = load("| ID | x |\n|---|---|\n| A-01 | y |\n")
    assert check_structure(front, rows)
    front, rows = load(make_text([row(1)], state="finished"))
    assert any("unknown state" in p for p in check_structure(front, rows))


def test_fenced_tables_are_not_read_as_a_checklist():
    text = make_text([row(1)]) + "\n```\n| ID | x |\n|---|---|\n| ZZZ-09 | y |\n```\n"
    _f, rows = load(text)
    assert [c[0] for c in data_rows(rows)] == ["TST-01"]


def test_parity_folder_discovery_ignores_readme_and_inventories(tmp_path):
    for n in ("README.md", "inventory-x.md", "page.md"):
        (tmp_path / n).write_text("x")
    assert [p.name for p in checklist_files(tmp_path)] == ["page.md"]
