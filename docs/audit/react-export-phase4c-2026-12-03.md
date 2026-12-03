# Export from /v2 (Phase 4c): report export, QC plot files and Taxonomy file, checklist and measurements, 2026-12-03

Verification of the work planned in
`docs/superpowers/plans/2026-12-03-react-migration-phase4c-export.md`
(Task 8), on the local branch `feat/react-migration-phase4c`, created from
`feat/react-migration-phase1` at `4a54dd86`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each with its
own review; the ledger and the task reports are kept in the plan workspace
(`.superpowers/sdd/2026-12-03-react-migration-phase4c-export/`, outside the
tracked files). "Ledger" is `progress.md` there; "Task N report" is
`task-N-report.md`. This note states what was built, measured and not
measured; it does not declare a review passed, and the project owner has not
reviewed it.

## Outcome

An operator can produce the exported report from `/v2`: the Dashboard has an
Export Results button and dialog (folder typed or chosen with the folder
dialog of plan 4b, "Include raw data files", Generate, a progress text and
percent from a job, Cancel, a final sentence and a download of
`report.html`). The Quality Control page saves the four plots as PNG files
made in the browser, and the Taxonomy page saves the drawn chart as one
standalone HTML file. The Phase 4 exit criterion's "exported" is met for
`/v2` alone (`tests/e2e/test_v2_export.py::test_a_run_is_exported_from_v2_alone`:
Start, Stop, export with raw files, download, from the page only, with a fake
workflow that writes a results tree). Acknowledge and Dismiss stay in plan
4f, the Watchlist YAML download in plan 4d.

Built:

- `core/export/report_generator.py`, `report_inputs.py`, `raw_copy.py`,
  `report_folder.py`: the generator takes its watchlist (`WatchlistInput`)
  instead of loading one, writes a new subfolder per export and can be
  cancelled (Task 2; the split was forced by the 800-line code-size gate).
- `api/jobs.py`, `api/exports.py`, `api/export_registry.py`,
  `api/models/exports.py`: cancellable jobs, `POST /exports`,
  `GET /exports/defaults`, `GET /exports/{id}`, `GET /exports/{id}/report.html`,
  `POST /jobs/{id}/cancel` (Task 3).
- `GET /taxonomy/export.html` and the sample form (Task 4), and the shared
  `export_dir_refusal` for Dash's two chart exports.
- React: `dashboard/ExportDialog.tsx`, `components/FolderDialog.tsx` (moved
  from the Configuration page), `qc/ExportPlots.tsx`, `qc/plotFiles.ts`,
  `charts/savePng.ts`, the Taxonomy Export link (Tasks 5 and 6).
- Seven browser tests (`tests/e2e/test_v2_export.py`, Task 7), which also
  found and fixed a defect of the export dialog (Escape closed both dialogs
  when the folder browser was stacked on it).
- `docs/parity/export.md`, complete (29 rows; see below).

## Corrections (both interfaces unless marked)

- **E1** The report never screens with an unloaded watchlist without
  saying so, and it screens the watchlist the Dashboard's verdict screens
  (decisions D5, D8, D9). A failed load or a failed screen reads NOT SCREENED
  with the reason beside it, also under PIPELINE ERROR; the `/v2` outcome,
  Dash's message, the run-end report's log and the `nanometa-report` exit
  status (1, after writing) state it. The review of Task 2 found that
  Dash's first version read the per-tab `watchlist-entries-snapshot` Store,
  which follows only that tab's edits, so a report could disagree with the
  banner (ruling 4): the main-process gate now writes the live manager's
  entries into the `export-request` Store at the click.
- **E2** Dash's Taxonomy export refuses a page from another computer and
  writes only inside the results folder, as the QC export does; both use
  `export_dir_refusal`, which refuses when no results folder is open (ruling
  8). The remote-refusal fence knows `write_html` and `write_image`.
- **E3** Dash's Export Results writes a new `nanometa_report_<stamp>`
  subfolder (D1).
- The raw copy no longer reports a full or read-only destination as a
  partial omission with a complete export; it fails the export and removes
  what was written (Task 3; this also changes Dash).

## Rulings recorded in the ledger

1. The PNG function is split into `prepareSvgForExport` (unit-tested; jsdom
   has no canvas) and the canvas draw (checked in Chromium).
2. `generate(..., new_subfolder=True)`; the run-end report and the command
   pass False (the Reports page globs `<results>/report`).
3. The code-size failure in `qc_tab.py` came from an earlier commit and was
   fixed in a separate small task (T2b).
4. Dash's export screens the live manager at the click, not the tab's Store.
5. `nanometa-report` keeps writing into the `--output` folder named, with no
   subfolder.
