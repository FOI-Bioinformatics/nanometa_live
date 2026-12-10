"""The Watchlist page view (plan 4d, Task 7; design goals 3 and 4, decisions
8, 10 and 12).

``gather_watchlist`` states what Dash's Watchlist tab shows: the stats bar,
the lists in quick-start order, one page of the Monitored Pathogens table
with its mapping and genome columns, and the notices. ``list_entries`` is
one list's accordion and ``watchlist_yaml`` Dash's Download as YAML. The
queries are normalised, never refused.
"""

from __future__ import annotations

import re

from unittest.mock import MagicMock, patch

import pytest
import yaml

from nanometa_live.core.watchlist.service import (
    entry_values,
    get_watchlist_service,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    _get_watchlist_loader,
    get_watchlist_manager,
    reset_watchlist_manager,
)
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_watchlist_service import ALPHA, BETA, _write_list

pytestmark = pytest.mark.unit

TULARENSIS = stable_entry_id(263, None, "Francisella tularensis")
E_COLI = stable_entry_id(562, 4000001, "Escherichia coli")
E_COLI_E = stable_entry_id(562, 4000002, "Escherichia coli_E")
ANTHRACIS = stable_entry_id(1392, None, "Bacillus anthracis")
CUSTOM = stable_entry_id(999991, None, "Examplea fictiva")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project with two watchlists (alpha on) and an installed service."""
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    _write_list(project / "watchlists", "alpha", ALPHA)
    _write_list(project / "watchlists", "beta", BETA)
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    install_watchlist_service({"project_dir": str(project), "data_dir": str(data),
                               "watchlist": {"enabled": True, "builtin": ["alpha"]}})
    yield project
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


@pytest.fixture
def no_mappings():
    """No taxid mapping collection loaded (restored afterwards)."""
    from nanometa_live.core.taxonomy import taxid_mapping
    saved = taxid_mapping._mapping_collection
    taxid_mapping._mapping_collection = None
    yield
    taxid_mapping._mapping_collection = saved


def _collection(*mappings):
    from nanometa_live.core.taxonomy.taxid_mapping import (
        MappingConfidence, TaxidMapping, TaxidMappingCollection)
    collection = TaxidMappingCollection(database_path="/db")
    for taxid, db_taxid, name, confidence in mappings:
        collection.mappings[taxid] = TaxidMapping(
            ncbi_taxid=taxid, canonical_name=name, db_taxid=db_taxid,
            db_name=name, confidence=MappingConfidence(confidence),
            match_score=1.0, match_method="exact_name")
    return collection


class Genomes:
    """A genome manager stand-in: which taxids have a genome and a BLAST
    database."""

    def __init__(self, genomes=(), blast=()):
        self.genomes, self.blast = set(genomes), set(blast)
        self.asked = []

    def has_genome(self, taxid):
        self.asked.append(taxid)
        return taxid in self.genomes

    def has_blast_db(self, taxid):
        return taxid in self.blast


def _gather(**kwargs):
    from nanometa_live.viewmodels.watchlist import gather_watchlist
    kwargs.setdefault("genome_manager", Genomes())
    return gather_watchlist(get_watchlist_service(), **kwargs)


def _by_id(view):
    return {e.entry_id: e for e in view.entries}


# --------------------------------------------------------------------------- #
# What Dash shows
# --------------------------------------------------------------------------- #

def _text(component) -> str:
    children = getattr(component, "children", None)
    if children is None:
        return ""
    if isinstance(children, (list, tuple)):
        return " ".join(_text(c) if hasattr(c, "to_plotly_json") else str(c)
                        for c in children)
    if hasattr(children, "to_plotly_json"):
        return _text(children)
    return str(children)


def _find(component, wanted_type, acc=None):
    """Components whose pattern id has ``type`` ``wanted_type``."""
    acc = [] if acc is None else acc
    cid = getattr(component, "id", None)
    if isinstance(cid, dict) and cid.get("type") == wanted_type:
        acc.append(component)
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            if hasattr(child, "to_plotly_json"):
                _find(child, wanted_type, acc)
    elif hasattr(children, "to_plotly_json"):
        _find(children, wanted_type, acc)
    return acc


def _badges(component, acc=None):
    """The text of every Kraken2 mapping badge in a component tree."""
    acc = [] if acc is None else acc
    if "kraken2-match-badge" in (getattr(component, "className", "") or ""):
        acc.append(_text(component).strip())
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            if hasattr(child, "to_plotly_json"):
                _badges(child, acc)
    elif hasattr(children, "to_plotly_json"):
        _badges(children, acc)
    return acc


def _dash_table(app, search="", page=1):
    from nanometa_live.app.tabs import watchlist_tab as wt
    fn = get_callback_fn(app, "watchlist-pathogens-table.children",
                         input_contains="watchlist-search-input")
    fake = MagicMock(triggered_id="watchlist-tab-state")
    with patch.object(wt, "ctx", fake):
        return fn({}, 0, search, None, {}, page, {})


def _shaped_watchlist():
    """alpha and beta on; E. coli_E off; a custom species; tularensis
    verified; a mapping for tularensis; a genome for anthracis."""
    service = get_watchlist_service()
    assert service.set_list_enabled("beta", True).ok
    assert service.set_entries_enabled([E_COLI_E], False).ok
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999991,
                               "category": "zoonotic_reservoir",
                               "common_name": "fiction"}).ok
    assert service.apply_verification([{
        "entry_id": TULARENSIS, "validated": True,
        "validation_date": "2026-12-03T10:00:00",
        "ncbi_link": "https://www.ncbi.nlm.nih.gov/taxonomy/263",
        "api_sciname": "Francisella tularensis",
        "lineage": ["Bacteria", "Pseudomonadota"]}]).ok
    return service


def test_the_view_states_what_dash_shows(project, no_mappings):
    from nanometa_live.app.tabs.watchlist_tab import (
        WATCHLIST_TABLE_PAGE_SIZE, register_watchlist_callbacks)
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.viewmodels.watchlist import BUILTIN_ORDER, PAGE_SIZE
    service = _shaped_watchlist()
    taxid_mapping._mapping_collection = _collection(
        (263, 4000263, "Francisella tularensis", "exact"))
    genomes = Genomes(genomes={1392}, blast={1392})
    app = make_callback_app(register_watchlist_callbacks)
    view = _gather(genome_manager=genomes)

    # The stats bar.
    stats = get_callback_fn(app, "watchlist-stat-total.children")({}, "x", {})
    assert stats == (
        str(view.stats.total), str(view.stats.active), str(view.stats.validated),
        f"Critical: {view.stats.critical}", f"High: {view.stats.high}",
        f"Moderate: {view.stats.moderate}", f"Low: {view.stats.low}")
    assert (view.stats.total, view.stats.active, view.stats.validated) == (6, 5, 1)

    # The lists, built-in in quick-start order, then the custom ones.
    builtin, custom = get_callback_fn(
        app, "watchlist-builtin-list.children")({}, {})
    dash_ids = [c.id["index"] for item in list(builtin) + list(custom)
                for c in _find(item, "watchlist-file-toggle")]
    dash_on = [c.value for item in list(builtin) + list(custom)
               for c in _find(item, "watchlist-file-toggle")]
    assert [wl.list_id for wl in view.lists] == dash_ids
    assert [wl.enabled for wl in view.lists] == dash_on
    assert [wl.list_id for wl in view.lists if wl.kind == "builtin"][:len(BUILTIN_ORDER)] \
        == list(BUILTIN_ORDER)
    assert {wl.list_id: wl.kind for wl in view.lists}["alpha"] == "custom"

    # One page of the table: the same rows in the same order.
    rows, count = _dash_table(app)[:2]
    assert count == str(view.total_matches) == "6"
    assert PAGE_SIZE == WATCHLIST_TABLE_PAGE_SIZE
    keys = [c.id["index"] for row in rows for c in _find(row, "watchlist-row-edit")]
    assert [service.key_of(e.entry_id) for e in view.entries] == keys
    toggles = [c for row in rows for c in _find(row, "watchlist-row-toggle")]
    assert [e.enabled for e in view.entries] == [t.value == "off" for t in toggles]
    assert [e.mapping_label for e in view.entries] == [
        b for row in rows for b in _badges(row)]
    removable = {c.id["index"] for row in rows
                 for c in _find(row, "watchlist-row-remove")}
    assert {service.key_of(e.entry_id) for e in view.entries if e.removable} \
        == removable
    names = " ".join(_text(row) for row in rows)
    for entry in view.entries:
        assert entry.name in names
    assert view.index_missing_sentence is None

    by_id = _by_id(view)
    assert by_id[TULARENSIS].mapping_state == "exact"
    assert by_id[TULARENSIS].mapping_db_taxid == 4000263
    assert by_id[TULARENSIS].validated is True
    assert by_id[TULARENSIS].verification.ncbi_link.endswith("/263")
    assert by_id[TULARENSIS].bsl_label == "BSL-3"
    assert by_id[E_COLI].mapping_state == "operator_set"
    assert by_id[E_COLI].mapping_label == "Operator-set"
    assert by_id[ANTHRACIS].has_genome is True and by_id[ANTHRACIS].has_blast_db
    assert by_id[TULARENSIS].has_genome is False
    assert by_id[E_COLI_E].enabled is False
    assert by_id[CUSTOM].custom and by_id[CUSTOM].removable
    assert not by_id[TULARENSIS].custom
    assert by_id[TULARENSIS].threat_label == "Critical"
    assert "enabled" in by_id[TULARENSIS].editable_fields
    assert "alert_threshold" in by_id[TULARENSIS].editable_fields
    # The fields the edit dialog opens with are the entry's own values.
    entry = get_watchlist_manager().get_all_entries()[service.key_of(TULARENSIS)]
    opened = entry_values(entry)
    view_values = {k: getattr(by_id[TULARENSIS], k) for k in opened}
    assert view_values == opened
    assert view.version == service.version


def test_the_genome_column_is_asked_for_the_visible_page_only(project):
    service = get_watchlist_service()
    for i in range(40):
        assert service.add_custom({"name": f"Fillerus organismus{i}",
                                   "taxid": 91000 + i}).ok
    genomes = Genomes()
    view = _gather(genome_manager=genomes)
    assert len(view.entries) == 25
    assert len(genomes.asked) == 25


def test_an_unreadable_genome_manager_is_stated_not_shown_as_absent(project):
    class Broken:
        def has_genome(self, taxid):
            raise OSError("unmounted")

        has_blast_db = has_genome

    view = _gather(genome_manager=Broken())
    assert view.genome_note
    assert {e.has_genome for e in view.entries} == {None}


def test_index_missing_is_stated_without_a_mapping_collection(project, no_mappings):
    view = _gather()
    assert view.index_missing_sentence.startswith(
        "Taxonomy index is empty or stale.")
    # /v2 has both stages; nobody is sent to the Dash interface for them.
    for stage in ("Building taxonomy index", "Generating taxid mappings",
                  "Preparation page"):
        assert stage in view.index_missing_sentence
    assert "Dash" not in view.index_missing_sentence
    by_id = _by_id(view)
    assert by_id[TULARENSIS].mapping_label == "Not Scanned"
    assert by_id[E_COLI].mapping_label == "Operator-set"


# --------------------------------------------------------------------------- #
# Search, filter, paging
# --------------------------------------------------------------------------- #

def test_search_matches_name_common_name_taxid_and_category(project):
    _shaped_watchlist()

    def ids(q):
        return {e.entry_id for e in _gather(q=q).entries}

    assert ids("francisella") == {TULARENSIS}
    assert ids("FICTION") == {CUSTOM}           # common name
    assert ids("1392") == {ANTHRACIS}           # taxid
    assert ids("zoonotic_res") == {CUSTOM}      # category (D12)
    assert ids("no such organism") == set()
    empty = _gather(q="no such organism")
    assert empty.total_matches == 0 and empty.pages == 1
    assert empty.empty_sentence == "No watchlist entry matches this search."
    assert empty.query.q == "no such organism"


def test_the_on_and_off_filter(project):
    _shaped_watchlist()
    off = _gather(show="off")
    assert [e.entry_id for e in off.entries] == [E_COLI_E]
    on = _gather(show="on")
    assert E_COLI_E not in _by_id(on) and on.total_matches == 5


def test_a_malformed_query_is_never_an_error(project):
    from nanometa_live.viewmodels.watchlist import normalise_watchlist_query
    service = get_watchlist_service()
    for i in range(40):
        assert service.add_custom({"name": f"Fillerus organismus{i}",
                                   "taxid": 91000 + i}).ok
    assert normalise_watchlist_query(None, None, None) == ("", 1, "all")
    assert normalise_watchlist_query("  coli ", "2", "ON") == ("coli", 2, "on")
    for page in ("abc", "", "-3", "0", "1.5", "2e3", "0x10", None, "１"):
        assert normalise_watchlist_query("", page, "all")[1] == 1, page
    assert normalise_watchlist_query("", "99999999999999999999", "x")[2] == "all"
    assert len(normalise_watchlist_query("x" * 1000, "1", "all")[0]) == 200

    last = _gather(page="99999999999999999999")
    assert (last.page, last.pages) == (2, 2)
    assert len(last.entries) == 44 - 25
    assert _gather(page="abc").page == 1
    assert _gather(show="maybe").query.show == "all"
    # Any type at all: the view states its default.
    assert _gather(q=12, page=object(), show=None).page == 1


def test_an_empty_watchlist_says_so(project):
    service = get_watchlist_service()
    assert service.set_list_enabled("alpha", False).ok
    view = _gather()
    assert view.entries == [] and view.total_matches == 0
    assert view.empty_sentence == "No pathogens in watchlist."


# --------------------------------------------------------------------------- #
# Notes
# --------------------------------------------------------------------------- #

def test_the_notes(project):
    from nanometa_live.core.watchlist.service import StartupNote
    from nanometa_live.viewmodels.watchlist import SHARED_NOTE, VALIDATION_NOTE
    service = get_watchlist_service()
    view = _gather()
    assert view.startup_note is None and view.shared_note is None
    assert view.validation_note == VALIDATION_NOTE
    assert "next Start" in VALIDATION_NOTE
    assert view.offline is False and _gather(offline=True).offline is True

    service.startup_note = StartupNote(source="previous", recovered_from=None,
                                       sentence="The file was recovered.")
    service.shared_with_another_instance = True
    view = _gather()
    assert view.startup_note == "The file was recovered."
    assert view.shared_note == SHARED_NOTE
    # Reading the page never dismisses the note (ruling G).
    assert _gather().startup_note == "The file was recovered."


def test_an_invalid_watchlist_file_is_stated(project):
    (project / "watchlists" / "broken.yaml").write_text(yaml.safe_dump({
        "version": "2.0", "metadata": {"name": "Broken"},
        "pathogens": [{"name": "X", "taxid_ncbi": "not a number",
                       "threat_level": "apocalyptic"}]}))
    _get_watchlist_loader().invalidate_cache()
    view = _gather()
    assert [f.file_name for f in view.invalid_files] == ["broken.yaml"]
    assert view.invalid_files_sentence.startswith("1 watchlist file failed")
    broken = {wl.list_id: wl for wl in view.lists}.get("broken")
    if broken is not None:
        assert broken.invalid_sentence


def test_a_list_carries_its_file_name_not_its_path(project):
    view = _gather()
    alpha = {wl.list_id: wl for wl in view.lists}["alpha"]
    assert alpha.file_name == "alpha.yaml"
    assert str(project) not in repr(view)
    assert alpha.deletable is False          # a project list, not an import
    assert alpha.source_label == "Project"


def test_no_service_is_the_error_state():
    from nanometa_live.viewmodels.watchlist import gather_watchlist
    view = gather_watchlist(None)
    assert view.state == "error"
    assert view.message == ("The watchlist service is not running in this "
                            "process; the watchlist cannot be shown.")
    assert view.entries == [] and view.lists == []


# --------------------------------------------------------------------------- #
# One list, and the YAML download
# --------------------------------------------------------------------------- #

def test_list_entries_of_a_list_on_and_off(project):
    from nanometa_live.viewmodels.watchlist import list_entries
    service = get_watchlist_service()
    assert service.set_entries_enabled([E_COLI_E], False).ok
    alpha = list_entries(service, "alpha")
    assert [e.name for e in alpha] == [p["name"] for p in ALPHA["pathogens"]]
    assert {e.entry_id: e.enabled for e in alpha}[E_COLI_E] is False
    assert all(e.on_watchlist for e in alpha)
    beta = list_entries(service, "beta")
    assert [e.name for e in beta] == [p["name"] for p in BETA["pathogens"]]
    anthracis = {e.entry_id: e for e in beta}[ANTHRACIS]
    assert anthracis.on_watchlist is False and anthracis.enabled is False
    # Entries alpha also holds are on the watchlist through alpha.
    assert {e.entry_id: e.on_watchlist for e in beta}[E_COLI] is True


def test_list_entries_of_an_unknown_list_raises_with_a_sentence(project):
    from nanometa_live.viewmodels.watchlist import (
        UnknownWatchlistList, list_entries)
    with pytest.raises(UnknownWatchlistList) as raised:
        list_entries(get_watchlist_service(), "../../etc/passwd")
    assert raised.value.sentence == "No watchlist named ../../etc/passwd was found."


def test_the_yaml_download_carries_an_edit_of_a_builtin_entry(project):
    """D12: an edited entry of a watchlist file is downloaded as edited."""
    from datetime import datetime
    from nanometa_live.viewmodels.watchlist import download_filename, watchlist_yaml
    service = get_watchlist_service()
    entry = get_watchlist_manager().get_all_entries()[service.key_of(TULARENSIS)]
    assert service.update_entry(TULARENSIS, {"alert_threshold": 77,
                                             "notes": "edited"},
                                entry_values(entry)).ok
    assert service.set_entries_enabled([E_COLI_E], False).ok
    doc = yaml.safe_load(watchlist_yaml(service))
    by_name = {p["name"]: p for p in doc["pathogens"]}
    assert by_name["Francisella tularensis"]["alert_threshold"] == 77
    assert by_name["Francisella tularensis"]["notes"] == "edited"
    assert "Escherichia coli_E" not in by_name          # active entries only
    assert doc["version"] == "2.0"
    assert download_filename(datetime(2026, 12, 3, 9, 5, 7)) == \
        "watchlist-2026-12-03_09-05-07.yaml"


def test_dash_downloads_the_same_yaml(project):
    """Dash's Download as YAML and the route's file are built by one
    function."""
    from nanometa_live.app.tabs.watchlist_tab import register_watchlist_callbacks
    from nanometa_live.viewmodels import watchlist as vw
    app = make_callback_app(register_watchlist_callbacks)
    fn = get_callback_fn(app, "watchlist-download.data")
    with patch.object(vw, "_now", return_value=__import__("datetime").datetime(
            2026, 12, 3, 9, 5, 7)):
        payload = fn(1)
        assert payload["content"] == vw.watchlist_yaml(get_watchlist_service())
    assert payload["filename"] == "watchlist-2026-12-03_09-05-07.yaml"


def test_a_problem_sentence_carries_no_path():
    """``safe_problem``: the loader's problem texts with every path reduced
    to the file name (fix round 1)."""
    import yaml as _yaml
    from nanometa_live.viewmodels.watchlist import safe_problem
    path = "/Users/someone/.nanometa/watchlists/bad.yaml"
    try:
        _yaml.safe_load(open_stream("pathogens:\n  - name: [unclosed\n", path))
    except _yaml.YAMLError as exc:
        raw = f"Invalid YAML syntax: {exc}"
    assert path in raw
    safe = safe_problem(raw, "bad.yaml")
    assert "/" not in safe and "someone" not in safe
    assert safe.startswith("Invalid YAML syntax: ")
    assert re.search(r"\(line \d+, column \d+\)$", safe), safe
    assert safe_problem(
        f"[Errno 13] Permission denied: '{path}'", "bad.yaml") == \
        "The file could not be read (PermissionError)."
    assert safe_problem(
        f"[Errno 2] No such file or directory: '{path}'", "bad.yaml") == \
        "The file could not be read (FileNotFoundError)."
    assert safe_problem(f"File not found: {path}", "bad.yaml") == \
        "File not found: bad.yaml"
    assert safe_problem("Pathogen 1: invalid threat_level 'x'", "bad.yaml") == \
        "Pathogen 1: invalid threat_level 'x'"
    # Any other absolute path is reduced to its last part.
    assert safe_problem(f"cannot use {path} or '/tmp/a b/c.yml'", "c.yml") == \
        "cannot use bad.yaml or 'c.yml'"


def open_stream(text, name):
    import io
    stream = io.StringIO(text)
    stream.name = name
    return stream


# --------------------------------------------------------------------------- #
# Disable All's confirmation (controller ruling K of Task 10)
# --------------------------------------------------------------------------- #

def test_the_disable_all_sentence_counts_the_switched_on_organisms():
    from nanometa_live.viewmodels.watchlist import disable_all_sentence
    assert disable_all_sentence(0) == (
        "No organism on the watchlist is switched on; Disable All changes nothing.")
    assert disable_all_sentence(1) == (
        "Disable All switches off the 1 organism on the watchlist that is "
        "switched on, whatever the search shows. It is no longer screened "
        "until it is switched on again.")
    assert disable_all_sentence(31) == (
        "Disable All switches off all 31 organisms on the watchlist that are "
        "switched on, whatever the search shows. They are no longer screened "
        "until they are switched on again.")


def test_the_view_carries_the_disable_all_sentence_of_its_stats(project):
    from nanometa_live.viewmodels.watchlist import (
        disable_all_sentence, error_watchlist_view)
    view = _gather(q="no such organism")
    assert view.stats.active > 0
    # The count is every switched-on entry, not the rows the search shows.
    assert view.disable_all_sentence == disable_all_sentence(view.stats.active)
    assert error_watchlist_view("x").disable_all_sentence == disable_all_sentence(0)


def test_a_verification_link_is_sent_only_when_its_scheme_is_https(project, no_mappings):
    """Ruling M of Task 11: a verification's links can come from an imported
    file, so only an https link is sent; any other value is null and the
    page draws no link for it."""
    from nanometa_live.viewmodels.watchlist import https_link
    service = get_watchlist_service()
    assert service.apply_verification([{
        "entry_id": TULARENSIS, "validated": True,
        "ncbi_link": "javascript:alert(1)",
        "gtdb_link": "http://gtdb.ecogenomic.org/searches?s=x"}]).ok
    shown = _by_id(_gather())[TULARENSIS].verification
    assert shown is not None
    assert (shown.ncbi_link, shown.gtdb_link) == (None, None)
    assert service.apply_verification([{
        "entry_id": TULARENSIS, "validated": True,
        "ncbi_link": "https://www.ncbi.nlm.nih.gov/taxonomy/263",
        "gtdb_link": "HTTPS://gtdb.ecogenomic.org/searches?s=x"}]).ok
    shown = _by_id(_gather())[TULARENSIS].verification
    assert shown.ncbi_link == "https://www.ncbi.nlm.nih.gov/taxonomy/263"
    assert shown.gtdb_link == "HTTPS://gtdb.ecogenomic.org/searches?s=x"
    for bad in (None, "", " https://x", "https:", "https:///path", "data:text/html,x",
                "ftp://x", "//example.org", 42):
        assert https_link(bad) is None, bad
    assert https_link("https://example.org/a?b=c") == "https://example.org/a?b=c"
