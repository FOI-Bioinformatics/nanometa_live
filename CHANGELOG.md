# Changelog

All notable changes to Nanometa Live are documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

Fixes from the feedback on the October 2026 Barcelona exercise (run on
v0.18.0), the typed HTTP API, and a preview of a new interface at `/v2`
(its shell, Dashboard, Organisms, Reports, Quality Control, Taxonomy and
Validation pages, run control: Start, Stop and Continue, the Configuration,
Watchlist, Preparation and Deployment pages, the report export, Acknowledge
and on-demand validation).

### Changed

- **Nextflow 26.10.8 and nanometanf 1.12.1 are required** (were 26.04.0 and
  1.12.0). The readiness row "Nextflow Version" now compares the patch
  number too.
- **An on-demand check validates the organism asked for, and no other.** It
  named every organism of the run as well, and in a batch run their earlier
  results could not be reused, so a check ran every confirmation of the run
  again (64 on a real run, one of them a 1 h 38 min BLAST) and stopped at
  the 30-minute limit. The check hands the run's validation results to the
  pipeline, which keeps the other organisms' results unchanged.
- **BLAST checks at most 500 reads per organism and sample** (nanometanf's
  `blast_max_reads`), a random subsample when there are more; the reads
  checked are the denominator of the share. The Validation page and the
  Organisms badges say so: "450 of 500, a random subsample of 7,843".
  minimap2 still aligns every read.
- **dash is held below 4.2 and plotly at 6.7.** With dash 4.2, seven
  browser tests in which a Dash tab follows a change or shows an answer
  fail, which pass with 4.1.0; dash 4.3 imports pydantic for every app,
  which the server without the API must start without; with 4.4 and 4.5
  the tests of ending a background job and of refusing a job started from
  another computer fail. The frontend's plotly.js is the one plotly 6.7
  bundles.

- **The watchlist is kept across restarts, and entries switched off before
  this version come back on once.** The lists switched on, custom species,
  edits and verification results are saved in the project's
  `watchlist_state.yaml`; earlier versions kept only each entry's on/off
  switch, in `watchlist_toggle_state.yaml`. That file is not read any more
  (it is left on disk), so **after upgrading, check the entries you had
  switched off**: each is screened again until it is switched off once
  more. The configuration file's `watchlist` block seeds a project's first
  start only; a saved configuration no longer carries one. A deployment
  bundle carries the state file. The state file needs a POSIX system.
- **The application no longer downloads Kraken2 databases.** Databases are
  prepared in advance and named on the Configuration page, or carried
  beside a bundle. The Preparation tab's download card and the registry
  files `kraken2_databases.yaml` and `kraken2_databases.local.yaml` are
  gone; a registry file left on disk is ignored.
- **The Deploy Offline wizard is removed from Dash.** Its steps are the
  Preparation page's Run All followed by Export on the Deployment page.
- **One preparation at a time per installation.** Run Preparation, a
  database scan, genome downloads, imports and deletes, a bundle export
  and a bundle import, from Dash, `/v2` or the command line, take one
  lock; a second start is refused at once and names what is running.
  Each stage's last outcome is kept and shown after a restart, a stage
  that could not fetch every genome reads as a warning rather than done,
  and genomes are fetched for switched-on organisms only.
- **Genome deletes and a bundle import are refused during an analysis**,
  and a Start is refused while a bundle import or an on-demand validation
  runs.
- **A bundle is never replaced unless asked.** An export writes under a
  temporary name and renames the finished archive, so a file with a
  bundle's name is always a complete bundle; an existing file needs
  "Replace the existing file" (`--replace` on the command line). An import
  that stopped partway is stated by the readiness checklist and blocks
  Start until the bundle is imported again.
- **Each report export writes a new folder**
  (`nanometa_report_<date>_<time>`), so an earlier export is not written
  over. The run-end report stays at `<results>/report/`.
- **An exported report screens the watchlist the Dashboard screens**, and
  a report written without a screen says so and why.
- **A watched family or genus is detected by its own row.** A watchlist
  entry above species rank (for example *Adenoviridae*, *Norovirus*) was
  reached only through species whose names contain the entry's name, so a
  run with 1,800 adenovirus reads read ALL CLEAR. Such an entry now counts
  the reads of its own report row.
- **A watched subspecies is counted at its own row.** Its alert stated the
  reads of the whole species; it now states its own, and names the species
  row beside it.
- **Some shipped watchlist entries were renamed or renumbered to NCBI's
  present taxonomy** (among them the poliovirus species and *Aspergillus
  fumigatus*). A corrected entry counts as new, so one you had switched
  off is screened again.
- **minimap2 identity is measured, not estimated** (nanometanf): reads
  below the identity threshold are no longer confirmed by minimap2, so
  lower-accuracy reads that were confirmed at about 99% may now read
  unconfirmed at their measured identity.
- **A page opened from another computer can read and cannot change
  anything**, in Dash as in `/v2`; answers sent to another computer are
  gzip-compressed.

### Fixed

- In the Dash interface the Taxonomy tab's flow chart labels were never moved beside their nodes on a freshly opened page, so many labels lay over their own node. The script watched a placeholder element that Dash replaces when the chart loads; it now watches the page.

- **A Dash tab no longer loses a change that a polling tick overtook.** A
  tick that came while a watchlist change, a new sample or a setting was
  being answered replaced that request, and was then taken for a tick with
  nothing new. The watched cards kept an organism that had been switched
  off, and the verdict banner the verdict of the previous watchlist, until
  the results next changed. The `/v2` pages were not affected.
- **A threat level's description no longer claims a biosafety class.** The
  text of the level "Critical" read "select agents and BSL-3+ pathogens" and
  was shown for every organism at that level, among them *Listeria
  monocytogenes* (BSL-2, not a select agent). Each level now states only how
  a detection is treated; the biosafety level stays the entry's own field.
- **Old results and runs are dated.** A results folder of last week read
  "Updated" just now, because the time shown was when the program first
  saw the files; it is now when the newest result file was written, and a
  time of another day carries its date.
- **A run started without confirmation testing no longer reads "pending
  confirmatory validation"**; it reads "confirmation testing is off".
- **A new batch no longer makes every open page sum every sample's
  statistics again.** At 96 barcodes of 60 batches the Dashboard's
  requests after a change took 284 ms instead of 1,154 ms with one tab
  open, and 560 ms instead of 4,275 ms with five.
- **`/v2`: a read that gets no answer ends**, so a page on a connection
  that died no longer keeps an old verdict on screen unmarked; events
  arriving faster than a route answers no longer hold back the update.
- **`/v2`: the keyboard focus stays on the control** after Start, Stop, a
  watchlist switch and a closed dialog, where it fell to the top of the
  page.
- **`/v2`: the Sankey's species labels stay inside the drawing**, negative
  controls are chosen with checkboxes, and above twelve samples the
  Organisms page counts the samples by data age instead of drawing a pill
  for each.
- **`/v2`: a bundle verification names the bundle it checked**, and its
  outcome goes when another bundle is named.
- **A real-time run that classified every file is no longer recorded as
  stopped.** The program's own inactivity timer fired about five minutes
  before the pipeline's and ended a healthy run without its final steps.
- **"Files processed" of a real-time run counts the pipeline's ledger.** A
  stopped run read "0 files processed" over 85 classified files.
- **Bundles, from four runs on an air-gapped rig**: `deploy --watchlists`
  switches the named lists on (it did nothing); a singularity bundle
  carries the images Nextflow asks for (it carried others, and the run
  failed at its first task); an image that apptainer cannot pull from its
  URL is taken from its docker image; a failed pull states the tool's
  reason; a conda pre-warm no longer fails on a build machine with less
  memory than the classifier asks for, and states why a scenario failed;
  an import no longer warns about paths it rewrites and states an input
  folder that is not on this machine.
- **The wheel ships the report template.** Every report failed on an
  installation made with pip.
- **A Nextflow launcher without its runtime jar is named**, with the
  remedy, by the import, `nanometa-prepare doctor` and readiness; they
  said "unknown" or "Could not parse".
- **The exported report counts organisms on one database row as one
  detection**, as the Dashboard does, and `nanometa-report --config` reads
  the project's taxid mappings.
- **A restart with `--config` after a run shows that run**, where neither
  the file nor the command line names a results folder.
- **A GTDB reference genome is used only when it is of the species asked
  for.** The first search result was taken whatever its name.
- **A starred organism is recorded by its database number**, so the
  preparation no longer asks NCBI about a number that is not NCBI's.

- **A new report reaches the screen sooner at 96 barcodes.** After a
  barcode's report arrived, the server checked every barcode's files again,
  although its walk of the results folder had just read them all. It now
  uses what that walk saw: on a generated real-time run of 96 barcodes the
  check after one report took 89 ms instead of 253 ms. A check that comes
  while a new report is still inside its 1 s stability window cannot read
  it, and the next check came about 3 s later at 96 barcodes; it now comes
  1 s later. Measured in a browser (40 arrivals, one barcode every 3 to 7 s,
  129 watched organisms): from a report to the screen at 96 barcodes
  median 1.30 s, at most 1.96 s, none over 3 s (with the first change
  only: median 2.17 s, 16 of 40 over 3 s, at most 6.84 s); at 24
  barcodes median 1.36 s, at most 2.00 s (was 1.80 s, at most 3.70 s).

- **`/v2`'s Export Plots saves all four QC images in Safari's engine.** The
  four PNG files were handed to the browser in one go, and WebKit (the
  engine of Safari) kept only the last, so one file of four was saved. They
  are now handed over 300 ms apart; all four arrive in WebKit, Firefox and
  Chromium.
- **`/v2`'s report download works in WebKit on Linux.** The Export dialog's
  "Download report.html" link carried no `download` attribute, and WebKit on
  Linux (GNOME Web) does not save an HTML attachment from such a link; it
  now carries it, as every other download link of `/v2` does.
- **The page buttons of `/v2`'s tables are readable in the dark theme in
  every engine.** They had no colours of their own, and WebKit on Linux drew
  them as white text on light grey (contrast about 1.8:1); they now use the
  interface's text, surface and border colours.
- **On Linux, a barcode, a batch report or a taxpasta profile that appears
  just after a read is no longer missed.** Linux stamps files from a clock
  that advances once per millisecond, so a change made in the same
  millisecond as a cached read left the cache's key unchanged, and the
  sample list, the batch progress and the taxpasta table could keep the
  earlier answer until the next change in that folder (until a restart when
  it was the last). These caches now read again when the read that stored
  them came within 50 ms of the folder's time stamp. The analysis folder
  chosen among folders of equal time is now the one with the later name.
- **A Dash tab no longer keeps stale content after an answer is lost.**
  When the browser discarded a callback's answer (a newer request of the
  same callback had been sent), later polling ticks were taken as already
  shown, and the tab could stay that way for up to two minutes: an empty
  alert panel, the STANDBY banner, the previous reports, QC figures,
  Taxonomy chart, Dashboard tiles or sample list. Each tab now records
  what it has shown itself, and the next polling tick draws a lost answer
  again.
- **/v2 Deployment keeps a folder, file name or Kraken2 folder typed before
  the page's defaults arrive.** They replaced the typed values, so a bundle
  could be written to the home folder under the default name.
- **An edit typed in the Dash Configuration tab just after an Apply is
  marked Modified.** It was kept, but the Modified badge stayed off, so the
  edit looked applied.
- **Watchlist > Download as YAML writes with libyaml's emitter** when
  PyYAML has it (the same text, about 6 times faster: 39 to 7 ms for 133
  entries).
- **Validation results, the per-read detail and the watchlist lists are
  read in the same order on every machine.** Result files and watchlist
  files were taken in the order the file system listed them, and of a
  read's BLAST hits with equal scores an arbitrary one was kept, so the
  read histograms could differ between machines.
- **An open Dash Configuration tab follows a change made elsewhere without
  falling one change behind.** It could keep the previous
  change's values as unsaved edits, marked stale, until the next change.
- **"BLAST Verified" on an organism's card now means what the Validation page
  calls Confirmed (plan 4g): some organisms that read "BLAST Verified" before
  now read "Partial Match".** The card asked only for 80% of the reads; the
  Validation page also asks for 90% mean identity and 10 validated reads. Card,
  alert, report and Validation page now state one status.
- **Acknowledge leaves a record (plan 4g).** It wrote one line to the
  application's log and nothing on any page. It is now a line of
  `<results>/logs/alert_acknowledgements.tsv` with the time and the number of
  reads, is stated on the alert card and beside the verdict in every open page,
  says when more reads have come since, survives a restart, and is listed in
  the exported report, which also names the alerts that were not acknowledged.
  High-risk alerts can be acknowledged as well as critical ones. It changes no
  verdict, count or card, and records no name. **Dismiss was removed**: it
  changed nothing on the page.
- **On-demand validation (plan 4g), in Dash as in `/v2`.** Cancel ends the
  pipeline (it closed the dialog, and the pipeline went on for up to 30
  minutes). An analysis and a validation refuse each other, and one validation
  runs at a time (two could share one working folder). A second check of an
  organism states its own result (it repeated the first one's), and a check
  that failed does not state an earlier result. The result is shown on the
  organism's card. A watched organism can be validated too. The reference
  genome is looked up by the organism's name when it is not on the watchlist (a
  number of the database could name another organism at NCBI). Failures before
  the launch say what was missing.
- **A validated select agent on a grafted database no longer stays
  "Pending"** on its alert card and in its report (plan 4g): the result is
  looked up under the organism's number in the database.
- **After a Continue, the Validation page shows a pair's newer result** (plan
  4g) and not the one in the summary file of the run before.
- **The star on an organism's card (plan 4g)** switches a switched-off entry of
  the organism on instead of adding a second one, gives an added species the
  threat level of the watched organism it belongs to (it was always moderate),
  and is not offered for a genus or family that no watchlist entry names.
  Before it switches off an organism behind ACTION REQUIRED it asks, in both
  interfaces, and the message then says that the alert is no longer raised; one
  press ended the alarm, and Dash said nothing. Where the results cannot be read
  for such an alert, it asks as well.
- **An on-demand validation uses the settings of its run (plan 4g).** It ran
  with the pipeline's defaults (for example mapping quality 10 where the run
  used 30), and every other organism of the run was checked again with them and
  its result replaced. The run's own settings are used, and the dialog says so
  when the configuration has changed since.
- **A failed confirmation check is no longer said to take reads out of the
  counts** (plan 4g). The report listed it as lost input and, with every other
  failed task, as reads absent from every count; the verdict banner said the
  same. The report now names such a task on its own and says that the counts are
  not affected.
- **`/v2` no longer sends you to the Dash interface for what it has itself**
  (plan 4g): the readiness panel links to the Preparation page, the Watchlist
  page names its two stages for a missing taxonomy index, and the line "More of
  the dashboard is in the current interface" is gone.
- **A run lock left behind no longer blocks a results folder** when it belongs
  to another user's application that is gone, or when the number of its
  pipeline has been given to another program since (plan 4g).
- **Dash's verdict banner no longer says "pending confirmatory validation"
  above a validated alert** (plan 4g).
- **Dash's header says "Checking..." with Start disabled until the first
  readiness answer** (plan 4g). It said "Ready".
- **Opening a Dash page starts no background work that changes something (plan
  4g).** The "Validating Entries" dialog could open by itself.
- **A watchlist change made elsewhere reaches an open Dash Organisms tab**
  (plan 4g).
- **One configuration for the whole application (plan 4b).** Two Dash tabs,
  or a Dash tab and the API, held separate copies of the configuration and
  the last one sent won: a Start could launch settings another tab had
  applied, and the readiness check could describe a third. The server now
  holds one configuration with a version; Apply, Reset and Load from a page
  based on an older version are refused with "The configuration was
  changed elsewhere since this page loaded it. Review the current values
  and apply again.", and every open tab follows a change made elsewhere.
  Dash's Start and the readiness check use that configuration.
- **Configuration corrections (plan 4b), in Dash as in `/v2`.** Every
  number field is bounded and parsed on the server, with a sentence that
  names it by its label (hit groups above 10, read lengths above 50,000 and
  out-of-range assembly values were accepted; a non-numeric port raised).
  A configured 0 for "Minimum depth to assemble" and "Re-assemble every
  (files)" reaches the pipeline (it was replaced by 30 and 10). Load keeps
  this machine's data and project folders and offline mode. Save for Later
  sanitises the name, refuses "last-session", and no longer renames the
  live configuration's run. Reset keeps the derived results folder (the
  Dashboard left the current folder). Open Results during a run is refused
  (the message said the dashboard moved while every page stayed on the
  run). A mid-run Apply keeps all of the run's folders and says which
  settings wait for the next Start. The offline branch list offers master
  and dev (it offered "main"). A repository-URL pipeline source in a
  configuration file is kept and named as such. The "Minimum reads to offer
  validation", Update Interval and Dashboard Port texts state the default
  and behaviour the code has.
- **Dash's controls refuse a page opened from another machine** (Start,
  Stop, Apply, Reset, Load, Save, Delete, the offline switch and Open
  Results), with "Changes can be made only on the machine running Nanometa
  Live."
- **A bundle import states how to keep its configuration**: after a
  restart, Nanometa Live uses the imported configuration only when started
  with `--config <home>/config.yaml`.
