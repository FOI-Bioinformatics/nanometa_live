"""The fixed words of the React pages are the words Dash writes.

Each page's `frontend/src/<page>/words.ts` (``WORDS_FILES``: the Organisms
page, the Dashboard, the shell, the Pathogen Report dialog, the Reports
page, the Quality Control page, the Taxonomy page, the Validation page, the
run control, the Configuration page, the Watchlist page, the Preparation
page and the Deployment page; and the folder browser's
`frontend/src/components/folderWords.ts`, which two pages open) holds its
fixed vocabulary. Every
entry is preceded by a line `// dash: <path under the repository root>` naming
the Python file that writes the same text; the line applies to the one entry
below it. The text of each entry must appear verbatim in that file; a template
is searched as one text, each `${...}` hole matching an f-string field. An entry
without its own citation, or a line the parser cannot read, is an error. So a change of wording on one side without the other fails here.
Adjacent string literals in the Python source (implicit concatenation) are
joined before the search, and comments and docstrings are removed first: a word
that survives only there is not text Dash renders.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "frontend" / "src" / "organisms" / "words.ts"
DASHBOARD_WORDS = ROOT / "frontend" / "src" / "dashboard" / "words.ts"
SHELL_WORDS = ROOT / "frontend" / "src" / "shell" / "words.ts"
REPORT_WORDS = ROOT / "frontend" / "src" / "report" / "words.ts"
REPORTS_WORDS = ROOT / "frontend" / "src" / "reports" / "words.ts"
QC_WORDS = ROOT / "frontend" / "src" / "qc" / "words.ts"
TAXONOMY_WORDS = ROOT / "frontend" / "src" / "taxonomy" / "words.ts"
VALIDATION_WORDS = ROOT / "frontend" / "src" / "validation" / "words.ts"
RUN_WORDS = ROOT / "frontend" / "src" / "run" / "words.ts"
CONFIGURATION_WORDS = ROOT / "frontend" / "src" / "configuration" / "words.ts"
WATCHLIST_WORDS = ROOT / "frontend" / "src" / "watchlist" / "words.ts"
PREPARATION_WORDS = ROOT / "frontend" / "src" / "preparation" / "words.ts"
DEPLOYMENT_WORDS = ROOT / "frontend" / "src" / "deployment" / "words.ts"
#: The folder browser's words: a shared component (the Configuration page and
#: the Dashboard's Export Results open it), held to Dash as a page's are.
FOLDER_WORDS = ROOT / "frontend" / "src" / "components" / "folderWords.ts"
WORDS_FILES = (WORDS, DASHBOARD_WORDS, SHELL_WORDS, REPORT_WORDS, REPORTS_WORDS,
               QC_WORDS, TAXONOMY_WORDS, VALIDATION_WORDS, RUN_WORDS,
               CONFIGURATION_WORDS, WATCHLIST_WORDS, PREPARATION_WORDS, DEPLOYMENT_WORDS,
               FOLDER_WORDS)

_DASH = re.compile(r"^\s*//\s*dash:\s*(\S+)\s*$")
_STRING = re.compile(r"^  (\w+): '((?:[^'\\]|\\.)*)',$")
_TEMPLATE = re.compile(r"^  (\w+): \(([^)]*)\) => `((?:[^`\\]|\\.)*)`,$")
_HOLE = re.compile(r"\$\{[^}]*\}")
# What Dash writes where the page has a hole: an f-string field, which may be
# followed by the percent sign the page's text carries ("{abundance:.1f}%").
_DASH_FIELD = r"\{[^{}]*\}%?"


def _code_only(text: str) -> str:
    """``text`` with every comment and every string statement (docstrings
    included) blanked to spaces, line breaks kept: what remains is the code
    whose literals Dash renders."""
    lines = text.splitlines(keepends=True)
    spans = []  # ((line, column), (line, column)), 1-based lines, characters
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            spans.append((tok.start, tok.end))

    def chars(line: int, byte_col: int) -> int:  # ast columns are UTF-8 bytes
        return len(lines[line - 1].encode("utf-8")[:byte_col].decode("utf-8"))

    for node in ast.walk(ast.parse(text)):
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            spans.append(((node.lineno, chars(node.lineno, node.col_offset)),
                          (node.end_lineno,
                           chars(node.end_lineno, node.end_col_offset))))
    out = [list(line) for line in lines]
    for (l0, c0), (l1, c1) in spans:
        for line in range(l0, l1 + 1):
            row = out[line - 1]
            start = c0 if line == l0 else 0
            end = c1 if line == l1 else len(row)
            for i in range(start, end):
                if row[i] not in "\r\n":
                    row[i] = " "
    return "".join("".join(row) for row in out)


def _python_text(path: Path) -> str:
    """The source of ``path`` without comments and docstrings, adjacent
    string literals joined."""
    text = _code_only(path.read_text(encoding="utf-8"))
    # Implicit concatenation: "a "\n "b" is the text "a b".
    return re.sub(r"([\"'])\s*\n\s*f?\1", "", text)


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def parse_entries(source: str) -> list[tuple[str, str | None, str | None]]:
    """(name, cited file or None, template or None) for each line of WORDS.

    `template` is the entry's text with each `${...}` hole kept; None, with the
    name `<line N>`, marks a line the parser cannot read. A citation applies to
    the one entry that follows it.
    """
    entries: list[tuple[str, str | None, str | None]] = []
    cited = None
    inside = False
    for number, line in enumerate(source.splitlines(), start=1):
        if line.startswith("export const WORDS"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith("}"):
            break
        stripped = line.strip()
        m = _DASH.match(line)
        if m:
            cited = m.group(1)
            continue
        if not stripped or stripped.startswith("//") or (stripped.startswith("/**") and stripped.endswith("*/")):
            continue
        m = _STRING.match(line) or _TEMPLATE.match(line)
        if m:
            entries.append((m.group(1), cited, _unescape(m.group(m.lastindex))))
            cited = None
        else:
            entries.append((f"<line {number}>", None, None))
            cited = None
    return entries


def missing_parts(source: str, root: Path = ROOT) -> list[str]:
    """Entries whose text is not in the Python file they cite, and unreadable lines."""
    problems = []
    for name, cited, template in parse_entries(source):
        if template is None:
            problems.append(f"{name}: cannot be read (one entry per line: name: 'text', or "
                            "name: (args) => `text`,)")
            continue
        if cited is None:
            problems.append(f"{name}: no '// dash:' line directly above it")
            continue
        path = root / cited
        if not path.is_file():
            problems.append(f"{name}: {cited} does not exist")
            continue
        pattern = _DASH_FIELD.join(re.escape(p) for p in _HOLE.split(template))
        if not re.search(pattern, _python_text(path)):
            problems.append(f"{name}: {template!r} is not written in {cited}")
    return problems


def test_words_file_exists_and_has_entries():
    assert WORDS.is_file(), "frontend/src/organisms/words.ts is missing"
    assert len(parse_entries(WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(DASHBOARD_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(SHELL_WORDS.read_text(encoding="utf-8"))) >= 2
    assert len(parse_entries(REPORT_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(REPORTS_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(QC_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(TAXONOMY_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(VALIDATION_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(RUN_WORDS.read_text(encoding="utf-8"))) >= 14
    assert len(parse_entries(CONFIGURATION_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(WATCHLIST_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(PREPARATION_WORDS.read_text(encoding="utf-8"))) >= 15
    assert len(parse_entries(DEPLOYMENT_WORDS.read_text(encoding="utf-8"))) >= 15


@pytest.mark.parametrize("path", WORDS_FILES, ids=lambda p: p.parent.name)
def test_every_entry_cites_a_dash_file_and_its_text_is_there(path):
    assert missing_parts(path.read_text(encoding="utf-8")) == []


def test_the_fence_detects_a_planted_uncited_entry_in_the_dashboard_words():
    source = DASHBOARD_WORDS.read_text(encoding="utf-8")
    assert missing_parts(source) == []
    head = "export const WORDS = {\n"
    assert head in source
    planted = source.replace(head, head + "  planted: 'Sequences Analyzed',\n", 1)
    assert [p.split(":")[0] for p in missing_parts(planted)] == ["planted"]


def test_the_fence_detects_a_planted_uncited_entry_in_the_qc_words():
    source = QC_WORDS.read_text(encoding="utf-8")
    assert missing_parts(source) == []
    head = "export const WORDS = {\n"
    assert head in source
    planted = source.replace(head, head + "  planted: 'Base Quality',\n", 1)
    assert [p.split(":")[0] for p in missing_parts(planted)] == ["planted"]


def test_the_fence_detects_a_planted_uncited_entry_in_the_taxonomy_words():
    source = TAXONOMY_WORDS.read_text(encoding="utf-8")
    assert missing_parts(source) == []
    head = "export const WORDS = {\n"
    assert head in source
    planted = source.replace(head, head + "  planted: 'Organism Classification',\n", 1)
    assert [p.split(":")[0] for p in missing_parts(planted)] == ["planted"]


def test_the_fence_detects_a_planted_uncited_entry_in_the_validation_words():
    source = VALIDATION_WORDS.read_text(encoding="utf-8")
    assert missing_parts(source) == []
    head = "export const WORDS = {\n"
    assert head in source
    planted = source.replace(head, head + "  planted: 'Species Confirmation Results',\n", 1)
    assert [p.split(":")[0] for p in missing_parts(planted)] == ["planted"]


def test_the_fence_detects_a_misspelt_entry():
    cite = "// dash: nanometa_live/app/components/organism_components.py"
    good = f"export const WORDS = {{\n  {cite}\n  found: 'Organisms Found',\n}}\n"
    bad = good.replace("Organisms Found", "Organism Found")
    assert missing_parts(good) == []
    assert len(missing_parts(bad)) == 1
    uncited = "export const WORDS = {\n  found: 'Organisms Found',\n}\n"
    assert len(missing_parts(uncited)) == 1


def test_the_fence_joins_adjacent_literals_and_checks_template_parts(tmp_path):
    (tmp_path / "x.py").write_text('t = ("Percentage of "\n     "DNA")\nf"{n} of all"\n')
    src = (
        "export const WORDS = {\n  // dash: x.py\n"
        "  a: 'Percentage of DNA',\n  // dash: x.py\n  b: (n: number) => `${n} of all`,\n}\n"
    )
    assert missing_parts(src, tmp_path) == []
    assert missing_parts(src.replace("of all", "of every"), tmp_path) != []


# ---- the fence's own holes (each was open before the stricter parser) ---------


def _src(*body: str) -> str:
    return "export const WORDS = {\n" + "\n".join(body) + "\n}\n"


def test_an_entry_without_its_own_citation_is_an_error(tmp_path):
    (tmp_path / "x.py").write_text('a = "One"\nb = "Two"\n')
    src = _src("  // dash: x.py", "  one: 'One',", "  two: 'Two',")
    problems = missing_parts(src, tmp_path)
    assert len(problems) == 1 and problems[0].startswith("two:")


def test_a_template_is_checked_as_one_text_not_as_fragments(tmp_path):
    (tmp_path / "x.py").write_text('a = f"Show {n} more {noun}"\nb = "watched organisms"\n')
    good = _src("  // dash: x.py", "  a: (n: number, noun: string) => `Show ${n} more ${noun}`,")
    assert missing_parts(good, tmp_path) == []
    # Every fixed part is in the file, but never in this order.
    swapped = _src("  // dash: x.py", "  a: (n: number) => `watched organisms ${n} Show`,")
    assert missing_parts(swapped, tmp_path) != []


def test_a_template_of_punctuation_only_is_checked_against_its_holes(tmp_path):
    (tmp_path / "x.py").write_text('s = f"{detected_count}/{total}"\n')
    ok = _src("  // dash: x.py", "  c: (d: number, t: number) => `${d}/${t}`,")
    assert missing_parts(ok, tmp_path) == []
    # A "/" elsewhere in the file must not vouch for a template Dash does not write.
    (tmp_path / "y.py").write_text('s = f"{a}:{b}"\npath = "x/y"\n')
    bad = _src("  // dash: y.py", "  c: (d: number, t: number) => `${d}/${t}`,")
    assert missing_parts(bad, tmp_path) != []


def test_an_entry_the_parser_cannot_read_is_an_error(tmp_path):
    (tmp_path / "x.py").write_text('a = "One two"\n')
    multi = _src("  // dash: x.py", "  one:", "    'One two',")
    assert missing_parts(multi, tmp_path) != []
    odd = _src("  // dash: x.py", "  one: 'One' + ' two',")
    assert missing_parts(odd, tmp_path) != []
    stray = _src("  // dash: x.py", "  one: 'One two',", "  garbage here")
    assert missing_parts(stray, tmp_path) != []


# ---- OWN_WORDS: the page's own words are not Dash text left uncited --------------

DASH_ORGANISM_FILES = (
    "nanometa_live/app/tabs/main_tab.py",
    "nanometa_live/app/tabs/main_tab_helpers.py",
    "nanometa_live/app/components/organism_components.py",
    "nanometa_live/app/layouts/main_layout.py",
)


def own_entries(source: str, const: str = "OWN_WORDS") -> list[tuple[str, bool, str | None]]:
    """(name, has a reason comment, text) of each entry of ``const`` (OWN_WORDS).

    A reason is a `//` comment line directly above the entry (the lines of a
    comment block above it count as one reason). Text is None for a line the
    parser cannot read.
    """
    entries = []
    inside = False
    has_reason = False
    for number, line in enumerate(source.splitlines(), start=1):
        if line.startswith(f"export const {const} "):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith("}"):
            break
        stripped = line.strip()
        if stripped.startswith("//"):
            has_reason = True
            continue
        if not stripped:
            has_reason = False
            continue
        m = _STRING.match(line) or _TEMPLATE.match(line)
        if m:
            entries.append((m.group(1), has_reason, _unescape(m.group(m.lastindex))))
        else:
            entries.append((f"<line {number}>", False, None))
    return entries


#: Texts at least this long are searched as substrings of the Dash files.
OWN_SUBSTRING_MIN = 12


def own_problems(source: str, root: Path = ROOT, files=DASH_ORGANISM_FILES,
                 const: str = "OWN_WORDS") -> list[str]:
    texts = [_python_text(root / f) for f in files if (root / f).is_file()]
    problems = []
    for name, reason, text in own_entries(source, const):
        if text is None:
            problems.append(f"{name}: cannot be read")
            continue
        if not reason:
            problems.append(f"{name}: no reason comment above it")
        # A template's fixed parts joined by a field, as in the WORDS fence.
        pattern = _DASH_FIELD.join(re.escape(p) for p in _HOLE.split(text))
        # A short word ("old") occurs inside any prose, so it counts only as a
        # whole string literal; a sentence counts wherever it appears.
        if len(text) < OWN_SUBSTRING_MIN:
            pattern = "[\"']" + pattern + "[\"']"
        if any(re.search(pattern, t) for t in texts):
            problems.append(f"{name}: {text!r} is Dash text; move it to WORDS with its citation")
    return problems


DASH_DASHBOARD_FILES = (
    "nanometa_live/app/tabs/dashboard_tab.py",
    "nanometa_live/app/tabs/dashboard_helpers.py",
    "nanometa_live/app/layouts/dashboard_layout.py",
    "nanometa_live/app/components/waiting_banner.py",
    "nanometa_live/app/components/pathogen_alert.py",
    "nanometa_live/app/components/attribution.py",
    "nanometa_live/app/components/modern_components.py",
)

DASH_SHELL_FILES = (
    "nanometa_live/app/components/header.py",
    "nanometa_live/app/tabs/dashboard_tab.py",
)

DASH_REPORT_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/tabs/dashboard_render.py",
    "nanometa_live/app/tabs/dashboard_helpers.py",
    "nanometa_live/app/tabs/dashboard_tab.py",
    "nanometa_live/viewmodels/pathogen_report.py",
)

DASH_REPORTS_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/tabs/reports_tab.py",
    "nanometa_live/app/tabs/reports_helpers.py",
    "nanometa_live/viewmodels/reports.py",
    "nanometa_live/viewmodels/assembly.py",
    "nanometa_live/viewmodels/report_tiles.py",
)

DASH_QC_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/tabs/qc_tab.py",
    "nanometa_live/app/tabs/qc_tab_helpers.py",
    "nanometa_live/app/layouts/qc_layout.py",
    "nanometa_live/app/components/organism_components.py",
    "nanometa_live/viewmodels/qc.py",
    "nanometa_live/viewmodels/qc_cards.py",
)

DASH_TAXONOMY_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/layouts/classification_layout.py",
    "nanometa_live/app/tabs/classification_tab.py",
    "nanometa_live/app/tabs/classification_helpers.py",
    "nanometa_live/viewmodels/taxonomy.py",
)

DASH_VALIDATION_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/layouts/validation_layout.py",
    "nanometa_live/app/tabs/validation_tab.py",
    "nanometa_live/app/tabs/validation_tab_helpers.py",
    "nanometa_live/app/tabs/validation_status_helpers.py",
    "nanometa_live/app/tabs/validation_render.py",
    "nanometa_live/viewmodels/validation.py",
)

DASH_RUN_FILES = (
    "nanometa_live/app/components/header.py",
    "nanometa_live/app/components/collision_modal.py",
    "nanometa_live/app/callbacks/start_stop.py",
    "nanometa_live/app/callbacks/status.py",
)

DASH_CONFIGURATION_FILES = (
    "nanometa_live/app/layouts/config_layout.py",
    "nanometa_live/app/components/config_form.py",
    "nanometa_live/app/tabs/config_tab.py",
    "nanometa_live/app/tabs/config_tab_helpers.py",
    "nanometa_live/app/utils/config_follow.py",
    "nanometa_live/viewmodels/configuration.py",
    "nanometa_live/viewmodels/configuration_fields.py",
)

DASH_WATCHLIST_FILES = (
    "nanometa_live/app/layouts/watchlist_layout.py",
    "nanometa_live/app/layouts/watchlist_preparation_layout.py",
    "nanometa_live/app/tabs/watchlist_tab.py",
    "nanometa_live/viewmodels/watchlist.py",
    "nanometa_live/viewmodels/watchlist_texts.py",
    "nanometa_live/viewmodels/watchlist_entries.py",
)

DASH_PREPARATION_FILES = (
    "nanometa_live/app/app.py",
    "nanometa_live/app/layouts/preparation_layout.py",
    "nanometa_live/app/tabs/preparation_tab.py",
    "nanometa_live/app/tabs/preparation_helpers.py",
    "nanometa_live/app/tabs/preparation_stage_runs.py",
    "nanometa_live/viewmodels/preparation.py",
    "nanometa_live/viewmodels/preparation_texts.py",
    "nanometa_live/viewmodels/preparation_genomes.py",
)

DASH_DEPLOYMENT_FILES = (
    "nanometa_live/app/layouts/deployment_layout.py",
    "nanometa_live/app/layouts/preparation_layout.py",
    "nanometa_live/app/tabs/preparation_tab.py",
    "nanometa_live/app/tabs/preparation_helpers.py",
    "nanometa_live/viewmodels/deployment.py",
    "nanometa_live/viewmodels/deployment_texts.py",
)

#: Each words file and the Dash files its OWN_WORDS must not repeat.
OWN_FILES = {WORDS: DASH_ORGANISM_FILES, DASHBOARD_WORDS: DASH_DASHBOARD_FILES,
             SHELL_WORDS: DASH_SHELL_FILES, REPORT_WORDS: DASH_REPORT_FILES,
             REPORTS_WORDS: DASH_REPORTS_FILES, QC_WORDS: DASH_QC_FILES,
             TAXONOMY_WORDS: DASH_TAXONOMY_FILES,
             VALIDATION_WORDS: DASH_VALIDATION_FILES,
             RUN_WORDS: DASH_RUN_FILES,
             CONFIGURATION_WORDS: DASH_CONFIGURATION_FILES,
             WATCHLIST_WORDS: DASH_WATCHLIST_FILES,
             PREPARATION_WORDS: DASH_PREPARATION_FILES,
             DEPLOYMENT_WORDS: DASH_DEPLOYMENT_FILES,
             FOLDER_WORDS: DASH_CONFIGURATION_FILES + DASH_DASHBOARD_FILES}


@pytest.mark.parametrize("path", WORDS_FILES, ids=lambda p: p.parent.name)
def test_own_words_carry_a_reason_and_are_not_dash_text(path):
    source = path.read_text(encoding="utf-8")
    assert len(own_entries(source)) >= 1
    assert own_problems(source, files=OWN_FILES[path]) == []


def test_the_own_words_fence_detects_a_planted_entry(tmp_path):
    (tmp_path / "d.py").write_text('title = "No Watched Organisms"\n')
    good = "export const OWN_WORDS = {\n  // reason\n  reset: 'Reset',\n}\n"
    assert own_problems(good, tmp_path, ("d.py",)) == []
    planted = good.replace("}\n", "  // reason\n  title: 'No Watched Organisms',\n}\n", 1)
    assert [p.split(":")[0] for p in own_problems(planted, tmp_path, ("d.py",))] == ["title"]
    uncommented = "export const OWN_WORDS = {\n  reset: 'Reset',\n}\n"
    assert own_problems(uncommented, tmp_path, ("d.py",)) == ["reset: no reason comment above it"]


def test_a_word_only_in_a_comment_or_docstring_is_not_dash_text(tmp_path):
    """Dash renders string literals, not comments or docstrings: a word that
    survives only there is reported, by both fences."""
    (tmp_path / "x.py").write_text(
        '"""Module docstring: Organisms Found."""\n'
        '# Comment: Awaiting Results\n'
        'def f():\n'
        '    """Function docstring: No Watched Organisms"""\n'
        '    return "Shown"  # trailing: Not Detected\n'
        'label = ("Percentage of "  # a comment between two parts\n'
        '         "DNA")\n')
    for text in ("Organisms Found", "Awaiting Results", "No Watched Organisms",
                 "Not Detected"):
        src = _src("  // dash: x.py", f"  a: '{text}',")
        assert missing_parts(src, tmp_path) != [], text
    for text in ("Shown", "Percentage of DNA"):
        assert missing_parts(_src("  // dash: x.py", f"  a: '{text}',"),
                             tmp_path) == [], text
    own = "export const OWN_WORDS = {\n  // reason\n  a: 'No Watched Organisms',\n}\n"
    assert own_problems(own, tmp_path, ("x.py",)) == []


# ---- The words of shared components -------------------------------------------

COMPONENTS = ROOT / "frontend" / "src" / "components"
PAGER_WORDS = COMPONENTS / "pagerWords.ts"
PAGE_DIRS = ("dashboard", "organisms", "qc", "reports", "report", "shell", "taxonomy")
_PAGE_IMPORT = re.compile(r"from '\.\./(%s)/" % "|".join(PAGE_DIRS))


def test_shared_components_import_nothing_from_a_page():
    """A component under frontend/src/components/ is used by several pages;
    it takes its words from a module beside it, not from one page's words."""
    found = [f"{p.name}: {m.group(0)}"
             for p in sorted(COMPONENTS.glob("*.ts*"))
             for m in _PAGE_IMPORT.finditer(p.read_text(encoding="utf-8"))]
    assert found == []


def test_pager_words_carry_a_reason_and_are_not_dash_text():
    """The pager's words are its own (the grids of Dash draw their own
    controls): each has a reason, and none is text a Dash page writes."""
    source = PAGER_WORDS.read_text(encoding="utf-8")
    names = [name for name, _r, _t in own_entries(source, "PAGER_WORDS")]
    assert names == ["rowsPerPage", "previousPage", "nextPage", "pageOf"]
    files = DASH_ORGANISM_FILES + DASH_DASHBOARD_FILES + DASH_QC_FILES
    assert own_problems(source, files=files, const="PAGER_WORDS") == []


def test_no_page_repeats_the_pager_words():
    """The pager's words have one definition: no page's words file keeps a copy."""
    pager = {name for name, _r, _t in own_entries(
        PAGER_WORDS.read_text(encoding="utf-8"), "PAGER_WORDS")}
    for path in WORDS_FILES:
        own = {name for name, _r, _t in own_entries(path.read_text(encoding="utf-8"))}
        assert own & pager == set(), path
