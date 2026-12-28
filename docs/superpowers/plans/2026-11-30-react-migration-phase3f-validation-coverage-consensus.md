# React Migration Phase 3f (Validation: Genome Coverage and Consensus) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the read-only Validation page at `/v2/validation` with the Dash tab's two remaining sub-tabs. Every number, band, sentence and threshold is decided once in Python and rendered by both interfaces. This completes Phase 3.
- **Genome Coverage.** The summary, the result cards with "Show all", the organism selector and the "View Coverage" jump from a card. The confidence (MAPQ) filter and the depth threshold. The depth plot, the cumulative curve and the depth histogram. The coverage statistics, their interpretation and the conserved-region caveat. The coverage export.
- **Consensus.** The organism selector, the statistics, the caption, the "no consensus" warning and the FASTA download.

**Architecture:** As plans 3a to 3e.
- **Coverage rows** already exist in the Validation view (`viewmodels/validation.py`, the minimap2-class rows). A coverage section view, `viewmodels/validation_coverage.py`, takes them from `gather_validation` and adds the coverage summary, cards and selector.
- **Plots and statistics** of one result come from a second view, `viewmodels/validation_coverage_detail.py`. It parses the result's PAF lazily on request, through the existing `parse_paf_coverage`. It memoises the derived numbers (downsampled series, curve, histogram, statistics), never the per-base depth arrays.
- **Consensus** is a third view, `viewmodels/validation_consensus.py`, over `collect_consensus_results`.
- **The API** adds coverage and consensus routes. `/validation` keeps sending the BLAST rows only (plan 3e ruling T4-a).
- **Dash.** The coverage and consensus callbacks render from these views.
- **React.** The page draws the plots with the SVG charts. These are lines, an area and bars from numbers; there is no plotly on this page (developer guide).

**Tech Stack:** As plan 3e. No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, with decision records 0011 to 0013.

Other sources:
- **Survey:** `docs/parity/inventory-2026-11-28-other-tabs.md` section C, cited as INV-C. It is research; the code is right where they differ.
- **Fact digest:** the Dash Validation tab's code, written for plan 3e. Sections 6 and 7 cover Coverage and Consensus with file:line references and verbatim strings; its facts are restated where a task needs them.
- **Plan 3e:** its note `docs/audit/react-validation-phase3e-2026-11-30.md` and its checklist `docs/parity/validation.md`, whose 19 `left out: plan 3f` rows this plan settles.
- **Project rules:** CLAUDE.md "API and state hub" and "Validation System". The developer guide's "Adding a data page" section is binding.

