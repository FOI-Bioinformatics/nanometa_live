# React Migration Phase 3e (Validation: the shared view and the BLAST sub-tab) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a read-only Validation page at `/v2/validation` that reaches parity with the Dash Validation tab's shared parts and its BLAST sub-tab ("Sequence Matching"):
- the page heading, the introduction, the scope and criteria lines, and the help card;
- the cumulative / single-batch view;
- every empty and diagnostic state;
- the BLAST summary card, the result cards with their status filter, sort and "Show all";
- the match-quality chart and the detailed results table;
- the per-read detail and both exports.

Every count, status, sentence and threshold is decided once in Python and rendered by both interfaces. The Genome Coverage and Consensus sub-tabs are plan 3f.

**Architecture:** As plans 3a to 3d.
- The Dash store builder (`build_validation_store`, `app/tabs/validation_tab_helpers.py`) and the decisions now spread over the BLAST callbacks, `validation_status_helpers.py` and `validation_layout.py` move into a view model, `nanometa_live/viewmodels/validation.py`. It reads results only through the shared parser (`get_validation_parser(...).get_validation_results`), never a second reader.
- The per-read detail is a second view, `nanometa_live/viewmodels/validation_reads.py`, parsed lazily on request.
- Dash stores the view's JSON in `validation-data-store`. Its per-result keys stay those the coverage and consensus callbacks read today, so those callbacks are untouched until plan 3f.
- The API serialises the same objects in the request thread.
- React draws the match-quality chart and the per-read histograms with the SVG charts of plan 3c. There is no plotly on this page: these are bars from numbers (developer guide, plan 3d).

**Tech Stack:** As plan 3d. No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, in particular:
- "Goals and working targets";
- "Target architecture";
- the Phase 3 row of "API and event contract" (`GET /validation`);
- "Phases and gates";
- "Invariants".

Decision records 0011 to 0013 also apply.

Other sources:
- **Survey:** `docs/parity/inventory-2026-11-28-other-tabs.md` section C, cited as INV-C. It is research, not requirement: where it and the code differ, the code is right.
- **Fact digest of the current code:** written for this plan with file:line references (2026-11-30). Its facts are restated where a task needs them.
- **Pattern and lessons:** plans 3a to 3d and their notes, and CLAUDE.md "API and state hub" and "Validation System". The developer guide's "Adding a data page" section is binding.