- **Run control (plan 4a), in Dash as in `/v2`.** Continue is no longer
  offered over a different input (input folder, sample handling,
  processing mode or Kraken2 database), which mixed two datasets in one
  cumulative report. Continue and "Move existing & start fresh" ask the
  readiness check again, and Continue reads the run record from disk at the
  decision. A start in visualization-only mode is refused by the server,
  not only by the disabled button. Start reads the readiness service's
  result and opens only when that result describes the configuration being
  launched (it read the tab's copy, up to one poll old). The archive and
  the start run in one backend transition, and nothing is archived while
  another pipeline writes the folder (two decisions in flight could each
  archive, and an archive over a live run split its results). A Continue
  that finds no earlier work directory says the run started fresh. A
  collision decision whose folder or description changed since the dialog
  opened shows the new description instead of acting.
- **Run announcements in Dash.** A Stop made in another tab, through the
  API or by the inactivity backstop was announced as "has finished. Results
  are up to date."; the announcement now follows the run's recorded stop
  reason. One of the two announcements at a run's end was often lost
  (one renderer took two toast channels, and dash-renderer keeps only the
  newest execution of a callback); each channel now has its own renderer.
  A run that ends in error is announced once, as "Analysis error", and no
  longer also as finished. After an Apply, the Start button could stay
  disabled until a reload; it now follows the readiness service's result.
- **Dash's POST routes refuse a request from another origin.** A web page
  in the same browser could start or stop a run through Dash; a request
  whose `Origin` does not name the request's own `Host`, or whose `Host` is
  neither a loopback name nor the `--host` value, is now refused with 403.
- **`POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS` on `/v2`** answer 405
  with the interface's content security policy; they reached the Dash app
  without it.

- **Ten taxids of the built-in pathogen list were wrong.**
  `core/config/data/pathogens.yaml`, which the Dashboard's built-in
  pathogen check and the Pathogen Report read, named Serratia marcescens
  (615) as *Burkholderia mallei*, *B. mallei* (13373) as *B. pseudomallei*,
  any *E. coli* (562) as O157:H7, *Rickettsia prowazekii* (782) as
  *Brucella melitensis*, the genus *Rickettsia* (780) as *Brucella abortus*,
  the genus *Salmonella* (590) as *S. enterica*, Dengue virus (12637) as
  Lassa virus, the family *Filoviridae* (11266) as Ebolavirus, the
  pre-2023 Marburg taxid (11269), and rabies virus (11292) as Variola virus,
  threat level critical. Each now carries the shipped watchlists' NCBI
  taxid, and a test cross-checks every entry a watchlist names
  (`tests/test_pathogen_database_taxids.py`).
- **A database whose taxids are not NCBI's no longer borrows an NCBI
  taxid.** On a GTDB or grafted database a report row whose number equals a
  watched entry's NCBI taxid had opened that entry's Pathogen Report
  (B. anthracis, critical, for an unrelated organism at 1392), shown the
  watched card as detected with that row's reads, named that row's samples
  for the detection, and its star switched the select agent's entry off. A
  raw taxid is now trusted only where the database profile says taxids are
  NCBI's. With no profile loaded (before the Preparation scan) the GTDB
  name variants are generated, so a grafted select agent is no longer read
  as ALL CLEAR, and the Organisms page no longer reads "not detected" for
  what the banner announces.
- **The star of a watched card toggles its own entry.** It had added a
  second, "moderate" entry for the card's row, which took the row and
  turned ACTION REQUIRED into MONITORING at the same reads. Watched cards
  key their controls by their entry, so not-detected cards without a taxid
  no longer share control ids (a duplicate id had broken the Dash renderer
  before, 2026-08-19).
- **Each fork of a watchlist entry opens its own report.** The three
  *E. coli* fork cards (one NCBI taxid, 562) opened the first fork's
  report, and their Acknowledge and Dismiss controls shared one id;
  Dismiss now names the organism ("Alert for TaxID 562 dismissed" did not
  say which). On a GTDB database two cards could share a number; each card
  now has one report key, unique across the shown cards, and a card
  without one offers no report control.
- **Under NanoPlot QC each sample's statistics were read twice**, so the
  Dashboard's sample table, the QC tab's summary and the exported report's
  per-sample QC showed a doubled Data Size and no N50.
- **The Dashboard's general alerts.** When the alerts could not be
  computed the list said "System is operating normally"; it now says the
  alerts could not be computed and why. The overall quality figure, an
  estimate, read "Overall quality is 80% (target >55%)" as if measured; it
  now says "estimated" and names its source. The pathogen group lists at
  most 30 organisms and states the rest, as the alert panel does.
- **The Pathogen Report.** The time it showed as "Reported" is when the
  dialog was opened; it reads "Report generated". The dialog is red only
  for an entry behind ACTION REQUIRED (it was red for every critical
  record, including an organism not detected), and the watched entry
  decides its threat level and action.
- **The Reports tab.** A failed assembly hides no declined target; a
  produced assembly keeps its low-depth "fragments" note; only the latest
  attempt of a target is listed; the Live Performance alerts beyond 25 and
  unreadable entries are counted; the reads-per-batch chart numbers its
  batches from the session's count. The taxpasta table is computed once
  per change of the profiles (each render re-read and pivoted all of them,
  about 75 ms at 96 profiles).
- **The Reports tab labels the pipeline's read figure as an estimate.**
  nanometanf estimates each batch's reads from its file size, and the
  Live Performance panel showed that figure as "Total reads" and
  "Reads/sec" beside the counted reads on the Dashboard (596,019 against
  76,642 at the exercise). The tiles and the trend axis now say
  "estimated", with the reason on hover.
- **The QC tab shows the reads before filtering on a chopper run.** chopper
  records no count of its input outside its own log line, so the QC tab
  said "not recorded" and the operator could not see how many reads the
  filter removed or compare the run with MinKNOW. nanometanf (from the
  release after 1.12.0) publishes that line per batch under
  `chopper/<sample>/counts/`; the stage strip, the read-filtering lines
  and the guidance banner now read it (`core/utils/chopper_counts.py`),
  always as chopper's own pair of input and kept counts, never chopper's
  input over a SeqKit or Kraken2 count that may lag it. chopper does not say why it
  dropped a read, so the per-reason lines say "not recorded by the read
  filter". A run without the files reads as before.
- **One read-support rule on every card, named for what it measures.**
  "High confidence" meant 100 reads or more on the Dashboard alert cards
  and 1,000 or more on the Organisms cards, showed no threshold, and sat
  beside "pending confirmatory validation", where it read as if the
  identification had been confirmed. Every card, the Pathogen Report modal
  and the help text now use `core/utils/read_support.py` (high at 100
  reads, moderate at 20) and say "read support", with the thresholds and
  "does not confirm the identification" on hover. A species with 500 reads
  is now high on the Organisms tab, as it already was on the Dashboard.
  The unused `high_confidence_reads` / `medium_confidence_reads` config
  reads are gone.
- **A results folder reopened after its run ended shows that run.** A
  restarted app said STANDBY, "Click 'Start Analysis' to begin processing"
  and a run time of 00:00:00 above the run's detections. Where the header
  would say STANDBY it now reads the recorded outcome from
  `.nanometa.run.json` ("LAST RUN - Completed at 12:12 (ran 3 h 12 min)"),
  and the run-time tile shows that run's duration and state
  (`app/utils/previous_run.py`). An active run is never described this way.
- **MinKNOW's `unclassified` barcode folder is named for what it holds.**
  A Japanese encephalitis detection was attributed to "unclassified,
  barcode11, barcode06": the reads MinKNOW could not assign to a barcode,
  shown as one more sample under a word Kraken2 uses for something else.
  The sample selector, the alert-card chips and popover, the verdict banner,
  the System Alerts, the Pathogen Report modal and the exported report now
  show "unclassified (no barcode)"
  (`core/utils/sample_labels.py`); the sample's value, paths and keys are
  unchanged.
- **The QC base-statistics cards say which reads they describe.** SeqKit's
  merged statistics and the Kraken2 report are written on different
  cadences and can describe different reads: at the exercise 63.9 Mb of
  bases sat beside 76,642 classified reads (834 bp a read) and a mean
  length of 1,282 bp, because SeqKit had measured about 49,900 of them.
  The Base Quality and Read Statistics cards now name their SeqKit read
  count and, when the number of reads Kraken2 processed (classified and
  unclassified) differs by more than 1% (and 10 reads),
  say that the two describe different sets of reads
  (`qc_tab_helpers.read_set_note`).
- **A high-risk alert card states the read support of its own reads.** The
  Dash card was never given a read-support level and fell back to "high",
  so a high-risk hit with 12 reads read "12 DNA matches | 0.50% of sample |
  high read support". High-risk cards now take the level from their reads
  as critical cards do: 12 reads read "low read support", 50 "moderate",
  500 "high". Found while the card was ported to the new interface.
- **Organisms tab, grafted watched organisms.** On a database with grafted
  nodes (flextaxd builds such as Bioshield), a watched organism whose node
  differs from its NCBI taxid (B. anthracis at 4005020) was missing from the
  Organisms banner and from the watched badge's count when the tab's
  callback ran in a background worker, and its BLAST badge never resolved,
  because the validation lookup did not carry the database taxid. Both
  resolve now, and a forked entry (one of several sharing an NCBI taxid)
  whose report row carries another name reaches the banner.
- **Organisms tab, counts and states.** The watched badge's first number
  is the number of detected watched cards (a watched genus with reads read
  "0/1" beside "Detected (1)"). Rows tied in reads at the Show Top cut are
  listed in report order; the order was undefined. The tab reads the
  results folder the verdict reads. A sample without output reads "This
  sample has produced no output.", a sample whose report cannot be read yet
  "No report could be read for this sample yet." (both read "Select a
  sample or start an analysis..."), and a failed load "Organism data could
  not be read" with the reason. A subspecies card reads "Identified at
  Subspecies level", not "Identified at S1 level".
- **Quality Control tab: figures it stated without measuring them**
  (found while the tab was ported to the new interface; the Dash tab now
  renders the same view models as `/v2/qc`). Base pairs drawn as reads
  times 1500 when only Kraken2 reports existed are not measured, and the
  charts say why. "Raw reads (before filtering)" no longer shows the batch
  statistics' estimate; it is fastp's or chopper's count, else "not
  recorded". A sample without a Kraken2 report, QC output or batch reads
  "--", not 0 or 0%, and a newest batch report that cannot be read is not
  stated as the cumulative figures. "Files awaiting processing" counts the
  sample folders of a by_barcode run (it read 0). The share removed and the
  pass rate are stated against the filter's own kept count, the "After
  filtering" heading and the strip's subtitle name the tool that produced
  the number, a card states one tool's values, the N50 word follows the
  band its colour follows in amplicon mode, "Last updated" is when the
  results changed rather than the render time, the help dialog states what
  the charts measure, and the CSV states the page's numbers. The charts'
  Kraken2 fallback reads each sample through the loaders (a sample on a
  standard report beside cumulative ones, and a real-time sample with only
  batch reports, were left out), and a sample without a file time is no
  longer placed at the time of the request. The checklist is
  `docs/parity/qc.md` (corrections C1 to C15).
- **Taxonomy tab: a watched label from another organism, and silent empty
  and failed charts** (found while the tab was ported; the Dash tab now
  renders the same view as `/v2/taxonomy`). On a database whose taxids are
  not NCBI's a row could be labelled with another watched entry by its raw
  report taxid: a *Bacillus subtilis* row at report taxid 263 was marked
  "Francisella tularensis (critical)". The raw taxid is now used only where
  the database profile says taxids are NCBI's. Each cause of an empty chart
  has its own message (no results folder, a sample without output, no
  report readable yet or unreadable reports, every read unclassified) where
  all read "No Classification Data Yet ... Check that a sample is
  selected". A report that could not be read is stated beside the chart, a
  failure to identify the watched organisms is stated (they may then be
  hidden by the cap or the minimum), and a failure to build the chart is a
  message logged once rather than an "Error: ..." label on an empty figure
  logged on every render. An empty minimum-reads box takes the scaled
  default for many barcodes, as the placeholder states, rather than 10.
  The checklist is `docs/parity/taxonomy.md` (corrections C1 to C6).
  The notes beside the chart state each watched organism whose rank the
  selected levels do not draw, whose reads are then in an unmarked
  ancestor (a subspecies under the default levels, a serovar such as
  *S.* Typhi under any levels, a species under Overview).
- **Validation tab: statements that were not what it measured** (found
  while the tab's shared view and sequence-matching sub-tab were ported;
  the Dash sub-tab now renders the same view as `/v2/validation`). On a
  database whose taxids are not NCBI's a result without a name could be
  labelled through the NCBI taxid of another organism (a result at node
  1392 read "Bacillus anthracis"); the NCBI taxid now names a result only
  where the database profile says taxids are NCBI's. A check whose read
  total was not recorded read "40 of 0 (0.0%)" and "Weak match", with a
  summary of "no validation data" beside validated reads; it reads "40 of
  --" and says the total was not recorded. "Species checked" counted
  results; the summary states checks (sample and organism pairs) and
  species. The status filter's percentage labels omitted the identity,
  read and breadth rules and offered no Failed; it offers the status words
  and Failed. A sample without results read as the run-level diagnosis
  ("Waiting for validation results"); it states the sample and how many
  results other samples hold. A folder opened in visualization-only mode
  with validation off read "No validation results in this results folder"
  over results on disk. The per-read confidence call weighed per-read
  query coverage as if it were the share of the reference covered; it
  weighs the genome breadth minimap2 measured, or leaves that part out and
  says so. The per-read export holds every read's best hit, not the 5,000
  shown, and the batch-id memo is cleared at a run boundary. The
  checklist is `docs/parity/validation.md` (corrections V1 to V12).
- **Validation tab, Genome Coverage and Consensus: statements that were
  not what they measured** (found while the two sub-tabs were ported; the
  Dash sub-tabs now render the same views as `/v2/validation`). The
  coverage summary counted a "both" check twice, so its status counts could
  exceed its checks; each check is counted once, also in the `minimap2`
  summary of `GET /validation`. A "both" result in the coverage tab showed
  BLAST's "Read Alignment %"; a coverage card shows Mapping Confidence and
  the measured genome breadth, and a result whose source carried no MAPQ
  reads "--" rather than "0 / 60". Coverage cards were sorted by per-read
  query coverage under a "coverage" heading; they are sorted by status, then
  measured genome breadth. The depth histogram stopped at the 99th
  percentile without saying so; it states how many positions lie deeper.
  The Consensus sub-tab had one empty text for every cause; it names the
  cause. The coverage CSV wrote 0 for values not measured; it writes an
  empty cell. The "Masked (N)" badge computed a warning above 10% and
  ignored it; the caution is shown with a sentence. The FASTA download
  opened the path the statistics implied without confining it; it opens
  only a regular file inside `validation/consensus/` of the results folder.
  The checklist is `docs/parity/validation.md` (corrections V13 to V21).
- **A validation result file added with an older modification time is
  read.** The validation parser's cache was fingerprinted by the newest
  modification time in the validation folders, so a pair file published
  with an older time than one already present (an mtime-preserving copy,
  or tasks finishing out of order), a removed file other than the newest,
  and any on-demand result were not read until something newer changed.
  The fingerprint now also folds the entry count and the sums of the
  entries' times, sizes and names.

### Added

- **Each sample's alerts in the `/v2` sample table and selector**: a
  Watched column and a count on the selector, with "Below threshold" and
  "Too few reads" kept apart from "None".
- **A Deployment page in the `/v2` preview** (`/v2/deployment`): bundle
  export, verify and import as jobs with progress, and a Cancel that ends
  a running image pull or pre-warm.
- **A Preparation page in the `/v2` preview** (`/v2/preparation`): the
  readiness checklist, the eight stages with their last outcomes, Run and
  Run All with Cancel, the database section and the reference genomes.
- **A Watchlist page in the `/v2` preview** (`/v2/watchlist`): lists,
  entries, search, edit, custom species, import, verification and
  Download as YAML.
- **Export in the `/v2` preview**: Export Results as a cancellable job
  with a download, the four Quality Control plots as PNG files and the
  Taxonomy chart as a standalone file.
- **The report's "Alert acknowledgements" section** lists every
  acknowledgement of the run and the alerts that have none.

- **Acknowledge, on-demand validation and the star in the `/v2` preview**
  (plan 4g): Acknowledge on alert cards and in the Pathogen Report, Validate on
  organism cards with a dialog that shows the progress, can be closed while the
  validation runs and links to the result, the star on organism cards, and
  View in Validation in the report. HTTP API additions: `POST
  /alerts/acknowledge`, `GET /validation/on-demand`, `POST
  /organisms/{taxid}/validate`, `GET /validation/on-demand/jobs/{job_id}`, `PUT
  /organisms/{taxid}/watched`, the event `alerts.acknowledged` and the job kind
  `on_demand_validation`.
- **A Configuration page in the `/v2` preview** (`/v2/configuration`, plan
  4b): every field with Dash's words and Python's feedback for each path, a
  folder dialog, Apply, Reset, Load, Save for Later and Delete, and the
  offline switch in the shell header. HTTP API additions: `GET /config`,
  `PUT /config`, `POST /config/reset`, `GET /config/presets`, `POST
  /config/presets`, `POST /config/presets/{name}/load`, `DELETE
  /config/presets/{name}`, `PUT /config/offline`, `GET /config/path-check`,
  `GET /config/folders` (the reads only on the machine running Nanometa
  Live), the field `offline` of `GET /run/status`, and `version` in the
  data of `config.changed`.
- **Run control in the `/v2` preview** (plan 4a): Start and Stop in the
  shell header, the Stop confirmation, the dialog for a results folder that
  already holds results (Continue, "Move existing & start fresh", Cancel),
  and a notice region below the header that shows each start's or stop's
  progress and outcome. Whether Start is available, and why not, every
  refusal and every sentence of the dialog are decided by one function for
  Dash and the API (`viewmodels/run_control.py`). HTTP API additions:
  `POST /run/start`, `POST /run/stop`, `GET /jobs`, `GET /jobs/{job_id}`,
  the field `controls` of `GET /run/status`, and the events `job.progress`
  and `job.done`.
- **A write guard for the API** (decision record 0014): every write route
  needs a per-launch token held in an HttpOnly cookie that the `/v2` page
  sets (named per port), an `Origin` naming the page's own origin, a
  loopback `Host` and a loopback client address. Writes through the API are
  therefore possible only on the machine running Nanometa Live; after a
  server restart an open page's write is refused with a sentence and the
  page offers Reload.

- **A Validation page in the `/v2` preview** (`/v2/validation`, read-only):
  the shared view (heading, scope and criteria lines, help card, the
  cumulative or single-batch view, every diagnosis) and the sequence-
  matching (BLAST) sub-tab: the summary, the result cards with their status
  filter, sort and Show all, and, in sections opened on request, the
  match-quality chart (at most the 100 lowest mean identities), the
  results table and the per-read detail of one result (confidence call,
  three histograms binned on the server, reference subjects and one page
  of reads), with the CSV and per-read TSV exports; the Genome Coverage
  sub-tab (summary, cards, the MAPQ filter and depth threshold, the depth
  plot with the stretches below the threshold, the cumulative curve, the
  depth histogram, the statistics and interpretation of one result, and
  the CSV export) and the Consensus sub-tab (statistics of each consensus
  and the FASTA download). HTTP API additions: `GET /validation`,
  `GET /samples/{sample}/validation`, their CSV exports,
  `GET /samples/{sample}/validation/{taxid}/reads` and its TSV export;
  `GET /validation/coverage` and `GET /samples/{sample}/validation/coverage`
  with their CSV exports, `GET /samples/{sample}/validation/{taxid}/coverage`,
  `GET /validation/consensus`, `GET /samples/{sample}/validation/consensus`
  and `GET /samples/{sample}/validation/{taxid}/consensus.fasta`.
- **A Taxonomy page in the `/v2` preview** (`/v2/taxonomy`, read-only): the
  Flow View (Sankey) and Ring View (Sunburst) with Dash's controls (colour,
  minimum DNA sequences with Apply, organisms per level, height, domains,
  presets and levels), the caption, the legend, watched organisms marked by
  a red fill or outline and a warning glyph, and the help section. The
  figures are built in Python and drawn with a plotly.js 3.5.0 partial
  bundle (Sankey and Sunburst only, the version Python's plotly bundles),
  loaded only by this page; the controls show the settings the server
  applied. The Export button is not on it yet. HTTP API additions:
  `GET /taxonomy` and `GET /samples/{sample}/taxonomy`.
- **A Quality Control page in the `/v2` preview** (`/v2/qc`, read-only):
  the stage strip, the guidance banner, the Base Quality and Read
  Statistics cards, the Export QC Report link (CSV), the Sample Breakdown
  (sorted and paged in the browser), the four processing charts (plain SVG
  with a table of their numbers; no zoom or image download), the technical
  statistics and the help card and dialog. Bands, statuses and guidance are
  shown by word and icon, not in green or red. Export Plots is not on it
  yet. HTTP API additions: `GET /qc`, `GET /samples/{sample}/qc`,
  `GET /qc/samples`, `GET /qc/charts`, `GET /qc/export` and
  `GET /samples/{sample}/qc/export`.
- **The rest of the Dashboard, the Pathogen Report and a Reports page in
  the `/v2` preview** (read-only): the figures with the run time, the
  Sample Quality card, the sample table, the general alerts, the waiting
  banner, the freshness badge, the help dialog and the header's throughput
  tile; the Pathogen Report dialog, opened from an alert card, an Organisms
  card ("Details") or a watched card, with print; and `/v2/reports` with
  the live performance figures, the abundance table, the assembly card,
  the pipeline reports and the embedded MultiQC report. Acknowledge,
  Dismiss, Refresh and Export Results are not on them yet. Parity with the
  Dash tabs is recorded in `docs/parity/dashboard.md` and `reports.md`.
- **HTTP API additions for those pages:** `GET /dashboard`,
  `GET /samples/{sample}/dashboard`, `GET /dashboard/samples`,
  `GET /run/notices`, `GET /alerts/{taxid}/report`,
  `GET /organisms/{taxid}/report`, `GET /watched/{entry_key}/report`,
  `GET /reports` and `GET /reports/files/{key}`; `throughput` and
  `server_time` on `/run/status`, the run's `started_at` and `ended_at`,
  `report_key` on each alert card, and `counted_taxid` and `entry_key` on
  each watched entry, whose `taxid` may now be null.
- **A preview of a new interface at `/v2`** (React, read-only), served by
  the same server when the package was built with its frontend; the Dash
  header links to it only then. It shows the run state, header status,
  verdict strip, readiness and sample selector, and on its Dashboard the
  verdict banner with attribution, the pathogen alert panel and the sample
  list, worded on the Python side (only the marks for a sample's yes/no
  properties are composed in the browser). It makes no request outside the
  server and sends a content security policy that forbids one. It does not
  replace the Dash interface, which covers everything else. The release
  builds the frontend into the wheel and the sdist, so an installed package
  needs no Node; without a build `/v2` names the command that makes one and
  `nanometa-prepare doctor` reports it.
- **HTTP API additions** (read-only, under `/api/v1`): `GET /alerts`, the
  pathogen alert panel built from the same matching as the verdict;
  `GET /alerts/{taxid}/samples`, every sample row of one card;
  `GET /run/readiness`, the readiness checklist with the Start gate's
  answer and the header badge's label; the header status line on
  `/run/status` and the verdict's tone and attribution wording on
  `/verdict`; the event `readiness.changed`. The schema is at
  `/api/v1/openapi.json` (`docs/api-reference.md`).
- **The event `config.changed`.** The state hub publishes it when the
  configuration or the active watchlist changed, so that an open `/v2`
  page refreshes what depends on them (the verdict, the alert panel, the
  sample list's negative-control marks, readiness and the organisms
  lists) when the verdict itself is unchanged: for example a watchlist
  entry that is not detected, enabled or disabled under BELOW ALERT
  THRESHOLD, or a declared negative control. Dash tabs relay it to other
  tabs of the browser and do not refresh for it.
- **An Organisms page in the `/v2` preview** (`/v2/organisms`, read-only):
  the summary, the watched organisms with their detected and not-detected
  cards, the top organisms, filters, a sortable table, export and each
  sample's age since its last data. It reads one sample's view and filters
  the loaded rows in the browser by a rule defined once in Python, with the
  filters in the URL. The Watch and Validate buttons, the on-demand
  validation dialog, the Details action, the help card and the operator
  guide are not on it yet. Its parity with the Dash tab is recorded in
  `docs/parity/organisms.md`.
- **HTTP API additions for that page:** `GET /organisms` and
  `GET /samples/{sample}/organisms` (the view the Dash tab now renders
  from; a sample name not in the current sample list is 404), and
  `GET /organisms/export` and `GET /samples/{sample}/organisms/export` (the
  file Dash's export writes for the same rows); `last_data_at` on each
  sample and `server_time` on `GET /samples`.
- The typed HTTP API, the state hub and the event stream of the previous
  phase (decision records 0011 and 0012 in `docs/decisions/`) are also
  unreleased and ship with this release.

- `scripts/field_run_triage.py RESULTS_DIR [--json]`: every per-sample read
  count the GUI could show (Kraken2, SeqKit merged and per batch, chopper's
  input and kept counts) side by side, the samples whose counts describe
  different reads, and the run's outcome, failed tasks, lost-input markers
  and the pipeline's file-size read estimate. For reading a results folder
  brought back from the field.

### Changed

- **The Dash Validation tab's sequence-matching sub-tab renders from the
  same view as the API** (`viewmodels/validation.py`,
  `viewmodels/validation_reads.py`); the Validation store holds that view
  with one copy of each result. The Genome Coverage and Consensus sub-tabs
  render from the coverage and consensus views as well
  (`viewmodels/validation_coverage.py`, `validation_coverage_detail.py`,
  `validation_consensus.py`); the coverage plots keep the derived numbers
  per PAF version, so a change of the depth threshold no longer parses the
  PAF again (the parse was 174 ms of a 5 Mbp reference's 1.3 s per change in
  Dash, the rest the figures), and a
  malformed PAF line is logged once per file version rather than once per
  line and parse.
- **The Dash Taxonomy tab renders from the same view as the API**
  (`viewmodels/taxonomy.py`), so the two interfaces draw the same figure;
  the chart builders return the figure with its caption and legend as data
  and Dash puts them back into the figure as before.
- **The `/v2` build checks each page's chunks against a size budget**
  (Quality Control 20 kB, Taxonomy 425 kB, Validation 20 kB gzip) and
  fails when plotly.js could reach the first load. `maplibre-gl`, a dependency of plotly.js, is
  overridden to 6.20.0, which carries no known advisory.
- **The Dash Dashboard, Pathogen Report and Reports tab render from the
  same view models as the API** (`viewmodels/dashboard.py`, `notices.py`,
  `throughput.py`, `pathogen_report.py`, `reports.py`), so the two
  interfaces state the same figures and words. The general alerts are
  computed once per results folder and change, for every tab and the API
  together, so the alert engine's history no longer advances once per
  reader. A figure that was not measured shows "--" where it showed "0".
  The throughput tile's rate is averaged over 40 s whatever the polling
  cadence.
- **Pipeline report files are served from the session's results folder,
  sandboxed.** A report opens in a unique origin with a content security
  policy that allows no external request, from the folder's own handle
  without following a symbolic link; a trace beyond 5 MiB is cut with a
  stated last line. The Dash tab's report links name their folder in a
  signed parameter, so a link opened in one tab no longer serves the
  folder another tab rendered last.
- **The BLAST badge thresholds (80 and 50 percent) have one definition**
  (`core/utils/validation_levels.py`), which the Organisms tooltip, its
  help line, the validation results card and the badges read. No wording
  changed. The Organisms tab renders from the same view model as the API
  (`viewmodels/organisms.py`).
- **The readiness checklist is computed by one service in the app
  process**, which the dashboard and the API both read; the state hub never
  runs a check. Under the default server its probes start with the server,
  so `docker info` and `nextflow -version` run once a minute from start-up,
  not only after a first browser tab has opened.

## [0.20.0] - 2026-11-24

**Requires nanometanf v1.12.0**: this release sends a digit-only sample
name, a single taxid to validate and a schema-validated `--validation_only`
launch, which v1.11.0 refuses, and Start Analysis refuses an older checkout
by name.

Most of the changes below come from audits between 2026-10-28 and
2026-11-24 and from live tests of the interface. Start is gated on the
readiness checklist and the run lock records the pipeline's process; the
launch sends the machine's memory ceiling; on-demand validation shares the
main run's resolution and reads the incremental classifier's output;
watchlist matching, the taxid mapping and the exported report key on entry
identity, and GTDB report names match NCBI watchlist names. Values the
interface showed without having measured them (QC rates, read-filter
counts, validation identity, organism counts, export totals) are now
measured or marked as not measured. The Sankey and Sunburst charts place
each taxon under its nearest displayed ancestor, colour by lineage and mark
watched taxa.

### Fixed

- **Medium findings of the 2026-11-24 live test.** Each displayed value is
  now measured, or marked as not measured:
  - Alert cards' validation badge: BLAST is no longer hidden by a minimap2
    row for the same pair; identity is read-weighted over the samples that
    were measured (failed samples' zeros pulled it down) and labelled
    "N% identity (in k of n samples)".
  - Validation criteria banner states the read and breadth floors that
    decide CONFIRMED and describes MAPQ as a counting filter, not a rule.
  - QC table "Avg. Q score": a sample with no reads shows "--", not
    "Invalid Number"; fastp runs no longer show `10 + 25 x Q30` as a mean
    quality (fastp reports none).
  - QC read statistics on chopper/filtlong runs: the Kraken2 total (which
    counts filtered reads) is no longer shown as the raw count, so the
    "passed 100%" line and the fixed 60/30/10 removal split are gone; the
    lines say "not recorded". The N50 card no longer blames "FASTP mode".
  - QC guidance judges a pass rate only where one was measured; every
    sample of a NanoPlot-only run was told to re-sequence.
  - QC plots on seqkit runs use the loader's sample name ("run.2" was
    "run") and each sample's file time (all points sat at "now").
  - QC export writes the Q20/Q30/GC the Base Quality card shows (one shared
    computation, `fastp_quality_rates`) and the pooled seqkit metrics.
  - Organisms TXT export: "Total DNA Sequences" is the sample's read total,
    not the table's reads summed across ranks (a genus row contains its
    species); the % note says what it is a share of.
  - Dashboard tile "Species Detected" is now "Organisms Found" and counts by
    the Organisms tab's rule (`count_organisms_found`, moved to
    `core/taxonomy/ranks.py`).
  - Organisms "Minimum abundance": a typed 0 is 0 (it became 0.1) and
    values such as 0.05 are accepted.
  - The alert panel no longer reports "Overall quality 50%" from an average
    read length when no quality was measured.
  - Dashboard sample table: the row selection clears when the dropdown names
    another sample, so clicking the same row again selects it.
  - Welcome text, Apply tooltip and help text describe what is kept
    ("Last Session", restored through Configuration > Load); the header
    badge reads "Session saved" instead of "Auto-saved".
  - Add Custom Species refuses a non-positive taxid or threshold and a
    species already on the list (same taxid pair or name), with a message.

- **Organisms-tab inline BLAST validation badge resolves on GTDB/flextaxd
  databases.** `validation_loaders._load_blast_validation_data_uncached`
  matched each watched organism by its NCBI taxid only, while on a flextaxd
  build nanometanf names the per-read BLAST files and keys the Kraken2 report
  by the grafted *db* taxid (e.g. *B. anthracis* `Bacillus_A anthracis` at
  4005020, not 1392), and the organism card looks the result up by that same
  db taxid. The badge therefore read `no_data`/0% for exactly the grafted
  select agents even when confirmatory BLAST ran. The loader now matches on
  the db taxid then the NCBI taxid (`_candidate_taxids`) across all three
  tiers and stores the result under both ids; `main_tab` forwards `db_taxid`
  from the watchlist store. On an NCBI database `db_taxid` is unset and the
  behaviour is unchanged. Pinned in
  `tests/test_validation_loaders.py::TestFlextaxdDbTaxidMatch`.

- **`paf_breadth` computes genome breadth per reference sequence.** The
  lightweight coverage summary that feeds the Validation tab's
  CONFIRMED-vs-PARTIAL grading pooled every contig's intervals into one
  coordinate space and divided by the longest contig, so a multi-contig
  reference (chromosome + plasmids, or a draft assembly) over-counted breadth
  and could exceed 1.0. It now merges intervals per target name and divides by
  the summed length of the contigs seen, matching `parse_paf_coverage`. Pinned
  in `tests/test_paf_parser.py::TestPafBreadthPerContig`.

- **Doc:** `parameter_mapping._validation_params` docstring said
  `min_reads_for_validation` defaults to 50; the real default is 10.

### Added

- **`nanometa-prepare doctor` row "nf-schema plugin".** nanometanf pins an
  nf-schema version (3.0.0 since 2026-10-29) and Nextflow fetches it from
  registry.nextflow.io when the plugin cache lacks it. Two paths depend on
  the cache rather than the network: a GUI Start seeds each run's `NXF_HOME`
  from `~/.nextflow` and a bundle export copies `nf-schema-<ver>` from the
  cache, so a build machine without it shipped an air-gapped bundle that
  failed at the registry probe. The row reads the pin from the checkout
  (`--pipeline`, else the default pulled checkout under `NXF_ASSETS` /
  `NXF_HOME/assets` / `~/.nextflow/assets`), lists the cached versions and
  names the one command to run while online. `_seed_nextflow_home` now links
  `plugins/` beside `framework/` and `capsule/`, so the cached plugin is what
  a per-run home sees. The log scanner also recognises nf-schema's
  "Value is [string] but should be [integer]" as a wrong-typed parameter.
  The doctor's checks moved from `cli/prepare.py` into `cli/doctor.py`
  (the former crossed the 800-line code-size gate); `prepare` re-exports the
  names. The Java row now shows the `java -version` line that names the
  version rather than a `Picked up JAVA_TOOL_OPTIONS` banner.

### Fixed

- **On-demand validation surfaces a clean failed result when the offline
  environment cannot be built.** `OnDemandValidator.validate_via_nanometanf`
  called `NextflowManager._build_nextflow_env` outside its `try`, and that call
  `raise`s `RuntimeError` in offline mode when a configured conda cache is
  missing (a moved or not-yet-restored bundle); `RuntimeError` was not in the
  except tuple, so it escaped uncaught in the background worker instead of the
  designed `None` return that `validate_organism` turns into a failed
  `ValidationResult` with an actionable message. The build is now wrapped and
  writes the message to the run's failure log. Pinned in
  `tests/test_on_demand_validator_offline_env.py::TestEnvBuildFailureIsCleanResult`.
  (The file crosses the 800-line code-size ceiling by a few lines for this
  guard; its launcher was already a baselined large function, so the baseline
  records the file rather than splitting the module for a six-line fix.)

- **`report_missing_paths` no longer flags the bundle-relative pipeline-source
  sentinel.** `./pipeline_source` / `../nextflow_plugins` are sentinels
  `normalise_path` deliberately preserves (resolved at bundle-import time), but
  the missing-path probe `os.path.exists`-checked them against the working
  directory and raised a spurious startup toast. Those prefixes are now skipped
  alongside `remote:` / URL / `git@`. Pinned in
  `tests/test_path_utils.py::TestReportMissingPaths`.

- **The dashboard Alerts panel surfaces a pipeline ERROR on an output-less
  run.** `compute_overall_status_cache` recomputed only on a results-fingerprint
  change or a non-redundant interval tick, and a run that errors without
  writing to the watched data subdirs does not change the fingerprint, so the
  cache never re-ran `run_status_for_alerts` with the error state and the alert
  engine's error/completion branch saw a healthy run. The cache now bypasses
  the redundant-interval gate on a run-state change (ACTIVE / ERROR / COMPLETE
  / STOPPED / STANDBY), mirroring the verdict banner's `_VERDICT_LAST_RUN_STATE`
  bypass; `backend-status` stays a State so its per-tick churn does not defeat
  the gate. Pinned in
  `tests/test_dashboard_tab_callbacks.py::TestStatusCacheRecomputesOnRunStateChange`.

- **Doc:** three QC callbacks (`update_per_sample_table`,
  `update_base_quality_card`, `update_read_statistics_card`) had their
  docstring placed below the `active_tab` guard, making it a dead expression;
  moved above the guard. No runtime change.


- **A post-run Apply that moves the results folder survives.**
  `hydrate_app_config_from_live_run` overlaid the launched config
  (`backend_manager.config`, set at Start and kept after the run ends) onto a
  tab whose resolved results dir differed from the run's, on every tick. Once
  a run finished and the operator applied a new results folder for the next
  run, that tab's new folder differed from the finished run's, so it read as a
  fresh "tab holding another folder" and was reverted to the old run's config
  on the next poll. Hydration now acts only while `status.running`; after the
  run ends the operator reconfigures freely, and a fresh tab opened afterwards
  is adopted by `reseed_config_after_refresh` (which already fires for a
  completed, errored or stopped run) rather than here. Pinned in
  `tests/test_startup_callbacks.py::TestPostRunReconfigurationSurvives`; every
  mid-run hydration test is unchanged.
- **An NCBI watchlist name matches its GTDB counterpart without a taxid
  mapping.** The live name matcher (`TaxonomyMatcher.build_entry_index` /
  `match_row_indexed`, used by the dashboard's detection pass, the exported
  report's threat screen and the custom-watchlist alert resolver) indexed
  only an entry's cheap name forms, never the speculative GTDB genus-suffix
  forms. So on a GTDB database the operator had not scanned into a taxid
  mapping, an entry named `Bacillus anthracis` could not reach a report row
  named `Bacillus_A anthracis`: the genus differs, so the genus+species and
  substring tiers both miss, and the only bridge -- the taxid-mapping
  collection -- was absent. `build_entry_index` now takes
  `generates_gtdb_variants` and, when set, indexes each entry's GTDB
  genus-suffix forms at the variant tier, exactly as the taxid-mapping
  `match_strategies` gate them. The flag is derived from
  `DatabaseProfile.generates_gtdb_variants` (GTDB or undetectable
  nomenclature; unknown counts as generate, so a GTDB report is never
  silently missed before indexing) at all three call sites, folded into the
  manager's index cache key, and off by default so the NCBI path and every
  existing caller are unchanged. Pinned in
  `tests/test_gtdb_suffix_matching.py`.
- **A custom watchlist entry with no `alert_threshold` screens at its threat
  level's default, not a flat 10.** Three paths defaulted an unstated
  threshold to 10 where `WatchlistEntry.from_dict` derived it from the threat
  level (critical 5 / high 10 / moderate 50 / low 100): the `PathogenEntry`
  dataclass field, `PathogenDatabase._load_user_watchlist`'s `defaults` dict,
  and the custom-entry branch of `check_for_dangerous_pathogens`. The same
  custom critical entry therefore alerted at 5 reads on the dashboard's
  watchlist pass and at 10 through the alert database, and a critical entry
  loaded straight from YAML was half as sensitive as the table intends.
  `alert_threshold` is now `None`-when-unstated everywhere and derived through
  the one `default_alert_threshold` table; an explicit operator value is
  always kept. The Watchlist tab's pathogen row shows the derived value rather
  than a flat placeholder, and `docs/configuration.md` states the per-threat
  defaults. Pinned in `tests/test_custom_watchlist_threshold_default.py`
  alongside the existing `tests/test_alert_threshold_single_default.py`.

- **A mid-run Apply Settings survives the next tick.**
  `hydrate_app_config_from_live_run` copied the live config (what the
  pipeline was launched with; Apply never changes it) over every tab's
  `app-config` on every poll while a run existed, so a
  `negative_control_samples`, `min_reads_for_validation` or
  `update_interval_seconds` applied mid-run was reverted within one poll
  while the toast promised it took effect now (bug audit 2026-11-06,
  finding 13). A tab that already carries the run's results dir has been
  hydrated and now receives only the running-run path keys
  (`RUNNING_RUN_PATH_KEYS`, the set `pin_running_run_paths` holds on
  Apply); a tab without it, or holding another folder, still receives the
  live config wholesale.

- **The alert engine receives the run's real state.** `_generate_alerts`
  read `running`, `completed`, `error_count`, `pending_files` and
  `processed_files` off the overall-status dict, which nothing wrote, so
  the completion, error and backlog alerts could never fire (bug audit
  2026-11-06, item 37). `compute_overall_status_cache` now merges
  `run_status_for_alerts(backend_status)` into the cache, translating the
  backend's `files_processed` / `files_waiting` / `errors` to the engine's
  names. The dead `active_alerts` key, "calculated later" by nothing, is
  gone.
- **A launch that failed before Popen no longer stays "running"** (audit
  2026-11-06, finding 6; 198 of 200 launches on the reproduction).
  `NextflowManager.start` sets the running flags before it spawns the
  launch thread, so a thread that fails at once (unwritable log, offline
  mode with a missing conda cache) has the last word; the monitor then
  records PIPELINE ERROR with the launcher's own message instead of
  showing SCREENING until an operator Stop labelled the run stopped.
- **A Stop pressed after Nextflow exited keeps the run's real outcome**
  (finding 8). `BackendManager.stop` asks the workflow manager first and,
  when the pipeline is already gone, classifies through the same terminal
  path the monitor uses -- a completed run stays completed and no
  `stop_reason: operator` is written. A Stop that fails while the pipeline
  may still be alive keeps the lock and the running state.
- **The finished run's monitor thread no longer releases the next run's
  lock** (finding 12). The lock is released under the status lock before
  the monitor's final sleep, every release carries the lock generation the
  thread started with, the loop exits when a newer run begins, and
  `start()` joins a live previous monitor briefly. Companion: a refused
  `_acquire_lock` no longer adopts the holder's lock path, and
  `_record_final_status` writes where `write_run_metadata` wrote.
- **A PID another user owns is alive, not stale.** `_process_exists`
  returned False on `PermissionError`, calling another operator's live lock
  stale (finding 27).
- **The Nextflow report, timeline and trace exist on a GUI run** (finding
  23). `-with-trace`/`-with-report`/`-with-timeline` replace nanometanf's
  `pipeline_info/` targets rather than copying them, and all three pointed
  at `<data_dir>/logs/`, so the Reports tab's three Nextflow entries were
  always absent and the export never carried them. The launcher now names
  the trace `<outdir>/pipeline_info/execution_trace_<ts>.txt` (the status
  poller reads that path) and sends no report/timeline flag; the pipeline's
  config writes both.
- **Archive moves `realtime_stats/`, `realtime_reports/`, `chopper/`,
  `filtlong/` and `assembly/`** (finding 24). Left behind, a previous
  real-time run's throughput figures stood on the Reports tab for a whole
  batch run.
- **On-demand validation launches under the machine's ceilings** (finding
  32): the command carries `--max_memory` and `--max_cpus` from the same
  resolver the main launch uses (`resource_ceiling_params`). BLAST and
  minimap2 asked `8.GB * attempt` under the pipeline's 16 GB default, so an
  8 GB laptop aborted where the main run had been clamped.
- **On-demand results are written atomically and read back under the key
  they were written with** (finding 35). `_save_results` claimed
  write-then-rename and did a plain write; it wrote `percent_validated`
  where `load_validation_result` read `validation_rate`, so a reloaded
  result carried 0.0.
- **The GUI reads the incremental classifier's per-read output** (finding
  4, GUI side). `ReadExtractor` resolves
  `kraken2/<sample>.cumulative.kraken2.output.txt`, else every
  `kraken2/<sample>/batches/batch_N.kraken2.output.txt`, before the flat
  standard-branch names it alone looked for; `parameter_mapping` sends
  `save_reads_assignment` / `save_output_fastqs` when the config sets them,
  not only when watchlist validation runs. The pipeline half (publishing
  the classified FASTQ and a flat per-read output in incremental mode) is
  nanometanf WP2a; CLAUDE.md states what the pipeline publishes today.
