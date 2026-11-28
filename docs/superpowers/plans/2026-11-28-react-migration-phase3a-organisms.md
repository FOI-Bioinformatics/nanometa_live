# React Migration Phase 3a (Data-Page Foundation and Organisms) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a read-only Organisms page at `/v2/organisms` that reaches parity with the read-only parts of the Dash Organisms tab, and establish the pattern every later data page follows: a view model that Dash renders from and the API serialises, per-sample routes computed in the request thread, view state in the URL, and a parity checklist as the exit.

**Architecture:** The decisions of today's 440-line `update_main_results` callback (which rows, which counts, which words, which badge) move into `nanometa_live/viewmodels/organisms.py`. Dash keeps its layout and renders from that view; the API serialises the same object under `GET /api/v1/organisms` and `GET /api/v1/samples/{sample}/organisms`. Nothing is added to a hub tick: page data is computed when asked for, from the loader caches. The React page loads one sample's view, filters and sorts it in the browser with a rule whose single definition is in Python, and refetches on `results.changed`.

**Tech Stack:** Python 3.11/3.12, FastAPI, Pydantic 2, pandas, pytest, Playwright (Python); TypeScript (strict), React 19, Vite, Mantine, TanStack Router and Query, Vitest and Testing Library, openapi-typescript; npm with the committed lock file. No new runtime dependency on either side.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, sections "Goals and working targets", "Target architecture" (structural change 1), "API and event contract" (the Phase 3 row), "Phases and gates" (Phase 3: "Parity checklist per page") and "Invariants" ("Must be shown again in React"). Decision records 0011 and 0012. Gate B decision and its conditions: `docs/audit/react-shell-dashboard-phase2-2026-11-27.md`, section "Gate B decision, 2026-11-28". Inventory this plan was written from: `docs/parity/inventory-2026-11-28-organisms.md` (cited below as INV with a section number). The implementer of a task reads the INV sections its brief names; the inventory is research, not a requirement, and where it and the code differ the code is right.

**Preconditions:**

- Phases 1 and 2 and the latency follow-up are on the local branch `feat/react-migration-phase1` (head `d07567d` when this plan was written). This plan runs on a new local branch `feat/react-migration-phase3a` created from it. Nothing is pushed and no pull request is opened until the project owner says so; never commit to `dev`.
- From Gate B onward no new interface work is done in Dash (spec). In this plan Dash changes in two ways only: the Organisms tab renders from the view model with the same output, and the corrections listed under "Corrections to the current interface" in Global Constraints.
- Python tests run with `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-tmp` (add `-o addopts=""` for a focused run of named files). Frontend commands run with `npm --prefix frontend run <script>`.

## Phase 3 plan series

Phase 3 is five pages and the read-only remainder of the Dashboard. It is planned as a series; each plan is written after the one before it has landed, because each builds on what that one settled. Order and scope (from `docs/parity/inventory-2026-11-28-other-tabs.md`, closing section):

| Plan | Scope | Introduces |
|---|---|---|
| 3a (this plan) | Organisms page; per-sample freshness in `/samples` | view-model-per-page pattern, per-sample routes, view state in the URL, shared-rule case files, parity checklist and its fence, a 3,100-taxa test tree |
| 3b | Reports page; Dashboard remainder (tiles, sample table, throughput, waiting banner, alerts list, pathogen report dialog, help texts) | file serving through the API with the content security policy; a typed pathogen report, which the Organisms "Details" action then opens |
| 3c | Quality Control page | the first charts (plotly.js partial bundle behind a wrapper), the QC data-source fallbacks as a view model |
| 3d | Taxonomy page | Sankey and Sunburst from figure data built in Python |
| 3e | Validation page | lazy per-read and coverage detail routes, downloads, the cumulative and single-batch axis |

Left for Phase 4 from the Organisms tab, because they change state on the server: the Watch button, the Validate button, the on-demand validation dialog and its results. Left for plan 3b: the "Details" action (pathogen report dialog), the help card and the operator guide dialog.

## Global Constraints

Server side:

- The API is read-only, lives under `/api/v1` and changes only by addition. New routes: `GET /organisms`, `GET /samples/{sample}/organisms`, `GET /organisms/export`, `GET /samples/{sample}/organisms/export`. New fields: `SampleView.last_data_at`, `SamplesResponse.server_time`. No new event type: `results.changed` covers this page.
- Nothing in this plan adds work to a hub tick (`StateHub.tick` and what it calls). Page data is computed in the request thread from the loader caches. Reason: the hub spaces its ticks at 20 times their cost, so each millisecond added to a tick adds 20 ms to the time a change takes to reach every screen.
- A sample name from a URL is used only after it has been found in the hub's current sample list (`hub.snapshot().samples`). An unknown name is HTTP 404 and no loader is called with it.
- No endpoint answers HTTP 500 for a state the page can describe. A missing results folder, a sample without output, a sample not yet measured and a loader failure are states of the view (`OrganismsView.state`), each with words decided in Python.
- `viewmodels/` holds plain functions and dataclasses and imports neither pydantic nor fastapi; pydantic models live only in `api/models.py`. The Dash app must still start on the Werkzeug server with fastapi, uvicorn, a2wsgi and pydantic absent (`tests/test_server_composition.py`).
- The verdict stays reached only through `gather_verdict` (`tests/test_verdict_entry_fence.py`). This page decides no verdict; where it states depth it uses the same floor as the verdict (`min_reads_for_validation`, default `DEFAULT_LOW_READ_FLOOR`).
- Per-taxon reads are `cumul_reads`; sequences analysed is `get_classification_stats` (root plus unclassified); species includes `S1` to `S3` wherever a watched organism is matched (`core/taxonomy/ranks.py`). These are existing rules (CLAUDE.md "Sequences-analyzed metric", "Species includes subspecies", "Attribution counts `cumul_reads`") and the view model keeps them by calling the existing helpers, not by re-deriving them.
- Every module-level cache added is wired into both `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches` and named in `tests/test_cache_inventory.py`. This plan adds none by design; a task that finds it needs one says so in its report with a measurement.
- Every existing test passes without edits unless a task names the edit. The coverage floor in `pytest.ini` and the code-size gate (`scripts/check_code_size.py`, functions over 80 lines) are not relaxed; new functions stay under 80 lines. The per-poll cost gate is run with the CI arguments: `python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`.
- No back-compatibility aliases: when a helper moves, its importers and tests are updated in the same commit.
- A quantity that Python formats with decimals is sent twice: as a number (for sorting and bars) and as its text (`abundance` 12.3456 and `abundance_text` "12.3%"). Integers are sent as numbers only.