**Preconditions:**
- **Branch.** Create a new local branch `feat/react-migration-phase3f` from `feat/react-migration-phase1` at ba51768 or later. Nothing is pushed and no pull request is opened. Never commit to `dev`.
- **Commands.**
  - Python: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t<N>`, with `-o addopts=""` for named files; delete the basetemp at the end of the task.
  - Frontend: `npm --prefix frontend run <script>`. Never run vitest from the repository root.
  - Browser: `NANOMETA_E2E=1` on `tests/e2e/`.
- **Binding lessons of 3a to 3e**, carried on every dispatch:
  - **TDD.** A test is written and shown failing before its code. A test of behaviour that already holds is shown failing by a deliberate break, then reverted. Writing the code before its tests is a process defect (plan 3e Task 7).
  - **Gates every task.** Every task runs the code-size gate (`scripts/check_code_size.py`): plan 3e twice missed a module crossing 800 lines.
  - **Oracle first.** A recorded oracle replaces a live comparison before the code it compares against changes.
  - **Memos.** A memo stores no view that can go stale inside one epoch. A Dash Store never holds two copies of a row (`tests/test_payload_budgets.py`).
  - **Labels.** A label is never looked up through a raw taxid on a database whose taxids are not NCBI's: use `watchlist_names` (plan 3e V7).
  - **Data words.** A sentence about the data comes from Python, and a test with a sentinel text proves the browser does not compose it.
  - **Browser tests.** Every task that changes a `/v2` page re-runs its browser tests.

## Rulings on the spec

1. **The PAF is parsed in the request thread, and only the derived numbers are memoised.**
   - `parse_paf_coverage` allocates one 4-byte depth value per reference position: 20 MB for a 5 Mbp genome, up to 2 GB at `MAX_GENOME_SIZE`. Dash parses the whole file again on every control change.
   - The detail view keeps the parse's results, never the arrays: at most about 5,000 depth points, the cumulative curve, 50 histogram bins and the statistics.
   - The memo is keyed on the PAF's version (realpath, mtime_ns, size, inode) and the MAPQ filter.
   - The depth threshold is not in the key. It only selects which of the kept points are below it, which is cheap.
   - Cost: a first look at a large reference takes the parse time, which is measured and stated.
2. **The plots are SVG.**
   - The depth plot is a filled line with the below-threshold stretches marked and a labelled threshold line. The cumulative curve is a line. The histogram is a bar chart with a labelled vertical mean line.
   - `frontend/src/charts/LineChart.tsx` gains an optional filled area, marked x-ranges and horizontal or vertical reference lines. `BarChart` gains a vertical marker.
   - Dash's range slider and zoom are not ported (a `not ported:` row). The amplicon zoom, which Python decides (the x-range of the covered region plus padding), is ported as the plot's x-range.
3. **Colours follow React's rules, not Dash's.**
   - Dash draws the below-threshold region and the low-coverage interpretation in red, and good coverage in green.
   - In React: below-threshold stretches and the cautionary interpretations are amber, the "good coverage" interpretation is neutral, and red is never used. Each is stated in words (plan 3e ruling 4; "ported with correction" rows).
   - Dash keeps its colours.
4. **The coverage export and the FASTA download are GET routes**, as the BLAST export (plan 3e ruling 6).
   - The FASTA is opened with the confinement the Reports page uses. `open_report_file` (`core/utils/reports_loader.py`) opens by a fixed report key, so its descriptor walk (from the results folder's descriptor, one component at a time, never following a link) is factored into a shared helper that both call, with no alias.
   - The helper refuses anything but a regular file inside `validation/consensus/`, and the FASTA is streamed.
   - A FASTA path from any other place is refused with a sentence, never served.

## Global Constraints

### Server side

- **Routes.** The API is read-only, under `/api/v1`, and changes only by addition. New routes:
  - `GET /validation/coverage` and `GET /samples/{sample}/validation/coverage` (query `view`, `batch`): the coverage section;
  - `GET /samples/{sample}/validation/{taxid}/coverage` (query `view`, `batch`, `min_mapq`, `depth`): one result's plots and statistics;
  - `GET /validation/coverage/export` and `GET /samples/{sample}/validation/coverage/export` (CSV);
  - `GET /validation/consensus` and `GET /samples/{sample}/validation/consensus`;
  - `GET /samples/{sample}/validation/{taxid}/consensus.fasta` (`text/plain`, attachment).

  No new event type. No new field on an existing model, except where a task names one.
- **Query text is normalised, never refused.**
  - `min_mapq` is an integer 0 to 60, default 0. Dash's input bounds and default; Dash coerces a bad value to 0.
  - `depth` is an integer 1 to 1000, default 10. A bad value becomes 10 and a value below 1 becomes 1, as Dash does.
  - An unknown view, batch or a repeated parameter falls back to its default.

  The response states what was applied. Never 422 or 500.
- **Request thread and lookups.**
  - Page data is computed in the request thread; nothing is added to `StateHub.tick`.
  - A sample name is found in the hub's list, and a taxid among that sample's coverage-class (minimap2 or both) or consensus rows of the current view, before any file is opened. Otherwise 404 with a sentence.
- **Results come only through the shared parser** (`gather_validation`, plan 3e), and the PAF only through the file rule `_load_real_coverage` follows today:
  - cumulative: `validation/minimap2/<sample>_taxid<tid>.paf`, then `on_demand_validation/<sample>_<tid>_ondemand.paf`;
  - batch: `validation/minimap2/batch/<sample>_taxid<tid>_<batch>.paf`.

  The rule moves into the detail view as one function, and Dash's helper calls it (no alias). Consensus comes only through `collect_consensus_results`.
- **States.**
  - Section and consensus views: `ok | diagnostic | error`. A diagnostic reuses the Validation view's diagnosis, and the method-specific sentences ("Coverage Not Run", "No Coverage Confirmed") come from Python.
  - Detail view: `ok | filtered | no_paf | error`, with Dash's sentences:
    - filtered: "Alignments exist, but none has MAPQ >= {min_mapq}. Lower the confidence filter above (0 shows all alignments).";
    - no_paf: "No PAF file found for this species/sample. Ensure minimap2 validation ran and results are in validation/minimap2/.".
  - Error messages carry the exception's type only, never its text, in every validation route, including plan 3e's route-level fallbacks: `api/validation.py` `_message` (the parked ruling of plan 3e). The exception text goes to the log, once per message.
- **Memos.**
  - `validation_coverage_detail._detail_memo` is keyed on (PAF realpath, mtime_ns, size, inode, min_mapq) and holds derived numbers only. At most 16 entries, least recently used evicted first. One lock per key. Older versions of the same file are dropped on insert. A parse that fails is remembered per file version (plan 3e ruling T3-a). An unreadable or missing file is not kept.
  - `validation_consensus._view_memo` follows the Validation view's rules (realpath, epoch, sample, watchlist and mapping signatures, profile flags; only `ok` kept).
  - Both are wired into `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches` and named in `tests/test_cache_inventory.py`.
- **Logging.** The malformed-line warning of `parse_paf_coverage` is logged at most once per file version, not once per line per parse. Today it logs a warning per line on every parse.
- **Dash callbacks keep their ids, Outputs, Inputs and gates.**
  - `load_consensus_data` keeps `interval_tick_is_redundant_store`.
  - Dash's coverage plots stay driven by their own Inputs, as today.
  - The Dash Store holds one copy of each row. The consensus Store holds the consensus view's rows once.
  - `tests/test_tab_gating.py`, `tests/test_validation_store_selfheal.py` and `tests/test_payload_budgets.py` pass. They are extended for the consensus Store only.
- **Imports and numbers.**
  - `viewmodels/` imports neither pydantic nor fastapi.
  - A decimal travels as a number and its text. `None` means not measured and is never shown or exported as 0.
- **Tests.** Every existing test passes without edits unless a task names the edit. The coverage floor, the code-size gate and the per-poll gate (CI arguments) are not relaxed. No aliases.

### Corrections to the current interface

Each is a checklist row marked as a correction. Dash takes it too unless marked React only.

- **V13.** The coverage summary counts a "both" check twice: once as its own row and once as the aggregate's separate minimap2 record. Its status counts can then exceed its checks (plan 3e ruling T2-b). It counts each (sample, taxid) once.
- **V14.** A "both" result in the coverage tab shows BLAST metrics ("Read Alignment %"). Dash decides the metric by `validation_method == "minimap2"`. In the coverage tab, a coverage-class card shows the coverage metrics: Mapping Confidence and the measured genome breadth.
- **V15.** Coverage cards are sorted by `coverage_breadth`, which is per-read query coverage, under a "coverage" heading. They are sorted by status rank, then measured genome breadth, then the query value.
- **V16.** The depth histogram's bins stop at the 99th percentile of covered depth, so deeper positions are silently left out. The view states it, e.g. "Positions deeper than {p99}x (the deepest 1%) are not shown."
- **V17.** The Consensus sub-tab has one empty text for every cause: disabled, results folder missing, running, never run. It uses the Validation view's diagnosis, plus a consensus-specific sentence when validation ran without consensus generation.
- **V18.** The coverage CSV writes 0 for values not measured, does not scale `coverage_breadth` while the BLAST CSV does, and drops the screen's names. It is written from the rows, as plan 3e's BLAST CSV after I2.
- **V19.** The "Masked (N)" badge computes a warning colour above 10% and then ignores it. Python sends the level (caution above 10%), and both interfaces show it with a word.
- **V20, React only.** Dash's plots do not refresh when the PAF grows during a run: the store is not their Input. React refetches an open detail on `results.changed`.
- **V21.** The FASTA download opens the path the stats imply without confining it to the results folder (ruling 4). It is served only through the sandboxed opener.

### Frontend

- **Files.**
  - New code under `frontend/src/validation/`: a Genome Coverage sub-tab and a Consensus sub-tab replacing the two "current interface" entries.
  - SVG chart extensions (ruling 2), with tests.
  - The Validation route's budget in `npm run size` may rise by the measured growth plus 5 kB, rounded up to the next 5 kB; state the figure.
- **No decision logic in components.** Fixed vocabulary goes in `frontend/src/validation/words.ts` under `// dash:` citations. Every band, interpretation sentence and level, the caveat, which stretches are below the threshold, the amplicon x-range, the histogram's bins and labels, and the statistics' texts come from Python. The state-literal fence holds.
- **What the browser computes:** URL state (sub-tab, the selected coverage and consensus results, `min_mapq`, `depth`) and checking the two numbers before Apply.
  - The integer ranges are 0 to 60 and 1 to 1000.
  - The spec's invariant: "a number is validated before Apply".

  Nothing else.
