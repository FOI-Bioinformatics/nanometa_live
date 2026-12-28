# React Migration Phase 4c: Export (design)

Date: 2026-12-03. Programme spec: `docs/superpowers/specs/2026-11-26-react-migration.md`
(Phase 4 exit criterion: "A run can be configured, started, stopped, continued and exported
from `/v2` alone"). Builds on plans 4a (jobs, write guard, run control) and 4b (configuration
service, folder dialog). Phase 4 order confirmed by the project owner on 2026-12-03: 4c Export,
4d Watchlist, 4e Preparation and Deployment, 4f on-demand validation with Acknowledge and
Dismiss.

## Intent

An operator can produce the run's exported report from the React interface, and save the
two chart exports Dash offers, without opening Dash. 4c completes the Phase 4 work needed
for the exit criterion's "exported"; Acknowledge and Dismiss stay in 4f.

## What exists

- **Already in React** (plain download links on read-only GET routes): Organisms
  txt/csv/xlsx, QC CSV, Validation BLAST CSV, coverage CSV, per-read TSV, consensus FASTA.
  Not changed by this plan.
- **Dash only, in scope:**
  1. *Export Results* (Dashboard): `ReportGenerator.generate(output_dir, include_raw,
     progress_cb)` writes `report.html`, `summary.json`, `metadata.json` and, optionally,
     `raw/<subdir>/` copies (capped by `export_max_raw_bytes`, 5 GiB default) into an
     operator-typed folder. Background worker with staged progress (5/10/60/85/95/100 %),
     Cancel, a watchdog, mid-run allowed (the report states an interim snapshot).
  2. *QC Export Plots*: four PNGs written on the server by kaleido from the Dash figures.
  3. *Taxonomy Export*: the figure written as one HTML file on the server.
- **Machinery to reuse:** `JobManager` (`api/jobs.py`: submit, `job.progress`, `job.done`,
  `GET /jobs/{id}`), `require_write` and `require_local_read` (`api/write_guard.py`), the
  run-control route pattern (`api/run_control.py`: 202 with a job, 409 refusal, 403 guard,
  never 422/500), the 4b folder dialog (`GET /config/folders`, `FolderDialog.tsx`), the
  confined file walk (`reports_loader.open_file_beneath`), `find_local_plotly_js`.

## Goals

1. **Export Results from `/v2`.** A button on the Dashboard page opens a dialog: the
   destination folder (typed, or picked with the 4b folder dialog; default
   `<results>/reports`), "Include raw result files" (default on, as Dash), Generate.
   Generate is a guarded write route that starts a job; the dialog shows the job's stage
   text and percent and a Cancel; at the end it states where the report was written and
   offers **Download report.html** (decision: both a folder and a download, owner
   2026-12-03, option C).
2. **QC Export Plots from `/v2`** as browser downloads: the four charts on the page saved as
   PNG files made in the browser from the drawn SVG charts (owner 2026-12-03, option A).
   Nothing is written on the server.
3. **Taxonomy Export from `/v2`** as a browser download: one standalone HTML file of the
   chart as currently drawn (the applied settings), with plotly inlined so it opens
   offline, built by the server on a read-only GET route like the CSV exports (owner
   2026-12-03, option A).
4. **Both interfaces state the same report.** The report is built by one function from the
   configuration service's configuration and the hub's results folder for the API, so a
   `/v2` export and a Dash export of the same run and settings give the same
   `summary.json` (except timestamps and output paths).

## Non-goals

- Acknowledge, Dismiss, Refresh (plan 4f). The Watchlist YAML download (plan 4d).
- A zip of the report folder, or downloading raw copies through the browser.
- Changing what the report says (template, charts, screening), beyond the corrections
  below.
- Chart zoom/pan; image download of other React charts.

## Anti-goals (a failure even if it works)

