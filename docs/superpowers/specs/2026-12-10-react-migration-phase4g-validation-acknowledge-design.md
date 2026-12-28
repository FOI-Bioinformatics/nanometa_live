# React Migration Phase 4g: On-demand validation and Acknowledge (design)

Date: 2026-12-10. Programme spec: `docs/superpowers/specs/2026-11-26-react-migration.md`
(Phase 4: "Controls and forms ... on-demand validation"). Builds on plan 4a (jobs, write
guard, `plan_start`), 4c (cancellable jobs, the report's inputs), 4d (the watchlist
service), 4e (the preparation lock, the delete refusal) and 4f (`run_child`, the import
refusal, the shutdown that cancels running jobs). This is the last plan of Phase 4.

## Intent

Two things an operator does with a detection, from either interface:

- **Acknowledge it.** When an operator acknowledges an ACTION REQUIRED alert, that is
  easy to see during the run and afterwards, in the log and in the report (owner,
  2026-12-10).
- **Check it.** Start a confirmation test (BLAST, minimap2 or both) for one organism
  after the run, follow it, cancel it, and see its result where the organism is shown.

With these, every Dash control has a `/v2` counterpart or a recorded reason for having
none, which is what Phase 4 is to deliver.

## What exists (read 2026-12-10)

**Acknowledge and Dismiss** (`app/tabs/dashboard_tab.py`,
`app/components/pathogen_alert.py`). A critical card has Acknowledge, a high-risk card a
small cross titled "Dismiss alert", and the Pathogen Report dialog has "Acknowledge
Alert" on every opening. Each writes one line to the application log and shows a toast.

- A1: nothing else is recorded. The card does not change, another tab or a reload shows
  no trace, and the exported report does not mention it.
- A2: the toast says "This action has been logged for audit purposes." The line goes to
  `<data_dir>/logs/nanometa_live_<time>.log` among all other lines (the ten newest
  launches are kept), and in visualization mode to no file at all.
- A3: "Alert for X dismissed" is shown while the card stays.
- A4: none of the three refuses a page from another computer.

**On-demand validation** (`app/tabs/main_tab.py`, `core/workflow/on_demand_validator.py`,
`on_demand_helpers.py`). Validate is offered on an Organisms card of an unwatched
species with enough reads when confirmation testing is on. The dialog offers the method;
a background worker runs `nextflow run -resume ... --validation_only` in the main run's
launch folder and work folder.

- V1: Cancel only closes the dialog. The worker has no `cancel=`, and the Nextflow run
  continues for up to 30 minutes.
- V2: `plan_start` does not know about a running validation, so Start Analysis launches
  a second Nextflow in the same launch and work folder.
- V3: two validations can run at once (two tabs, two instances); only the list of
  genomes is locked.
- V4: validating with All Samples selected saves one result under the sample name
  "all", which the Validation page then lists as a sample (reproduced 2026-12-10).
- V5: the Validate button is written to show the result's percentage, and
  `organisms_render` never passes it, so a finished validation leaves no trace on the
  card.
- V6: a failure before the launch (no input folder, no genome, an invalid genome)
  reaches the operator as "nanometanf validation did not return a result. Check the
  pipeline log", and no log was written.
- V7: a validation that fails or is ended leaves its organism in the cumulative genome
  list, so every later validation runs it again.
- V8: a genome it has to fetch is written to the shared cache without the preparation
  lock.
- V9: an alert card whose validation is pending says "Click Validate on the Organisms
  tab to add it", and a watched organism's card has no Validate button.
- V10: a check of "both" methods saves the BLAST figures only, under the method "both",
  and the Validation page then drops the pair's own minimap2 result.
- V11: the saved record replaces the pipeline's result for the same sample, organism and
  method whatever its age, and the validator reads its own result back through the same
  rule: a second check of a pair returns the first one's figures, and results added by a
  later Continue stay hidden. The pipeline publishes every on-demand result into
  `<results>/validation/` itself, so the record only repeats part of it.
- V12: an alert card and the Pathogen Report look a validation up by the watchlist
  entry's NCBI (or synthetic) taxid only, while results are named by the database taxid.
  On the in-house databases a validated select agent stays "Pending".
- V13: the validator looks for a genome under the report's taxid only. A genome the
  preparation stored under the entry's NCBI taxid reads as missing, and a taxid that
  exists only in the database can be sent to NCBI, where it names another organism.
- V14: the check before a launch accepts any per-read output. The pipeline takes the
  reads from `<results>/kraken2/<sample>.kraken2.classified.fastq.gz`, which is not what
  is checked; the original input folder is only its fallback.