Corrections to the current interface (each is one definition replacing several, made because the view model needs one answer; each is listed in the parity checklist as a correction):

- A rank code `S1`, `S2` or `S3` is worded "Subspecies" wherever a rank is put into words. Today the card reads "Identified at S1 level" and the table shows the raw code.
- The BLAST badge thresholds (80 and 50 percent) have one definition in Python; the tooltip, the help line and the results card take their numbers from it. No wording changes.

Frontend:

- Source in `frontend/src/organisms/`; the route is loaded lazily, so the initial bundle for `/v2/` stays within its budgets (250 kB JavaScript, 60 kB CSS, gzip; `npm run size`).
- Components contain no decision logic. No file under `frontend/src/` outside `*.test.ts(x)`, `catalogue/` and `test/` may contain a verdict-state or run-state literal (`tests/test_frontend_contract.py`). Colour and icon follow `tone`, `level` and the design rules below.
- The browser computes two things for this page and nothing else: which loaded rows pass the view filters, and how old a timestamp is now. Each has one definition in Python and a generated case file under `tests/fixtures/api/` that the TypeScript implementation must reproduce exactly (Task 5 writes them, Task 7 tests against them).
- Every title, sentence, label and note from the API is rendered verbatim and completely.
- The browser holds no authoritative state. Server data lives in the query cache, keyed by sample; a view of one sample is never shown under another sample's name while a request is pending (no `keepPreviousData` across keys). View state lives in the URL: the root search parameter `sample`, and on this route `ranks`, `min` and `top`.
- Design rules (programme design system, as in Phase 2): red only for ACTION REQUIRED and watched organisms; amber for not measured or caution; green only for an earned ALL CLEAR; everything else neutral. Every state also has an icon and a word. Tabular numerals, numbers right-aligned with thousands separators. Every component has four designed states: loading (a skeleton), empty, stale ("Not current, received HH:MM:SS", tone kept) and error. A validation or read-support level is therefore shown by its word and icon, never by green or red.
- The DOM holds roughly the visible set: cards past the cap of 20 and the not-detected list are rendered only when opened.
- Zero external requests; every `/v2` response keeps the content security policy.
- Working budgets, measured on a generated tree of 4 samples with about 3,100 species per report and a 129-entry watchlist (Task 11 builds it): `GET /samples/{sample}/organisms` at most 128 kB; at most 3,500 DOM elements on the Organisms page with the lists closed; a filter change redraws within 100 ms with no request; a report change reaches the page within 3 s on the small tree.
- Documentation and code comments use modest scientific language.

## Review Focus

Conditions the spec implies and an operator will meet. Each is pinned by the named test.

1. A sample name in the URL is crafted or out of date (`..`, an encoded slash, a barcode from an earlier run, the literal "All Samples"). It must be a 404 with no filesystem read. Pinned in Task 4, `test_unknown_sample_is_404_and_calls_no_loader`.
2. The selected barcode has no report yet, or its report is being rewritten. The page must say the sample is not measured; it must not show "0 organisms" or an empty watched list that reads as a negative result. Pinned in Task 3, `test_unmeasured_sample_is_a_state_not_an_empty_result`, and Task 8, "says the sample is not measured and lists nothing".
3. The run is shallow (6 reads) and the watchlist has 35 entries, none detected. The depth caveat must sit above the collapsed "Not Detected" list, visible without opening it. Pinned in Task 3, `test_caveat_below_the_floor`, and Task 8, "shows the depth caveat above the closed not-detected list".
4. The operator switches barcode while the previous barcode's request is still pending, or the server is unreachable. The page must never show barcode A's organisms under barcode B's name. Pinned in Task 7, "a new sample starts from loading, not from the previous sample's rows", and Task 9, "marks the view not current when a refetch fails and keeps the sample's own rows".
5. The database is a flextaxd build: a watched organism sits at a grafted database taxid (`Bacillus_A anthracis`, 4005020) that differs from its NCBI taxid (1392). The watched row and its validation badge must both resolve. Pinned in Task 3, `test_watched_row_and_badge_resolve_by_db_taxid`.
6. The URL carries filter values no control could produce (`top=100000`, `ranks=XYZ`, `min=-1`, `min=abc`). The page must apply the one normalisation rule Python states (`normalise_organism_filters`: an out-of-range value goes to the nearest limit, an unreadable one to the default, unknown ranks are dropped and an empty selection becomes the default ranks) and make no request with the raw values. Pinned in Task 7, "normalises URL values by the shared rule". (Amended 2026-11-28 during Task 3: the first wording said "falls back to the defaults", while Task 6 clamps; one rule now serves the page, the export and Dash.)

## File Structure

```
docs/parity/
  README.md                       how a checklist is written and what the fence checks
  organisms.md                    the checklist for this page
  inventory-2026-11-28-*.md       research (already present)
nanometa_live/
  core/taxonomy/ranks.py          + rank_plain_label
  core/utils/validation_levels.py VALIDATED_RATE, PARTIAL_RATE, validation_level (one definition)
  viewmodels/organisms.py         OrganismsView and its parts, select_organism_rows,
                                  build_organisms_view, gather_organisms
  app/tabs/main_tab.py            update_main_results renders from the view
  app/tabs/organisms_render.py    Dash renderers for the view (moved out of the callback)
  app/components/organism_components.py   badges render from viewmodels data
  api/models.py                   + OrganismsResponse and its parts; SampleView.last_data_at
  api/organisms.py                the four organisms routes (add_organism_routes)
  api/app.py                      includes them; /samples merges freshness
scripts/dump_api_fixtures.py      + organisms fixtures, rules.*.json
tests/fixtures/api/organisms.*.json, rules.organism_filter.json, rules.age_label.json
tests/test_parity_checklists.py, test_viewmodels_organisms.py, test_api_organisms.py,
      test_organisms_dual_rendering.py
tests/e2e/test_v2_organisms.py
frontend/src/
  api/keys.ts queries.ts client.ts events.ts     + organisms
  organisms/filter.ts age.ts search.ts           browser-side rules and URL state
  organisms/OrganismsPage.tsx OrganismSummary.tsx WatchedBanner.tsx WatchedSection.tsx
            OrganismCard.tsx NotDetectedList.tsx TopOrganisms.tsx OrganismFilters.tsx
            OrganismTable.tsx ExportMenu.tsx FreshnessRow.tsx   (+ a test file each)
  shell/Navigation.tsx            Organisms becomes a link
  router.tsx                      + /organisms (lazy)
  catalogue/entries.tsx           + entries for every component above
```

---

### Task 1: Parity checklist format and its fence

**Files:**
- Create: `docs/parity/README.md`, `docs/parity/organisms.md`, `tests/test_parity_checklists.py`