- **Design rules as 3a to 3e.** Every component has loading, empty, stale and error states. A new sample starts from loading. The detail keeps the previous plots under "Updating" within the same result. The DOM holds roughly the visible set: cards capped at 30 until "Show all"; plots drawn only for the selected result.
- **Zero external requests.** The CSP is unchanged.
- **Working budgets.** Measured on a coverage tree built with `scripts/perf/fixtures.py` `FixtureSpec`, with a 5 Mbp reference at about 50x and a multi-contig reference of 200 contigs, and on the synthetic tree:

  | What | Budget |
  |---|---|
  | `GET .../coverage` detail response | at most 96 kB |
  | Cold detail at the 5 Mbp, 50x PAF (parse and derive) | measured and recorded |
  | Detail memo hit | under 10 ms, checked serially by `scripts/perf/validation_coverage_time.py --check` |
  | Resident size of one memo entry | measured |
  | `GET /validation/coverage` at 129 x 24 | measured and pinned as a recorded ceiling with about 10% headroom, as plan 3e ruling T4-c |
  | DOM on the Genome Coverage sub-tab at 129 x 24 with a result's plots shown | at most 3,000 |
  | Report change to the coverage summary, synthetic tree | within 3 s |

  Every timing is recorded with the 1-minute load average.
- Documentation and code comments use modest scientific language.