- **Compatibility floor is nanometanf 1.12.0** (finding 28): the first
  version that accepts the digit-only `sample_name`, the single-taxid
  `taxids_to_validate` and the schema-validated `--validation_only` the GUI
  sends. A `1.12.0dev` checkout passes as the development pre-release of
  the floor; 1.11.0 is refused by name.
- **Three probes looked at the wrong thing** (finding 37): the readiness
  "Input Directory" check counts top-level `*.fq*` beside `*.fastq*`;
  `_check_db_index` and `mobile_lab_preparer` probed a `{db_hash}_index.pkl`
  that `TaxidMapper` deletes and rebuilds (the preparer's skip-existing
  never skipped; the readiness row passed on a pickle-only install), both
  now probe the `_index.json` the mapper writes.
- **The validation parser re-probes its layout on every read** (audit
  2026-11-06, finding 7). The shared `ValidationParser` chose between
  `blast_validation/`, `validation/blast/`, `validation/` and `blast/` once,
  at construction. With `validation_method: both` minimap2 finishes first,
  so the parser built on the first poll pinned `validation/`, and every
  `blast.tsv` published later into `validation/blast/` was outside its glob:
  the BLAST sub-tab stayed empty for the life of the process while a fresh
  parser found the result. The layout is now probed at the start of each
  read (four `exists` calls; a changed answer drops the results cache), and
  nanometanf's `validation/blast/` is globbed for TSVs and their stats
  sidecars even when a legacy top-level directory resolves first.