**Interfaces:**
- Produces: the checklist table format every later page uses, and `tests/test_parity_checklists.py`, which every later task of this plan must keep passing as it fills rows in.

A checklist is one Markdown table per page with these columns: `ID` (`ORG-01`...), `What the operator sees or relies on`, `Dash source` (file and function), `Status`, `Evidence`. `Status` is one of exactly: `ported`, `ported with correction`, `added in React`, `left out: plan 3b`, `left out: Phase 4`, `not ported: <reason>`, `open`. `Evidence` names a test as `path::test_name` (Python) or `path > "test title"` (frontend) for the first three statuses, and is a sentence for the others.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_parity_checklists.py
def test_every_checklist_row_has_a_known_status(): ...
    # each data row of each docs/parity/*.md table (not README, not inventory-*)
    # has a Status from the closed list above
def test_ported_rows_name_tests_that_exist(): ...
    # for status in {ported, ported with correction, added in React}:
    # the Evidence cell names a file that exists and a test name found in it
def test_no_row_is_open_on_a_finished_page(): ...
    # a checklist whose front matter says `state: complete` has no `open` row
def test_ids_are_unique_and_sequential_per_page(): ...
```

- [ ] **Step 2: Run it; expected FAIL** (no checklist exists): `pytest tests/test_parity_checklists.py -o addopts=""`.
- [ ] **Step 3: Write `docs/parity/README.md`** (the format above, in under 40 lines) **and `docs/parity/organisms.md`** with front matter `state: in progress` and one row per item of INV section 1 (the 13 screen elements and the card's parts) and INV section 6 (the 25 rules). Rows this plan leaves out are filled in now with their status (`left out: Phase 4` for the Watch button, the Validate button, the on-demand dialog and results, INV 6 items 17 and 24; `left out: plan 3b` for the Details action, the help card and the operator guide); INV 6 items 13 to 16 and 22, which exist only because of Dash's worker processes and component ids, are `not ported: dissolves with Dash (spec, Invariants)`. Every other row is `open`.
- [ ] **Step 4: Run the tests; expected PASS** (the page is `in progress`, so `open` rows are allowed).
- [ ] **Step 5: Commit** `docs(parity): checklist format, fence, and the Organisms checklist`.

---

### Task 2: One wording for ranks and one definition of the validation levels

**Files:**
- Modify: `nanometa_live/core/taxonomy/ranks.py`, `nanometa_live/app/components/organism_components.py`, `nanometa_live/app/layouts/main_layout.py` (the grid's rank map, the tooltip and help line numbers), `nanometa_live/app/tabs/main_tab_helpers.py` (`render_validation_results_card`), `nanometa_live/core/utils/validation_loaders.py`
- Create: `nanometa_live/core/utils/validation_levels.py`
- Test: `tests/test_rank_wording.py`, `tests/test_validation_levels.py`

**Interfaces:**
- Produces: `rank_plain_label(rank: Any) -> str` in `core/taxonomy/ranks.py` ("Species" for `S`, "Subspecies" for `S1` to `S3`, "Genus", "Family", "Order", "Class", "Phylum", "Kingdom", "Domain", "Unclassified" for `U`; the stripped code itself for anything else; "" for empty). `VALIDATED_RATE = 80.0`, `PARTIAL_RATE = 50.0`, `validation_level(rate: Optional[float], has_data: bool) -> str` returning `"validated" | "partial" | "failed" | "no_data"` in `core/utils/validation_levels.py`.

- [ ] **Step 1: Write the failing tests.** `tests/test_rank_wording.py`: `rank_plain_label` for each code above, for `" S1 "`, `None` and `"R2"`; `_rank_to_plain_language` in `organism_components.py` returns the same for every code (one definition); the grid's rank map in `main_layout.py` is generated from `rank_plain_label` (assert the JavaScript map text contains `"S1": "Subspecies"`). `tests/test_validation_levels.py`: 80.0 is validated, 79.99 partial, 50.0 partial, 49.99 failed, no data is `no_data`; the tooltip in `main_layout.py`, the help line, `render_validation_results_card` and the on-disk status in `validation_loaders.py` each give the same level for 80, 79.99, 50 and 49.99 (parametrised); a grep assertion that the literals `80` and `50` as validation thresholds appear in no file under `nanometa_live/app/` (pattern: `>= 80`, `>= 50`, `80%+`, `50-80%` outside strings built from the constants).
- [ ] **Step 2: Run them; expected FAIL** (functions missing; four copies of the thresholds).
- [ ] **Step 3: Implement.** `_rank_to_plain_language` delegates to `rank_plain_label`. The four threshold sites call `validation_level` or format their sentence from the two constants, keeping today's sentences character for character apart from the numbers' source.
- [ ] **Step 4: Run the new tests and** `pytest tests/test_main_tab.py tests/test_main_tab_helpers.py tests/test_main_tab_callbacks.py tests/test_validation_loaders.py tests/test_component_budgets.py tests/test_layouts_structure.py -o addopts=""`; expected PASS with no edit to those files. If one of them pinned "S1" as rendered text, change that assertion to "Subspecies" and name the test in the report.
- [ ] **Step 5: Fill in the checklist rows** for rank wording and the badge thresholds (`ported with correction`), run `tests/test_parity_checklists.py`, then the full suite and `scripts/check_code_size.py`.
- [ ] **Step 6: Commit** `refactor(organisms): one wording for ranks, one definition of the validation levels`.

---

### Task 3: The Organisms view model

**Files:**
- Create: `nanometa_live/viewmodels/organisms.py`
- Test: `tests/test_viewmodels_organisms.py`

**Interfaces:**
- Consumes: `load_kraken_data(main_dir, sample)`, `unreadable_reports_of(frame)` (`core/utils/classification_loaders.py`); `get_classification_stats(frame)` (`app/utils/callback_helpers.py`); `count_organisms_found(frame)`, `rank_plain_label` (`core/taxonomy/ranks.py`); `filter_detected_species(frame, watchlist, entries_snapshot)`, `get_all_watchlist_with_detection(frame, watchlist, entries_snapshot)`, `not_detected_caveat(...)`, `resolve_min_abundance` (`app/tabs/main_tab_helpers.py`); `load_blast_validation_data(main_dir, watchlist, sample)` (`core/utils/validation_loaders.py`); `read_support_level`, `read_support_label`, `READ_SUPPORT_TOOLTIP` (`core/utils/read_support.py`); `threat_level_info` (`core/config/threat_levels.py`); `is_negative_control(sample, config)` (`core/utils/attribution.py`); `unreadable_reports_clause(count)` (`app/tabs/verdict_states.py`); `validation_level` (Task 2); `resolve_outdir_for_fingerprint(config)`.
- Produces (all frozen dataclasses, JSON-safe field types only):

```python
ORGANISM_RANKS_OFFERED = ("S", "S1", "G", "F")
DEFAULT_RANKS = ("S", "G")
DEFAULT_MIN_ABUNDANCE = 0.1
DEFAULT_TOP = 10
TOP_MIN, TOP_MAX = 5, 100
MAX_VISIBLE_CARDS = 20           # moved here from main_tab.py