**Preconditions:**
- **Branch.** Work runs on a new local branch `feat/react-migration-phase3e` created from `feat/react-migration-phase1` at 2763407 or later. Nothing is pushed and no pull request is opened. Never commit to `dev`.
- **Commands.**
  - Python: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t<N>`, with `-o addopts=""` for named files. Delete the basetemp at the end of the task.
  - Frontend: `npm --prefix frontend run <script>`. Never run vitest from the repository root.
  - Browser: `NANOMETA_E2E=1` on `tests/e2e/`.
- **Binding lessons of 3a to 3d**, carried on every dispatch:
  - A test is written and shown failing before its code.
  - A test of behaviour that already holds is shown failing by a deliberate break, then reverted.
  - A file listing or manifest never gates a load.
  - An in-suite timing test asserts a work bound; wall-clock budgets go in a serial script under `scripts/perf/`.
  - A 96-sample tree restores the loader cache capacity it raised.
  - Recorded oracles replace live comparisons before the code they compare against changes.
  - A memo stores no view that can go stale inside one epoch: diagnostic, not-measured, or built after a failed lookup (plan 3d final review).
  - A label is never looked up through a raw taxid on a database whose taxids are not NCBI's (plan 3d C5).
  - Every task that changes a `/v2` page re-runs its browser tests.

## Rulings on the spec

1. **Plan 3e covers the shared view and the BLAST sub-tab; plan 3f covers Genome Coverage and Consensus.**
   - Why: the Validation tab is the largest page, with three sub-tabs, 26 callbacks, PAF files of hundreds of MB and four download types. The coverage plots parse a whole PAF per control change, which needs its own budgets and memo.
   - The React page shows the Genome Coverage and Consensus sub-tabs as entries that say they exist only in the current interface, as the navigation does for unported pages.
   - Their checklist rows are `left out: plan 3f`.
   - The parity fence (`tests/test_parity_checklists.py` `FIXED_STATUSES`, `docs/parity/README.md`) gains that status in Task 1.
2. **Bars from numbers are SVG, not plotly.**
   - The match-quality chart (one bar per BLAST result, with a min-max range and a reference line) and the three per-read histograms use `frontend/src/charts/BarChart.tsx`, extended with an optional range per bar and a labelled reference line.
   - The histograms are binned in Python: 30 bins, as Dash's `nbinsx=30`. The browser receives at most 30 numbers per histogram, never every read; Dash ships every read to the browser.
   - Cost: no zoom or image download, as on the QC page.
3. **The per-read table pages on the server.**
   - Dash parses the TSV and ships up to 5,000 rows to an AG Grid that sorts and filters them in the browser.
   - The API keeps Dash's order: best hit per read, by bitscore, descending. It sends one page of 50 with the total, from `GET .../reads?offset=`.
   - There is no column sort or filter on that table (a `not ported:` row).
   - Cost: an operator cannot re-sort 5,000 reads by identity in the browser; the histograms show the distributions.
4. **Status tones follow the React colour rules, not Dash's.**
   - Dash colours Confirmed green, Partial amber, Low Confidence red and Failed dark.
   - In React green is reserved for an earned ALL CLEAR, and a confirmed select agent is not reassuring.
   - Confirmed is drawn neutral-strong with its word and icon. Partial, Low Confidence and Failed are caution (amber). No Data is neutral.
   - Bars of the match-quality chart are neutral, and those below the reference line are amber.
   - Each is a "ported with correction" row (as REP-06, QC). Dash keeps its colours.
5. **The Detailed Results table is a plain table**, sorted in the browser by numbers the API sends, and paged at 25 with 10, 25, 50 and 100 offered. This follows the QC Sample Breakdown (plan 3c ruling 2).
   - AG Grid's per-column filter is not ported.
   - The status filter of the cards applies to the cards only, as in Dash.
6. **Exports are GET routes** answering CSV or TSV, as the QC export (plan 3c). The BLAST CSV and the per-read TSV are read-only files, not state changes.

## Global Constraints

### Server side

- **Routes.** The API is read-only, under `/api/v1`, and changes only by addition. New routes:
  - `GET /validation` and `GET /samples/{sample}/validation` (query `view=cumulative|batch`, `batch=<id>`);
  - `GET /validation/export` and `GET /samples/{sample}/validation/export` (CSV, `text/csv`);
  - `GET /samples/{sample}/validation/{taxid}/reads` (query `offset`);
  - `GET /samples/{sample}/validation/{taxid}/reads/export` (TSV, `text/tab-separated-values`).

  No new event type and no new field on an existing model.
- **Query text is normalised, never refused.** An unknown view, a batch id that is not listed, a negative or non-numeric offset, or a repeated parameter maps to its default, and the response states what was applied. Never 422 or 500.
- **Page data is computed in the request thread** from the parser's caches. Nothing is added to `StateHub.tick`; a quiet tick stays one `check_data_freshness` call and no report parse.
- **Sample names.** A sample name from a URL is used only after it is found in the hub's sample list (404 with a sentence and no parser call otherwise). A taxid in a per-read route is used only after it is found among that sample's BLAST-class results in the current view (404 otherwise, no file opened).
- **Results come only from the shared parser.** They are read through `get_validation_parser(main_dir).get_validation_results(...)` and `collect_batch_results` (batch view). This keeps the aggregate-plus-disk-scan merge, on-demand supersession, the per-target genome breadth and the stability windows as they are (CLAUDE.md "Validation System"; `tests/test_blast_validation_parser.py::TestAggregateWinsHidesBlast`). No view or route opens a validation file itself, except the per-read view, which opens exactly the BLAST TSV `_blast_tsv_path` names today.
- **States.** The view's state is one of `ok | diagnostic | error`. A `diagnostic` view carries the diagnosis of `compute_validation_status` (code, severity, headline, detail; verbatim words; `validation_status_helpers.py`). The method-specific states are decided in Python:
  - "BLAST Not Run";
  - "No BLAST Results";
  - the sample-scoped sentence of correction V5.

  No endpoint answers 500 for a state its view can describe.
- **One memo, `validation._view_memo`.**
  - Key: results folder realpath, loader freshness epoch, sample, view mode, batch id, the configuration keys the view reads (`blast_validation`, `validation_method`, `minimap2_min_mapq`, `processing_mode`, `visualization_only`), the backend's `running`, the watchlist signature (`WatchlistManager.watchlist_signature()`), the mapping signature (`mapping_collection_signature`) and the database profile flags.
  - Rules: epoch 0 bypasses it. At most 16 entries, least recently used evicted first. Older epochs of the same folder are dropped on insert. One lock per key.
  - Kept only for state `ok`. A `diagnostic` view reads the genome manager's database status and the watchlist, neither of which moves the epoch. An `error` view is never kept.
  - The per-read view has its own memo, `validation_reads._parse_memo`, on (TSV realpath, mtime_ns, size, inode), at most 8. Both are wired into `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches` and named in `tests/test_cache_inventory.py`.
- **Correction V9.** `_batch_ids_memo` (`validation_tab_helpers.py`) moves with the batch enumeration into the view model. It is wired into both reset paths and removed from the inventory's exemption comment; today it is never cleared on a run switch.
- **Dash callbacks keep their ids, Outputs, Inputs and gates.**
  - `load_validation_data` keeps `interval_tick_is_redundant_store` and the Store-backed fingerprint (`tests/test_validation_store_selfheal.py` passes unedited).
  - The coverage and consensus callbacks are not changed (plan 3f); they read `data["results"]` rows whose keys stay as today (`sample_id`, `taxid`, `species`, `validation_method`, `status`, `percent_validated` and the rest of the slim dict).
  - `tests/test_tab_gating.py` passes unedited.
- **Imports.** `viewmodels/` imports neither pydantic nor fastapi. The response models are in `api/models/validation.py`. The Dash app still starts without fastapi, uvicorn, a2wsgi and pydantic.
- **Numbers.** A decimal quantity is sent as a number and as its text; integers as numbers only. `None` means not measured and is never shown as 0.
- **Taxids.** A result's taxid is the pipeline's taxid as written in the file names and the aggregate: the database taxid on a flextaxd/GTDB build, e.g. 4005020 for *B. anthracis*. A name for a result without a species is looked up by the database taxid first, and by the NCBI taxid only when `taxids_are_ncbi()` holds (plan 3b rule; correction V7 if the current lookup does otherwise).
- **Tests.** Every existing test passes without edits unless a task names the edit. The coverage floor, the code-size gate and the per-poll gate with the CI arguments are not relaxed. No back-compatibility aliases.

### Corrections to the current interface

Each is a statement the Dash tab makes today that is not what it measures. Each becomes a checklist row marked as a correction, and Dash takes it too unless marked React only.

- **V1.** The summary's "Species checked: N" counts results, one per sample, organism and method class, not species. It states both counts: "Checks: N (sample and organism pairs); species: S".
- **V2.** The card status filter labels carry percentage bands ("Confirmed (>80%)", "Partial (50-80%)", "Low Confidence (<50%)") that omit the identity, read-count and genome-breadth rules. The filter has no "Failed" option though the summary counts failures. Labels become the status words, and "Failed" is offered.
- **V3.** The per-read confidence call has two problems:
  - It is fed `coverage_breadth`, which is per-read query coverage, as if it were the fraction of the reference covered. Its reasons then read "Broad reference coverage (N%)" with a number that is not reference coverage.
  - Its amplicon exemption comes from the QC read-length heuristic, not from the result's measured coverage.

  The breadth component uses the result's PAF-derived `genome_breadth` and `coverage_concentrated` when measured. When they are not measured, the component is left out with the reason "Reference coverage was not measured for this result." It never uses query coverage. The help text states what the call weighs.
- **V4.** The per-read TSV export is the same top-5,000-by-bitscore table as the screen, and its file says nothing of the cut. The export holds every read's best hit, as its name says.
- **V5.** A selected sample with no validation results reads as the run-level diagnosis, for example "Waiting for validation results from the pipeline." while other samples have results. The view states "No validation results for {sample}." followed by "{n} results exist for other samples." when that is true.
- **V6.** The store's run-wide `summary` (from `get_validation_summary`) ignores the sample filter and is read by no callback. It is dropped; the summary is computed from the view's own rows.
- **V7, conditional.** A result without a species name is labelled through `watchlist_species_by_taxid`, which maps the NCBI taxid and the database taxid alike to a name. Task 2 tests first whether, on a database whose taxids are not NCBI's, a result can be labelled with another entry's name.
  - If it can, the NCBI-taxid path is gated on `taxids_are_ncbi()` and the row is a correction.
  - Otherwise the row records that the rule held.
- **V8, React only.** The per-read detail in Dash does not refresh when the results change: the store is a State of that callback. React refetches it on `results.changed`.
- **V9.** `_batch_ids_memo` is never cleared on a run switch (see Server side).

### Frontend

- **Files.** New code goes under `frontend/src/validation/`: the page, a lazily loaded route `/validation`, and a navigation link replacing the disabled entry. The SVG `BarChart` gains an optional per-bar range and a labelled reference line, with tests. The initial bundle stays within 250 kB JavaScript and 60 kB CSS gzip. The Validation route chunk gets a budget in `npm run size` at its measured gzip size plus 5 kB, rounded up to the next 5 kB, set in Task 6.
- **No decision logic in components.**
  - Fixed vocabulary goes in `frontend/src/validation/words.ts`, each entry under a `// dash: <file>` citation, and is added to `WORDS_FILES`. That covers the heading, the introduction, the banner and the help card, the sub-tab names, the column headings and the sort names.
  - Statuses (`confirmed | partial | low | no_data | failed`) are sent with their badge word and explanation from Python. The state-literal fence holds.