## Review Focus

1. **A large or multi-contig reference** (5 Mbp at 50x; 200 contigs).
   - The detail answers within its measured time and sends at most about 5,000 depth points.
   - The memo holds numbers, not arrays.
   - Malformed lines are logged once per file version.

   Pinned in Task 3: `test_the_memo_keeps_no_depth_array`, `test_a_malformed_line_is_logged_once_per_file_version`. Also Task 4: `test_the_detail_payload_at_5_mbp`.
2. **A PAF whose every alignment is below the MAPQ filter**, or whose every line is malformed. The detail is `filtered` with Dash's sentence, never an empty plot that reads as no coverage. Pinned in Task 3: `test_all_alignments_below_the_filter_is_the_filtered_state`.
3. **Amplicon coverage** (a 16S-like locus: breadth below 5%, local depth 10x or more, 200 bp or more covered).
   - The detail sends the zoomed x-range, the covered-region statistics, the focused interpretation and the conserved-region caveat.
   - The card's status (which may be Confirmed) and the interpretation (which may read "Sparse coverage") are both stated as they are, side by side. Neither is hidden.

   Pinned in Task 3: `test_amplicon_coverage_is_zoomed_and_caveated`.
4. **A consensus stats file whose FASTA is a symbolic link out of the folder**, or a FASTA path outside `validation/consensus/`. The download is refused with a sentence and nothing outside is read (V21). Pinned in Task 4: `test_a_fasta_outside_the_consensus_folder_is_refused`.
5. **A real-time run where a PAF grows.**
   - The detail memo does not serve the old version.
   - The React detail refetches on `results.changed` (V20).
   - A batch-only result opens from the batch view's PAF.

   Pinned in Task 3: `test_a_grown_paf_is_parsed_again`. Also Task 7: "results.changed refetches the open coverage detail".

## File Structure

```
docs/parity/validation.md                    the 19 plan-3f rows settled; state: complete
nanometa_live/
  viewmodels/validation_coverage.py          CoverageCard, CoverageSection, gather_coverage_section, coverage_csv
  viewmodels/validation_coverage_detail.py   paf_path_for, CoverageSeries, CoverageStat, CoverageDetail,
                                             gather_coverage_detail (memo)
  viewmodels/validation_consensus.py         ConsensusRow, ConsensusView, gather_consensus (memo), fasta_for
  api/validation_coverage.py, api/models/validation_coverage.py, api/app.py (wiring)
  api/validation.py                          route-level error messages type-only
  app/tabs/validation_render.py, validation_tab.py   coverage and consensus callbacks render from the views
  app/components/coverage_plots.py, consensus_helpers.py, app/tabs/validation_tab_helpers.py
                                             decisions move out; Dash-only rendering stays
  core/parsers/paf_coverage_parser.py        the malformed-line warning once per file version
scripts/dump_api_fixtures.py                 + coverage, coverage detail, consensus fixtures
scripts/perf/validation_coverage_time.py     serial check
frontend/src/charts/LineChart.tsx, BarChart.tsx   area, marked ranges, reference lines, vertical marker
frontend/src/validation/                     CoverageTab, CoverageDetail, ConsensusTab (+tests), words.ts
tests/test_viewmodels_validation_coverage*.py, tests/test_viewmodels_validation_consensus.py,
tests/test_api_validation_coverage.py, tests/test_validation_coverage_dual_rendering.py,
tests/fixtures/validation_coverage_oracle/, tests/e2e/test_v2_validation_coverage.py
```

---

### Task 1: The coverage and consensus rows of the checklist

**Files:** Modify `docs/parity/validation.md`.

- [ ] **Step 1:** turn each of the 19 `left out: plan 3f` rows into `open` rows that a reviewer can check against the screen, checked against the code (`validation_tab.py`, `validation_tab_helpers.py`, `validation_layout.py`, `coverage_plots.py`, `consensus_helpers.py`, `consensus_parser.py`, `paf_coverage_parser.py`, `validation_guards.py`). Split rows that hold several elements. Add:
  - one row per correction V13 to V21;
  - one row per React colour correction (ruling 3);
  - `not ported:` for Dash's range slider and plot zoom (ruling 2).