@dataclass(frozen=True)
class OrganismRow:
    taxid: int; name: str; rank: str
    reads: int                   # cumul_reads
    abundance: float; abundance_text: str     # Kraken2 %, "12.3%"
    read_support: str            # high | moderate | low | none
    watched: bool

@dataclass(frozen=True)
class ValidationBadge:
    method: str                  # "BLAST" | "minimap2"
    level: str                   # validated | partial | failed | no_data
    label: str; detail: str      # today's badge text and detail text

@dataclass(frozen=True)
class WatchedRow:
    taxid: int; ncbi_taxid: int; name: str
    detected: bool; status_label: str         # "DETECTED" | "NOT DETECTED"
    reads: int; abundance: float; abundance_text: str
    read_support: str
    rank_label: str              # what the card puts after "Identified at"
    threat_level: str; threat_label: str; threat_meaning: str
    annotation: str
    validation: Tuple[ValidationBadge, ...]   # empty when validation is off or absent

@dataclass(frozen=True)
class WatchedBanner:
    headline: str                # "3 watched species with reads: "
    names: Tuple[str, ...]       # the first five
    more: Optional[str]          # "(+2 more)"
    footnote: str

@dataclass(frozen=True)
class OrganismsView:
    sample: str                  # "All Samples" or the sample name
    state: str                   # ok | no_results | no_output | not_measured | error
    title: str; message: str     # for every state but ok
    total_reads: Optional[int]; classification_rate: Optional[float]
    classification_rate_text: str
    organisms_found: int
    rows: Tuple[OrganismRow, ...]
    watched: Tuple[WatchedRow, ...]           # detected first, as today
    watched_detected: int; watched_total: int
    watched_banner: Optional[WatchedBanner]
    not_detected_caveat: Optional[str]
    notes: Tuple[str, ...]       # unreadable-report clause, negative-control sentence
    rank_labels: Mapping[str, str]            # code -> word, for the offered ranks and S2, S3
    read_support_labels: Mapping[str, str]; read_support_tooltip: str
    validation_enabled: bool

def select_organism_rows(rows: Sequence[OrganismRow], ranks: Sequence[str],
                         min_abundance: float, top: int) -> List[OrganismRow]: ...
def build_organisms_view(frame, *, sample: str, config: Mapping[str, Any],
                         watchlist: Sequence[Mapping[str, Any]],
                         entries_snapshot=None, validation=None,
                         has_output: bool = True,
                         aggregate_total_reads: Optional[int] = None) -> OrganismsView: ...
def gather_organisms(*, config: Mapping[str, Any], sample: Optional[str],
                     watchlist: Sequence[Mapping[str, Any]] = (),
                     entries_snapshot=None, has_output: bool = True,
                     aggregate_total_reads: Optional[int] = None) -> OrganismsView: ...
