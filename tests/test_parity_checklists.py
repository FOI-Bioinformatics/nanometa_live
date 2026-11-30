"""Fence for the parity checklists under docs/parity/.

The checking logic is in functions here so each rule can be run on small texts
that break it, as well as on the real folder.
"""
import ast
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
    "left out: plan 3f",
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


_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_SEPARATOR_CELL = re.compile(r":?-{3,}:?")


def split_cells(line):
    """Cells of one table line; `\\|` stays inside its cell as `|`."""
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return [c.strip().replace("\\|", "|") for c in _UNESCAPED_PIPE.split(inner)]


def parse_checklist(text):
    """Return (front matter dict, rows).

    Rows are {"header": cells}, {"cells": cells} and {"problem": text}. Fenced code
    blocks are skipped. A table is a run of consecutive lines starting with `|`; the
    first must be the header and the second the separator. A second run of such lines
    (after a blank line or any other line) is reported, never read.
    """
    front = {}
    lines = text.split("\n")
    body = lines
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                body = lines[i + 1:]
                break
            if ":" in lines[i]:
                k, v = lines[i].split(":", 1)
                front[k.strip()] = v.strip()
    blocks, current, in_fence = [], [], False
    for line in body:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            current = []
            continue
        if in_fence:
            continue
        if line.strip().startswith("|"):
            if not current:
                blocks.append(current)
            current.append(line)
        else:
            current = []
    rows = []
    if len(blocks) != 1:
        rows.append({"problem": f"expected exactly one table, found {len(blocks)}"})
    for n, block in enumerate(blocks):
        if n:
            continue
        rows.append({"header": split_cells(block[0])})
        if len(block) < 2 or not all(_SEPARATOR_CELL.fullmatch(c) for c in split_cells(block[1])):
            rows.append({"problem": "the line after the header must be the separator"})
        for line in block[2:]:
            rows.append({"cells": split_cells(line)})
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
    problems += [r["problem"] for r in rows if "problem" in r]
    headers = [r["header"] for r in rows if "header" in r]
    if headers and headers[0] != COLUMNS:
        problems.append(f"table header must be exactly {COLUMNS}")
    for cells in data_rows(rows):
        if not any(cells):
            problems.append("a row is empty")
        elif len(cells) != len(COLUMNS):
            problems.append(f"row {cells[0]} has {len(cells)} cells")
        elif not cells[0]:
            problems.append("a row has no ID")
    if not data_rows(rows):
        problems.append("no data rows")
    return problems


def full_rows(rows):
    return [c for c in data_rows(rows) if len(c) == len(COLUMNS)]


def check_statuses(rows):
    return [
        f"{c[0]}: unknown status {c[3]!r}" for c in full_rows(rows) if not is_valid_status(c[3])
    ]


def split_evidence(evidence):
    """Split on `;` outside double quotes, so a quoted title may contain one."""
    parts, buf, quoted = [], "", False
    for ch in evidence:
        if ch == '"':
            quoted = not quoted
        if ch == ";" and not quoted:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def _python_tests(src):
    """Module-level test functions, and per class its test methods, not marked skip or xfail."""
    tree = ast.parse(src)

    def runnable(fn):
        if not fn.name.startswith("test_"):
            return False
        return not any(
            re.search(r"\b(skip|skipif|xfail)\b", ast.unparse(d)) for d in fn.decorator_list
        )

    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    top = {n.name for n in tree.body if isinstance(n, funcs) and runnable(n)}
    classes = {
        n.name: {m.name for m in n.body if isinstance(m, funcs) and runnable(m)}
        for n in tree.body
        if isinstance(n, ast.ClassDef)
    }
    return top, classes