- [ ] **Step 2:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): the coverage and consensus rows of the Validation checklist`.

---

### Task 2: The coverage section view

**Files:**
- Create `nanometa_live/viewmodels/validation_coverage.py`, `tests/test_viewmodels_validation_coverage.py` and `tests/fixtures/validation_coverage_oracle/` (recorded first).
- Modify the reset paths and the inventory if a memo is added. Prefer reusing `gather_validation`'s memo.

**Interfaces:**

```python
@dataclass(frozen=True)
class CoverageCard:
    key: str; sample_id: str; taxid: int; species: str; method: str
    status: str; status_rank: int; badge: str; explanation: str
    reads_text: str; identity_text: str
    metric_label: str; metric_text: str; metric_hint: str          # V14: Mapping Confidence for coverage-class
    genome_breadth: Optional[float]; genome_breadth_text: str
    detail_text: str
@dataclass(frozen=True)
class CoverageSection:
    state: str; message: str                                       # ok | diagnostic | error
    diagnosis: Optional[Diagnosis]; coverage_state: str            # results | not_run | none_confirmed | sample_without_results
    coverage_title: Optional[str]; coverage_message: Optional[str]
    summary: MethodSummary                                         # V13: each (sample, taxid) once
    cards: Tuple[CoverageCard, ...]                                # V15 order
    selector: Tuple[ReadGroup, ...]; entries: Tuple[Tuple[str, str, str], ...]   # (key, sample, label), gated names
def gather_coverage_section(*, config, backend_status, sample, main_dir, view_mode="cumulative",
                            batch=None, profile=None) -> CoverageSection: ...
def coverage_csv(section: CoverageSection, view: ValidationView) -> str: ...   # V18
```

- [ ] **Step 1: Record the oracle, then write the failing tests.**
  - **Oracle first.** Record Dash's coverage summary, empty state, cards and selector options into `tests/fixtures/validation_coverage_oracle/` before any change. Use plan 3e's oracle trees (`tests/validation_trees.py`) plus a tree with a "both" aggregate entry. Commit it on its own.
  - **Tests:**
    - `test_the_section_states_what_dash_shows` (the oracle, except the corrections);
    - `test_a_both_check_is_counted_once` (V13);
    - `test_a_coverage_card_shows_coverage_metrics` (V14);
    - `test_cards_sort_by_measured_genome_breadth` (V15);
    - `test_coverage_not_run_and_none_confirmed_are_pythons` (with `validation_method` blast and minimap2);
    - `test_a_sample_without_results_is_stated_as_such`;
    - `test_the_selector_names_are_gated` (the V7 collision of plan 3e);
    - `test_the_csv_writes_no_zero_for_a_value_not_measured` (V18).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement over `gather_validation` (no second parser read).
- [ ] **Step 4:** run with `tests/test_viewmodels_validation.py tests/test_validation_*.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commits `test(validation): Dash's coverage section recorded as an oracle` and `feat(viewmodels): the coverage section; a both check counted once, coverage metrics on coverage cards`.

---

### Task 3: The coverage detail view

**Files:**
- Create `nanometa_live/viewmodels/validation_coverage_detail.py` and `tests/test_viewmodels_validation_coverage_detail.py`.
- Modify `core/parsers/paf_coverage_parser.py` (the warning once per file version), `validation_tab_helpers.py` (`_load_real_coverage` calls `paf_path_for`), the reset paths and the inventory.

**Interfaces:**

```python
@dataclass(frozen=True)
class CoverageSeries:
    x: Tuple[float, ...]; y: Tuple[float, ...]              # at most ~5,000 points, smoothed as Dash
    below: Tuple[Tuple[float, float], ...]                  # x-ranges below the threshold
    x_range: Optional[Tuple[float, float]]                  # the amplicon zoom, else None
    title: str; x_label: str; y_label: str; threshold_label: str
@dataclass(frozen=True)
class CoverageStat:
    label: str; value_text: str; tooltip: str
@dataclass(frozen=True)
class CoverageDetail:
    state: str; message: str                                # ok | filtered | no_paf | error
    key: str; species: str; sample_id: str; reference_text: str
    applied_min_mapq: int; applied_depth: int
    depth: Optional[CoverageSeries]
    cumulative: Optional[CoverageSeries]                    # y in %, title/labels as Dash's normal or concentrated form
    histogram_edges: Tuple[float, ...]; histogram_counts: Tuple[int, ...]; histogram_labels: Tuple[str, ...]
    histogram_mean: Optional[float]; histogram_mean_label: str; histogram_note: Optional[str]   # V16
    stats: Tuple[CoverageStat, ...]
    interpretation_level: str; interpretation_text: str      # good | partial | low | none, Dash's sentences
    caveat: Optional[str]                                     # conserved_region_caveat
    horizon_note: Optional[str]                               # batch view
def paf_path_for(main_dir: str, sample: str, taxid: int, batch: Optional[str]) -> Optional[str]: ...
def normalise_coverage_query(raw) -> Tuple[int, int]: ...    # (min_mapq, depth)
def gather_coverage_detail(*, row, main_dir, min_mapq: int, depth: int,
                           batch: Optional[str] = None) -> CoverageDetail: ...   # memo
```