- **A stability-window skip is transient in every loader, not only the
  Kraken2 ones** (finding 10). The validation parser, the three fastp
  loaders and the seqkit batch loader skipped a file younger than one
  second and then cached the reduced result under a fingerprint that
  already included that file. The window closes by time passing, which
  changes no mtime, so the file stayed out of the totals until something
  else changed under the directory: in batch mode the last fastp JSON
  written was missing from the QC totals, in real time a BLAST pair caught
  mid-rewrite disappeared. `loader_utils.StabilitySkips` records the skip
  and the store is withheld on that call, the `transient_skip` rule the
  Kraken2 loaders already followed.

- **The mtime-cache fingerprint is taken before the parse, not after**
  (finding 11). `_store_mtime_cache` fingerprinted the sample's files at
  store time; a cumulative report rewritten between parse and store was
  cached under its new fingerprint with the frame parsed from the old
  content and served as `hit` until the next rewrite -- permanently when
  the rewrite was the run's last (the file said 999, three reloads returned
  100). `_mtime_cache_lookup` returns the fingerprint that decided the
  miss, and `load_kraken_data`, the fastp/nanoplot/seqkit loaders and
  `load_blast_validation_data` store under it. No extra filesystem walk:
  the store no longer computes one.

- **The on-disk BLAST fallback divides by the clade** (finding 22).
  `load_blast_validation_data`'s `blast.tsv` fallback took the per-rank
  `reads` column as its denominator while the pipeline validates the clade
  (`KreportTree.cladeOf`); on the documented *F. tularensis* report (3,406
  direct / 9,602 clade) the rate read 282%. It now uses `cumul_reads`
  (falling back to `reads`), clamps the rate to 100, and keys its cache
  entry on the sample's Kraken2 reports as well as `validation/`, so a
  report that advances is not served with the old rate.

- Four cache-hygiene items from the same audit (37): `_file_mapping_cache`
  is cleared by `invalidate_sample_cache` (the inventory listed it as
  cleared at a run boundary while nothing cleared it, so a new run into the
  same outdir could be answered with the previous run's file mapping); the
  staleness scope is the parent of the LAST `kraken2` path component, so a
  results tree under a directory itself named `kraken2` is flagged under
  the right scope; `paf_breadth`'s cache is read, evicted and written under
  a lock (two callback threads scanned and inserted concurrently); and
  `load_kraken_latest_batch` returns an empty frame when the batch winner
  exists but cannot be read this poll instead of falling through to the
  standard report, which is a different horizon (the incremental layout's
  placeholder or whole-sample total).
- **Fuzzy name matching no longer binds a watchlist entry to a congener.**
  `FuzzyMatchStrategy` scored the whole name at 0.85, and its candidates all
  share a genus, so `burkholderia mallei` against `burkholderia pseudomallei`
  scored 0.864 and was accepted -- a melioidosis sample raised a glanders
  (Tier 1) alert under the wrong organism's name, with no ambiguity
  disclosure. The species epithets are now compared on their own at the same
  threshold: a typo inside one epithet still matches, a GTDB polyphyly suffix
  is not a difference, and a genus- or family-level entry is not gated.

- **The exported report screens the watchlist through the taxid mapping and
  the matcher.** `_match_entry_rows` compared `db_taxid or taxid` against the
  frame's taxid column and fell back to an exact lowercase name compare, so on
  a GTDB/flextaxd database *Bacillus anthracis* (NCBI 1392) against the row
  `Bacillus_A anthracis` (4005020) matched nothing: every entry read
  `detected=False` and the report printed the green "NO WATCHED ORGANISMS
  DETECTED" for a run the dashboard alarmed on. Row resolution moved to
  `core/export/watchlist_screen.py`, which adds the mapping collection's
  `db_taxid` and routes the name fallback through `TaxonomyMatcher` at the 0.7
  alert floor; the collection is loaded from `{db_hash}_mappings.json` when the
  export runs in a worker with no singleton.

- **A bare trinomial watchlist entry resolves to its subspecies node.**
  `parse_binomial` set the subspecies only for the explicit `subsp.` spelling,
  so *Francisella tularensis holarctica* generated only species-level variants
  and landed on the parent species wherever the database writes `subsp.` --
  collapsing Type A and Type B onto one match. A trinomial's third word is now
  the subspecies epithet (rank words, serovar codes and strain numbers
  excluded) and the `subsp.` form is generated ahead of the species fallback.

- **A watchlist override lands on the entry it names.** `_apply_override`
  indexed `_entries[taxid]` while a fork entry -- same NCBI taxid, different
  `db_taxid` -- is stored under its own key, so an override for one of the
  Bioshield *E. coli* variants moved another organism's threshold. It resolves
  through `resolve_entry_key`, and each exported override record now carries
  `db_taxid` and `name` so a session round trip can identify its entry.

- **A config naming a missing watchlist without `enabled` is reported.**
  `unresolved_watchlist_ids` defaulted the block's `enabled` to False where the
  loader defaults it True, so such a config loaded zero entries while the
  CRITICAL "Watchlist Files" row and the startup toast stayed silent.

- **The validation launch parameters fall back to `default_config()`.**
  `_validation_params` carried its own literals and two diverged:
  `validation_method` fell back to `blast` against a default of `minimap2`, and
  `e_val_cutoff` to `1e-10` against `0.01`. Invisible for a config read from
  disk, decisive for one built in code -- confirmation testing then ran a
  method the operator never chose at an e-value two orders of magnitude
  stricter.

- **The report's "Top Organisms" sorts on clade reads.** It sorted on the
  per-rank `reads` column while displaying Kraken2's clade `%`, so
  *F. tularensis* at 60% of a run ranked below *E. coli* at 2% and could fall
  off the end of the table.

- **A taxid mapping is keyed by entry identity.** Several watchlist entries
  legitimately share one NCBI taxid while naming different database nodes (GTDB
  polyphyly, NCBI subspecies), and `generate_mappings` wrote
  `mappings[ncbi_taxid]`, so the three Bioshield *E. coli* variants left one
  mapping and two database nodes resolved to no entry in
  `_build_db_taxid_index`. The key now follows `_identity_key`, rides the record
  as `TaxidMapping.entry_key` so a reload and a rescan reconstruct it, and the
  slim browser store keys on it too.

- **A custom watchlist entry is found however the report spells the name.** The
  lookup was an exact lowercase compare, and the miss did not merely lose a
  custom threshold: where the built-in database matched the row by substring,
  the "not in the watchlist" branch suppressed the alert entirely. Resolution
  goes through `TaxonomyMatcher` at the 0.7 floor, one pass over the rows.

- **Three taxonomy state files are written atomically.** The taxid mapping
  collection, the database index cache and the NCBI/GTDB taxonomy cache used
  `open(path, "w")`, which truncates first; a truncated mappings file loads as
  None and every entry then reads UNMAPPED -- a negative result produced by an
  I/O accident, over a file that also holds the operator's manual
  verifications.

- **The report's decision banner respects each entry's `alert_threshold`.** It
  alarmed on any detection, so one read of a critical entry rendered ACTION
  REQUIRED where the dashboard renders MONITORING. A below-threshold detection
  is still reported, as REVIEW RECOMMENDED.

- **`NCBIClient.get_lineage` honours the per-host circuit breaker.** It issues
  its own request (it needs XML) and consulted neither the breaker nor reported
  to it, so with NCBI degraded every lineage call still paid the full timeout
  after the breaker had opened, and its failures never counted towards opening
  it. A response that arrives but does not parse is still not counted.

- **`sample_name` is sent to the pipeline as a string.** A YAML
  `sample_name: 7` loaded as an int and reached nanometanf's `InputDetector`,
  which takes a String. The mapping coerces it; a digit-only name such as
  `007` is sent verbatim (nanometanf 1.12.0dev accepts it, and keeps it).

- Four places where the dashboard rendered less than it knew (field audit
  2026-10-28, M1, M2, M3, M8). A loader exception during a run showed a
  calm grey STANDBY; it is now the amber RESULTS UNREADABLE state with the
  error named. The final execution trace is re-read after Nextflow exits,
  so tasks that finished in the last poll window (the final aggregator, a
  last isolated failure) are counted, and a clean exit without a single
  task (a real-time timer that fired before any file arrived) reads
  "Complete - no task ran" instead of PIPELINE ERROR. The backend polls
  free space on the results volume every tick and the header and verdict
  subtitle say so below the 5 GB floor, since a full disk ends a run
  COMPLETE over truncated reports. And the first polls after boot stay at
  the active cadence, so a dashboard opened on existing results shows them
  within seconds rather than after the 60 s idle interval (79 s measured).
- The field install is documented, pinned and checked. `nanometa_live_env.yml`
  omitted six runtime requirements (dash-ag-grid, diskcache, psutil,
  multiprocess, dill, openpyxl), so an environment built from it failed at
  import and `pip install .` then reached PyPI, on a machine with no
  network; the file now carries every requirement at the same floor, with
  a test keeping it in step with `requirements.txt`. A Start into a new
  results folder gave the get.nextflow.io launcher a fresh `NXF_HOME` with
  no runtime jar, which it downloads and `NXF_OFFLINE` does not prevent;
  the launch now seeds the per-run home from `~/.nextflow` and
  `nanometa-prepare doctor` reports whether the runtime is cached. The
  Operator Guide gained the install steps the bundle does not cover and a
  pre-departure checklist ending with one real air-gapped run.
- On-demand validation launches on a default install. The launcher placed
  the configured `pipeline_source` in the command verbatim, so the default
  `remote:dev` became `nextflow run remote:dev`, not a project name, and
  every on-demand validation ended with "did not return a result". The
  launch now goes through the same translation as Start Analysis
  (`parse_pipeline_source`: repository plus `-r` revision, or a local
  checkout); the test asserts the command line.
- Start Analysis now refuses a run that fails a CRITICAL readiness check,
  and names the rows. The checklist looked like a gate and was not one: the
  header button's disabled attribute was the only barrier, the Preparation
  tab's Start button proxied past it, and the Start callback never read
  the readiness Store, so "Not Ready, 10/25 checks passed" sat above an
  enabled Start Analysis button. The refusal is server-side on every click
  (`readiness_blocks_start`); a readiness state never computed refuses too.
  `start_without_readiness: true` in the configuration, or
  `NANOMETA_ALLOW_NOT_READY=1`, starts anyway.
- A pipeline that outlives the dashboard is no longer invisible. Nextflow
  runs in its own session and survives a GUI crash; the lock recorded only
  the GUI's PID, so the next launch called the lock stale and started a
  second pipeline into the same results and work folders. The lock now
  records the pipeline's PID once known, a launch into a folder whose
  pipeline still lives is refused with that PID and how to stop it, a
  startup toast names such a run, and the lock is opened without
  truncating the holder's record (a second instance used to report an
  empty "Lock info").
- **The memory ceiling never rises above `--max_memory`.** `conf/base.config`
  raises `resourceLimits.memory` to `kraken2_memory_gb` so an operator's
  explicit PlusPFP size is honoured, and that also raised it above a
  laptop's RAM when the request was sized from a database larger than the
  machine (Nanometa Live sends `hash.k2d` + 4 GB); the local executor
  refuses a request above physical memory and aborts the run. The ceiling
  is now `min(max(16, kraken2_memory_gb), max_memory)`, and the three
  Kraken2 processes clamp their no-mmap retry (`full * attempt`, which
  asked for twice the RAM exactly when a segfault had made a retry
  necessary) to the same param. The 128 GB default leaves every existing
  invocation unchanged; Nanometa Live sends the host's own ceiling.
  Verified in a stub run: a 29 GB request under `--max_memory 12.GB` is
  traced at 12 GB.

- A Kraken2 database larger than the laptop no longer aborts the run at its
  first classifier task. The launch sized the request from `hash.k2d` and
  nothing compared it to the machine; nanometanf raised its memory ceiling
  to the request, and Nextflow's local executor refuses a request above
  physical memory with a message the header did not recognise. The launch
  now sends this machine's memory ceiling (`max_memory`, total minus 2 GB),
  which nanometanf clamps to; the readiness checklist gained a "Database
  Memory" row that is CRITICAL when the database cannot fit in memory and
  WARNING when it fits only through the page cache; and the header names
  the executor's refusal when it does happen.
- A pre-warmed conda bundle no longer arrives with every byte-compiled
  Python module corrupted. Import relocates the recorded build prefix with
  a NUL-padded rewrite meant for C string tables, and a `.pyc` is marshal
  data with length-prefixed strings: the bytes after the path shifted, the
  module failed at first import with "bad marshal data", and relocation
  reported zero failures. Conda byte-compiles every noarch package with the
  env's absolute prefix, so every Python-based pipeline process (the
  canonical writers, the Kraken2 merger and report generator, taxpasta,
  multiqc, nanoplot) was dead on arrival on an air-gapped machine.
  Relocation now removes a `.pyc` that carries the old prefix (Python
  regenerates it from source) and counts the removals; the bundle-deploy
  workflow gained a job that builds a real Python environment under a
  padded prefix, moves it, relocates it and imports a byte-compiled module
  with the relocated interpreter.
- A finished batch run is no longer described as "still classifying". A
  chunk whose reads the quality filter removes entirely never reaches the
  classifier and gets no per-batch report, so the chunk plan was never
  matched on disk and the verdict subtitle read "preliminary: 1 of 5
  barcodes still classifying" under a COMPLETE badge, permanently. The
  progress helper now reads the run's final status: a completed run counts
  every planned barcode as complete, and a stopped or errored run says "not
  fully classified" instead.
- The "Validating Entries" modal no longer flashes on every page load. The
  background validation worker took the per-row Validate buttons as its own
  Inputs; rendering the table adds those buttons, which fires the callback,
  and the worker's running clause opened the modal for the seconds the
  worker process took to start before the body's guard could decline. A
  main-process gate now admits only a genuine click and writes a request
  Store the worker fires from.
- The "All Samples" `%` column is the clade share, as in a Kraken2 report.
  The aggregate divided direct reads by the total, so a genus showed only
  its unresolved reads and root and domain read 0.0%, and the Organisms
  tab's minimum-abundance filter kept different rows than for one sample.