6. The export registry outlives runs (D10 over the plan's reset wiring).
7. A job outcome carries no path and only an exception's type; the detail is
   on the loopback-only `GET /exports/{id}`.
8. Containment is refused, not skipped, when no results folder resolves.

## Parity checklist

`docs/parity/export.md` is `complete`: 29 rows. Ported: EXP-01 to 03, 05,
08, 13, 14, 17, 20 to 26 (EXP-20 to 26 were ported in earlier plans). Ported
with correction: EXP-04, 06, 09, 10, 15, 16, 18, 19, 27, 28. Added in React:
EXP-11, 12. Not ported: EXP-07 (the export watchdog guards a Dash worker
process that can die; a `/v2` export is a job of the server's own manager,
which ends every job), EXP-29 (plan 4d). The three review minors of Task 1
were applied (EXP-09 names the gate, EXP-29 lists `watchlist_layout.py`,
EXP-11 and 12 separate the Dash fact from the `/v2` behaviour).
`tests/test_parity_checklists.py` passes.

## Measurements

Machine: macOS arm64, 11 CPUs, 18 GB, headless Chromium under Playwright,
other projects' jobs running (1-minute load average 4.5 to 6.0 during the
measurements; the full suite itself raised it to 26). One run each of the
sequences below; these are single measurements, not a distribution. A
scratch test (not committed) used the e2e rig of Task 7 (real
`BackendManager`, fake workflow, real `ReportGenerator`).

Export of a synthetic results tree of 24 samples (`generate_test_dataset`,
PATHOGEN_DETECTED, 74 files, 60 kB), POST to a finished job (wall time of the
job as `/exports/{id}` reads it; the POST itself answered in 63 to 225 ms;
job events counted in the browser's event stream):

| Raw files | Wall time | Output size | `job.progress` events |
|---|---|---|---|
| included | 0.28 to 0.44 s (3 runs) | 5.41 MB | 1 |
| not included | 0.26 to 0.28 s (2 runs) | 5.35 MB | 1 |

The report itself (5.35 MB, mostly the inlined plotly.js) dominates; the
tree is small. With 20,000 further files of 2 kB (41 MB) under `multiqc/`,
24 samples:

| Raw files | Wall time | Output size | Events |
|---|---|---|---|
| included | 9.12 s and 7.43 s | 46.4 MB | 19 and 16 `job.progress` (about 2.1 per second) |
| not included | 0.42 s and 0.34 s | 5.35 MB | 2 |

The event rate follows the 250 ms throttle (the last text of a burst is
included); it is below 4 per second in every run. The POST answered within
the 200 ms budget in every run but one (225 ms at load 5.4, the first call
after the page loaded); `tests/test_api_exports.py::test_routes_answer_within_200_ms`
pins the budget with a blocking job, and Task 4 measured the Taxonomy file at
13.2 to 14.5 ms warm.

QC PNG export in Chromium, 24-sample tree, the charts section closed at the
click (so it opens first): from the click on Export to the fourth download
0.371 to 0.375 s in three runs (load 5.0); the four downloads arrive within
4 ms of each other. The images are 1400 by 948 pixels, white at the corner in
the dark scheme, with 3.3%, 3.3%, 42.0% and 29.6% of pixels painted
(`test_qc_plots_and_the_taxonomy_file_download`).

## Gates (2026-12-03, head before this commit `317c798d`)

| Gate | Result |
|---|---|
| `conda run -n nf-core python -m pytest -q -p no:cacheprovider` | 8606 passed, 269 skipped, 5 xfailed (171.5 s; baseline 8532 / 263 / 5) |
| `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2` | 94 files, 821 tests passed |
| `npm --prefix frontend run lint` | clean |
| `npm --prefix frontend run typecheck` | clean |
| `npm --prefix frontend run build` | built (the usual chunk-size notice for plotly) |
| `npm --prefix frontend run size` | initial JavaScript 194.8 kB gzip (budget 250), CSS 40.9 kB (60), QC 13.8 kB (20), Validation 15.8 kB (20), Configuration 7.5 kB (25), Taxonomy 406.3 kB (425) |
| `npm --prefix frontend run check:api` | schema matches `docs/api/openapi-v1.json` |
| `scripts/check_code_size.py` | no new violations |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_export.py`, `test_v2_run_control.py`, `test_v2_configuration.py` | 32 passed (300.2 s) |
| `tests/test_parity_checklists.py` | 26 passed (also in the full run) |

## What was not measured

- A desktop Chrome, Firefox or Safari download of the four PNGs (the
  multiple-download prompt), a real network peer, a real Nextflow run, a
  field laptop, Linux.
- An export of a real-size run (tens of GB of raw files) or of 96 samples.
- The effect of a cancel at the very end of a copy on a very fast disk.

Known limits are in CLAUDE.md, "Known limits of Phase 4c".
