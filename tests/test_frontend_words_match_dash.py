"""The fixed words of the React Organisms page are the words Dash writes.

`frontend/src/organisms/words.ts` holds the page's fixed vocabulary. Every
entry is preceded by a line `// dash: <path under the repository root>` naming
the Python file that writes the same text. The text of each entry (for a
template, each fixed part between the `${...}` holes) must appear verbatim in
that file, so a change of wording on one side without the other fails here.
Adjacent string literals in the Python source (implicit concatenation) are
joined before the search.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "frontend" / "src" / "organisms" / "words.ts"

_DASH = re.compile(r"^\s*//\s*dash:\s*(\S+)\s*$")
_ENTRY = re.compile(r"^\s{2}(\w+):\s*(.+?),?\s*$")
_LITERAL = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"|`((?:[^`\\]|\\.)*)`")
_HOLE = re.compile(r"\$\{[^}]*\}")


def _python_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    # Implicit concatenation: "a "\n "b" is the text "a b".
    return re.sub(r"([\"'])\s*\n\s*f?\1", "", text)


def parse_entries(source: str) -> list[tuple[str, str | None, list[str]]]:
    """(name, cited file or None, fixed parts) for each entry of WORDS."""
    entries = []
    cited = None
    inside = False
    for line in source.splitlines():
        if line.startswith("export const WORDS"):
            inside = True
            continue
        if not inside:
            continue
        if line.startswith("}"):
            break
        m = _DASH.match(line)
        if m:
            cited = m.group(1)
            continue
        m = _ENTRY.match(line)
        if m:
            parts: list[str] = []
            for lit in _LITERAL.finditer(m.group(2)):
                body = next(g for g in lit.groups() if g is not None)
                parts += [p.strip() for p in _HOLE.split(body) if p.strip()]
            entries.append((m.group(1), cited, parts))
    return entries


def missing_parts(source: str, root: Path = ROOT) -> list[str]:
    """Entries whose fixed text is not in the Python file they cite."""
    problems = []
    for name, cited, parts in parse_entries(source):
        if cited is None:
            problems.append(f"{name}: no '// dash:' line above it")
            continue
        path = root / cited
        if not path.is_file():
            problems.append(f"{name}: {cited} does not exist")
            continue
        text = _python_text(path)
        problems += [f"{name}: {part!r} is not in {cited}" for part in parts if part not in text]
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
        "  a: 'Percentage of DNA',\n  b: (n: number) => `${n} of all`,\n}\n"
    )
    assert missing_parts(src, tmp_path) == []
    assert missing_parts(src.replace("of all", "of every"), tmp_path) != []
