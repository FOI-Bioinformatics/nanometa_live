"""The fixed words of the React Organisms page are the words Dash writes.

`frontend/src/organisms/words.ts` holds the page's fixed vocabulary. Every
entry is preceded by a line `// dash: <path under the repository root>` naming
the Python file that writes the same text; the line applies to the one entry
below it. The text of each entry must appear verbatim in that file; a template
is searched as one text, each `${...}` hole matching an f-string field. An entry
without its own citation, or a line the parser cannot read, is an error. So a change of wording on one side without the other fails here.
Adjacent string literals in the Python source (implicit concatenation) are
joined before the search.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "frontend" / "src" / "organisms" / "words.ts"

_DASH = re.compile(r"^\s*//\s*dash:\s*(\S+)\s*$")
_STRING = re.compile(r"^  (\w+): '((?:[^'\\]|\\.)*)',$")
_TEMPLATE = re.compile(r"^  (\w+): \(([^)]*)\) => `((?:[^`\\]|\\.)*)`,$")
_HOLE = re.compile(r"\$\{[^}]*\}")
# What Dash writes where the page has a hole: an f-string field, which may be
# followed by the percent sign the page's text carries ("{abundance:.1f}%").
_DASH_FIELD = r"\{[^{}]*\}%?"


def _python_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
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


def test_every_entry_cites_a_dash_file_and_its_text_is_there():
    assert missing_parts(WORDS.read_text(encoding="utf-8")) == []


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


def own_entries(source: str) -> list[tuple[str, bool, str | None]]:
    """(name, has a reason comment, text) of each entry of OWN_WORDS.

    A reason is a `//` comment line directly above the entry (the lines of a
    comment block above it count as one reason). Text is None for a line the
    parser cannot read.
    """
    entries = []
    inside = False
    has_reason = False
    for number, line in enumerate(source.splitlines(), start=1):
        if line.startswith("export const OWN_WORDS"):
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


def own_problems(source: str, root: Path = ROOT, files=DASH_ORGANISM_FILES) -> list[str]:
    texts = [_python_text(root / f) for f in files if (root / f).is_file()]
    problems = []
    for name, reason, text in own_entries(source):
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


def test_own_words_carry_a_reason_and_are_not_dash_text():
    assert len(own_entries(WORDS.read_text(encoding="utf-8"))) >= 5
    assert own_problems(WORDS.read_text(encoding="utf-8")) == []


def test_the_own_words_fence_detects_a_planted_entry(tmp_path):
    (tmp_path / "d.py").write_text('title = "No Watched Organisms"\n')
    good = "export const OWN_WORDS = {\n  // reason\n  reset: 'Reset',\n}\n"
    assert own_problems(good, tmp_path, ("d.py",)) == []
    planted = good.replace("}\n", "  // reason\n  title: 'No Watched Organisms',\n}\n", 1)
    assert [p.split(":")[0] for p in own_problems(planted, tmp_path, ("d.py",))] == ["title"]
    uncommented = "export const OWN_WORDS = {\n  reset: 'Reset',\n}\n"
    assert own_problems(uncommented, tmp_path, ("d.py",)) == ["reset: no reason comment above it"]