- Sankey proportions are shares of all reads. The total summed cumulative
  reads over every rank, which counts each read once per rank, so every
  percentage was several times too low.
- Sunburst sectors count each read once. Node values are cumulative, but
  the chart used `branchvalues="remainder"`, which adds a parent's value on
  top of its children's: deeper branches outweighed shallower ones and the
  "Of parent group" figure was wrong.
- A sample whose report holds no reads is shown as "No reads" in the
  Dashboard sample table, not "Excellent / Complete / 100.0%". The table's
  read count and match rate use the same definition as the dashboard tile.
- Watchlist cards keep one row per entry. Entries sharing an NCBI taxid but
  naming different database nodes (*E. coli*, *E. coli_E*, *E. coli_F*)
  were collapsed into one card, which dropped a variant above its threshold
  from the Detected cards; each now reads its own node.
- The pathogen alert panel no longer stays stale for up to two minutes when
  two triggers arrive within its 2 s debounce: the dropped render was
  recorded as shown before the debounce declined it.
- The Organisms, QC and Validation panels show the last batch of a run. A
  poll landing within a second of a new report rendered without it (the
  loaders skip a file that may be mid-write) and recorded the fingerprint
  as rendered; the file then settled without changing the fingerprint. The
  fingerprint now marks a subdirectory whose newest file is still settling.
- The Preparation tab's Start Analysis button follows the header button. It
  forwarded its click to the header button even when that was disabled
  (visualization-only mode, failed readiness), and during a run, when the
  header button is Stop, it opened the stop prompt.
- The header throughput tile reports a stall. Its rate window holds about
  50 s of ticks and the stall threshold is 120 s, so from the window alone
  a run whose reads stopped read "idle" for ever; the last-progress time is
  now carried across ticks.
- The Dashboard alerts panel no longer raises CRITICAL "0.0% of sequences
  classified" before any data exists: an unmeasured rate was read as 0.0.
- The "High number of pending files" alert counts files not yet processed.
  The engine was given every read file in the watched folder, processed
  ones included, so a mostly classified real-time folder of 400 files
  raised it with 10 waiting.