- A report that reads NO WATCHED ORGANISMS DETECTED or NOT SCREENED because the watchlist
  was not loaded in the process that built it (the generator swallows the load failure
  today and screens nothing without saying why). An export must never claim a screen it did not make, nor hide why it made none.
- A write to an arbitrary folder from a page on another computer, or a download route that
  serves files from an operator folder to another computer.
- An export that silently overwrites an earlier report.
- A long export whose Cancel does nothing, or a job that stays "running" for ever.
- An offline machine whose exported HTML (report or taxonomy) tries to load plotly from a
  CDN.

## Constraints

- Every write route takes `require_write` (loopback, token cookie, Origin, Host) and answers
  within 200 ms; long work is a job. No route answers 422 or 500. Nothing added to a hub
  tick.
- The API process and Dash share one process (Dash is mounted in the FastAPI app); the
  watchlist manager singleton is the one Dash loaded, but the export must not rely on
  that: it loads or verifies the watchlist itself (see corrections).
- Words decided once in Python and sent as data; React's fixed words reproduce Dash and cite
  it (`words.ts` fence). Modest scientific language.
- No new Python or npm dependency (no kaleido on the `/v2` path, no image library in the
  browser beyond the platform's canvas).
- C14 (owner 2026-12-03): a page from another computer can look but not change anything.

## Decisions (owner)

- Destination: a folder on this computer plus a download of its `report.html` (C).
- Chart exports: browser downloads (A).
- Mid-run export stays allowed, as in Dash; the report's existing interim-snapshot wording
  applies (no new decision needed; stated here as carried).

## Decisions (mine, for the owner to check)

1. **Each export writes into a new timestamped subfolder** of the chosen folder:
   `<chosen>/nanometa_report_<YYYY-MM-DD_HH-MM-SS>/`, so a second export never overwrites
   the first (anti-goal). Dash wrote directly into the chosen folder; Dash's export takes
   the same rule so both interfaces write the same layout. The automatic run-end report
   (`backend_manager`, `<outdir>/report`) is unchanged.
2. **The destination may be any folder on this computer** the server can create or write,
   as in Dash (USB sticks included); the write guard already restricts the route to this
   machine. The route checks it before the job starts (exists or can be created, is a
   folder, is writable) and refuses with a sentence otherwise.
3. **Cancel is cooperative**: the job stops at the next stage boundary or the next raw file
   copied, removes the partly written subfolder, and ends as cancelled with a sentence.
   This needs a cancel request on `JobManager` (`POST /jobs/{id}/cancel`, guarded) that
   other job kinds may ignore. One export at a time: a second Generate while one runs is
   refused with a sentence naming the running one.
4. **The report download** is `GET /exports/{export_id}/report.html` (decision 10):
   `require_local_read` (this machine only, since the folder is the operator's), the file
   opened through the confined walk beneath the export's recorded subfolder, served with the
   report files' sandbox CSP and nosniff as an attachment. After a server restart the
   export is unknown and the link is gone (the file stays on disk, and the dialog's final
   sentence names its path).
5. **The watchlist is handed to the generator** by its caller, never self-loaded behind a
   swallowed exception (decisions 8 and 9; correction E1).
6. **Taxonomy HTML** comes from `GET /taxonomy/export.html` and
   `/samples/{sample}/taxonomy/export.html` with the page's query (normalised exactly as
   `/taxonomy`); it decorates the figure for a standalone file (title, caption, legend, as
   Dash's `decorate_figure`), inlines plotly from `find_local_plotly_js` (never a CDN; if no
   local bundle exists the answer is a 404 sentence, not a broken file), file name
   `taxonomy_<view>_<sample>_<stamp>.html`. Read-only, so not guarded beyond what `/taxonomy`
   takes.
7. **QC PNGs** are made in the browser from the drawn SVG with computed styles inlined,
   on a white background in the light scheme whatever the page's scheme, at 2x pixel
   density, one file per chart: `<base>_{cumul_reads,cumul_bp,batch_reads,batch_bp}_<stamp>.png`
   as Dash names them, base defaulting to `qc_plots`. Charts not measured (gaps, the C1
   Kraken2-only base pairs) are saved as drawn, with their own "not measured" text.

8. **The watchlist the report screens is the one the Dashboard's verdict screens**: the
   live watchlist manager's active entries (the hub's verdict reads the same singleton).
   The API passes them from the process's manager; Dash's export worker takes them from the
   `watchlist-entries-snapshot` Store (the sanctioned worker pattern in CLAUDE.md), not from
   the tab's slim `app-config` copy. The configuration service's watchlist block is not
   used, because watchlist edits reach it only in plan 4d and it can lag the manager.
   Goal 4's equality test compares the two interfaces with the same manager state.