```

Decisions this task fixes (INV section 3 is the source for today's behaviour):

- `rows` holds, for each offered rank, the 100 rows with the most `cumul_reads` among rows with `taxid > 1`, in one list ordered by `cumul_reads` descending with report order as the tie-break (a stable sort). `select_organism_rows` then applies today's chain: rank in `ranks`, `abundance >= min_abundance`, the same order, the first `top`. With `top <= 100` this must equal today's chain over the whole frame; Step 1's oracle test proves it. If the oracle fails because `%` is not monotone in `cumul_reads` in some frame, add the 100 rows with the highest `%` per rank to `rows` and say so in the report.
- Top-organism cards are the selected rows that are not watched (so fewer than `top` cards can show, as today); the table and the count badge use all selected rows. The view carries `watched` on each row; it does not pre-compute the cards.
- `rank_label` on a watched row is "Species", as today's cards hard-code it (INV open question 2). The checklist row says so.
- `state`: `no_results` when there is no results folder (title "No Organism Data", message "Select a sample or start an analysis to view organism results", today's words); `no_output` when `has_output` is false (same title; message "This sample has produced no output."); `not_measured` when the frame is empty for a sample that has output (same title; message "No report could be read for this sample yet."); `error` when the loader raises (title "Organism data could not be read", message the exception's text); `ok` otherwise. In every state but `ok`, `rows` and `watched` are empty and `watched_total` still counts the active watchlist entries.
- `notes`: `unreadable_reports_clause(n)` when `unreadable_reports_of(frame)` lists reports; "This sample is declared a negative control." when `is_negative_control(sample, config)`.
- `total_reads` in the aggregate view is `aggregate_total_reads` when given (Dash passes its status cache value, as today) and the frame's own figure otherwise.
- `watchlist` is Dash's legacy `main-watchlist-store` list and is empty for the API. The entries used for detection and for the validation lookup (with `db_taxid`) come from the loaded watchlist manager, or from `entries_snapshot` in a Dash worker process, exactly as `main_tab.py:379-384` and `460-465` do today.
- `validation` badges per watched row follow today's rules (INV 3.4): none when `config["blast_validation"]` is false or the watchlist is empty; one BLAST badge, or BLAST and minimap2 when minimap2 figures exist; texts as today.

- [ ] **Step 1: Write the failing tests** in `tests/test_viewmodels_organisms.py`, using `core/testing/mock_data_generator.generate_test_dataset` and hand-written report frames:
  - `test_select_rows_equals_the_frame_chain` (the oracle): a copy of today's chain from `main_tab.py:425-436` kept in the test; over generated frames of 50, 500 and 3,100 species with genera and families, per-sample and "All Samples", for every subset of the offered ranks, `min_abundance` in (0, 0.01, 0.1, 1, 5) and `top` in (5, 10, 100): the taxid lists are equal.
  - `test_rows_are_capped_per_rank`: 3,100 species, 400 genera and 150 families give 100 `S`, 100 `G` and 100 `F` rows.
  - `test_reads_are_cumulative_and_total_is_root_plus_unclassified`, `test_organisms_found_uses_the_one_rule`.
  - `test_unmeasured_sample_is_a_state_not_an_empty_result` (Review Focus 2): an empty frame with `has_output=True` gives `state == "not_measured"`, no rows, no watched rows, `watched_total` as loaded; `has_output=False` gives `no_output`; no results folder gives `no_results`; a raising loader gives `error` with the message.
  - `test_caveat_below_the_floor` (Review Focus 3): 6 reads, floor 10, undetected entries: the caveat is today's sentence; at 10 reads it is `None`; with `total_reads` unknown it is `None`.
  - `test_watched_rows_one_per_entry_detected_first`, `test_badge_count_equals_detected_rows`, `test_watched_banner_wording` (1, 5 and 7 detected: singular headline, five names, "(+2 more)", today's footnote).
  - `test_watched_row_and_badge_resolve_by_db_taxid` (Review Focus 5): an entry with `taxid` 1392 and `db_taxid` 4005020, a report row at 4005020 and a BLAST file named by 4005020: the row is detected and carries a BLAST badge.
  - `test_snapshot_and_singleton_give_the_same_view`: the same entries through `entries_snapshot` and through the loaded manager.
  - `test_notes_carry_unreadable_reports_and_negative_control`.
  - `test_view_is_json_safe_and_picklable` (`dataclasses.asdict` round-trips through `json` and `pickle`).
- [ ] **Step 2: Run them; expected FAIL** (module missing).
- [ ] **Step 3: Implement** `viewmodels/organisms.py`. `build_organisms_view` is pure given its arguments; `gather_organisms` resolves the folder, loads the frame and the validation data and calls it. No function over 80 lines.
- [ ] **Step 4: Run the tests; expected PASS.** Then `pytest tests/test_verdict_entry_fence.py tests/test_server_composition.py tests/test_cache_inventory.py -o addopts=""`.
- [ ] **Step 5: Commit** `feat(viewmodels): the Organisms view`.

---

### Task 4: Organisms routes

**Files:**
- Create: `nanometa_live/api/organisms.py`, `tests/test_api_organisms.py`
- Modify: `nanometa_live/api/models.py`, `nanometa_live/api/app.py`, `docs/api/openapi-v1.json` (generated), `frontend/src/api/schema.d.ts` (generated)

**Interfaces:**
- Consumes: `gather_organisms` (Task 3); `hub.snapshot()` (`epoch`, `results_dir`, `status`, `samples`); `session.effective_config(status)`; the watchlist as the server process holds it: `get_watchlist_manager()` loaded for the session's configuration the way `gather_alert_panel` ensures it (`dashboard_helpers.py`, the `manager.load_config(config)` pattern).
- Produces: `add_organism_routes(router: APIRouter, hub: StateHub, session: ActiveSession) -> None`; response model `OrganismsResponse(epoch: int, results_dir: str, filters: OrganismFiltersView, view: OrganismsViewModel)` with `OrganismFiltersView(ranks_offered: list[RankOption(code, label)], default_ranks: list[str], default_min_abundance: float, default_top: int, top_min: int, top_max: int, card_cap: int)`; routes `GET /organisms` (All Samples) and `GET /samples/{sample}/organisms`.

- [ ] **Step 1: Write the failing tests** (build the client the way `tests/test_api_alerts.py` does):
  - `test_all_samples_and_one_sample_answer_with_their_own_views`.
  - `test_unknown_sample_is_404_and_calls_no_loader` (Review Focus 1): for `"nope"`, `".."`, `"%2e%2e"`, `"a%2Fb"`, `"All Samples"` and a name from a results folder that is no longer the hub's: status 404 and `load_kraken_data` (patched to count) was not called.
  - `test_states_are_data_not_errors`: no results folder, a sample without output, a raising loader: each is HTTP 200 with its `state`, `title` and `message`.
  - `test_response_carries_epoch_and_results_dir_of_the_snapshot`.
  - `test_filters_block_states_the_python_defaults_and_limits`.
  - `test_one_load_per_request_and_no_parse_when_warm`: with a warm loader cache, one request makes one `load_kraken_data` call for the sample and no `_parse_kraken2_report_uncached` call.
  - `test_the_hub_tick_is_not_touched`: a hub tick with this route registered calls nothing from `viewmodels.organisms` (patch `gather_organisms` to raise; `hub.tick()` still succeeds).
  - `test_payload_budget_at_3100_taxa_and_129_watched`: at most 128,000 bytes.
- [ ] **Step 2: Run them; expected FAIL.**
- [ ] **Step 3: Implement.** The sample route resolves the name against `snapshot().samples` before anything else; `has_output` comes from that entry. The 404's `detail` is the sentence the page shows: `No sample named "{sample}" in the current results.` Both routes are plain `def` (thread pool). Regenerate the schema with `python scripts/dump_openapi.py` and the types with `npm --prefix frontend run gen:api`.
- [ ] **Step 4: Run** the new tests, `tests/test_api_openapi_snapshot.py`, `npm --prefix frontend run check:api`; expected PASS.
- [ ] **Step 5: Report the request cost** (median of 20 warm requests, 3,100 taxa, 129 watched, with machine and load average) in the task report. Above 100 ms: stop and report before adding any cache.
- [ ] **Step 6: Commit** `feat(api): organisms for all samples and for one sample`.

---

### Task 5: Fixtures and the two shared-rule case files

**Files:**
- Modify: `scripts/dump_api_fixtures.py`, `tests/test_api_fixtures.py`
- Create (generated): `tests/fixtures/api/organisms.*.json`, `tests/fixtures/api/rules.organism_filter.json`, `tests/fixtures/api/rules.age_label.json`

**Interfaces:**
- Consumes: the response models of Task 4; `select_organism_rows`; `_format_age_label` and `_band_for_age` (`app/components/freshness_pill.py`).
- Produces: fixtures `organisms.all_samples`, `organisms.one_sample`, `organisms.watched_detected_and_not` (3 detected with validation badges in every level, 6 not detected), `organisms.shallow_with_caveat`, `organisms.subspecies` (rows at `S1`), `organisms.many` (400 rows, 129 watched, 25 detected), `organisms.no_results`, `organisms.no_output`, `organisms.not_measured`, `organisms.error`, `organisms.negative_control_and_unreadable`. `rules.organism_filter.json`: `{"rows": [...], "cases": [{"ranks": [...], "min_abundance": x, "top": n, "taxids": [...]}], "normalise": [{"ranks": raw, "min": raw, "top": raw, "result": {"ranks": [...], "min_abundance": x, "top": n}}]}` with at least 40 selection cases including ties, `min_abundance` 0, and `top` at both limits, and at least 30 normalisation cases whose raw values are the texts a URL carries (from `normalise_organism_filters`, added in Task 3's fix round). `rules.age_label.json`: `{"cases": [{"age_s": x | null, "label": "12s", "band": "fresh"}]}` for ages on both sides of every boundary (60, 300, 3600), 0, a negative age and null, where `band` is a tone-free word (`fresh`, `ageing`, `old`, `unknown`) mapped in the script from today's colour bands.

- [ ] **Step 1: Write the failing tests**: `test_every_organisms_state_has_a_fixture` (the five states), `test_rule_case_files_are_what_python_computes_now` (the `--check` mode covers the new files), `test_filter_cases_cover_ties_and_limits`.
- [ ] **Step 2: Run; expected FAIL.**
- [ ] **Step 3: Extend the script** in its existing style (constructed inputs, real view models and response models, deterministic output, group names added to `GROUPS`).
- [ ] **Step 4: Run** `python scripts/dump_api_fixtures.py`, then the tests and `--check`; expected PASS.
- [ ] **Step 5: Commit** `test(fixtures): organisms responses and the two shared-rule case files`.

---

### Task 6: Per-sample freshness in `/samples`, and the export routes

**Files:**
- Modify: `nanometa_live/api/models.py`, `nanometa_live/api/app.py`, `nanometa_live/api/organisms.py`, `scripts/dump_api_fixtures.py`
- Test: `tests/test_api_samples_freshness.py`, `tests/test_api_organisms_export.py`

**Interfaces:**
- Consumes: `freshness_map_for_fingerprint` (`app/utils/freshness.py`; read its signature and memo before use); `build_organism_export(table_data, export_format, filename, total_reads, sample)` (`app/tabs/main_tab_helpers.py`); `normalise_organism_filters` and `select_organism_rows`.
- Produces: `SampleView.last_data_at: Optional[float]` (seconds since the epoch of the sample's newest output file); `SamplesResponse.server_time: float`; routes `GET /organisms/export` and `GET /samples/{sample}/organisms/export` with query parameters `format` (`txt`, `csv`, `xlsx`), `ranks` (repeatable), `min_abundance`, `top`, `filename` (optional).

- [ ] **Step 1: Write the failing tests.**
  - Freshness: `test_samples_carry_last_data_at_and_server_time`; `test_freshness_is_merged_in_the_request_not_in_the_tick` (a hub tick calls nothing from `app/utils/freshness`; two requests in one epoch compute the map once); `test_a_sample_without_files_has_null`.
  - Export: `test_export_equals_what_dash_downloads` (for each format, the bytes equal `build_organism_export` given the rows `select_organism_rows` returns for the same parameters); `test_export_applies_the_same_limits_as_the_page` (the query values go through `normalise_organism_filters`: `top=100000` gives `TOP_MAX`, unknown ranks are dropped; a bad `format` is 422); `test_filename_is_sanitised` (path separators, quotes, control characters and newlines never reach `Content-Disposition`; an empty name gives today's default); `test_export_of_an_unknown_sample_is_404`; `test_export_of_a_state_without_rows_is_409_with_the_view_message`.
- [ ] **Step 2: Run; expected FAIL.**
- [ ] **Step 3: Implement.** `/samples` merges the freshness map into the hub's list in the route, memoised on the snapshot's epoch by the existing memo; the hub's `_observe_samples` is not changed. The export routes return a `Response` with the media type and a `Content-Disposition: attachment` header.
- [ ] **Step 4: Run** the tests, regenerate schema, types and fixtures (`samples.*` gain the two fields), run `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py`; expected PASS. Run the per-poll cost gate.
- [ ] **Step 5: Commit** `feat(api): per-sample freshness in /samples; organisms export`.

---

### Task 7: Frontend plumbing: queries, URL state, the two browser-side rules, the route

**Files:**
- Modify: `frontend/src/api/keys.ts`, `queries.ts`, `client.ts`, `events.ts`, `frontend/src/router.tsx`, `frontend/src/shell/Navigation.tsx`, `tests/test_frontend_contract.py`
- Create: `frontend/src/organisms/filter.ts`, `age.ts`, `search.ts`, `OrganismsPage.tsx` (a frame only in this task), and a test file for each

**Interfaces:**
- Consumes: the generated types; `rules.organism_filter.json`, `rules.age_label.json` (through `frontend/src/test/fixtures.ts`).
- Produces: `keys.organisms(sample: string | undefined)`; `useOrganisms(sample)`; `selectRows(rows, {ranks, min, top}): Row[]`; `ageLabel(ageSeconds: number | null): string`, `ageBand(ageSeconds): 'fresh' | 'ageing' | 'old' | 'unknown'`; `readOrganismSearch(search, filters): {ranks, min, top}` and `writeOrganismSearch(...)`; the route `/organisms` loaded with `lazyRouteComponent`; "Organisms" in the navigation as a link that keeps the search.

- [ ] **Step 1: Write the failing tests.**
  - `filter.test.ts`: "reproduces every case of rules.organism_filter.json" (taxid lists equal, in order).
  - `age.test.ts`: "reproduces every case of rules.age_label.json".
  - `search.test.ts`: "normalises URL values by the shared rule" (Review Focus 6: every `normalise` case of `rules.organism_filter.json`, among them `top=100000`, `top=4`, `ranks=XYZ`, `min=-1`, `min=abc`, repeated keys); "omits a parameter that equals its default"; "keeps the sample parameter untouched".
  - `queries.test.ts` (extend): "a new sample starts from loading, not from the previous sample's rows" (Review Focus 4); "results.changed marks every organisms query stale"; "an unknown sample (404) is not retried".
  - `Navigation.test.tsx` (extend): "Organisms is a link and keeps the selected sample".
  - `tests/test_frontend_contract.py`: `test_shared_rules_have_a_case_test` (each `rules.*.json` is imported by a test file under `frontend/src/`).
- [ ] **Step 2: Run** `npm --prefix frontend test`; expected FAIL.
- [ ] **Step 3: Implement.** `INVALIDATES['results.changed']` and `['samples.changed']` gain the organisms prefix key. The route validates its own search parameters and passes raw texts to `readOrganismSearch` once the response's `filters` block is known; no request depends on them.
- [ ] **Step 4: Run** `typecheck`, `lint`, `test`, `build`, `size`; expected PASS, initial JavaScript within budget and the organisms chunk separate (state both sizes in the report).
- [ ] **Step 5: Commit** `feat(frontend): organisms route, queries, URL state and the two browser-side rules`.

---

### Task 8: Summary, banner, cards and the watched section

**Files:**
- Create: `frontend/src/organisms/OrganismSummary.tsx`, `WatchedBanner.tsx`, `OrganismCard.tsx`, `WatchedSection.tsx`, `NotDetectedList.tsx`, with a test file each

**Interfaces:**
- Consumes: `useOrganisms`, the fixtures of Task 5, `QueryFrame`/`StateFrame`, `Count`, the read-support and validation display already used by `dashboard/AlertCard.tsx` (reuse it; move it to `components/` if both pages need it, in this commit).
- Produces: the components named above. `OrganismCard` takes either a watched row or an organism row and renders: name, status label and threat label with its meaning as `title` (watched only), annotation, the abundance bar and `abundance_text` "of all DNA sequences", reads with the Count component and "DNA sequences identified", the read-support word with `read_support_tooltip` as `title`, "Identified at {rank word} level", and the validation badges (method, label, detail).

- [ ] **Step 1: Write the failing tests** (from fixtures):
  - `OrganismSummary.test.tsx`: "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row"; "renders each state's title and message verbatim" (the four non-ok states); "shows every note".
  - `WatchedBanner.test.tsx`: "renders headline, names, the more-phrase and the footnote verbatim"; "renders nothing without a banner".
  - `OrganismCard.test.tsx`: "a detected watched row shows its status, threat label with its meaning, reads and support word"; "an undetected watched row says Not detected and shows no bar value"; "validation badges show method, label and detail for each level" (the four levels, by word and icon; assert no element carries the `ok` or `danger` tone class); "a subspecies row reads Subspecies".
  - `WatchedSection.test.tsx`: "shows the count as detected/total from the API"; "shows 20 detected cards and a Show N more control that mounts the rest"; "shows the depth caveat above the closed not-detected list" (Review Focus 3: the caveat is in the document while the list's cards are not); "mounts not-detected cards only when opened and removes them when closed"; "says the sample is not measured and lists nothing" (Review Focus 2: the `not_measured` fixture renders the message and neither a count of zero nor an empty-watchlist sentence); "keeps its tone and says Not current when the query is stale".
- [ ] **Step 2: Run; expected FAIL.**
- [ ] **Step 3: Implement.** Cards past `filters.card_cap` and the not-detected cards are not in the DOM until opened. Watched organisms may use the watched (red) token; read support and validation levels use neutral and caution tones with their words.
- [ ] **Step 4: Run** `typecheck`, `lint`, `test`; expected PASS.
- [ ] **Step 5: Fill in the checklist rows** these tests cover; run `tests/test_parity_checklists.py`.
- [ ] **Step 6: Commit** `feat(frontend): organisms summary, banner, cards and watched section`.

---

### Task 9: Top organisms, filters, table, export, freshness row, and the page

**Files:**
- Create: `frontend/src/organisms/TopOrganisms.tsx`, `OrganismFilters.tsx`, `OrganismTable.tsx`, `ExportMenu.tsx`, `FreshnessRow.tsx`, with a test file each
- Modify: `frontend/src/organisms/OrganismsPage.tsx`

**Interfaces:**
- Consumes: `selectRows`, `readOrganismSearch`/`writeOrganismSearch`, `ageLabel`/`ageBand`, `useSamples` (now with `last_data_at` and `server_time`), the export routes.
- Produces: the assembled page, in today's order (INV section 1): notes, watched banner, freshness row, summary, "Organism Results" heading with the count of selected rows and the export menu, watched section, "Top Organisms Found" with its count, filters, the table.

- [ ] **Step 1: Write the failing tests.**
  - `OrganismFilters.test.tsx`: "offers the ranks the API offers, with its labels"; "a change writes the URL and redraws without a request" (assert the fetch mock was not called); "Reset returns to the API's defaults and clears the parameters".
  - `TopOrganisms.test.tsx`: "cards are the selected rows that are not watched"; "the count is the number of selected rows"; "shows the No Matches sentence when the filters select nothing"; "Show N more mounts the cards past the cap".
  - `OrganismTable.test.tsx`: "lists the selected rows with name, rank word, reads and abundance text"; "sorts by reads and by abundance as numbers"; "pages by 25".
  - `ExportMenu.test.tsx`: "each format links to the export route with the current sample and filters"; "is disabled, with the view's message as its title, in a state without rows".
  - `FreshnessRow.test.tsx`: "shows nothing for fewer than two samples"; "labels each sample's age from last_data_at and server_time with the shared rule"; "an unknown age reads -- and carries the unknown band"; "ages advance with the clock without a request" (fake timers).
  - `OrganismsPage.test.tsx`: "renders the sections in order for the all-samples fixture"; "an unknown sample shows the server's sentence and a link to All Samples"; "marks the view not current when a refetch fails and keeps the sample's own rows" (Review Focus 4); "shows the loading skeleton for a sample not yet loaded".
- [ ] **Step 2: Run; expected FAIL.**
- [ ] **Step 3: Implement.** Filters apply at once (today's tab needs "Apply Filters"; the checklist row records the difference and its reason, the 100 ms target). The table is a plain sortable table of at most 100 rows; no grid library is added in this plan (ruling: AG Grid arrives with the first page whose table can exceed a few hundred rows; cost if wrong: one table rewritten).
- [ ] **Step 4: Run** `typecheck`, `lint`, `test`, `build`, `size`; expected PASS.
- [ ] **Step 5: Fill in the checklist rows**; run `tests/test_parity_checklists.py`.
- [ ] **Step 6: Commit** `feat(frontend): the Organisms page`.

---

### Task 10: Dash renders the Organisms tab from the view model

**Files:**
- Create: `nanometa_live/app/tabs/organisms_render.py`, `tests/test_organisms_dual_rendering.py`
- Modify: `nanometa_live/app/tabs/main_tab.py`, `nanometa_live/app/components/organism_components.py`

**Interfaces:**
- Consumes: `gather_organisms`, `select_organism_rows`, the view dataclasses (Task 3).
- Produces: `render_organisms(view: OrganismsView, *, ranks, min_abundance, top, blast_validation_enabled: bool, min_reads_for_validation: int) -> tuple` returning the ten outputs of `update_main_results` in their order; `update_main_results` becomes: resolve inputs, `gather_organisms(..., entries_snapshot=..., aggregate_total_reads=...)`, `render_organisms(...)`.

This task comes after the React page on purpose: by then the view model has been exercised by a second renderer, and the dual-rendering test has something to compare with. The Validate and Watch buttons stay in Dash exactly as they are (they need `show_validate`, which the renderer computes from the row and the two arguments above, as today).

- [ ] **Step 1: Write the failing tests** in `tests/test_organisms_dual_rendering.py`, modelled on `tests/test_alert_panel_dual_rendering.py`: on a generated tree with detected and undetected watched entries, validation in three levels, a subspecies row and more than 20 cards, for the aggregate and for one sample:
  - `test_dash_and_api_show_the_same_cards`: the texts of the Dash cards (name, status, reads, abundance text, support word, rank line, badge label and detail), in order, equal those built from the API response for the same filters.
  - `test_dash_and_api_agree_on_counts_banner_and_caveat`.
  - `test_dash_and_api_agree_on_every_non_ok_state` (title and message).
  - `test_update_main_results_makes_one_view` (patch `gather_organisms` to count: one call per invocation; `load_kraken_data` is not called from `main_tab.py` any more).
- [ ] **Step 2: Run; expected FAIL.**
- [ ] **Step 3: Implement.** Move the component building out of the callback into `organisms_render.py`, one function per section, none over 80 lines. Keep every component id, class, Store and output as it is. `main_layout.py` takes the filter defaults and limits (`DEFAULT_RANKS`, `DEFAULT_MIN_ABUNDANCE`, `DEFAULT_TOP`, `TOP_MIN`, `TOP_MAX`, the offered ranks) and `main_tab.py` takes `MAX_VISIBLE_CARDS` from `viewmodels/organisms.py`, so the API's `filters` block and the Dash controls cannot differ.
- [ ] **Step 4: Run, without editing them:** `pytest tests/test_main_tab.py tests/test_main_tab_helpers.py tests/test_main_tab_callbacks.py tests/test_organisms_depth_caveat.py tests/test_low_read_floor_consistency.py tests/test_organisms_total_reads.py tests/test_organisms_uses_dashboard_cache.py tests/test_organisms_found_count.py tests/test_min_abundance_input.py tests/test_read_support.py tests/test_watched_cards_in_worker.py tests/test_watchlist_cards_variant_entries.py tests/test_watched_organisms_count_matches_cards.py tests/test_component_budgets.py tests/test_process_memos_per_tab.py tests/test_background_heavy_parsers.py tests/test_readiness_spawn_gate.py tests/test_multirun_cache_isolation.py tests/test_layouts_structure.py -o addopts=""`. Expected PASS. A test that patches a name which moved (`main_tab.load_kraken_data` and similar) may have its patch target changed and nothing else; list each such edit in the report.
- [ ] **Step 5: Run** the full suite, `scripts/check_code_size.py` (the baseline entry for `update_main_results` must now be removable: remove it) and the per-poll cost gate.
- [ ] **Step 6: Commit** `refactor(organisms): the Dash tab renders from the Organisms view`.

---

### Task 11: Catalogue entries and browser tests

**Files:**
- Modify: `frontend/src/catalogue/entries.tsx`, `frontend/src/catalogue/catalogue.test.tsx`, `tests/e2e/conftest.py`
- Create: `tests/e2e/test_v2_organisms.py`

**Interfaces:**
- Consumes: every component of Tasks 8 and 9, every `organisms.*` fixture, the e2e helpers (`_start_server`, `generated_dataset`, `write_watchlist`, `backdate`, `run_axe`, `external_requests`).
- Produces: `dataset_3100_taxa(tmp_path) -> Dataset` in `tests/e2e/conftest.py` (4 samples, about 3,100 species per report with genera and families, a 129-entry watchlist of which 25 are present), reusable by later plans.

- [ ] **Step 1: Write the failing tests.**
  - `catalogue.test.tsx` (extend): "has an entry for every organisms fixture and for each component in loading, empty, stale and error"; every entry is marked as example data.
  - `tests/e2e/test_v2_organisms.py`: `test_page_shows_the_selected_sample` (aggregate, then a barcode through the selector; the URL carries `sample`); `test_a_report_change_reaches_the_page_within_3_s` (small tree, the method of `test_v2_dashboard.py`'s settled-report test); `test_filter_change_is_local_and_fast` (3,100 taxa: no request during ten filter changes; each redraw within 100 ms by `performance.now()` around the click and the next frame); `test_dom_budget_with_lists_closed` (at most 3,500 elements; the not-detected cards are absent until opened); `test_payload_budget` (the response is at most 128 kB); `test_unknown_sample_in_the_url_says_so` (the page shows the 404 as a state, not a blank page, and offers All Samples); `test_export_downloads_what_the_page_shows`; `test_no_external_requests_and_no_axe_violations` (both themes).
- [ ] **Step 2: Run** `npm --prefix frontend test` and `NANOMETA_E2E=1 ... pytest tests/e2e/test_v2_organisms.py -o addopts=""`; expected FAIL.
- [ ] **Step 3: Implement** the catalogue entries and the dataset; fix what the browser tests show.
- [ ] **Step 4: Run** the whole e2e suite twice, the frontend gates and `scripts/capture_catalogue.py` against a running server (state the number of images).
- [ ] **Step 5: Commit** `test(e2e): the Organisms page; catalogue entries`.

---

### Task 12: Documentation, the finished checklist, measurements

**Files:**
- Modify: `docs/parity/organisms.md`, `docs/api-reference.md`, `docs/developer-guide.md`, `frontend/README.md`, `CLAUDE.md`, `CHANGELOG.md`
- Create: `docs/audit/react-organisms-phase3a-2026-11-28.md`

- [ ] **Step 1: Finish the checklist.** Every row has a status other than `open`; set `state: complete`; `tests/test_parity_checklists.py` passes (it now refuses an open row). List every difference from Dash in one section of the checklist: the corrections (rank wording, one threshold definition), the additions (the `no_output` and `not_measured` states and their sentences, the notes for unreadable reports and negative controls), what applies at once (filters), what is carried over as it is (the watched card's rank line, the top-N cut before watched rows are removed, the three counts), and what is left out with its plan.
- [ ] **Step 2: Write the note** `docs/audit/react-organisms-phase3a-2026-11-28.md`: what was built; the budgets with what was measured (payload, DOM, filter redraw, latency, request cost, the organisms chunk's size), each with machine, date, load average and repetitions; whether each figure is from a run, a browser test or arithmetic; what Gate C's conditions gained from this plan (a browser measurement at about 3,100 taxa now exists for one page; nothing at 24 or 96 barcodes was added); what is owed.
- [ ] **Step 3: Update the references.** `docs/api-reference.md`: the four routes, the two fields, the view's states. `docs/developer-guide.md`: "Adding a data page" (view model, request-thread route, fixtures and rule cases, checklist), in under 60 lines. `CLAUDE.md`, section "API and state hub": the rules this plan established, each in the file's own style with its test (page data is computed in the request thread, never in a hub tick; a sample name from a URL is checked against the hub's list first; the two browser-side rules and their case files; a decimal quantity travels as number and text) and, under "Known limits", what is left out. `CHANGELOG.md` under Unreleased.
- [ ] **Step 4: Run** `pytest tests/test_decision_records.py tests/test_parity_checklists.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py -o addopts=""`, then the full suite, the code-size gate, the per-poll gate, the frontend gates and the e2e suite; record the results in the note.
- [ ] **Step 5: Commit** `docs: the Organisms page, its checklist and measurements`.