- [ ] **Step 1: Write the failing tests.**
  - `test_the_detail_states_what_dash_draws`: series values and titles against Dash's three figure builders and the statistics summary on the synthetic whole-genome and amplicon PAFs, recorded before any change.
  - `test_the_memo_keeps_no_depth_array` (Review Focus 1: no numpy array in a memo entry; size of an entry printed).
  - `test_a_malformed_line_is_logged_once_per_file_version`.
  - `test_all_alignments_below_the_filter_is_the_filtered_state` (Review Focus 2).
  - `test_amplicon_coverage_is_zoomed_and_caveated` (Review Focus 3).
  - `test_the_threshold_changes_only_the_below_ranges` (the memo is not rebuilt).
  - `test_a_grown_paf_is_parsed_again` (Review Focus 5).
  - `test_the_histogram_states_what_it_leaves_out` (V16).
  - `test_the_on_demand_paf_is_read_when_no_pipeline_paf_exists`.
  - `test_the_batch_view_reads_the_batch_paf`.
  - `test_a_failed_parse_is_remembered_per_file_version`.
  - `test_memo_is_reset_by_both_paths`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. The figure builders in `coverage_plots.py` stay Dash's renderers and are fed the detail's series (Task 8).
- [ ] **Step 4:** run with `tests/test_paf_parser.py tests/test_paf_breadth_multicontig.py tests/test_amplicon_coverage_ux.py tests/test_coverage_threshold_control.py tests/test_cache_inventory.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commit `feat(viewmodels): the coverage detail; derived numbers memoised per PAF version`.

---

### Task 4: The consensus view, the routes and the fixtures

**Files:**
- Create `nanometa_live/viewmodels/validation_consensus.py`, `nanometa_live/api/validation_coverage.py`, `nanometa_live/api/models/validation_coverage.py`, `tests/test_viewmodels_validation_consensus.py`, `tests/test_api_validation_coverage.py` and `scripts/perf/validation_coverage_time.py`.
- Modify `api/app.py`, `api/models/__init__.py`, `api/validation.py` (error messages type-only), `scripts/dump_api_fixtures.py`, `tests/test_api_fixtures.py` (registration), the generated schema, types and fixtures.

**Interfaces:**

```python
@dataclass(frozen=True)
class ConsensusRow:
    key: str; sample_id: str; taxid: int; species: str; label: str        # gated name; " - no consensus"
    has_sequence: bool; warning: Optional[str]                              # Dash's span <= 0 sentence
    badges: Tuple[Tuple[str, str, str], ...]                                # (label, text, level) — V19
    caption: str
@dataclass(frozen=True)
class ConsensusView:
    state: str; message: str; diagnosis: Optional[Diagnosis]               # V17
    rows: Tuple[ConsensusRow, ...]; groups: Tuple[ReadGroup, ...]; default_key: Optional[str]
def gather_consensus(*, config, backend_status, sample, main_dir, profile=None) -> ConsensusView: ...
def fasta_for(main_dir: str, row: ConsensusRow): ...                        # an open, confined stream (V21)
```

The routes are listed in Global Constraints and follow `api/validation.py`'s pattern (one snapshot, sample and taxid gates, never 422, the error state logged once per message). The FASTA route answers `text/plain` with `Content-Disposition: attachment; filename="<sample>_taxid<taxid>_consensus.fasta"`.

- [ ] **Step 1: Write the failing tests:**
  - consensus: `test_the_view_states_what_dash_shows` (recorded before any change), `test_the_empty_states_follow_the_diagnosis` (V17), `test_masked_n_above_10_percent_is_a_caution` (V19), `test_the_selector_names_are_gated`;
  - routes: one per route and state; `test_unknown_sample_is_404_and_opens_no_file`; `test_a_taxid_not_among_the_samples_results_is_404`; `test_a_malformed_query_is_never_an_error` (MAPQ -1, 61, "abc"; depth 0, 5000); `test_one_snapshot_per_response`; `test_routes_add_nothing_to_the_tick`; `test_the_detail_payload_at_5_mbp` (at most 96,000 bytes, size printed); `test_the_coverage_section_ceiling_at_129_x_24` (measured, pinned with about 10% headroom); `test_a_fasta_outside_the_consensus_folder_is_refused` (Review Focus 4: a symbolic link and a path outside); `test_error_messages_carry_the_type_only` (every validation route, including plan 3e's fallbacks); `test_the_exports_are_the_views`;
  - fixtures `validation_coverage.*`, `validation_coverage_detail.*` (whole genome, amplicon, filtered, no PAF, batch, error) and `validation_consensus.*`;
  - the serial script: median of 20 detail memo hits under 10 ms, and printing the cold parse at 5 Mbp, the multi-contig parse and an entry's resident size.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; regenerate the schema, types and fixtures.
- [ ] **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_api_validation.py tests/test_state_hub.py tests/test_server_composition.py`, `npm --prefix frontend run check:api`, the serial script and the code-size gate.
- [ ] **Step 5:** commits `feat(viewmodels): the consensus view; its empty states follow the diagnosis` and `feat(api): the coverage and consensus routes; error messages name the type only`.