9. **A failed watchlist load is stated, not hidden** (E1's form, every caller: the `/v2`
   job, Dash's export, the automatic run-end report and the `nanometa-report` CLI). The
   generator receives either entries or a load failure; on a failure the report reads NOT
   SCREENED (the template's existing branch, so the decision banner never claims a screen)
   and states the reason beside it; the `/v2` job's outcome and Dash's final message say
   the report was written without a screen and why; the CLI exits with status 1 after
   writing. No caller skips the report.
10. **The download lives as long as the process**, not as long as the job record (which
    `JobManager` drops after 10 minutes): exports are kept in a small in-process registry
    keyed by an export id (at most 20, oldest dropped, wired into both reset paths), and the
    route is `GET /exports/{export_id}/report.html`.
11. **The downloaded `report.html` is the folder's file, unchanged.** Its links to pipeline
    reports and raw copies are relative to the folder and do not work in a downloaded copy;
    the dialog's final sentence says so and names the folder ("Links to the pipeline reports
    and raw files work from the report in <folder>."). No second render path.
12. **One export at a time applies to `/v2` exports** (the API's job manager). Dash's export
    runs in a worker process the job manager cannot see; it keeps its own running state.
    Two exports started in the same second from the two interfaces cannot collide: the
    subfolder name takes a `_2`, `_3` suffix when it exists. Dash's Cancel still ends its
    worker by killing it, which leaves the partial subfolder (a recorded limit); `/v2`'s
    cooperative Cancel removes it.

## Corrections (both interfaces unless marked)

- **E1** The report never screens with an unloaded watchlist without saying so; it screens
  the Dashboard's watchlist (decisions 5, 8, 9).
- **E2** Dash's Taxonomy export refuses a page from another computer (C14 gap found while
  scoping this plan: `export_classification_plot` writes a file and has no refusal and no
  folder confinement; the remote-refusal fence did not list `write_html`). It is confined
  as QC's export is (inside the results folder), and the fence learns `write_html` and
  `write_image`.
- **E3** Dash's Export Results writes the timestamped subfolder (decision 1).

## Approaches considered

- **Job route + dialog on the Dashboard (chosen).** Reuses 4a's job machinery and 4b's
  folder dialog; progress and outcome come through `job.progress`/`job.done`.
- *A synchronous route returning the report file.* Rejected: raw copies take minutes, and
  the route must answer within 200 ms.
- *Server-written chart files as jobs.* Rejected by the owner (option B): two more write
  routes and folder checks for small files.

## What is left to the builder

Exact model and field names; the dialog layout (Mantine modal, as run control's);
where the PNG serialisation lives (`frontend/src/charts/`); how cancel is threaded through
`ReportGenerator` (a check in `progress_cb` and in the raw copy loop is the expected shape);
the parity checklist rows (`docs/parity/export.md`, every Dash export control: ported,
ported with correction, or not ported with its reason); browser tests at the exit
criterion (an export from `/v2` with a fake results tree, the download, Cancel, a refusal
from a LAN peer, an offline export with no CDN reference, the PNG and HTML downloads); the
audit note and CLAUDE.md "Known limits of Phase 4c".