**Other rows still "left out: Phase 4" in `docs/parity/`:** the Watch star (ORG-37,
ORG-57, WL-36, WL-37), the Dashboard's Refresh (DASH-35, DASH-64), the Preparation
page's Open Deployment button (PREP-36), the report dialog's Go to Validation (DASH-31),
Regenerate mappings after an import (PREP-41; plan 4f's stage links cover it), and the
export rows that plan 4c covered (DASH-36, QC-66, TAX-47, TAX-56, REP-30).

## Goals

1. An acknowledgement is stored with the run, shown on the alert in both interfaces,
   kept across a restart, and listed in the exported report.
2. Critical and high-risk cards have the same Acknowledge (owner). Dismiss is gone from
   Dash and is not built in `/v2`.
3. On-demand validation from `/v2`: a server job with progress, a Cancel that ends
   Nextflow, and its result on the organism's card and on the Validation page.
4. Start and a validation refuse each other, in both interfaces.
5. No row of the parity checklists reads "left out: Phase 4" when the plan ends.

## Non-goals

- Who acknowledged: the application has no user accounts. No name and no note field.
- Removing or editing an acknowledgement. It changes nothing that would need undoing.
- Running a validation during an analysis, queueing validations, or validating several
  organisms in one request.
- Any change in nanometanf.

## Anti-goals (a failure even if it works)

- An acknowledgement that hides a card, changes a verdict, a tone, a count or an alarm
  colour, or removes a detection from the report.
- A card or report that shows an acknowledgement of another run, or of another organism
  sharing an NCBI taxid.
- An interface that says something was recorded when it was not.
- An alert whose reads have risen since it was acknowledged and that does not say so.
- A Cancel that leaves Nextflow running, in either interface.
- Two Nextflow launches in one launch folder, by this application's Start and Validate
  in either interface.
- A validation against another organism's genome.
- A page from another computer acknowledging, validating or cancelling.

## Constraints

- Write routes take `require_write`, answer within 200 ms, never 422 or 500; long work is
  a job. Reads follow the data-page rules. Nothing is added to a quiet hub tick. Job
  outcomes name no path.
- `select_verdict` and `gather_verdict` are not changed.
- Words decided once in Python and sent as data; React's fixed words cite Dash. Modest
  scientific language. No new Python or npm dependency. No back-compat shim.
- What Dash or the command line shares with the jobs imports no pydantic and nothing
  from `api/`. POSIX only for locks (`fcntl`).

## Decisions (owner)

- An acknowledgement is easy to see during the run and afterwards, in the log and the
  report (2026-12-10).
- High-risk cards have Acknowledge too (2026-12-10).
- On-demand validation is a server job in the application's process, as in 4e and 4f
  (2026-12-10).

## Decisions (mine, for the owner to check)

### Acknowledge

1. **The log is the record.** Each acknowledgement is one line appended to
   `<results>/logs/alert_acknowledgements.tsv`, a text file with a header that opens in
   a spreadsheet: time (with time zone), organism, NCBI taxid, database taxid, threat
   level, reads, and the interface it was made in. One file serves as the log and as
   what the screens and the report read, so they cannot disagree. (The proposal in the
   conversation was a hidden JSON file; this one can be read by a person.) The line is
   appended under a file lock and fsynced; a line that cannot be parsed is skipped and
   counted, never a failure of the page. The application log keeps its line too.
2. **It belongs to the run.** `logs/` is one of the folders Archive moves, so a new run
   starts without acknowledgements and the archive keeps its own. Continue keeps them.
   Opening an earlier run's results shows that run's, and new ones are written there.
3. **What can be acknowledged** is a hit that puts the verdict in ACTION REQUIRED
   (`AlertPanel.action_required`, which includes hits the 30-card cap hides), named by
   its entry, never by the card's `report_key`, which depends on the cards shown. A
   recorded line belongs to an entry when both taxids are equal; when one side lacks a
   taxid (a database taxid or an NCBI taxid can be filled in during a run), when the
   taxids both have are equal and the names agree, the rule the watchlist service uses
   for its own records. One function decides this for the card, the count and the
   report. A synthetic taxid is written as an empty column. Cards of watched organisms below that
   level have no Acknowledge, as today. The report dialog offers it only for such a hit;
   Dash's button there is hidden otherwise.
4. **What the card shows.** After an acknowledgement: "Acknowledged 14:32 at 1,240
   reads", with the date when it was not today. When the reads are now higher: "now
   3,910", and the button reads "Acknowledge again", which appends a second line. The
   card keeps its colour, its place and its View Report. The reads recorded are the ones
   the card showed, because that is what the operator saw.
5. **Beside the verdict.** Under an ACTION REQUIRED banner, and in the strip on the
   other `/v2` pages: "2 of 3 alerts acknowledged", or "No alerts acknowledged yet".
   When reads have risen since: "2 of 3 alerts acknowledged; 1 has more reads since".
   It is a line of its own: the verdict's words, tone and colour do not change.
6. **The request** carries the results folder the page showed, the identity and the
   reads shown. It is refused, with nothing written, when the session now shows another
   folder, when the organism is no longer an ACTION REQUIRED hit, and when the file
   cannot be written ("not recorded", with the exception's type). Success is stated only
   after the line is on disk. Dash's two controls use the same function and gain the
   refusal for a page from another computer (A4).
7. **Following.** Another open `/v2` page shows an acknowledgement within 3 seconds and
   an open Dash tab at its next poll at the latest, whichever interface made it. How is
   left to the builder, within "nothing added to a quiet tick".
8. **The report.** A section "Alert acknowledgements" after the pathogen screening lists
   every line of the file: organism, time, reads then, reads in this report. It names
   the high-priority organisms without one ("Not acknowledged: X, Y"). It appears when
   there is a high-priority detection or a recorded line. `summary.json` carries the
   same list. The decision banner is not changed. `nanometa-report` and the run-end
   report use the same code; an acknowledgement made after the run-end report was
   written appears in the next export, and the section states the time it was read.
9. **A file that cannot be read** is stated where the acknowledgements would be ("The
   acknowledgements could not be read"), on the card panel and in the report. It is
   never shown as "not acknowledged".

### On-demand validation

10. **One lock for validations**, `<data_dir>/validation.lock`, taken by the `/v2` job
    and by Dash's worker for the whole validation, with the mechanism of the preparation
    lock (non-blocking, a record of holder and organism, a dead holder does not block).
    It is in the data folder because the launch folder and the work folder are. A second
    validation is refused at once, naming the one that runs (V3).
11. **Start is refused while a validation runs**, with the code `validation_running` and
    a sentence that names the organism and says it can be cancelled on the Organisms
    page (V2). It is checked where 4f's `import_running` is, so Dash, the API and the
    disabled button agree, and again when the launch begins. The lock's record also
    holds the process id of the validation's Nextflow once it runs: while that process
    lives, a validation counts as running even if the application that started it is
    gone (the rule the run lock already has). The deletes' and the import's refusals
    read the lock too, in place of the name of Dash's background job.
12. **A validation is refused** while an analysis runs or starts (as in Dash today),
    while a pipeline left from an earlier session still runs in the session's results
    folder, while a bundle import runs, in visualization-only mode, without a pipeline
    source, when the run kept no classified reads for confirmation testing, and, when
    the organism's genome is missing, in offline mode. Each has its own sentence, given
    before anything starts (V6). The original input folder is not needed when the
    classified reads are there (V14), so an earlier run can be checked with the input
    drive detached; no change in nanometanf is needed for that. The state of the
    analysis is checked again once the lock is held, where the interface can see it
    (the `/v2` job; Dash's worker cannot, as in 4f). An analysis started by another
    instance of the application on the same data folder is not seen: a stated limit,
    which two instances' analyses already have.
13. **The genome** (V13). The server decides it, the request only names the organism's
    row. For a watched organism the genome is the one the preparation stores for that
    entry, with its NCBI-named file as the fallback the main launch already uses. A
    missing one is fetched first, through the preparation's own fetch, which keeps the
    number a genome is stored under apart from the number NCBI may be asked about; a
    taxid that exists only in the database is never sent to NCBI, and the organism is
    then looked up by name. The fetch takes the preparation lock, for the fetch only
    (V8); when a preparation holds it, the validation ends with the busy sentence.
14. **Cancel** ends Nextflow's process group (terminate, then kill after the grace
    period of `run_child`) and then cleans up (decision 15), in both interfaces (V1).
    In `/v2` the job is asked. Dash's worker is a separate process, and Dash's own
    `cancel=` kills it at once without either step, so its Cancel leaves a request that
    the worker looks for while it waits, through a main-process gate that refuses a page
    from another computer. The dialog has Close, which leaves the validation running and
    says so, and Cancel validation while one runs. A server that stops asks both kinds
    to cancel and waits as it does in 4f.
15. **A cancelled or failed validation leaves no trace in later ones** (V7): the
    organism is taken out of the cumulative genome list again if this validation had
    added it. A cancel is not reported as a failure and writes no failure log. If the
    process is killed before it can clean up, the next validation does it.
16. **The results are the pipeline's files** (V4, V10, V11). An on-demand validation
    publishes its results into `<results>/validation/` like the main run, and every
    screen reads them from there. The separate record no longer holds figures and no
    longer replaces anything: it states that a check was made on demand, for which
    organism and method, and when. So the newest result is the one shown, depth and
    breadth are never lost, "both" keeps two results, and no sample "all" appears.
    Figures in records written by earlier versions are ignored; their results are in
    the pipeline's files.
17. **The outcome** names the sample in view when one is selected, else the sample with
    the most reads checked, with reads confirmed of reads checked and the mean identity,
    and links to that result on the Validation page. A validation that finished without a
    result for the organism says that, as a caution, not as a success.
18. **Where Validate is offered.** As in Dash (confirmation testing on, at least the
    configured minimum of reads, species rank), and also on a detected watched
    organism's card at any rank the watchlist matches, subspecies included, so the
    advice on a pending alert is true (V9). The organism is named by the taxid its reads
    are counted under. The alert card and the Pathogen Report then find the result by
    that taxid first, and by the entry's NCBI taxid only where the database's taxids
    are NCBI's (V12). Python decides whether Validate is offered and, when it is not
    possible now, why.
19. **On the card** (V5): a result made on demand is shown for the sample in view with
    its method, status word and share, in both interfaces, with the words and colours of
    the existing validation badges.
20. **Progress** in both: preparing, fetching the genome, running the pipeline, reading
    the results. A percentage is not shown, because none is measured. A running
    validation is taken up from `GET /jobs` when the page opens, and lives in the shell
    so that it survives a navigation.

### The rest of Phase 4

21. **Watch star** on the Organisms cards of `/v2`, through the routes of plan 4d. It
    sends the state it asks for, never a flip. A species no entry names is added as a
    custom species with Dash's values (moderate, threshold 10).
22. **Open Deployment** on the Preparation page and **Go to Validation** in the report
    dialog are links.
23. **Refresh is not ported**: `/v2` reads again when the server announces a change, and
    marks what is not current. Recorded with that reason.
24. Rows that plans 4c and 4f already covered get their status and evidence.
25. **First commit:** the three sentences set aside from plan 4f (CLAUDE.md: a verify
    removes its temporary folder, not a partial file; the export's refusal can take up
    to about 30 s with a slow Docker daemon; the audit note names
    `core/utils/paths.CALLBACK_CACHE_RE`).

## What the operator sees

An alert card, before and after:

```
 ! Francisella tularensis                         [ View Report ]
   1,240 reads, barcode06, barcode07              [ Acknowledge ]

 ! Francisella tularensis                         [ View Report       ]
   3,910 reads, barcode06, barcode07              [ Acknowledge again ]
   Acknowledged 14:32 at 1,240 reads; now 3,910
```

The validation dialog while it runs:

```
 Validate Bacillus subtilis
 Method: BLAST
 Running the pipeline...  (started 14:40)
 You can close this window; the validation continues.
                          [ Cancel validation ]  [ Close ]
```

The report:

```
 Alert acknowledgements (read 2026-12-10 16:05)
 Organism                  Time               Reads then   Reads in this report
 Francisella tularensis    2026-12-10 14:32        1,240                  3,910
 Not acknowledged: Yersinia pestis
```

## Approaches considered

**On-demand validation** (owner chose the first):

- **A server job in the application's process.** Jobs, Cancel, refusals and shutdown
  exist; the validator gains a cancel check and a lock.
- **A kind of run inside the backend manager.** Start, Stop and the header would know of
  it, but the run state the verdict reads would gain a second meaning.
- **Port the dialog and send the operator to Dash.** Phase 4 would not be met, and V1
  and V2 would stay.

**The acknowledgement's record:**

- **A readable log file in the results folder (chosen).** Moves with the run, is the log
  and the source at once, and can be read without the application.
- **A hidden JSON file plus a log line.** Two records of one act that can disagree.
- **The project's state folder.** Survives Archive, so a new run would show the old
  run's acknowledgements.

## What is left to the builder

- Route paths, model and module names, and the order of columns.
- How an acknowledgement reaches open pages (decision 7).
- The form of Dash's cancel request (decision 14) and of the on-demand record
  (decision 16).
- How the preparation lock's mechanism is shared with the validation lock.
- The budgets: route times and the payload the acknowledgements add at 30 cards (measure,
  then set them as in earlier plans).
- Browser tests use the fake workflow of plan 4a. What a real Nextflow validation does
  is stated as not measured unless one is run.