---

### Task 5: Line areas, marked ranges and reference lines

**Files:** Modify `frontend/src/charts/LineChart.tsx`, `BarChart.tsx`, `charts.css` and `charts.test.tsx`.

**Interfaces:**
- `LineChart` gains:
  - `filled?: boolean`;
  - `marked?: readonly { from: number; to: number }[]`, drawn as caution bands with their meaning in the accessible table;
  - `xRange?: [number, number]`;
  - `references?: readonly { axis: 'x' | 'y'; value: number; label: string }[]`;
  - per-point texts for the accessible table.
- `BarChart` gains `marker?: { value: number; label: string }`, a vertical line on the x-axis of a binned chart.

- [ ] **Step 1: Write the failing tests:**
  - "fills the area under the line";
  - "draws each marked range as a caution band and lists it in the table";
  - "an x-range limits the drawn domain";
  - "draws horizontal and vertical reference lines with their labels";
  - "a vertical marker on a bar chart";
  - "uses no red or green";
  - "draws 5,000 points as one path".
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run `typecheck`, `lint`, `test` and `size` (QC and Validation chunks within budget).
- [ ] **Step 5:** commit `feat(frontend): line areas, marked ranges and reference lines`.

---

### Task 6: The Genome Coverage sub-tab: summary, cards, selector and controls

**Files:**
- Create `frontend/src/validation/CoverageTab.tsx` with its tests.
- Modify `ValidationPage.tsx` (the sub-tab row: Genome Coverage becomes a tab; the URL parameter `tab`), `api/keys.ts`, `queries.ts`, `events.ts`, `words.ts`, `frontend/scripts/check-bundle-size.mjs` and `tests/e2e/test_v2_validation.py`.

- [ ] **Step 1: Write the failing tests:**
  - "the Genome Coverage tab shows the summary, the checks line and the reads line verbatim";
  - "Coverage Not Run and No Coverage Confirmed show Python's sentences";
  - "a coverage card shows Mapping Confidence and the genome breadth" (V14);
  - "the cards show at most 30 until Show all";
  - "View Coverage on a card selects its result and scrolls to the plots";
  - "the MAPQ filter and the depth threshold refuse values outside their ranges and say why";
  - "Apply writes min_mapq and depth to the URL";
  - "the selector lists coverage results grouped by sample with Python's labels";
  - "the coverage export link names the sample and the view";
  - "a new sample starts from loading; the tab keeps its controls within one sample";
  - "results.changed, config.changed, samples.changed and run.status refetch the section".
  - Browser: Genome Coverage tab loads, axe in both schemes, no external request.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the frontend gates, the e2e suite and the code-size gate.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): the Genome Coverage summary, cards and controls`.

---

### Task 7: The Genome Coverage plots and statistics, and the Consensus sub-tab

**Files:** Create `frontend/src/validation/CoverageDetail.tsx` and `ConsensusTab.tsx` with their tests; modify `ValidationPage.tsx`, `words.ts` and `tests/e2e/test_v2_validation.py`.

- [ ] **Step 1: Write the failing tests:**
  - "the depth plot draws Python's series, the below-threshold bands and the threshold line" (sentinel labels);
  - "an amplicon result is drawn over Python's x-range";
  - "the cumulative curve and the histogram use Python's titles, labels, mean line and note" (V16, sentinel);
  - "the statistics and the interpretation are Python's, never green or red" (ruling 3);
  - "the conserved-region caveat is shown when sent";
  - "filtered and no PAF show Python's sentences and draw no plot";
  - "a threshold change keeps the plots under Updating";
  - "results.changed refetches the open coverage detail" (V20, Review Focus 5);
  - "the Consensus tab lists results by sample, defaults to the first with a sequence, and shows the badges, levels and caption verbatim" (V19);
  - "a result without a consensus shows Python's warning and no download";
  - "the FASTA download link names the organism";
  - "the consensus empty states follow the diagnosis" (V17).
  - Browser: `test_coverage_plots_draw_for_the_selected_result`, `test_the_fasta_downloads`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; set the route budget by the rule in Global Constraints.
- [ ] **Step 4:** run the frontend gates, the e2e suite and the code-size gate.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): coverage plots and statistics; the Consensus tab`.

---

### Task 8: Dash's coverage and consensus sub-tabs render from the views