def _frontend_titles(src):
    """Titles that are the whole first argument of a `test(` or `it(` call.

    Block comments and whole-line `//` comments are removed first. Not handled: `test.each`,
    a comment marker inside a string literal, a title built by concatenation or a template
    with substitutions (none of which this repository's tests use as evidence).
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"^\s*//.*$", "", src, flags=re.M)
    pattern = r"^\s*(?:test|it)\(\s*([\"'`])((?:\\.|(?!\1).)*)\1\s*,"
    return {m.group(2) for m in re.finditer(pattern, src, flags=re.M)}


def find_missing_test(root, ref):
    """Return a problem string, or None when the named test exists."""
    ref = ref.strip()
    m = re.fullmatch(r"(\S+\.tsx?)\s*>\s*\"(.+)\"", ref)
    if m:
        path, title = m.groups()
        f = root / path
        if not f.is_file():
            return f"{ref}: file {path} does not exist"
        if title not in _frontend_titles(f.read_text(encoding="utf-8")):
            return f"{ref}: no test( or it( call titled exactly {title!r} in {path}"
        return None
    m = re.fullmatch(r"(\S+\.py)::(\w+)(?:::(\w+))?", ref)
    if m:
        path, first, second = m.groups()
        f = root / path
        if not f.is_file():
            return f"{ref}: file {path} does not exist"
        try:
            top, classes = _python_tests(f.read_text(encoding="utf-8"))
        except SyntaxError:
            return f"{ref}: {path} does not parse"
        if second is None:
            return None if first in top else f"{ref}: no runnable module-level test_ function {first} in {path}"
        if first not in classes:
            return f"{ref}: class {first} not found in {path}"
        return None if second in classes[first] else f"{ref}: no runnable {second} in class {first}"
    return f"{ref}: not path::test_name or path > \"title\""


def check_evidence(rows, root):
    problems = []
    for id_, _, _, status, evidence in full_rows(rows):
        if status in TESTED_STATUSES:
            refs = split_evidence(evidence)
            if not refs:
                problems.append(f"{id_}: {status} row names no test")
            problems += [f"{id_}: {p}" for ref in refs if (p := find_missing_test(root, ref))]
        elif status == "open":
            if evidence:
                problems.append(f"{id_}: an open row holds no evidence")
        elif len(evidence.split()) < 4:
            problems.append(f"{id_}: evidence must be a sentence of at least four words")
    return problems


def check_finished(front, rows):
    if front.get("state") != "complete":
        return []
    return [f"{c[0]}: open row on a complete page" for c in full_rows(rows) if c[3] == "open"]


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


def row(n, status="open", evidence="", prefix="TST"):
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


def test_left_out_plan_3f_is_a_status_and_other_plans_are_not():
    _f, rows = load(make_text([row(1, "left out: plan 3f", "Genome Coverage is plan 3f.")]))
    assert check_statuses(rows) == []
    assert check_evidence(rows, ROOT) == []
    _f, rows = load(make_text([row(1, "left out: plan 3g", "Genome Coverage is plan 3g.")]))
    assert check_statuses(rows) == ["TST-01: unknown status 'left out: plan 3g'"]


def test_a_left_out_row_needs_a_sentence():
    _f, rows = load(make_text([row(1, "left out: Phase 4", "")]))
    assert check_evidence(rows, ROOT)
    _f, rows = load(make_text([row(1, "left out: Phase 4", "Needs the write endpoints.")]))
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


# ---- fix round 1: holes the review found -------------------------------------

def _frontend_file(tmp_path, src):
    (tmp_path / "w.test.tsx").write_text(src)
    return tmp_path


def _ev(tmp_path, evidence, status="ported"):
    _f, rows = load(make_text([row(1, status, evidence)]))
    return check_evidence(rows, tmp_path)


def test_a_title_prefix_is_not_evidence(tmp_path):
    _frontend_file(tmp_path, 'test("shows the title", () => {});\n')
    assert _ev(tmp_path, 'w.test.tsx > "shows the title"') == []
    assert _ev(tmp_path, 'w.test.tsx > "shows the"')
    assert _ev(tmp_path, 'w.test.tsx > "title"')


def test_skipped_todo_and_commented_frontend_tests_are_not_evidence(tmp_path):
    _frontend_file(
        tmp_path,
        'test.skip("a", () => {});\nit.todo("b");\n// test("c", () => {});\n'
        '/* it("d", () => {}); */\ndescribe("g", () => {\n  it(\n    "e",\n    () => {},\n  );\n});\n',
    )
    for t in "abcd":
        assert _ev(tmp_path, f'w.test.tsx > "{t}"'), t
    assert _ev(tmp_path, 'w.test.tsx > "e"') == []


def test_python_evidence_must_be_a_real_test_function(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(
        "import pytest\n\ndef helper():\n    pass\n\n"
        "class TestK:\n    def test_in_class(self):\n        pass\n\n"
        "class TestOther:\n    def test_other(self):\n        pass\n\n"
        "def test_top():\n    pass\n\n"
        "@pytest.mark.skip(reason='x')\ndef test_skipped():\n    pass\n\n"
        '"""\ndef test_in_docstring():\n    pass\n"""\n'
    )
    ok = ["tests/test_a.py::test_top", "tests/test_a.py::TestK::test_in_class"]
    for ref in ok:
        assert _ev(tmp_path, ref) == [], ref
    bad = [
        "tests/test_a.py::helper",
        "tests/test_a.py::TestK::test_other",
        "tests/test_a.py::TestOther::test_in_class",
        "tests/test_a.py::test_in_class",
        "tests/test_a.py::test_skipped",
        "tests/test_a.py::test_in_docstring",
    ]
    for ref in bad:
        assert _ev(tmp_path, ref), ref


def test_a_blank_line_inside_the_table_is_reported():
    text = make_text([row(1), row(2)]).rstrip("\n").split("\n")
    text.insert(len(text) - 1, "")
    front, rows = load("\n".join(text) + "\n")
    assert any("table" in p for p in check_structure(front, rows))


def test_a_second_table_is_reported():
    text = make_text([row(1)]) + "\nMore.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
    front, rows = load(text)
    assert any("table" in p for p in check_structure(front, rows))


def test_dash_only_and_empty_rows_are_data_not_separators():
    text = make_text([row(1)]) + "| ORG-02 | - | - | - | - |\n| | | | | |\n"
    front, rows = load(text)
    problems = check_structure(front, rows) + check_statuses(rows)
    assert any("ORG-02" in p or "TST-02" in p or "empty" in p for p in problems)
    assert any("empty" in p for p in problems)


def test_missing_front_matter_is_reported_on_its_own():
    text = "| " + " | ".join(COLUMNS) + " |\n|---|---|---|---|---|\n" + "| TST-01 | a | b | open |  |\n"
    front, rows = load(text)
    assert check_structure(front, rows) == [
        "front matter lacks page",
        "front matter lacks dash_tab",
        "front matter lacks state",
    ]


def test_status_is_case_and_text_exact():
    for bad in ("Ported", "ported (partly)", "OPEN", "left out: phase 4", "not ported:"):
        _f, rows = load(make_text([row(1, bad, "Some words here.")]))
        assert check_statuses(rows), bad


def test_an_escaped_pipe_stays_inside_its_cell():
    _f, rows = load(make_text([("TST-01", "a \\| b", "f.py, fn", "open", "")]))
    assert data_rows(rows)[0][1] == "a | b"
    assert check_structure({"page": "p", "dash_tab": "t", "state": "in progress"}, rows) == []


def test_a_left_out_row_needs_a_sentence_not_a_token():
    for ev in ("x", "-", "", "too short"):
        _f, rows = load(make_text([row(1, "left out: Phase 4", ev)]))
        assert check_evidence(rows, ROOT), ev
    _f, rows = load(make_text([row(1, "not ported: reason", "It is a Dash detail.")]))
    assert check_evidence(rows, ROOT) == []


def test_an_open_row_holds_no_evidence():
    _f, rows = load(make_text([row(1, "open", "tests/test_x.py::test_y")]))
    assert check_evidence(rows, ROOT)
    _f, rows = load(make_text([row(1, "open", "")]))
    assert check_evidence(rows, ROOT) == []


def test_evidence_split_keeps_semicolons_inside_quoted_titles(tmp_path):
    _frontend_file(tmp_path, 'test("a; b", () => {});\ntest("c", () => {});\n')
    assert _ev(tmp_path, 'w.test.tsx > "a; b"; w.test.tsx > "c"') == []