- The ACTION REQUIRED count matches the organisms named under it. It
  included moderate-tier hits, which are now stated separately ("plus N
  moderate-risk").
- Alert-card confidence uses the Pathogen Report modal's bands, and a
  MODERATE card draws an amber bar (the component tested for "MEDIUM" and
  drew the red bar of LOW).
- The banner's elapsed time stops at the end of a completed or failed run.
  Only a stopped run recorded its end time.
- Pooled QC statistics are weighted. "All Samples" read length, quality,
  Q20/Q30 and GC were plain means across samples, so a 10-read sample
  counted as much as a 1,000-read one; mean length is now total bases over
  total reads and the per-base figures are base-weighted. An N50 or median
  that cannot be derived (several samples, or summed real-time batches,
  including nanometanf's merged seqkit row) is shown as unknown rather than
  as the largest N50, the mean of N50s, or the mean read length.
- The Taxonomy filters apply to both charts. "Minimum DNA Sequences" was
  ignored by the Sankey and applied to direct reads of species only in the
  Sunburst; both now hide taxa below the value on cumulative reads. The
  Sunburst honours the Domain selection, and its "Of total" is a share of
  all reads, as is the Sankey's "Proportion".
- In visualization-only mode the Validation tab says whether the folder
  holds validation results instead of "Validation is disabled. Enable it in
  the Configuration tab" beside a form showing it enabled, and the setup
  welcome dialog is not shown.
- The Configuration tab is not marked Modified on a fresh load: a key the
  saved configuration lacks is compared with the default the form shows.
- A page load no longer rewrites last-session.yaml. Dash re-fires the
  watchlist file toggles when they are added to the page, and each re-fire
  was applied and saved, which also flipped the header badge to Auto-saved.
- The readiness checklist states its warnings and critical failures beside
  the passed count, and the header pill names what blocks ("4 blocking")
  instead of "17/25 checks". A missing Nextflow is reported once, an HTTP
  error from the NCBI probe counts as reachable (the host answered), other
  network failures are described in plain words, and the Pipeline Source
  message points to the Configuration tab.
- Threat-level badges render in their level's colour. Bootstrap's default
  badge class overrode the inline colour, so every badge was grey and
  Moderate's dark text on grey was hard to read.
- The header lays out at 1366 px without the status text running under
  the Offline switch, and wraps at narrow widths.
- Per-tick cost: the per-sample freshness map is reused while the results
  fingerprint is unchanged (it scanned every batch-report directory each
  tick, 86-98 ms at 96 barcodes x 300 batches), and input-file counting
  re-lists only directories whose mtime changed (113 ms per refresh at 96 x
  500 files, inside the status lock).
- "Organisms Found" counts species with reads (subspecies included) plus
  genera whose reads resolve no further than the genus. It counted species
  and genus rows with direct reads, which missed a species whose reads sit
  in its subspecies and counted a genus beside its own species.
- A sample's QC files are its own and its batch/chunk companions only.
  "NTC" also matched "NTC_2" and "sample_A" matched "sample_A_rep1", and
  their reads were summed into the shorter-named sample.
- The Reports assembly panel lists declined targets and failed assembly
  tasks beside the assemblies that were produced; one assembly used to hide
  them all. A targeted assembly is headed with its taxid, so it is told
  apart from the same sample's metagenome assembly.
- A validation whose process failed is counted and named as failed, not as
  No Data ("not checked").
- The count of input files a real-time run did not classify comes from
  nanometanf's processed-inputs ledger, recorded when the run ends. The
  inbox-minus-processed figure counted files the age filter skipped and
  files an earlier run classified, and said they "arrived after the run
  ended"; without a ledger the header and report now state only the
  difference.
- backend-status changes only when the status does. The auto-stop
  countdown is published as a deadline and the store write is skipped when
  only the monitor's timestamp moved; each tick of a run used to re-fire
  the ~13 callbacks that take it as an Input.
- Test datasets generated by `scripts/generate_test_datasets.py` now build a
  valid taxonomic hierarchy by construction, fixing the intermittent CI
  failures in `tests/test_visualization_integration.py::TestDataLoading`
  (`Invalid indentation jump at <species>: 10 -> 14`). The generator assigned
  taxids to the intermediate ranks (D/P/C/O/F/G) with
  `hash(name) % 90000 + 1000`; CPython randomises `str` hashing per process
  (`PYTHONHASHSEED`), so on some runs two intermediate nodes collided on one
  taxid. The loader aggregates rows by taxid (the "All Samples" path), so a
  collision silently dropped one intermediate row and left a species following
  its family directly — a hierarchy the validator correctly rejects. Measured
  across hash seeds, ~2% produced a collision, matching the observed
  non-determinism. Intermediate ranks now draw stable, unique, non-colliding
  taxids from a reserved high block, so the hierarchy is valid regardless of
  `PYTHONHASHSEED` or the random species draw. (`mock_data_generator.py` was
  checked and is unaffected: it builds its tree from real, unique NCBI taxids.)
- `scripts/generate_6_barcode_dataset.py` (a standalone dev dataset generator)
  got the same stable intermediate-rank taxids, and its 70 synthetic organisms
  now form a strict taxonomic tree. Their ranks previously nested on
  non-dividing boundaries (genus `i//10`, family `i//20`, order `i//30`) with
  class/phylum keyed by `i%4`, so one synthetic genus landed under several
  phyla; the "All Samples" aggregate could not represent the non-tree and
  produced invalid indentation jumps for some random draws. Genus (`i//5`) now
  nests in family (`i//10`) nests in order (`i//20`), with a single consistent
  (phylum, class) pair per order.

- The Taxonomy charts draw every lineage. The Sankey linked a taxon only
  to an ancestor exactly one selected level up, so a lineage without that
  rank (Bacteria and Archaea have no Kingdom) or a taxon whose parent was
  capped out lost its links and was dropped: with the Overview preset
  Bacteria, 98% of the reads, vanished, and at the default cap of 10 a
  28,806-read F. tularensis was missing while the Sunburst showed it. Both
  charts now hang a taxon from its nearest displayed ancestor.
- The Subspecies Focus preset and the Subspecies level draw subspecies; the
  callback's level order had no "S1". The Life Domains selection redraws at
  once instead of waiting for the min-reads Apply button.
- Watched organisms stay on both charts whatever the cap and minimum-reads
  filter, with their lineage, and are marked: a warning glyph on the label,
  a hover line naming the watchlist entry and threat level, a red outline in
  the Sunburst and a red node in the Sankey.

- Dark mode keeps the alarm readable. The verdict banner and the pathogen
  alert cards keep their light backgrounds, but their text took the dark
  theme's light ink: "ACTION REQUIRED" was near-white on pale pink and the
  organism names on the cards were almost invisible. These surfaces now keep
  dark ink in dark mode.
- Configuration > Reset keeps the session's identity: its data and project
  folders, offline mode, port and visualization mode. It replaced app-config
  with bare defaults, which switched Offline off and sent every later
  session write to ~/.nanometa instead of the project.
- Configuration > Load lists the saved configurations. "Save for Later"
  wrote to a folder Load never listed, and the list was gated on a
  process-wide timestamp, so after a page reload Load said "No saved
  configurations found", even for the last session.
- A failed assembly is named on the Reports tab. The lookup read a
  "process" key the lost-input markers do not carry ("stage"), and a
  failure was checked after "not enabled".
- The Organisms-tab BLAST badge shows a BLAST confirmation when the
  aggregate lists the same pair by minimap2 only; it read "Not Verified".
- The single-batch BLAST view reads each batch's stats sidecar: every result
  read "Unknown, 0 of 0, Low Confidence". BLAST results built from files are
  named from the sidecar.
- The Pathogen Report modal counts a species' cumulative reads: a species
  whose reads sit in its subspecies read "0 sequences detected".
- Watched-organism cards show their threat level, category and annotation.
  They are built in a background worker whose watchlist is empty, and every
  card read "Unknown"; they now use the watchlist snapshot.
- Replacing an uploaded watchlist replaces what it screens: the removed
  entries stayed active until restart.

### Changed

- The Taxonomy charts colour by lineage by default: each top-level branch
  below Kingdom keeps one hue through every column or ring, so a branch can
  be followed across the chart (rank is already given by position). The
  seven hues are a validated colour-blind-safe set; further lineages are
  grey and red is reserved for watched organisms. The rank palettes remain
  under "Color by". Both charts share one title with a caption giving the
  read total, the unclassified share and how many taxa the filters hide;
  the Sunburst root is "Classified reads" with its share of all reads, its
  labels fit any orientation with ink chosen for contrast per sector, and it
  follows the Chart Height setting. The Sankey uses the full width, gives
  each node's share of its parent in the hover, and abbreviates a genus
  already drawn beside a species label ("E. coli").
- The PyPI upload is off by default: the publish workflow builds the
  distribution on every release and uploads only when the repository
  variable `PUBLISH_TO_PYPI` is `true`. The user guide installs from the
  GitHub release tag until the package is on PyPI.

## [0.19.0] - 2026-09-09

Every barcode gets a preliminary result before any barcode gets its final
one. **Requires nanometanf v1.11.0**: this release sends batch-chunking and
classifier-memory parameters the earlier pipeline does not declare, and Start
Analysis refuses an older checkout by name.

The 2026-09-06 audit measured how long a backlog of existing reads takes to
show a result for every barcode, in both processing modes, and found that
batch mode classified a whole barcode before showing anything and ran one
classifier task at a time on laptop RAM. The repairs below were measured
before and after; the full record is in
`docs/audit/time-to-first-result-2026-09-06.md`.

### Added

- Batch mode splits each sample into growing chunks instead of classifying a
  whole sample at once, so every barcode gets a preliminary result after the
  first, smallest chunk of every barcode has classified, rather than waiting
  for one barcode's full read set. The per-sample QC reports (NanoPlot,
  FastQC) run once per sample on every chunk's reads, not once per chunk
  (nanometanf `8a6286c`; an earlier build ran them per chunk and the QC
  backlog dominated the critical path). Measured on 12 barcodes x 20 files
  (11-CPU, 18 GB machine): the heavy corpus (4000 reads/file) reaches every
  barcode's first report in 86.9 s (spread 42.2 s), against an unchunked
  baseline of 208.6 s (spread 86.2 s) and an interim per-chunk-QC build that
  regressed to 461.7 s (spread 407.4 s); see
  `docs/audit/time-to-first-result-2026-09-06.md` for the full measurement.
- Kraken2 classification runs several samples in parallel where the database
  fits comfortably in the host's page cache, instead of one task at a time.
- The dashboard header, sample selector and verdict subtitle distinguish a
  preliminary batch-mode result from a complete one. The header counts
  complete, in-progress and pending barcodes; "preliminary" is reserved for
  the per-barcode badge and the verdict clause, which count different things.
- A "Chunked batch classification" switch in the Configuration tab, since
  chunking is a win on MinKNOW-sized files and a loss on very small ones.
  Disabled in real-time mode, where the setting does not reach the pipeline.
- Start Analysis refuses a nanometanf checkout below the required version
  (1.11.0 for this release) by name, and the readiness checklist reports the
  pipeline version.
- A README compatibility table pairing each GUI release with its nanometanf
  and Nextflow floor, fenced by a test against the code's own floor.
- Releases build and upload to PyPI through trusted publishing.
- `docs/decisions/`: ten decision records, and `CONTRIBUTING.md`.
- The server prints what is exposed when bound to a non-loopback host.

### Changed

- CI executes an imported singularity bundle on an amd64 runner, so amd64
  execution of a bundled image is observed rather than assumed.
- The user guide's prerequisites name Python 3.11 and Nextflow 26.04.0.

### Fixed

- A bundle import rebases `data_dir`, `genome_cache_dir` and `nanometa_home`
  onto the field installation, so the imported configuration no longer
  points at the build machine's directories, and clears `results_dir_override`,
  which named a build-machine folder the launcher would have recreated.

## [0.18.0] - 2026-09-04

Assembly stops being a step that can run, succeed and publish a number that is
not a result. **Requires nanometanf v1.10.0**: this release sends assembly
parameters the earlier pipeline does not declare, and its schema rejects them.

The 2026-09-03 audit drove real runs of both assemblers and measured what depth
the data could actually reach. On the demo corpus **no organism reached 2x of
its reference, where a usable draft needs about 30x** — yet a full-corpus run
published 63 contigs with an N50 of 12,368, built at a median coverage of 4,
and reported itself healthy. Assembly had also never appeared in any operator
documentation.

### Added

- **A declined assembly is a result you can act on.** Before assembling, the
  pipeline measures the sequence available for each target and divides it by
  the expected genome size. Where it falls short, the Reports tab shows what
  was measured rather than contigs:

  > barcode06, taxid 4007169 — insufficient depth
  > 0.43 Mb assigned; 0.23x of a 1.87 Mb reference. 30x is needed for a usable
  > draft, about 56 Mb more.

  A bar beside each target shows how far along the run is, so "keep
  sequencing" carries a number.
- **Depth is shown beside the shape.** The assembly panel gains a median-depth
  figure, and below 10x says outright that the contigs are fragments rather
  than a genome. The assembler states this in its own log and the pipeline
  records it per contig, but the summary the panel read never carried it, so
  an operator saw a contig count and an N50 and nothing to judge them by.
- **Assembly settings.** What to assemble (the whole sample, a detected
  watchlist organism, or both), the depth below which the run declines, how
  often to re-assemble during a live run, and whether to assemble below the
  floor anyway. Results produced that way are labelled as fragments everywhere
  they appear.
- **Assembly in the exported report**, both what was produced and what was
  declined. An exported run said nothing about it at all.
- **A readiness check** naming, before the run starts, the conditions that make
  it certain no assembly will be produced.
- **Documentation.** Assembly appears in the user guide and the configuration
  reference for the first time, including why a decline is normal.

### Changed

- **Assembly runs during a live sequencing run again.** It was switched off at
  launch because it assembled every arriving file separately and published each
  result over the last. Reads now accumulate per sample and the assembly
  re-attempts as they grow, with a final attempt when the session ends.
- **Miniasm is no longer offered.** It produces no assembly statistics, so
  choosing it left the Reports tab the form pointed at blank, and it has no
  build for Apple Silicon. A configuration file may still request it.

### Fixed

- **Off, declined, running, failed and produced are five distinguishable
  states.** The assembly panel rendered nothing at all for an empty result, so
  a run with assembly switched off and a run whose assemblies all failed looked
  identical.
- A failed assembly is named, drawing on the pipeline's own record of tasks it
  isolated.
- The launch no longer overrides an assembly setting without saying so on the
  Start toast.

## [0.17.2] - 2026-09-03

One fix, closing the last item the round-5 real-time drills left open.
Requires no pipeline change; nanometanf v1.9.0 remains the companion
release.

### Fixed

- **A real-time run whose input layout contradicts the selected sample
  handling now says so.** The Configuration tab rejects "By barcode" over a
  folder that already holds loose FASTQ files, but in real time the watched
  folder is legitimately empty when settings are applied, so that check
  could never fire. The run then grouped reads by what it found -- one
  sample per file under a by-barcode selection -- and nothing on any surface
  said so; the verdict attributed detections to filename stems as if they
  were samples. The layout is now compared with the selected mode on every
  poll, from the same directory listing that counts waiting files, and a
  mismatch is named in three places: the verdict banner's subtitle, the
  header while the run is active and after it ends, and the readiness
  "Input Directory" check, which fails with the change that resolves it. The
  converse case is named too, when per-sample subfolders arrive under
  "Single sample" or "Per file". A mixed layout, an unselected mode, or an
  empty folder is never called a mismatch. Verified on a live run: the
  banner read "the watched folder holds FASTQ files directly but By barcode
  is selected, so each file is being treated as its own sample" directly
  above the per-file names it explains.

## [0.17.1] - 2026-09-03

Three defects found by driving the four real-time drills the round-5 audit
had left unexercised, against the 0.17.0 build: running totals off, a null
timeout, Apply during a run followed by Continue, and the three
sample-handling modes. The drills also confirmed what already worked --
the null timeout path end to end, validation method "both" under real time,
and single-sample, per-file and custom-named folder grouping, the last of
these exercising the nanometanf v1.9.0 fix on live data. Requires no
pipeline change; nanometanf v1.9.0 is still the companion release.

### Fixed

- **A sample with reads could display as zero for over a minute.** When a
  sample produces nothing in a batch, the pipeline publishes a placeholder
  report holding a single zero-read row so the sample is shown rather than
  omitted. Its cumulative report is meanwhile rewritten every batch, so it is
  perpetually inside the stability window that guards against reading a file
  mid-write. Report discovery fell through to the placeholder, and the sample
  read as a measured zero. Measured on a live run: one barcode read 0 for 85
  seconds and again for 88 seconds, at a Stop and at a Continue, while its
  report on disk held 77 reads and the run's aggregate held 817. Discovery
  now keeps the cumulative report when the report it would fall back to
  carries no reads, so the sample serves its last known good data or reports
  itself unmeasured. Both are honest; a measured zero is not. The fallback is
  unchanged for a report that does carry reads, which is what it exists for.
- **"Running totals in live mode" did nothing in live mode.** The pipeline
  classifies incrementally whenever real-time mode is set, whatever the
  switch says, because the live cumulative counts are built from the
  per-batch results; it even records this in its own log. Turning the switch
  off changed nothing: the run produced the same output tree and the
  dashboard the same reads. The switch decided only in batch mode, which its
  label did not name. It is now labelled for what it does, disabled and shown
  on in real time, and left to the operator in batch mode.
- **Continuing a run said nothing about changed analysis settings.** Each run
  now records the classifier, read-filter and validation settings it used,
  and the output-collision dialog lists every one that differs from the run
  that wrote the folder, with its previous and current value. Continuing
  otherwise appended batches classified under one set of settings to
  cumulative reports built under another, with nothing in the result
  recording which rows came from which. A folder written before this release
  records no settings, and the dialog stays silent rather than guessing.
- **Applying settings during a run could move the next run.** The running
  analysis kept its own folders, as the confirmation said, but the results
  folder override was not held with them, so the next Start went somewhere
  else. The operator then got no collision dialog and no offer to continue,
  because the new folder was empty. The override is now held for the duration
  of the run like the folders it derives.

## [0.17.0] - 2026-09-03

Every control on the Configuration tab now reaches the pipeline, or is gone.
The round-5 audit (2026-09-03) took the form itself as the object of study:
33 numbered hypotheses across both processing modes, settled by unit probe,
headless browser drill or live run, with every launch snapshotted and diffed
against the form values through the GUI's own key mapping. 30 were confirmed
defects. Pairs with nanometanf v1.9.0, which carries the pipeline side.

### Fixed

- **A value the browser refuses never reached the server, and Apply said it
  had.** Dash does not send a number input's value when it violates the
  widget's `min`, `max` or `step`, so Apply validated the PREVIOUS value,
  reported "Changes Applied" and saved the old one while the field showed
  what the operator typed. The click now runs a browser-side validity pass
  first and the server Apply fires from its result, refusing with the
  offending fields named. Measured before the fix on the read-length field:
  500, 1000, 550, 2000 and 1234 were all silently discarded.
- **The step grid refused ordinary values.** The HTML step is anchored at
  `min`, so `min=1, step=50` accepted only 1, 51, 101 and the default 1000
  could not be typed back. Integer fields now step by 1, float fields by
  any.
- **A rejected Apply no longer reports success.** The validating callback
  owns the green feedback alert, the dirty-check baseline and the Modified
  badge, so a refused Apply changes none of them. Reset rebases and persists
  like Apply. A form restored from the session draft is not marked
  initialised, so the badge reflects the restored edits instead of hiding
  them.
- **Form fallbacks and config defaults agree.** The form loader reads every
  fallback from one function, so a config lacking a key shows the value the
  app will use; `min_reads_for_validation` showed 50 while the app used 10.
  Three keys absent from the defaults made the form read Modified before any
  edit.
- **CPU Cores reached nothing.** It wrote three keys: one the launcher never
  read, and two that pinned CPUs on process names the pipeline does not have.
  The field is now the pipeline's per-task CPU ceiling, and the generated
  config carries no validation CPU pins.
- **A start that failed before Nextflow launched was announced as "Analysis
  Complete. Results are up to date."** The completion detector now arms only
  on an authoritative running status, never on the optimistic write the click
  makes. A new Start clears the previous run's errors, which a successful run
  after a failed one used to inherit and be recorded as PIPELINE ERROR. A
  fatal process failure names its task in the run metadata.
- **Confirmation testing that cannot run says so.** Validation silently
  disabled for want of a reference genome now reaches the operator as a
  launch warning on the Start toast, rather than a log line under a switch
  still showing on.
- **A missing `--config` file is fatal in full mode**, as it already was in
  visualization mode; it used to boot on defaults with two log lines. A
  failing `nextflow -version` reports what the command said instead of
  "Nextflow not found", which was wrong whenever the binary ran and failed.
- **Real-time input checks.** A by-barcode configuration pointing at a
  directory that already holds flat files is now rejected with the same
  suggestion batch mode gives; it used to pass Apply and the readiness list
  in silence. Negative controls can be declared from the input directory's
  sample folders before the first run has produced output.

### Changed

- **"Check Interval" is retired.** Real-time intake is event-driven and with
  a batch size of one every file is a batch on arrival; the field reached
  only a logged legacy pipeline parameter. Classifier tasks ran 6 to 15
  seconds apart under a 300-second setting.
- **"Maximum file age" became "Skip pre-existing files older than"** and now
  drives a real intake filter in nanometanf. It used to map to an alert
  threshold the dashboard never displayed, so it excluded nothing: six files
  aged three hours were classified under a 60-minute setting.
- **The launch sends what the header assumes.** The real-time grace period
  travels when the config carries it, so the auto-stop countdown and the
  pipeline timer no longer disagree; a hand-edited timeout of 0 is sent as
  "no timeout" rather than a value the schema rejects; watchlist taxids are
  no longer sent as priority samples, which the pipeline matches against
  sample names; assembly is switched off for real-time launches, where each
  small batch was assembled alone and failed.
- **A sample folder is any direct subfolder holding reads.** A batch
  by-barcode run over custom-named folders generates a samplesheet so each
  folder is one sample even on an older pipeline.

### Removed

- Dead configuration keys and launch-gate text for input modes the pipeline
  does not have, and the last remnants of the retired temp-file setting.

## [0.16.0] - 2026-09-02

How a real-time run ends is now part of what the dashboard says, and the
read filter means one thing whichever QC tool runs. The round-4 real-time
audit (2026-09-01/02) drove three live runs, three Stop drills, two
Continue drills, a mid-run export, a corrupt-input injection and a hard
kill, then replayed captured snapshots through the loaders; the read-length
audit (2026-09-02) traced the cutoff from the Configuration tab to the
executed command. Every finding below was fixed and verified on a live run
or a replay. Pairs with nanometanf v1.8.0, which carries the pipeline side
(real-time Continue, lost-input markers, the intake blind window, the fastp
filter, the inactivity timeout).

### Fixed
- **A stopped run is recorded and rendered as stopped.** Stop and the
  inactivity backstop declare their intent before signalling Nextflow (the
  monitor thread otherwise classified the dying process as completed or
  errored), and `.nanometa.run.json` records `final_status: stopped` with
  the reason, time, files processed and inbox size. The header says
  "Stopped (reason)", the banner badge reads STOPPED, and the verdict
  subtitle says the counts are partial. The exported report reads the same
  run state (completed / stopped / error / active) and qualifies its
  decision banner with it.
- **Isolated task failures are named after the run.** `processes_failed`
  and `failed_tasks` are recorded at run end; the header's Complete line
  names up to three, the verdict subtitle counts them, and the report's run
  clause states that their reads are absent from every count. The report
  also reads nanometanf's lost-input markers, which name the staged files
  a QC-stage failure lost.
- **A finished real-time run states its unprocessed input.** The header,
  the run metadata and the report give the inbox-minus-processed gap; the
  timeout field and the auto-stop countdown describe nanometanf's
  inactivity timer (timeout plus grace since the newest input file) instead
  of a wall-clock cap.
- **Continue into a populated results folder shows the continued run.**
  The sample list unions the manifest (written once, at session end) with
  disk discovery; a sample's canonical JSON is used only when it is no
  older than the sample's reports; any `kraken2/<sample>/` folder names the
  sample (the incremental classifier publishes `reports/` first, and the
  sample list caches on top-level directory mtimes); `realtime_batch_stats/`
  is archived with the rest and "Files processed" counts this run's
  snapshots only. The collision modal's Continue option describes exactly
  what nanometanf's ledger-based resume does, and says an older pipeline
  classifies everything again.
- **Every launch path resolves the results folder the same way.** The
  collision handler (Continue / Archive) launched into a fresh
  `analysis_<timestamp>` folder while the modal promised the described one;
  it now resolves through `resolve_run_outdir` and pins the directory the
  modal showed. A new browser tab takes the running app's configuration
  instead of the boot-time one.
- **A served stand-in frame is transient, never cached.** When a
  cumulative report was inside its 1 s stability window the loader served
  the last-good frame and cached it under the file's new fingerprint; the
  window then closed by time passing, which changes no mtime, so the
  stand-in was served until the next rewrite and the staleness registry
  was never cleared. Replay of one captured window reproduced an aggregate
  stuck for five polls, a "1 sample serving stale data" note that never
  cleared, and a sample vanishing for a poll. Loads built on a last-good
  frame or a tier fallback are no longer cached; a report under
  `batch_reports/` is treated as a delta whether or not its stats marker
  has landed (one batch's reads were served for a barcode while the
  marker lagged); between two copies of one batch report the readable one
  wins.
- **One alert per watchlist entry, where entry identity is (NCBI taxid,
  database taxid).** The Bioshield list carries *E. coli*, *E. coli_E* and
  *E. coli_F* under one NCBI taxid; keyed on the taxid alone the dedup
  collapsed them, and which survived flipped with the frame's row order.
- **Per-sample attribution in real time** (2026-09-01 audit): a
  sub-threshold sample is named beside the aggregate qualifier instead of
  only counted; a detection the aggregate called above threshold but
  spread below the per-sample discovery floor gets a second look without
  the floor (a select agent at 4/3/3 reads across three barcodes was
  ACTION REQUIRED attributed to nobody); a moderate-tier hit names its
  top sample; a sample whose report is absent or mid-rewrite is listed as
  not readable rather than passed off as clean.
- **Apply Settings while a run is active** keeps the live run's input and
  results folders and says pipeline settings apply to the next Start.
  On-demand validation refuses to arm while the pipeline runs (it shares
  the run's launch and work directories and adds a bare `-resume`).
- **Readiness**: a watchlist the config names must exist (a config copied
  under a new filename used to load zero entries silently, CRITICAL check
  plus startup toast); a never-created results directory is STANDBY, not
  RESULTS UNAVAILABLE.
- **The read filter reaches every QC tool.** The Read Filtering card's
  minimum length and mean quality were sent under chopper's parameter
  names only, and nanometanf applied no filter to fastp, so a `qc_tool:
  fastp` run ignored the card and filtered at fastp's 15 bp default. The
  launch sends the same values as `fastp_length_required` and
  `fastp_average_qual` (real nanometanf v1.8.0 parameters), the quality is
  coerced to the schema's 0-50, the readiness "Input Read Length" check
  takes the floor of the selected tool instead of exempting fastp, and the
  three filter keys are written by the default config (a fresh config read
  as Modified whenever any other field was touched, because the form fell
  back to values the snapshot lacked).
- **Two `removeChild` console errors at every Start/Stop flip** (round-4
  H35). The header's tooltip renders into a portal that the tooltip library
  detaches on its own, and its text was rewritten at the moment the button
  flipped. The hover text is the button's native title now.

### Added
- "Maximum read length (bp)" on the Read Filtering card, empty by default
  (no limit); a value reaches chopper and filtlong. fastp is given no upper
  bound because its `max_len1` trims rather than drops.
- filtlong in the QC-tool select, so its minimum-length field is a control
  something reads.
- `scripts/audit_realtime_timeline.py` and
  `scripts/audit_replay_snapshots.py`: sample a live results folder on a
  cadence, and replay captured snapshots through the loaders with the
  stability window observed.

### Changed
- **fastp is no longer offered in the Configuration tab.** chopper is the
  default and filtlong the alternative. A config file can still set
  `qc_tool: fastp`; the form then shows chopper, logs that Apply will save
  chopper, and Apply does so.

## [0.15.0] - 2026-08-27

Offline-deployment overhaul: the 2026-08-27 audit found conda-mode
bundles dead on arrival even between identical machines, and the
Deployment tab reporting green over broken bundles. Every finding is
fixed, and the full chain was verified live -- a real pre-warmed export,
import into a fresh home, then a complete nanometanf run fully offline
(`NXF_OFFLINE=true`) on the relocated environments: 18/18 tasks, zero
env re-creations, classification reports written.

### Fixed
- Pre-warmed conda environments now survive the move to the field
  machine. The cache was built under a throwaway tempdir, so every env's
  embedded prefix (shebangs, conda-meta, NUL-terminated strings inside
  binaries) pointed at a deleted path -- exit 127 on first use, even when
  re-imported on the build machine. The cache is built under a padded
  (>=180 char) prefix recorded in the manifest, and import relocates it:
  plain rewrite for text, length-preserving NUL-padded rewrite for
  binaries, symlink retargeting (`core/workflow/conda_cache_utils.py`).
- Every patched Mach-O binary is ad-hoc re-signed: the byte rewrite
  invalidates the code signature and Apple Silicon SIGKILLs the binary at
  exec (exit 137 -- looked exactly like OOM, hit only patched binaries
  such as python while unpatched C tools ran).
- Pre-warm scenarios now drive parameters nanometanf actually has, as a
  typed `-params-file` (the Nextflow 26 strict parser leaves CLI params
  as strings and nf-schema rejects them). Every scenario gets a stub
  Kraken2 database, so the classification branch -- and the VALIDATION
  subworkflow nested inside it -- actually instantiates; validation
  scenarios set `save_reads_assignment`/`save_output_fastqs` and a
  `{taxid: genome}` placeholder in the shape nanometanf validates.
  Previously the realtime and validation envs were never built while
  every scenario exited 0.
- A completing sweep materialises an env for every module
  `environment.yml` (processes downstream of nanometanf's empty-file
  filters never fire under `-stub`), with a per-env fallback that names
  unsolvable envs -- on macOS arm64 builds, `porechop` and `miniasm`
  have no bioconda builds and are reported instead of silently missing.
- Import preserves symlinks (previously dereferenced: multi-GB
  expansion, aborts on dangling links, silent file drops), tolerates and
  explains tar extraction refusals, cross-checks the restored env count
  against the manifest (`incomplete_conda_cache`), and the launch-time
  broken-env purge now sweeps the bundle-restored cache too. Offline
  mode refuses to launch when the configured conda cache is missing
  instead of attempting a doomed network solve.
- Export outcomes reach the operator: `export_bundle` returns an
  `ExportResult`, pre-warm and container-pull warnings fold into
  `export_warnings` (replayed by verify and import), the GUI renders
  amber with the warning list, and the CLI prints them.
- Deployment tab: a docker/singularity (or conda pre-warm) export
  without a resolvable local pipeline checkout is blocked instead of
  shipping a green bundle with zero images; the pre-export readiness
  gate checks the runtime for the selected engine; `finalize_import`
  pushes the imported config into the live app and reloads watchlists
  (the running app used to keep the pre-import config until restart);
  the wizard single-step callback runs in the background (step 7 ran a
  full export on the request thread); force-export gained a cancel.
- Readiness enforces the real Nextflow floor (26.04.0, was 23.0) and
  gains offline checks for the Nextflow plugins directory and the
  pre-warmed conda cache.

### Added
- "Verify Bundle (dry run)" button on the Import card (previously
  CLI-only), a force-import checkbox, an image target-platform selector
  (linux/amd64 default, linux/arm64) for container engines, and staged
  progress for the export worker.

### Companion nanometanf fixes (dev)
- Pointing `--kraken2_db` at a tar.gz archive crashed at workflow wiring
  (`UNTAR.out.versions` no longer exists on the topic-style module).
- The iGenomes s3 default blocked every air-gapped run at schema
  validation (nf-schema needs the nf-amazon plugin to stat s3, which
  cannot be downloaded offline); iGenomes now defaults off.

## [0.14.0] - 2026-08-26

### Fixed
- A Kraken2 report skipped by the 1-second file-stability gate froze out of the aggregate: the reduced union was cached under the directory fingerprint, which never advances again on a completed run, so the last-written barcode stayed missing from the verdict banner until an app restart (found live building the demo-4 dataset: barcode04 absent from ACTION REQUIRED). A stability-gate skip is transient by definition -- healing changes no mtime and therefore no cache key -- so both cache layers (the per-sample accumulation cache and the loader mtime/TTL tiers) now decline to store a result built with such a skip and re-parse on the next poll.
- The test suite could write into the operator's real `~/.nanometa`: tests
  constructing `OnDemandValidator` without `cache_dir` fell back to the home
  data dir and rewrote a 57-byte mock genome over the real
  `genomes/263.fasta`, which then shadowed validation on real runs (every
  organism "rejected", an empty Validation tab). The suite now exports
  `NANOMETA_DATA_DIR`/`NANOMETA_PROJECT_DIR` into a per-session temp sandbox
  at conftest import (`tests/test_home_isolation.py` is the fence), the
  leaking constructions pass explicit tmp cache dirs, and the tests that
  assert the no-env defaults clear the sandbox variables in their own scope.

## [0.13.0] - 2026-08-25

Round three of the hardening audits (2026-08-24/25): the data-volume axis
(large reports, hundreds of realtime batches, thousands of validation
pairs), memory and endurance on a field laptop, and truthfulness under
failure. Verified live: a 2h11m GUI-driven realtime run against the real
Bioshield database with the 129-entry watchlist, followed by failure
drills (kill -9, vanished results volume, corrupt reports, port
conflicts, double-clicks).

### Fixed
- The sample selector's "produced no output files" marker fired on healthy realtime samples: the file mapping recognised neither the cumulative Kraken2 report (written first in realtime mode) nor seqkit QC output, so a sample whose data was rendering in the Organisms tab was simultaneously labelled dataless. Both now count, and sample discovery also sees the realtime seqkit batch_stats layout. (Companion nanometanf fix: the unclassified/ bin is one sample, not one sample per chunk file.)
- **The verdict banner never lies about run health.** New PIPELINE ERROR
  and RESULTS UNAVAILABLE states (both amber/red, never green or grey):
  a pipeline killed mid-run rendered a green ALL CLEAR before, and an
  unplugged results volume rendered STANDBY. A detection still outranks
  the error, with "pipeline error - coverage is partial" appended.
  Samples served from the last-good fallback are counted in the
  subtitle ("N samples serving stale data") via a staleness registry
  the loader feeds; the exported report carries the same PIPELINE ERROR
  branch, reading the terminal status the backend now records into
  .nanometa.run.json. A fingerprint that saturates its stat cap
  degrades to TTL refresh instead of freezing forever; mid-write
  blast.tsv reads are gated; a corrupt toggle-state file warns and
  toasts instead of silently re-enabling everything.
- **Poll cost is O(changed data), not O(total data).** Measured on the
  extended perf harness: an incremental tick at 24 barcodes x 100
  batches dropped from 19.6 s / 2,414 file reads to 1.5 s / 119; a
  quiet tick at the 96-barcode envelope with 12,384 validation pairs is
  1.4 s with zero re-reads. Per-batch seqkit frames, the latest-batch
  path, per-sample aggregate accumulation (byte-identical, pinned by
  frame-equality tests), the validation parser and the main-tab
  validation loader are all cached on the standard mtime idiom; the
  batch drill-down selector is dir-mtime gated and capped with an
  explicit "latest N of M" row.
- **Memory plateaus on an overnight run.** The parsed-frame caches are
  byte-budgeted (default 2 GB; the envelope measured 3.8 GB resident
  before) with eager eviction of superseded report versions; each load
  stores one shared frame instead of three copies; the organisms memo
  keeps two epochs instead of four; the PAF-breadth, read-length and
  DB-taxonomy caches are bounded (all previously unbounded); old log
  rotation families are pruned at launch. A cache-inventory test fails
  on any module-level cache not wired into both reset paths.
- **No background worker spawns per tick.** Three background callbacks
  (readiness, Organisms rebuild, QC summary) had per-tick Inputs, so
  DiskcacheManager spawned OS processes every tick just to evaluate
  their guards -- measured live as a 28-34 fds/min pipe leak (4,500+
  after two hours). All three now run behind synchronous main-process
  gates; the periodic readiness probes run in a daemon thread with no
  spawn at all. A structural test fails any background callback that
  acquires a per-tick Input. Post-fix rate: ~2 fds/min under load.
- Operational resilience: a browser refresh mid-run restores the
  dashboard within one tick (the applied config is re-seeded from the
  live backend); Export/bundle/rescan workers are cancellable and a
  watchdog re-enables a modal whose worker died; Start is gated on a
  5 GB disk floor (override: NANOMETA_ALLOW_LOW_DISK=1); double-clicked
  Archive can no longer split results across two archive folders;
  port-in-use prints an actionable message; the realtime inactivity
  timeout uses the monotonic clock so a laptop lid-close cannot kill a
  healthy run on wake.

### Added
- Perf harness: taxa/batches/validation-pairs sweep axes, a validation
  fixture builder verified against the real parser, tracemalloc and
  cache-byte columns with a memory gate, and committed exercise-profile
  baseline cells at the 24- and 96-barcode envelopes.

## [0.12.0] - 2026-08-24

Round two of the large-scale hardening (2026-08-24): many barcodes (24-96)
and large watchlists together, with two acceptance criteria — the interface
never freezes, and the operator always sees progress. Measured on a
synthetic 96-barcode tree: the three per-tick attribution passes went from
283 ms to ~0 ms, a quiet 96-sample poll holds at 176 ms with no cache
cliff, and the per-tick browser upload drops roughly 35x.

### Fixed
- **Watchlist rows now address entries by the manager's storage key.** A
  fork entry (two Kraken2 database nodes sharing one NCBI taxid, such as
  the two *Burkholderia mallei* nodes) is stored under its `db_taxid`,
  while the UI addressed entries by the shared NCBI taxid: Disable All
  left 4 of 129 Bioshield entries active, Verify-all validated one of
  each pair twice and the other never, the fork rows carried duplicate
  component ids, and the accordion preview showed and toggled the
  sibling's state. Entry dicts now carry the storage key
  (`manager_key`), row component ids and bulk operations use it, and
  the NCBI taxid remains for display, reference links and genome
  lookups.
- **Per-tick server work no longer scales with barcode count several times
  over.** Loader cache capacity now scales with the detected sample count
  (a fixed cap of 100 evicted two thirds of ~300 live keys at 96 barcodes
  every cleanup); per-sample attribution is built once per tick and shared
  by the verdict banner, alert panel and dashboard alerts (was up to three
  full passes, the panel's unconditional); the validation parser is shared
  per results dir so its cache survives ticks; nanoplot gets the mtime
  cache every other loader had; freshness, file-mapping, processed-count
  and on-demand scans are single-scan or fingerprint-gated; a watchlist
  toggle no longer re-walks the results tree (the fingerprint keys on a
  derived results-dir Store instead of the whole config).
- **Every click path is de-frozen with visible progress.** Export Results
  runs in the background with a staged progress bar in the still-open
  modal (it ran minutes on the request thread and wrote its status into a
  closed modal); Start/Stop run in main-process threads with instant
  optimistic feedback and a terminal toast (failures included); Enable/
  Disable All persists once instead of once per entry (500 fsyncs);
  watchlist discovery finally consults its cache (three full YAML-corpus
  parses per toggle become cache hits); taxonomy lookup, QC plot export
  and the native path pickers are backgrounded with spinners; config path
  fields validate on blur, not per keystroke.
- **Wire payloads are slim.** The app-config Store carries a six-field
  watchlist form (~125 B/entry; the full form — 96-99% of the store — was
  re-uploaded by 24 per-tick callbacks, 4.4-16.9 MB per tick). Disk
  session files keep the full form. The taxmap store ships the 5 fields
  its consumers read; alert-card attribution popovers build their rows on
  open; overflow organism cards ship as data and render on the Show-more
  click.
- **Hidden tabs stop rebuilding.** The Sankey/Sunburst figure, QC figures,
  per-sample QC table and QC cards skip while their tab is hidden and
  render fresh on activation. The detection chain (status cache, verdict
  banner, alerts, alert panel, readiness, fingerprint) is never gated on
  the visible tab, enforced by a permanent introspection test.
- Progress gaps in existing background operations closed: database rescan
  reports its stages (the bar sat at 0%), Check Everything shows a spinner
  (was 15-20 s of dead air), BLAST database builds report per-item
  progress (was a silent plateau at 90%), single genome downloads show a
  note while running.

### Added
- Contract fence: every background callback must declare `running=` or
  `progress=`; per-tick call-count pins at 96 barcodes; payload budget
  tests; the perf benchmark axis extended to 48/96 barcodes with a
  regenerated baseline.

## [0.11.1] - 2026-08-21

A large-watchlist audit (2026-08-21): the 129-organism Bioshield watchlist
froze Chrome during import and made the dashboard sluggish afterwards. Three
independent causes were measured and fixed; watchlists up to 500 entries are
now covered by regression tests.

### Fixed
- **Per-poll matching cost no longer scales with watchlist size times report
  size.** The name-matching loop evaluated every (report row x entry) pair
  (~1.5 s per pass at 129 entries x 2000 rows), the verdict banner ran it
  twice per tick, the alert panel a third time, and nothing cached the
  result. A precomputed entry index (`TaxonomyMatcher.build_entry_index`),
  a single-pass above/below-threshold split, a content-keyed memo, and a
  cached builtin+custom pathogen merge take the same work to ~12 ms per
  tick. Behavior-identical, pinned by characterization tests against the
  previous loop semantics.
- **The browser no longer mounts the whole watchlist.** ~13,000 components
  (1.9 MB of component JSON) were live in the DOM at 129 entries: every
  watchlist's pathogen rows pre-rendered inside collapsed accordions, the
  full table, 129 tooltip instances, 129 missing-genome items rebuilt on
  every tab switch. Accordion rows now render on expand and unmount on
  collapse, the pathogens table paginates at 25 rows, organism-card
  tooltips are native `title` attributes, not-detected watched cards render
  on first open, detected cards share the existing show-more cap, and
  genome stats skip recomputing when the switch went to another tab.
- **Importing a watchlist shows progress instead of a frozen screen.** The
  upload ran synchronously on the request thread and parsed the YAML five
  to six times. It now runs in a background worker with the per-entry
  progress modal, parses at most twice (pinned by test), and no longer
  round-trips the decoded file through the browser on a filename collision.
- **Expanding a watchlist's pathogen list no longer collapses itself.** The
  lazily added checkboxes re-fired the nested-toggle callback, which
  treated the fire as an edit and re-rendered the file list over the
  expanded content. No-op and unresolvable-taxid fires are now ignored.

### Added
- Regression guards: component-budget tests for every large rendering
  surface, an O(rows + entries) matching-cost pin at the 500-entry /
  5000-row design target, a parse-count budget for imports, and memo
  isolation tests.

## [0.11.0] - 2026-08-20

A subspecies resolution exercise: seven barcodes of simulated nanopore reads
with known composition, run end to end against an in-house flextaxd database
that resolves *Francisella tularensis* into its four subspecies. Resolution
itself works -- Kraken2 named the correct subspecies in all four pure barcodes,
leading its nearest wrong sibling by 33-78x, and a 70/30 mixture of two
subspecies resolved into both components in the right order.

The path between a subspecies watchlist entry and its reference genome did
not. Before this release one of five entries obtained a usable genome; now all
five do, each carrying the right organism. Those fixes, and a change to where
the project directory lives, are what follow. No pipeline changes; nanometanf
stays at v1.7.0.

Minor rather than patch because the default project directory moves -- see
**Changed** first if you have an existing installation.

### Changed
- **The project directory no longer defaults to the working directory.** It
  was `os.getcwd()`, so launching from a clone wrote run results, taxid
  mappings, watchlist toggle state and operator watchlists *into the checkout*.
  Those paths are gitignored, so nothing was ever committed -- but `git clean
  -x` deletes them, `git add -f` commits them, and a project-local watchlist
  directory inside a repository is how several copies of one watchlist came to
  exist with no way to tell which was live. The default is now
  `~/nanometa-projects/<name>`, named from the analysis name, else the config
  file stem, else `default`.

  Existing installations that relied on the old behaviour will find a fresh,
  empty project on first launch. Pass `--project <dir>` (or set the project-dir
  environment variable) to keep using the previous location; both still take
  precedence over the default.
- Watchlist entries are keyed by database node rather than NCBI taxid. Four
  subspecies of one species share an NCBI parent taxid, so the previous key
  silently merged them and the last one loaded won. On the shipped Bioshield
  agent list this was the difference between 129 entries and 125: *B. mallei*
  collided with its own subsp. *mallei*, *B. melitensis* with subsp.
  *melitensis*, and three *E. coli* database nodes with each other.

### Fixed
- Reference genomes resolve for database-keyed entries, completing the
  fetch/cache split begun in 0.10.3. Three defects, all on the same path:
  - The batch download assigned `entry["taxid"]` the *cache* taxid and only
    then derived the fetch taxid from that same dict, so the flextaxd graft id
    went to NCBI -- exactly what `genome_fetch_taxid` documents it never does.
    A graft id sits below the pseudo-taxid band and so passes the "real NCBI
    taxid" check; only call order separates the two. Species entries were
    unaffected because the bacterial route tries a name-based GTDB lookup
    first, and GTDB has no rank below species -- which is why only subspecies
    exposed it.
  - Two "no reference genome" fallbacks wrote the FASTA under the NCBI taxid
    instead of the cache key, making the genome invisible to
    `has_genome(db_taxid)`: reported missing, and re-downloaded on every
    attempt.
  - An NCBI taxon query matches the whole subtree, so asking for the reference
    genome of *F. tularensis* (taxon 263) returned a *novicida* strain, the
    most sequence-divergent member of the group. Downloads and accession
    resolution now try `--tax-exact-match` first; the subtree remains a
    fallback, logged with the organism actually obtained rather than accepted
    in silence.
- Project watchlists are searched for in the project directory. The loader's
  contract names `<project_dir>/watchlists/` as the highest-priority source,
  but the manager was passing it the results directory, so two notions of
  "project" inside one class disagreed. Harmless while the two overlapped;
  with the project directory moved (above) they no longer do, and a watchlist
  placed where the documentation says it goes was never found. The results
  directory stays in the search path, because operator uploads saved to
  "project" have been landing there; the project directory wins on a filename
  collision.

### Added
- The Watchlist tab shows which file each watchlist was loaded from, as a
  truncated path with the full path on hover. A watchlist is keyed by file
  stem and can arrive built-in, from the project, or from an operator upload;
  when several copies of one stem exist there was previously no way to tell
  which was live.
- An example subspecies watchlist,
  `core/config/data/watchlists/examples/subspecies_francisella.yaml`: the
  *F. tularensis* species node plus its four subspecies, each carrying both
  `db_taxid` and `taxid_ncbi`. It is the worked example of why an entry below
  species needs both -- GTDB has no node below species, so an entry without
  `taxid_ncbi` has no route to a reference genome at all.
- `scripts/subspecies_exercise/`: the read generator, an evaluation script that
  judges pure, mixture, sister-species and negative-control barcodes by
  criteria appropriate to each, and the ground truth, so the exercise can be
  repeated against another database.
- Documentation: `docs/subspecies-resolution-test-plan.md` and
  `docs/audit/subspecies-2026-08-20.md`, the latter carrying the measured
  numbers and three findings deliberately left open -- a sister species
  raising a subspecies alert at the configured threshold, an absolute read
  threshold being the wrong instrument below species, and `confirmed` on the
  Validation tab not surviving the move below species.

### Known limitations
- **A subspecies `alert_threshold` cannot be set from species-level
  intuition.** Cross-assignment between the subspecies of one species runs at
  roughly 1-3% of clade reads, and that floor is a *fraction* of depth while an
  absolute threshold is not. At 10,000 reads per barcode it is 40-130 reads,
  above a threshold of 25. A related species can clear it too: *F.
  philomiragia*, containing no *F. tularensis*, put 45 reads on subsp.
  *novicida*.
- **`confirmed` on the Validation tab does not discriminate below species.**
  In a barcode containing only subsp. *holarctica*, all four subspecies return
  `confirmed`, which the current 10-read / 5%-breadth contract permits by
  design -- those floors separate a real organism from index-hop carryover,
  not two genomes that are 99.9% identical. The discriminating signal is
  present in the output (genome breadth separates 6-10x, while identity is
  useless at 99.60-99.84% across all four), but no verdict uses it that way
  yet. Read the breadth column, and treat a subspecies `confirmed` as
  confirmation of the species.

## [0.10.3] - 2026-08-19

Follow-on to 0.10.2 from the same live-testing campaign: a dilution series
(1%, 0.5%, 0.1% and below) simulated from Bioshield reference genomes, plus a
fresh-installation walkthrough. All three requested dilution levels were
detected, alarmed and confirmed by both validation methods; the fixes below
are what the exercise exposed on the way. No pipeline changes; nanometanf
stays at v1.7.0.

### Fixed
- Dashboard metric tiles no longer freeze mid-run. The sample selector
  embedded a second-resolution freshness age in its option labels, so the
  component was rewritten on every poll and stayed permanently pending; Dash
  defers every callback keyed on a pending component, which starved the
  `selected-sample` store and the tiles that follow it. Measured on a live
  run: zero calls in 35 seconds to either the selection or metrics callback
  while the status store already held 8,469 reads. The label now carries a
  coarse freshness bucket and the callback short-circuits when the option
  signature is unchanged; the precise age is still shown by the per-sample
  freshness pills. 0.10.2 addressed a symptom one hop downstream -- this is
  the cause.
- Reference genomes can be downloaded for database-keyed watchlist entries at
  all. The two roles of a taxid are now separate: fetch by the NCBI taxid
  (what a public database can answer) and cache under the database taxid
  (what every consumer looks up), via `genome_cache_taxid` /
  `genome_fetch_taxid`. Four call sites -- missing-genome and status queries,
  and the readiness checklist's genome and BLAST-database rows -- were
  reporting every Bioshield genome missing because they looked under the
  entry's synthetic taxid.
- The reference-genome guard compares at subspecies rank. It was genus-only,
  so a cached genome labelled *F. tularensis* subsp. *holarctica* that
  actually contained subsp. *novicida* passed silently and every Type B
  coverage figure was measured against the wrong reference. The guard now
  tolerates GTDB genus suffixes (`Bacillus_A`) and GTDB lumping (*B.
  pseudomallei* filed under *B. mallei*), so it does not cry wolf on correct
  field-database genomes.

### Changed
- The read-depth floor defaults to 10 instead of 50, and the verdict banner
  reads it from `min_reads_for_validation` like the Organisms tab and the
  exported report already did. The banner had a hard-coded 50, so with the new
  default the same detection would have been described three different ways.
- Watchlist hits below their alert threshold are shown rather than dropped,
  and never behind a green ALL CLEAR. A threshold decides whether a hit
  *alarms*, not whether it *exists*. Measured on a dilution barcode:
  *F. tularensis* subsp. *holarctica* at 8 reads and *Bacillus anthracis* at 7
  cleared the discovery floor but not their threshold of 10, and the Dashboard
  showed neither while the Organisms tab and the exported report both marked
  them DETECTED. Such hits now produce an amber BELOW ALERT THRESHOLD verdict
  naming the organisms and the depth. An above-threshold hit still wins
  outright and a genuinely clean screen is still green.

## [0.10.2] - 2026-08-19

Live-testing release. Every fix below was found by driving real realtime runs
against the Bioshield database -- first a sweep of every tab, then a focused
audit of the dashboard and top banner, then a synthetic multi-pathogen
exercise built from watchlist reference genomes (four barcodes, several
pathogens per sample, realistic nanopore reads). No pipeline changes;
nanometanf stays at v1.7.0.

### Fixed
- BLAST databases are prepared in the taxid space the genomes are cached in.
  A watchlist entry with no NCBI identity -- every bacterial Bioshield agent,
  76 of 129 -- is keyed by a synthetic taxid, while its reference genome is
  stored under the database taxid the reads are extracted for. Both
  launch-time guards received the entry taxids, so the database builder saw
  "no genome" for the entire set: a prepared reference reached the pipeline
  with no BLAST database and nothing in the log, leaving minimap2 coverage
  populated and the Sequence Matching sub-tab silently empty. The
  reference-mismatch guard was inert for the same reason, so a
  wrong-organism reference could be accepted without comment
- The Watchlist & Preparation tab counts prepared genomes correctly. It
  reported "0 downloaded / 129 missing" with eight reference genomes present
  in the configured cache, because it looked them up by the watchlist entry
  taxid rather than the database taxid the same entry already carries
- The dashboard metric tiles no longer freeze at zero. "Sequences Analyzed"
  and "Species Detected" read 0 for a whole realtime run while the verdict
  banner reported fourteen pathogens above threshold and the browser already
  held the real figures. The tiles were keyed on the sample-selector
  component, whose options are rebuilt on every poll from the per-sample
  freshness pills; a component with a pending output defers every callback
  keyed on it, so the tiles were starved for as long as data kept arriving.
  They now follow the shared selected-sample store, as every other tab does
- Cumulative counters no longer run backwards mid-run. The pipeline rewrites
  each sample's cumulative classification report per batch; a poll landing
  inside that write dropped the whole sample from the aggregate, so
  Sequences Analyzed stepped 3,943 -> 1,393 -> 9,394 and the
  above-threshold count flickered. The loader now serves the last good parse
  of a report while it is being rewritten
- The verdict banner shows completion promptly. It kept its ACTIVE state for
  over two minutes after a run finished, because the session-end files land
  before the status flip and the banner's refresh gate keys on file changes
  alone. A run-state change now bypasses that gate
- Coverage cards report the real mapping confidence. The session-end
  aggregate carries no mapping-quality field for its minimap2 entries, so
  cards showed "0 / 60" under a "30+ reliable" hint for near-perfect
  alignments; the per-pair statistics are now used to fill what the
  aggregate omits
- A panel that misses one browser update repairs itself within two minutes.
  The refresh gate used a server-side memo of what had been rendered, which
  diverges from the browser if a response is never applied -- on a quiet
  realtime run that froze the panel indefinitely. The memo now expires

## [0.10.1] - 2026-08-19

Field-bug-report release. A user running realtime analysis on a Bioshield
(flextaxd/GTDB) database reported three defects; each was reproduced against
a live realtime run before being fixed, and one further defect was found
during the reproduction. No pipeline changes -- nanometanf stays at v1.7.0.

### Fixed
- Realtime validation no longer freezes: the Validation tab's data store
  gated interval refreshes on an in-process "already rendered" memo, so a
  single store write the browser never applied left the panel stale for the
  rest of the run -- permanently once the run went quiet, since the results
  fingerprint stops changing then. The gate now uses a store-backed memo
  that rides the same response as the data, so a lost write self-heals on
  the next polling tick. The consensus store had the same gate and gets the
  same fix
- The pathogen report modal shows real read counts on GTDB and flextaxd
  databases. The alert card's View Report button carries the watchlist
  taxid (a pseudo-taxid for name-only entries), but the read/abundance
  lookup matched it against the Kraken2 report's database taxid; the two
  coincide only on an NCBI database, so the modal rendered N/A for
  organisms the dashboard showed at tens of thousands of reads. The lookup
  now tries candidate taxids: the clicked one, the entry's mapped database
  taxid, and the mapping collection's translation
- The View Report button works again when an organism is visible on both
  the Dashboard and the Organisms tab. Both surfaces emitted buttons under
  the same pattern-matching id type, so every watched detection produced
  two components with the same id; the duplicated id corrupted the click
  bookkeeping and the modal's reopen guard swallowed genuine clicks.
  Organism cards now use their own id type and the modal listens to both
- The dashboard no longer shows STANDBY over completed results when the
  app is reopened on a config that has not been through Start (for example
  a custom analysis folder set via `results_dir_override`). Twenty-six
  call sites across nine app modules resolved the results directory
  without the override fallback; all now use the shared resolver, and a
  contract test keeps the raw idiom from returning
- Verify Taxonomy IDs resolves entries again on GTDB-nomenclature
  databases (fix landed as `afc5e99` before this release; noted here
  because it is one of the three reported issues): the lookup no longer
  narrows the operator's NCBI/GTDB checkbox selection to the loaded
  database's detected nomenclature, which had disabled NCBI -- the only
  service that resolves name-only watchlist entries -- on every flextaxd
  field build

### Changed
- The watchlist table leads with detectability: the "In Database" column
  comes before the public-taxonomy lookup, the lookup is labelled
  "Name check" with a neutral badge instead of a green "Verified" tick,
  and the report modal's meta row matches. A name found in NCBI/GTDB says
  nothing about whether the loaded database can detect the organism

## [0.10.0] - 2026-08-19

Verification-driven release. Every change below was found or confirmed by
driving the real GUI operator flow against real Bioshield sequencing data --
a full batch release check, a realtime run fed by nanorunner, and a config
lifecycle audit -- rather than by unit tests alone. Pairs with nanometanf
v1.7.0; the two repositories are released together.

### Added
- Readiness check "Database Location": warns when the Kraken2 database sits
  on a removable or network volume, where memory-mapped random access is
  pathologically slow, and names the remedy (copy to local disk; the
  content-derived `db_hash` keeps cached indexes and mappings valid)
- On-demand validation failures write the command, working directory and
  captured stderr to `<results>/logs/` -- the directory the error message
  already told operators to check

### Changed
- Kraken2 resource sizing belongs to the pipeline: the generated `-c` config
  no longer pins `KRAKEN2_KRAKEN2` cpus/memory, so nanometanf's own scaling
  applies. GUI-launched runs classified single-threaded with an 8 GB cap
  regardless of hardware; the classification stage is now about 4x faster on
  the reference dataset (198 s to 44 s, whole run 14 min to 4m16s)
- `--kraken2_memory_gb` is derived from the measured database (hash size
  plus 4 GB headroom) instead of a flat default sized for MiniKraken
- Memory mapping defaults on for all platforms, ARM included; the retired
  ARM opt-out was dead code that also disagreed with the pipeline
- Apply Settings clears the "Modified" badge and rebases the dirty-check
  baseline, so the badge is a usable signal again

### Fixed
- A watchlist toggle no longer reverts applied settings: it persisted its
  whole in-memory config over `last-session.yaml`, and after a page reload
  that config is the boot config, silently undoing an applied change
- On-demand validation works end to end again: the Nextflow launch shares
  the main run's resume context (launch directory and work directory), the
  aggregate-scope `sample="all"` token no longer reads as a literal sample
  name, and the cumulative genome list seeds from the main run so the
  rebuilt `validation_results.json` keeps every previously validated pair
- The Validation tab resolves the results directory through the same
  override chain as the rest of the app; it previously reported "Results
  directory not found" for a live run whose files were in
  `results_dir_override`, and the batch drill-down selector came up empty
  for the same reason
- Genome lookup keys on the taxid reads are extracted for, so validation is
  possible on GTDB and custom databases
- The genome-coverage verdict considers real genome breadth, and confirmation
  requires read support; see the cross-repo contract below

### Testing
- Cross-repo contract tests pin what "confirmed" means (read and breadth
  floors, applied in the pipeline modules, including the realtime cumulative
  aggregator), the single-sourced Kraken2 memory-mapping decision and preload
  gate, and the per-batch progressive-report defaults that keep the dashboard
  live. Each fails if either repository drifts
- 3,785 tests

## [0.9.0] - 2026-08-17

Cumulative release covering the 2026-06 through 2026-08 development line,
including the 2026-08-16 cross-repo audit campaign (about 40 defects fixed in
this repository, with the matching pipeline fixes in nanometanf v1.6.1).

### Added
- Subspecies support end to end: S1-S3 ranks detectable and selectable in the
  Taxonomy and Organisms tabs, a dedicated subspecies table in the exported
  report, trinomial name variants in watchlist matching, and subspecies nodes
  reachable by the fuzzy/substring strategies
- Negative-control handling: declared controls (plus NTC/blank/fused NTC1
  name patterns) are annotated in per-sample attribution, the verdict banner,
  and the exported report; controls are reported, never suppressive
- Verdict integrity guards: NOT_SCREENED and INSUFFICIENT_READS states, a
  shallow-depth clause on detections, and dataless-sample marking, carried
  uniformly across the dashboard, Organisms panel, and exported report
- Realtime cumulative validation with per-batch drill-down, on-demand
  validation persistence across reloads, and a mid-run freshness signal from
  per-pair validation files
- Offline deployment hardening: singularity image bundling with Nextflow
  cache-name compatibility, import verification (checksums, architecture,
  partial-copy detection), and an air-gap-verified end-to-end flow
- PEP 621 packaging (pyproject.toml); code-size and per-poll-cost CI gates

### Changed
- Polling is adaptive: 10 s while a run is active, 60 s idle; heavy loaders
  are fingerprint-gated with per-sample cache scoping (quiet 24-sample poll
  cost reduced from O(N^1.65) to O(N^0.91))
- The multi-user run lock guards the real output directory
  (results_output_directory), not the internal analysis directory
- Dead configuration surfaces removed (unused validator/manager modules,
  inert form controls); config values are coerced to what nanometanf's
  schema accepts at launch time

### Fixed
- The "All Samples" aggregate resolves the Kraken2 report tier per sample, so
  a barcode still on batch reports is never dropped from the frame the
  verdict banner reads
- The aggregate discovery floor gates on cumulative reads (the column it
  reports), closing a false ALL CLEAR on subspecies-resolving databases
- A null realtime timeout reaches the pipeline as run-indefinitely instead of
  silently reverting to a 60-minute cutoff
- Disk-fallback BLAST results no longer claim 100% validation on an unknown
  denominator; ambiguous shared-node detections disclose the alternatives on
  the no-mapping path; GTDB-suffixed names clear the match threshold
- One malformed watchlist entry, alert record, or aggregate JSON entry costs
  only itself instead of truncating screening, alerts, or validation results
- Background callbacks gate their redundant work through stores that survive
  process isolation; readiness probes respect their TTL instead of running
  docker/nextflow checks every tick
- Stop reconciles a dead pipeline process instead of raising; an operator
  abort is announced as stopped, not completed; exported-report chart JSON
  cannot break out of its script element


## [0.8.0] - 2026-06-09

### Added
- BLAST-database build diagnostics: an honest built / already-present / failed breakdown with `makeblastdb` failure reasons, one automatic retry, and a launch-time guarantee that every validation taxid with a genome has a BLAST database
- Amplicon-aware coverage detection for multi-copy 16S and single-copy genes, with covered-region and local-depth metrics plus a cross-species 16S guard; TUL4 amplicon test fixture
- Validation result ordering: confirmed/validated detections sorted to the top of the BLAST cards, coverage cards, and stats table
- Reference-genome download-failure reporting, surfacing NCBI/GTDB-unreachable as the cause of a low genome/BLAST-database count
- Loading spinner on the reference-genome Refresh action
- Code-size ratchet (`scripts/check_code_size.py`) enforced in CI
- Canonical waterfall loading pattern (`canonical_loaders.py`): tries pre-computed JSON first, falls back to raw file parsing
- Manifest-based sample detection in `sample_detector.py` with glob fallback for backward compatibility
- `kraken2_helpers.py` module extracted from `classification_tab.py` (375 LOC of Kraken2-specific logic)
- 3 new built-in watchlists: Nosocomial/ESKAPE, Wastewater Surveillance, Zoonotic One Health
- 3 example custom watchlists: STI Pathogens, Neglected Tropical Diseases, Agricultural Plant
- Quick-start buttons for all 9 built-in watchlists
- Unmapped organism count displayed in Preparation tab taxid mapping
- `--host` CLI flag for controlling network binding (defaults to localhost)
- Log rotation (10MB main, 5MB API, with backups)
- Configuration documentation for watchlist v2.0 format
- Python 3.12 classifier in setup.py
- Pipeline crash detection in backend monitor (failed processes, unexpected termination)
- Realtime timeout enforcement (`realtime_timeout_minutes` now functional)
- Dashboard status cache (`dcc.Store`) to avoid redundant per-tick computation
- Path traversal protection in `delete_config()` and QC export callbacks
- Thread-safe locking on data loader caches and 7 singleton factories
- Thread-safe double-checked locking on `get_watchlist_manager()` singleton
- Thread-safe `_lock` on `WatchlistManager` entry mutations
- Custom watchlist persistence to `~/.nanometa/watchlists/` on import
- Custom watchlist delete button (user-created watchlists only)
- Upload validation feedback with detailed error messages
- `openpyxl` dependency for XLSX export
- `pipeline_profile` and `qc_tool` settings in default config.yaml
- "Remove All" button for bulk genome deletion with confirmation dialog

### Changed
- `pathogen_genomes.json` written to `pipeline_input/` instead of `validation/` so it survives the archive/rerun sweep (was causing a launch crash)
- QC stage-strip first box repurposed to "Reads Processed" in seqkit/chopper mode instead of showing N/A
- Coverage species dropdown enlarged and always labelled with a resolved species name
- Pipeline completion no longer switches away from a results tab the operator is viewing (only auto-navigates from a Setup tab)
- Header process counter shows "N done · M active" instead of a misleading "N/N"
- "Verify against DB" validation count reflects the enabled watchlist set
- Full dark-mode legibility pass: theme-aware inline-text colour variables and per-class `[data-theme="dark"]` overrides
- README, Installation, and tutorial tab references updated for the v2.0 tab layout (Watchlist & Preparation merged into one tab; Deployment tab added); Nextflow floor corrected to 26.04.0 and Python requirement to 3.11+
- `data_loaders.py` refactored from monolithic module (1,630 LOC) to re-export hub backed by `classification_loaders.py`, `qc_loaders.py`, `validation_loaders.py`, and `loader_utils.py`
- `sample_detector.py` updated to manifest-based detection with glob fallback
- `nanometa-sim` deprecated in favour of nanorunner (stub prints notice and exits)
- Default server binding from 0.0.0.0 to 127.0.0.1 (security)
- Dash version requirement from >=2.18.2 to >=4.0.0
- README requirements section updated to match actual dependencies
- `create_nextflow_config()` respects `pipeline_profile` setting (docker/singularity/conda)
- Default QC tool aligned to `chopper` across all config sources
- CI workflow updated: actions v4/v5, Python 3.12, removed nonexistent entry points
- `nanometa_demo.py` commands use list form instead of `shell=True`
- `_is_file_stable()` replaced blocking sleep with mtime-based check (non-blocking)

### Fixed
- Realtime config save rejecting an empty/watched input directory (by-barcode input-content checks now apply to batch mode only)
- Pathogen "View Report" modal reopening itself on a data refresh (pattern-matched button recreation re-firing the callback)
- Spurious "Validating 1/1" toast when merely selecting a watchlist
- "Data may be stale" badge persisting after a run completed
- BLAST validation empty while minimap2 worked, traced to missing BLAST databases for downloaded genomes
- Genome accession column showing placeholders (`virus_taxid_*`, `taxid_*`, `discovered`) instead of real NCBI accessions
- Offline deploy crash: `TaxidMapper.load_database()` called without required `database_path` argument
- `offline_mode` not propagated to API clients (NCBI, GTDB, genome manager) — network calls attempted in air-gapped mode
- `setup.py` install_requires failing due to unfiltered comments from requirements.txt
- Pathogen modal using wrong config key for results directory
- Redundant `_collect_samples_data()` calls (3-5x per tick reduced to 1x via status cache)
- Watchlist toggle state not persisted across restarts (now saved to `~/.nanometa/`)
- Pickle cache loading with type validation to reject corrupted or tampered caches
- `delete_config()` using undefined logger variable
- `fcntl` import crash on Windows
- `os.uname()` crash on Windows (replaced with `platform.node()`)
- Organism details modal showing "Unknown Organism" for non-watchlist species
- 3 circular callback dependencies (app-config self-reference, pathogen print, config alert)
- Parser double-counting from overlapping glob patterns and missing per-sample dedup
- Mutable cached Plotly figures in QC tab leaking state across requests
- `setup.py` `package_data` missing watchlist and pathogen YAML data files
- `MANIFEST.in` missing data files and `requirements.txt` for sdist builds
- Dashboard donut chart using `reads` column instead of `cumul_reads` (double-counting)
- `__main__.py` hardcoding `host="0.0.0.0"` bypassing localhost security default

### Removed
- Plugin system (`core/plugins/`) - unused scaffolding
- `core/utils/taxonomy_validator.py` - unused
- `core/utils/diversity_metrics.py` - unused
- `core/workflow/container_cacher.py` - unused
- `core/workflow/action_orchestrator.py` - unused
- `core/workflow/data_processor.py` - unused
- `app/utils/error_handler.py` - unused
- `nanopore_simulator.py`, `nanometa_demo.py` - replaced by nanorunner
- `generate_demo_data.py`, `verify_visualizations.py` (repo root) - unused scripts
- `DATA_SOURCE_REGISTRY` scaffolding from `sample_detector.py`
- 211 lines of dead CSS from `styles.css`
- Unused `scipy` dependency
- `pyfastx` dependency (only used by deprecated nanometa-sim)

## [0.6.1] - 2026-03-08

### Added
- Dash 4 migration: all DataTables converted to dash-ag-grid
- Orphaned button callbacks wired up (dashboard help/refresh, QC export, XLSX export)
- Config auto-persistence (auto-save on Apply, auto-load on startup)
- Readiness gating with pre-flight checklist and popover badge
- Input Files metric card on dashboard
- Hover popover on readiness badge showing check details

### Changed
- Donut chart empty state: axes hidden instead of showing artifacts
- CSS selectors updated for Dash 4 component rendering
- Footer badges and metric cards restyled for lab readability
- Font sizes increased for lab display readability (14px to 18px)
- Alert severity levels recalibrated (high-risk pathogens WARNING, low yield INFO)

### Fixed
- MATCH wildcard mismatch in preparation_tab.py breaking all callbacks app-wide
- Flask errorhandler(KeyError) swallowing all KeyErrors (buttons unresponsive)
- 17 orphaned taxmap callbacks referencing non-existent layout components removed
- Dashboard traffic light CSS class conflict forcing green on all states
- Clientside callback setTimeout returning from inner function
- Tab persistence conflicts with active_tab callback writes
- Sankey species label truncation
- QC and dashboard metrics not filtering by selected sample
- Watchlist quick-start not enabling entries on activation
- Watchlist merge not preserving enabled state
- Kraken2 report leading whitespace causing Sankey duplicate indices

## [0.6.0] - 2026-03-02

### Added
- Offline deployment capability for air-gapped field labs
- Bundle export/import via `nanometa-prepare` CLI
- Virus and fungi genome download support with taxid-based fallback
- Batch genome downloading
- ICTV 2024 binomial virus nomenclature
- Rank normalization for Kraken2 PlusPFP extended taxonomy
- 40 new tests (integration, PAF parser, UX component, E2E)
- Operator Guide for lab personnel
- Migration Guide for v1.x to v2.0 upgrade

### Changed
- Dashboard redesigned with 8 tabs (Dashboard, Organisms, QC, Taxonomy, Validation, Watchlist, Configuration, Preparation)
- Watchlist format upgraded to v2.0 (structured YAML with metadata and threat levels)
- 6 built-in watchlists audited and updated against authoritative sources

### Fixed
- ~4x read count inflation from duplicate batch report files
- BLAST column detection and minimap2 identity calculation in validation pipeline
- Spurious batch samples from recursive glob in sample detection
- Sankey layout positioning and composite key handling
- Watchlist expand chevron unreliable first-click

## [0.5.0] - 2025-12-15

### Added
- v2 dashboard with new tab-based layout
- Interactive Sankey and sunburst taxonomy visualizations
- BLAST and minimap2 validation tabs
- Pathogen watchlist system with threat-level alerts
- Real-time monitoring with dcc.Interval polling
- Multi-sample support for barcoded runs

### Changed
- Complete UI rewrite using Dash Bootstrap Components
- Configuration management via GUI instead of config files only

## [0.4.3] - 2024-01-22

### Fixed
- Remote access to the GUI

### Changed
- Installation and README documentation updates

## [0.4.2] - 2024-01-18

### Added
- In-GUI editing of BLAST cutoffs, the update frequency, the danger-colour threshold, and the dashboard headline

### Changed
- Snakefile, `config.yaml`, and `nanometa_gui.py` updates

## [0.4.1] - 2023-11-23

### Fixed
- Configuration bugs
- Error handling differing file timestamps

## [0.4.0] - 2023-11-19

### Added
- Support for external Kraken2 databases, with a bundled YAML of downloadable databases
- Buttons to save the Kraken2 report and species lists from the GUI
- Config variables editable via `nanometa-new`
- Requirement that the data path be set explicitly
- Demo dataset and an Installation guide

### Changed
- More robust config reading in the Snakefile
- Top-aligned main-tab sections

## [0.3.2] - 2023-10-04

### Fixed
- Dependency specifications

## [0.3.1] - 2023-10-01

### Added
- GTDB filtering
- Local-file processing (`process_local_files`)
- Batch and real-time processing modes

### Changed
- BLAST handling refactored

## [0.3.0] - 2023-09-28

### Added
- Temporary-file cleanup in the wrapper script (with a clean exit when the config file is missing or unparseable)
- Type hints on helper functions
- NCBI Datasets added to the conda environment

### Changed
- Major reorganisation of functions into modules
- Global `__version__` definition
- Renamed "live" to "runner"
- More flexible config handling

## [0.2.0] - 2023-09-07

### Added
- GitHub Actions continuous integration

### Changed
- Refactored the `new` and `sim` entry points
- Introduced the in-code `__version__` value

## [0.1.1] - 2023-06-29

### Added
- `-h` / `--help` for the command-line entry points
- `install_requires` in `setup.py`

### Changed
- Renamed the pipeline script to `nanometa-pipe`

## [0.1.0] - 2023-06-27

### Added
- Initial release: real-time Kraken2 result visualisation, species-of-interest tracking, and command-line configuration