**Files:**
- Create `tests/test_validation_coverage_dual_rendering.py`.
- Modify:
  - `validation_tab.py` (the coverage summary, empty state, cards, selector, plots, statistics, export; `load_consensus_data` stores the consensus view's rows once; the consensus selector, statistics and download);
  - `validation_render.py`;
  - `coverage_plots.py` and `consensus_helpers.py` (renderers fed by the views; decisions removed).

- [ ] **Step 1: Write the failing tests**, in the form of `tests/test_validation_dual_rendering.py`:
  - `test_dash_states_what_the_api_states` for the section, the detail and consensus over the oracle trees;
  - `test_the_corrections_reach_dash` (V13 to V19, V21);
  - `test_the_callbacks_call_the_views_and_no_parser` (the PAF parser and the consensus collector patched to raise);
  - `test_the_consensus_store_holds_one_copy_of_each_row` (budget in `tests/test_payload_budgets.py`);
  - `test_the_store_gate_still_skips_a_redundant_tick`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Dash keeps its own colours (ruling 3) and its range slider. Ids, Outputs, Inputs and gates are unchanged. Existing tests are unedited except patch targets of moved names and tests of removed code, each listed in the report.
- [ ] **Step 4:** run the full suite, the code-size and per-poll gates, the frontend gates, the e2e suite, and the smoke-test skill's check of the Validation tab with all three sub-tabs (no callback exception, clean console).
- [ ] **Step 5:** commit `feat(validation): the Dash coverage and consensus sub-tabs render from the views`.

---

### Task 9: Catalogue entries and browser tests at scale

**Files:** Modify `frontend/src/catalogue/entries.tsx` and its test, `tests/e2e/conftest.py` (a coverage fixture from the same `FixtureSpec` as the Task 4 tests; existing fixtures unchanged) and `tests/e2e/test_v2_validation.py`.

- [ ] **Step 1: Write the failing tests:**
  - catalogue entries for every coverage and consensus fixture and each component in its states, marked as example data;
  - `test_coverage_dom_budget` (at most 3,000 with a result's plots shown; count stable over 1 s);
  - `test_a_report_change_reaches_the_coverage_summary_within_3_s`;
  - `test_a_threshold_change_redraws_without_a_parse` (the request is a memo hit, timed);
  - `test_payload_budgets_in_the_browser`;
  - `test_the_coverage_export_and_the_fasta_download`;
  - axe and no external requests in both schemes on all three sub-tabs.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the e2e suite twice, the frontend gates and `scripts/capture_catalogue.py`.
- [ ] **Step 5:** commit `test(e2e): Genome Coverage and Consensus at scale; catalogue entries`.

---

### Task 10: Documentation, the completed checklist, measurements

**Files:**
- Modify `docs/parity/validation.md` (`state: complete`), `docs/api-reference.md`, `docs/developer-guide.md`, `frontend/README.md`, `CLAUDE.md` and `CHANGELOG.md`.
- Create `docs/audit/react-validation-coverage-phase3f-2026-11-30.md`.

- [ ] **Step 1:** settle every open row, with tests (the smallest missing test, shown failing first). `tests/test_parity_checklists.py` passes with the page complete.
- [ ] **Step 2:** write the note, in the sections of plan 3e's note:
  - every budget with its bound, figure, method, date, load average, repetitions and source;
  - the corrections;
  - the defects found;
  - the rulings;
  - the open questions below;
  - a closing paragraph stating that the read-only pages of Phase 3 are complete, and what is owed before Gate C.
- [ ] **Step 3:** update CLAUDE.md, section "API and state hub", with the rules this plan established, each with its test, and the known limits. Update the test count.
- [ ] **Step 4:** run every gate: full suite, code-size, per-poll, fixtures check, frontend gates, e2e, the wheel with `NANOMETA_REQUIRE_FRONTEND=1`, and every serial script. Record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Validation checklist complete` and `docs: Genome Coverage and Consensus; Phase 3 complete`.

---

## Open questions for the project owner

These are recorded here and in the note. The plan answers none of them.

1. **Two verdicts on one result.** A card's status uses a 5% genome-breadth floor (with an amplicon exemption). The coverage interpretation uses 80% breadth at 10x for "Good coverage" and 50% or 5x for "Partial". A Confirmed result can therefore sit beside "Low coverage - insufficient data to confirm this species". Should one rule hold, or should the interpretation name its own threshold?
2. **The on-demand PAF.** The plots read the on-demand PAF when the pipeline's is absent, but the status's genome breadth never reads it. Should the status follow the file the plots show?
3. **The plot zoom.** React draws the amplicon zoom Python decides but no free zoom or range slider (ruling 2). Is a free zoom needed on the depth plot?
4. **Gate C preparation.** With Phase 3 complete, which owed items come first: the 0.21.0 release, the field-laptop and 96-barcode measurements, or the operator review?