- **What the browser computes:**
  - writing the view mode, the batch, the card status filter, the sort and the selected per-read result into the URL;
  - filtering and sorting the cards by numbers the API sent (the sort keys of `sort_results_validated_first`: `status_rank` first, then the chosen number, or the species);
  - sorting the table;
  - paging both.

  There is no other browser rule and no new case file.
- **Design rules as 3a to 3d.** Every component has loading, empty, stale and error states. A new sample starts from loading. The DOM holds roughly the visible set:
  - the result cards are capped at 30 until "Show all", as Dash;
  - the chart, the table and the per-read detail sit in sections that render, and request, only when opened (as Dash's "Advanced" accordions);
  - the per-read table shows one page.
- **Zero external requests.** The `/v2` content security policy is unchanged.
- **Working budgets.** They are measured on a validation tree of 129 watched organisms by 24 samples (`scripts/perf/fixtures.py` `FixtureSpec(validation_pairs=..., validation_batches=...)`, Task 9) and on the synthetic tree (`tests/validation/generate_synthetic_data.py`):

  | What | Budget |
  |---|---|
  | `GET /validation` at 129 x 24 | at most 1 MB |
  | `GET .../reads` (one page) | at most 32 kB |
  | DOM elements on the page at 129 x 24, sections closed | at most 3,000 |
  | DOM elements, with the table and the per-read detail open | at most 3,500 |
  | Report change to the summary, synthetic tree, run active | within 3 s |
  | Card filter or sort redraw | within 100 ms, no request |
  | Memo hit on `GET /validation` at 129 x 24 | under 10 ms, checked serially by `scripts/perf/validation_request_time.py --check` |
  | First per-read parse of a 50,000-read TSV | measured and recorded |

  The 1 MB limit is a ceiling to be measured against, not a target: the measured figure and the per-result size are recorded, and an excess is reported for a ruling, as plan 3d's T5-a. Every timing is recorded with the 1-minute load average.
- Documentation and code comments use modest scientific language.

## Review Focus

1. **A minimap2-only aggregate beside an on-disk BLAST TSV** (the `TestAggregateWinsHidesBlast` shape). The BLAST sub-tab shows the BLAST result in both interfaces and never "BLAST Not Run". Pinned in Task 2: `test_a_minimap2_only_aggregate_does_not_hide_blast`.
2. **A selected barcode with no validation results while others have them.** The page states that this sample has none and how many others do (V5), never "Waiting for validation results from the pipeline." Pinned in Task 2: `test_a_sample_without_results_is_stated_as_such`. Also Task 6: "a sample without results states the sample".
3. **A flextaxd/GTDB database.** A result keyed by the database taxid 4005020 is labelled with its own entry's name, the per-read route accepts that taxid, and no result is labelled through a raw taxid on a database whose taxids are not NCBI's (V7). Pinned in Task 2: `test_a_result_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`. Also Task 4: `test_the_reads_route_accepts_the_database_taxid`.
4. **A check that failed, and a check that examined reads and validated none.** They read Failed and Low Confidence, never No Data. "Failed" can be filtered and appears in the summary's failure line. Pinned in Task 2: `test_failed_and_examined_but_unvalidated_are_not_no_data`. Also Task 6: "the Failed filter shows only failed checks".
5. **A real-time run where a per-pair `blast.tsv` is rewritten in place and the aggregate is absent.**
   - The view changes with the next epoch (the parser's fingerprint covers `validation/blast/` and `validation/minimap2/`).
   - The React page refetches on `results.changed`, and so does an open per-read detail (V8).
   - The per-read parse memo does not serve the previous file.

   Pinned in Task 3: `test_a_rewritten_tsv_is_parsed_again`. Also Task 6: "results.changed refetches the summary and the open per-read detail". Also Task 9: `test_a_report_change_reaches_the_summary_within_3_s`.

## File Structure

```
docs/parity/validation.md                checklist (whole tab; Coverage and Consensus rows left out: plan 3f)
docs/parity/README.md, tests/test_parity_checklists.py   + status "left out: plan 3f"
nanometa_live/
  viewmodels/validation.py               ValidationRow, MethodSummary, Diagnosis, BatchState, ValidationView,
                                         gather_validation (memo), validation_csv, batch enumeration (moved)
  viewmodels/validation_reads.py         Histogram, ReadsPage, ReadsView, gather_reads (parse memo), reads_tsv
  api/validation.py, api/models/validation.py, api/app.py (wiring)
  app/tabs/validation_tab.py             BLAST callbacks render from the view; the store holds the view's JSON
  app/tabs/validation_render.py (new)    Dash rendering of the view's BLAST parts
  app/tabs/validation_tab_helpers.py, validation_status_helpers.py, app/layouts/validation_layout.py
                                         decisions move out; Dash-only rendering stays
scripts/dump_api_fixtures.py             + validation, validation_reads fixtures
scripts/perf/validation_request_time.py  serial wall-clock check
frontend/src/charts/BarChart.tsx         + range per bar, reference line
frontend/src/validation/                 ValidationPage, ValidationHeader, BatchControls, BlastSummary,
                                         BlastCards, MatchQualityChart, BlastTable, ReadDetail,
                                         words.ts, validation.css (+tests)
tests/test_viewmodels_validation.py, tests/test_viewmodels_validation_reads.py, tests/test_api_validation.py,
tests/test_validation_dual_rendering.py, tests/fixtures/validation_oracle/, tests/e2e/test_v2_validation.py
```

---

### Task 1: The Validation checklist

**Files:** Create `docs/parity/validation.md`; modify `docs/parity/README.md` and `tests/test_parity_checklists.py` (`FIXED_STATUSES` gains `left out: plan 3f`).

- [ ] **Step 1: Write the failing test.** A checklist row with status `left out: plan 3f` and a sentence of evidence is accepted. The same row with `left out: plan 3g` is refused. Run it; expected FAIL on the first case.
- [ ] **Step 2:** add the status to the fence and the README.
- [ ] **Step 3: Write the checklist** in the README's format (`page: Validation`, `dash_tab: validation-tab`, `state: in progress`, prefix `VAL-`). Check every row against the code: `validation_layout.py`, `validation_tab.py`, `validation_tab_helpers.py`, `validation_status_helpers.py`, `blast_validation_parser.py`, `blast_confidence.py`, `blast_detail_plots.py`. The rows:
  - one per visible element and per truthfulness rule of INV-C sections 2 to 7 for the shared parts and the BLAST sub-tab;
  - one per correction V1 to V9;
  - one per React colour correction (ruling 4);
  - `left out: plan 3f` for each Genome Coverage and Consensus element (summary, cards, selector, MAPQ filter, depth threshold, three plots, statistics and interpretation, conserved-region caveat, "View Coverage" jump, coverage export, consensus selector, statistics and FASTA download);
  - `not ported:` for AG Grid's column filters and the per-read table's column sort (rulings 3 and 5).
- [ ] **Step 4:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 5:** commit `docs(parity): the Validation checklist`.

---

### Task 2: The Validation view

**Files:**
- Create `nanometa_live/viewmodels/validation.py`, `tests/test_viewmodels_validation.py` and `tests/fixtures/validation_oracle/` (recorded first, see Step 1).
- Modify `validation_tab_helpers.py` (the batch enumeration and `_batch_ids_memo` move out; Dash helpers import them), the reset paths and `tests/test_cache_inventory.py`.

**Interfaces:**

```python
@dataclass(frozen=True)
class ValidationRow:
    key: str                         # f"{sample_id}|{taxid}|{method_class}", unique in the view
    sample_id: str; taxid: int; species: str; method: str      # blast | minimap2 | both
    method_class: str                # blast | minimap2 (the class _filter_by_method uses)
    status: str; status_rank: int    # confirmed|partial|low|no_data|failed; rank of sort_results_validated_first
    badge: str; explanation: str     # Dash's card words (validation_layout.py), from Python
    total_reads: int; validated_reads: int
    percent_validated: float; percent_validated_text: str
    identity_mean: Optional[float]; identity_min: Optional[float]; identity_max: Optional[float]
    identity_text: str; identity_range_text: str
    alignment_length_mean: Optional[float]; read_alignment: Optional[float]   # coverage_breadth (query)
    avg_mapq: Optional[float]; reference_accession: str; reference_length: Optional[int]
    genome_breadth: Optional[float]; coverage_concentrated: bool
    detail_text: str                 # the card's " | "-joined detail line
    errors: Tuple[str, ...]
    store: Mapping[str, Any]         # the slim dict Dash's coverage/consensus callbacks read; not in the API model (plan 3f removes it)
@dataclass(frozen=True)
class MethodSummary:                 # one per method class, from the rows (V1, V6)
    confirmed: int; partial: int; low: int; no_data: int; failed: int
    checks: int; species: int; reads_validated: int; reads_total: int
    reads_text: str; failed_text: Optional[str]; checks_text: str
@dataclass(frozen=True)
class Diagnosis:
    code: str; severity: str; title: str; headline: str; detail: str   # compute_validation_status + empty_state_view
@dataclass(frozen=True)
class BatchState:
    available: bool; mode: str; batch: Optional[str]
    options: Tuple[Tuple[str, str], ...]; overflow_text: Optional[str]  # cap 100, newest first
@dataclass(frozen=True)
class ValidationView:
    state: str; message: str         # ok | diagnostic | error
    sample: str; scope_text: str; criteria_text: str
    batch: BatchState
    diagnosis: Optional[Diagnosis]
    blast_state: str                 # results | not_run | none | sample_without_results (V5)
    blast_message: Optional[str]; blast_title: Optional[str]
    rows: Tuple[ValidationRow, ...]
    blast: MethodSummary; minimap2: MethodSummary
    status_filters: Tuple[Tuple[str, str], ...]                         # V2: words, incl. Failed
    sort_options: Tuple[Tuple[str, str], ...]
    reference_identity: float        # the 90% line, from the status rule's constant
def gather_validation(*, config, backend_status, sample: Optional[str], main_dir: Optional[str],
                      view_mode: str = "cumulative", batch: Optional[str] = None,
                      profile=None) -> ValidationView: ...                # memo; never raises
def validation_csv(view: ValidationView) -> str: ...                      # BLAST-class rows, Dash's columns
def enumerate_batch_ids(main_dir: str) -> Tuple[str, ...]: ...           # moved; memo wired into resets
def clear_validation_memo() -> None: ...
```

- [ ] **Step 1: Record the oracle, then write the failing tests.**
  - **Oracle first.** Before any Dash code changes, record into `tests/fixtures/validation_oracle/` what Dash shows today:
    - the store from `build_validation_store`;
    - the BLAST summary's texts, the empty-state title and message, and the card texts in their default sort;
    - the identity chart's x, y, ranges and colours;
    - the table's rows.

    Record these over the synthetic tree (`generate_all_synthetic_data`), the same tree filtered to each sample, the batch view of batch "1", a disabled configuration, a missing folder, `validation_method: minimap2` with no BLAST rows, a minimap2-only aggregate beside a BLAST TSV, a tree with a failed TSV and one with an on-demand result superseding a pipeline result. Commit it on its own.
  - **Tests:**
    - `test_the_view_states_what_dash_shows`: against the oracle, except the rows marked as corrections;
    - `test_rows_come_from_the_shared_parser` (a patched `get_validation_parser` sees every call; no other validation file is opened);
    - `test_a_minimap2_only_aggregate_does_not_hide_blast` (Review Focus 1);
    - `test_a_sample_without_results_is_stated_as_such` (V5, Review Focus 2);
    - `test_failed_and_examined_but_unvalidated_are_not_no_data` (Review Focus 4);
    - `test_the_summary_counts_checks_and_species` (V1);
    - `test_the_status_filters_are_words_and_offer_failed` (V2);
    - `test_the_run_wide_summary_is_not_sent` (V6);
    - `test_a_result_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database` (V7; if it passes before any change, record that the rule held);
    - `test_on_demand_supersedes_the_pipeline_result`;
    - `test_the_batch_view_lists_at_most_100_newest_first_and_states_the_rest`;
    - `test_the_batch_memo_is_reset_by_both_paths` (V9);
    - `test_scope_and_criteria_texts_are_dashs`;
    - `test_a_view_is_memoised_only_when_ok`;
    - `test_one_build_per_key`;
    - `test_concurrent_first_readers_build_once`;
    - `test_a_hit_does_not_wait_behind_another_keys_build`;
    - `test_older_epochs_are_dropped`;
    - `test_memo_is_reset_by_both_paths`;
    - `test_a_parser_failure_is_the_error_state_logged_once`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. `compute_validation_status` and `empty_state_view` stay in `validation_status_helpers.py` (stdlib only) and are called by the view. Functions in the code-size baseline must not grow.
- [ ] **Step 4:** run with `tests/test_validation_*.py tests/test_blast_validation_parser.py tests/test_cache_inventory.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commits `test(validation): Dash's Validation tab recorded as an oracle` and `feat(viewmodels): the Validation view; sample-scoped states, check counts and status words stated`.

---

### Task 3: The per-read view

**Files:** Create `nanometa_live/viewmodels/validation_reads.py` and `tests/test_viewmodels_validation_reads.py`; modify the reset paths and the inventory.

**Interfaces:**

```python
@dataclass(frozen=True)
class Histogram:
    title: str; x_label: str; edges: Tuple[float, ...]; counts: Tuple[int, ...]   # 30 bins, all reads
@dataclass(frozen=True)
class ReadsPage:
    offset: int; limit: int; total: int; rows: Tuple[Mapping[str, Any], ...]     # best hit per read, by bitscore
@dataclass(frozen=True)
class ReadsView:
    state: str; message: str         # ok | no_reads | error
    key: str; species: str
    confidence_level: str; confidence_score: float; confidence_reasons: Tuple[str, ...]   # V3
    histograms: Tuple[Histogram, Histogram, Histogram]
    top_subjects: Tuple[Mapping[str, Any], ...]
    page: ReadsPage
    sampled_note: Optional[str]      # Dash's note when the table is a cut
def gather_reads(*, row: ValidationRow, main_dir: str, offset: int = 0) -> ReadsView: ...
def reads_tsv(*, row: ValidationRow, main_dir: str) -> str: ...                  # every read's best hit (V4)
```

`gather_reads` parses through `parse_blast_per_read` (the TSV that `_blast_tsv_path` names), memoised per file version. The confidence is `classification_confidence` fed the row's identity, the read count, and the row's `genome_breadth` and `coverage_concentrated` (V3).

- [ ] **Step 1: Write the failing tests:**
  - `test_the_histograms_have_30_bins_over_all_reads`;
  - `test_the_page_is_dashs_order_and_size`;
  - `test_the_confidence_never_uses_query_coverage` (V3: a row with `coverage_breadth` 0.95 and `genome_breadth` 0.02 states narrow reference coverage; one without `genome_breadth` states that reference coverage was not measured);
  - `test_the_export_holds_every_read` (V4, at 6,000 reads);
  - `test_a_rewritten_tsv_is_parsed_again` (Review Focus 5);
  - `test_an_unchanged_tsv_is_parsed_once`;
  - `test_a_missing_or_unreadable_tsv_is_a_state`;
  - `test_memo_is_reset_by_both_paths`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_blast_per_read_parser.py tests/test_blast_confidence.py tests/test_cache_inventory.py -o addopts=""`.
- [ ] **Step 5:** commit `feat(viewmodels): the per-read view; the confidence call weighs measured reference coverage`.

---

### Task 4: Validation routes, exports and fixtures

**Files:**
- Create `nanometa_live/api/validation.py`, `nanometa_live/api/models/validation.py`, `tests/test_api_validation.py` and `scripts/perf/validation_request_time.py`.
- Modify `api/app.py`, `api/models/__init__.py`, `scripts/dump_api_fixtures.py`, `tests/test_api_fixtures.py` (registration), the generated schema, types and fixtures.

**Interfaces:**
- `ValidationResponse(epoch, results_dir, view)` and `ValidationReadsResponse(epoch, results_dir, reads)`, each with `from_view`.
- `has_output` is not used: validation has its own states.
- Query text is read raw (`request.query_params.getlist`) and normalised in Python, as `api/taxonomy.py` does.
- Exports:
  - `Content-Disposition: attachment; filename="blast_validation_<sample or all_samples>.csv"`;
  - `filename="<sample>_taxid<taxid>_per_read.tsv"`;
  - names made safe as `api/qc.py` does.

- [ ] **Step 1: Write the failing tests:**
  - one per route for each state;
  - `test_unknown_sample_is_404_and_calls_no_parser`;
  - `test_a_taxid_not_in_the_samples_results_is_404_and_opens_no_file`;
  - `test_the_reads_route_accepts_the_database_taxid` (Review Focus 3);
  - `test_a_malformed_query_is_never_an_error`;
  - `test_one_snapshot_per_response`;
  - `test_routes_add_nothing_to_the_tick`;
  - `test_payload_budgets` (`/validation` at 129 x 24 at most 1,000,000 bytes, size printed; a reads page at most 32,000);
  - `test_a_memo_hit_does_bounded_work` (no parse, no file opened);
  - `test_a_view_that_cannot_be_serialised_is_the_error_state`;
  - `test_the_same_failure_is_logged_once`;
  - `test_the_exports_are_the_views`;
  - fixtures `validation.*`: populated, one sample, batch, disabled, no folder, no species, missing databases, running real time, waiting, BLAST not run, sample without results, failed, error;
  - fixtures `validation_reads.*`: ok, sampled, no reads, error.
  - The serial script: median of 20 memo hits at 129 x 24 under 10 ms; it also prints the first build time and the first per-read parse of a 50,000-read TSV.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; regenerate the schema, types and fixtures.
- [ ] **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py tests/test_server_composition.py`, `npm --prefix frontend run check:api` and the serial script.
- [ ] **Step 5:** commit `feat(api): the Validation routes and exports`.

---

### Task 5: Bar ranges and a reference line

**Files:** Modify `frontend/src/charts/BarChart.tsx`, `charts.css` and `charts.test.tsx`.

**Interfaces:** `BarChart` gains:
- `ranges?: readonly ({ low: number; high: number } | null)[]`, aligned with `bars`;
- `reference?: { value: number; label: string }`;
- an optional `tone: 'neutral' | 'caution'` on each bar, set by the caller from the API's data. The component decides no threshold itself.

- [ ] **Step 1: Write the failing tests** (plain `it(` titles):
  - "draws a range for each bar that has one and none for null";
  - "draws the reference line with its label";
  - "a caution bar is amber and states its value";
  - "the ranges are in the accessible table";
  - "uses no red or green".
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run `typecheck`, `lint`, `test` and `size` (QC chunk within its budget).
- [ ] **Step 5:** commit `feat(frontend): bar ranges and a reference line`.

---

### Task 6: The Validation page: header, view, states, summary and cards

**Files:**
- Create in `frontend/src/validation/`: `ValidationPage.tsx`, `ValidationHeader.tsx`, `BatchControls.tsx`, `BlastSummary.tsx`, `BlastCards.tsx`, `words.ts`, `validation.css`, with tests.
- Modify `frontend/src/router.tsx` (lazy `/validation`; settings in the URL as literal text), the navigation and its test, `api/keys.ts`, `queries.ts`, `events.ts`, `frontend/scripts/check-bundle-size.mjs` (the route budget) and `tests/test_frontend_words_match_dash.py`.
- Create `tests/e2e/test_v2_validation.py`.

**Interfaces:**
- `INVALIDATES`: `results.changed`, `config.changed`, `samples.changed` and `run.status` invalidate `keys.validationAll`. `run.status` is needed because a diagnosis depends on whether a run is active; a memo hit costs milliseconds.
- The sub-tab row shows "Sequence Matching" as the current tab, and "Genome Coverage" and "Consensus" as entries that exist only in the current interface (ruling 1).

- [ ] **Step 1: Write the failing tests:**
  - "shows the heading, the introduction, the banner and the help card in Dash's words, and the scope and criteria lines the API sends";
  - "each diagnosis shows its title, headline and detail, never red";
  - "BLAST Not Run and No BLAST Results show the API's sentences";
  - "a sample without results states the sample" (Review Focus 2);
  - "the summary shows the counts, the checks and species line, the reads line and the failure line verbatim" (V1);
  - "the cards show at most 30 until Show all";
  - "the card filter offers the status words and Failed" (V2);
  - "the Failed filter shows only failed checks" (Review Focus 4);
  - "sorts the cards by status rank then the chosen number, locally";
  - "a confirmed card is not green; a low-confidence card is amber with its word and icon" (ruling 4);
  - "the batch controls appear only when batches exist, write the URL and show the overflow sentence";
  - "a new sample starts from loading";
  - "results.changed refetches the summary";
  - "run.status refetches a diagnosis";
  - "the export link names the sample";
  - "Genome Coverage and Consensus are marked as in the current interface";
  - the words fence fails on a planted uncited entry.
  - Browser: `test_validation_page_loads_with_no_external_request` and axe in both schemes.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement in the Dash tab's order; set the route chunk budget by the rule in Global Constraints.
- [ ] **Step 4:** run the frontend gates and `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): the Validation page's states, summary and result cards`.

---

### Task 7: The Validation page: match quality, the results table and the per-read detail

**Files:** Create `frontend/src/validation/MatchQualityChart.tsx`, `BlastTable.tsx` and `ReadDetail.tsx`, with tests; modify `ValidationPage.tsx`, `words.ts` and `tests/e2e/test_v2_validation.py`.

- [ ] **Step 1: Write the failing tests:**
  - "the chart draws one bar per BLAST result with a positive identity, its range and the reference line, labelled by species and sample";
  - "a result below the reference line is a caution bar";
  - "the chart says why it is empty, in the API's words";
  - "the table has Dash's columns and sorts as numbers, not measured last";
  - "pages at 25 with 10, 25, 50 and 100 offered";
  - "the per-read selector lists BLAST results grouped by sample";
  - "the detail shows the confidence level, score and reasons verbatim";
  - "the three histograms are drawn from the API's bins";
  - "the per-read table shows one page and asks for the next";
  - "the sampled note is the API's";
  - "the reads export link names the organism";
  - "each section renders and requests only when opened";
  - "results.changed refetches the summary and the open per-read detail" (V8, Review Focus 5).
  - Browser: `test_sections_request_once_when_opened`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the frontend gates and the e2e suite.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): match quality, the results table and the per-read detail`.

---

### Task 8: Dash's BLAST sub-tab renders from the view

**Files:**
- Create `nanometa_live/app/tabs/validation_render.py` and `tests/test_validation_dual_rendering.py`.
- Modify `validation_tab.py`:
  - `load_validation_data` stores the view's JSON;
  - the scope note, the batch selector, the BLAST summary, the empty state, the cards, the chart, the table, the detail selector, the detail and both BLAST exports render from the view;
  - the coverage and consensus callbacks are untouched.
- Modify `validation_tab_helpers.py`, `validation_layout.py` and `validation_status_helpers.py`: the decisions that moved are removed, and Dash-only rendering stays.

- [ ] **Step 1: Write the failing tests**, in the form of `tests/test_qc_dual_rendering.py`:
  - `test_dash_states_what_the_api_states` (for each oracle tree, Dash's summary, empty state, card texts, chart data and table rows equal the API's view);
  - `test_the_corrections_reach_dash` (V1 to V7 and V9);
  - `test_the_coverage_and_consensus_callbacks_are_unchanged` (they still read the store's rows; the oracle's coverage cards and selector options are unchanged);
  - `test_the_blast_callbacks_call_the_view_and_no_parser` (the parser and the TSV reader patched to raise in `validation_tab`'s namespace);
  - `test_the_store_gate_still_skips_a_redundant_tick` (`tests/test_validation_store_selfheal.py` unedited).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Dash keeps its own colours (ruling 4 is React only). Existing tests are unedited except patch targets of moved names and tests of removed code, each listed in the report.
- [ ] **Step 4:** run the full suite, the code-size and per-poll gates, the frontend gates, the e2e suite, and the smoke-test skill's tab check of the Validation tab with all three sub-tabs (no callback exception, clean console).
- [ ] **Step 5:** commit `feat(validation): the Dash BLAST sub-tab renders from the view`.

---

### Task 9: Catalogue entries and browser tests at scale

**Files:** Modify `frontend/src/catalogue/entries.tsx` and its test, `tests/e2e/conftest.py` (a fixture `dataset_validation_129x24` from `scripts/perf/fixtures.py` `FixtureSpec`, without changing existing fixtures) and `tests/e2e/test_v2_validation.py`.

- [ ] **Step 1: Write the failing tests:**
  - catalogue entries for every validation fixture and each component in its states, marked as example data;
  - `test_validation_dom_budget` (at most 3,000 with sections closed and 3,500 with the table and the per-read detail open; no skeleton left; count unchanged over 1 s);
  - `test_a_report_change_reaches_the_summary_within_3_s` (synthetic tree, run active, a per-pair TSV rewritten);
  - `test_filter_and_sort_redraw_within_100_ms_without_a_request`;
  - `test_payload_budgets_in_the_browser`;
  - `test_requests_per_run_status`;
  - `test_the_exports_download`;
  - axe and no external requests in both schemes with every section open.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the e2e suite twice, the frontend gates and `scripts/capture_catalogue.py`.
- [ ] **Step 5:** commit `test(e2e): the Validation page at 129 x 24; catalogue entries`.

---

### Task 10: Documentation, the finished checklist, measurements

**Files:**
- Modify `docs/parity/validation.md`: `state: in progress` stays, because the plan 3f rows remain; every row this plan owns is settled.
- Modify `docs/api-reference.md`, `docs/developer-guide.md`, `frontend/README.md`, `CLAUDE.md` and `CHANGELOG.md`.
- Create `docs/audit/react-validation-phase3e-2026-11-30.md`.

- [ ] **Step 1:** settle every row this plan owns, with tests (the smallest missing test, shown failing first). No row of this plan stays `open`. `tests/test_parity_checklists.py` passes.
- [ ] **Step 2:** write the note, in the sections of plan 3d's note:
  - every budget with its bound, figure, method, date, load average, repetitions and source;
  - the corrections, and V7's outcome;
  - the defects found in the Dash tab;
  - the rulings;
  - the open questions below.
- [ ] **Step 3:** update CLAUDE.md, section "API and state hub", with the rules this plan established, each with its test:
  - Validation decided in `viewmodels/validation*.py`;
  - results only through the shared parser;
  - the two memos and what they keep;
  - the store holding the view's JSON until plan 3f;
  - V1 to V9.

  Add the known limits: the per-read table's server paging; no column filters; the coverage and consensus sub-tabs still in Dash only.
- [ ] **Step 4:** run every gate: full suite, code-size, per-poll, fixtures check, frontend gates, e2e, the wheel with `NANOMETA_REQUIRE_FRONTEND=1`, and the serial scripts. Record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Validation rows of plan 3e` and `docs: the Validation page (BLAST)`.

---

## Open questions for the project owner

These are recorded here and in the note. The plan answers none of them.

1. **Three validation vocabularies.** The Validation tab says Confirmed / Partial / Low Confidence / No Data / Failed. The Dashboard's alert cards say Validated / Partial / Not validated / Validation failed / Pending (`validation_badge_text`). The Organisms badge says BLAST Verified / Partial Match / Low Match / Not Verified, by a different rule (`core/utils/validation_levels.py`). Should one vocabulary and one rule hold?
2. **The 90% identity line.** The status rule's identity floor (90%, `determine_status`) and the BLAST hit filter (`validation_identity_threshold`, also 90 by default, sent to the pipeline) are separate settings. The chart's line and the criteria text follow the first. Should a changed `validation_identity_threshold` move either?
3. **A confirmed select agent's colour.** React draws Confirmed neutral-strong, because green is reserved for ALL CLEAR (ruling 4); Dash draws it green. Which should hold in the interface that becomes the default?
4. **The per-read table.** It pages on the server with no column sort (ruling 3). Is sorting 5,000 reads by identity in the browser needed?
