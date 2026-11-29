---
page: Reports
dash_tab: reports-tab
state: in progress
---

# Reports page parity checklist

Source: `docs/parity/inventory-2026-11-28-other-tabs.md`, section D (sections 2, 5, 6 and 7). Dash paths
are relative to `nanometa_live/`; RT = `app/tabs/reports_tab.py`, RH = `app/tabs/reports_helpers.py`,
RL = `core/utils/reports_loader.py`, APP = `app/app.py`. Every row is `open` until the page is built;
the status of each is settled in the later tasks of plan 3b.

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| REP-01 | The page shows, in order, the live performance card, the standardized abundance, the assembly card, the pipeline reports card and the embedded MultiQC report. | RT render_reports_content | open |  |
| REP-02 | In a real-time run a Live Performance card shows tiles for estimated reads per second, files per second, batches per minute, reads (estimated) and batches. | RH build_realtime_performance_panel | open |  |
| REP-03 | In a batch run the Live Performance card is absent. | RH build_realtime_performance_panel | open |  |
| REP-04 | The reads figures of the Live Performance card are labelled as estimates and carry the estimate note. | RH ESTIMATE_NOTE, build_realtime_performance_panel | open |  |
| REP-05 | A line chart shows the number of reads of each batch across the run. | RH build_realtime_performance_panel | open |  |
| REP-06 | The Live Performance card lists at most 25 alerts, each with a badge for its level. | RH build_realtime_performance_panel (level to badge colour map) | open |  |
| REP-07 | A standardized abundance table lists the top 25 taxa as rows and the samples as columns. | RH build_taxpasta_panel, RT _name_by_taxid | open |  |
| REP-08 | The standardized abundance table names the taxa as the Kraken2 report names them. | RT _name_by_taxid | open |  |
| REP-09 | An assembly card is always shown, in one of four states: not enabled, failed, declined, produced. | RH build_assembly_panel | open |  |
| REP-10 | An assembly that is not enabled reads "Assembly not enabled" and is told apart from one that is enabled with no result yet ("Assembly is enabled; no results yet."). | RH _assembly_absent_panel | open |  |
| REP-11 | A failed assembly names the failed tasks from the lost-input markers. | RT _assembly_failed_tasks, core/export/run_status.py read_lost_inputs | open |  |
| REP-12 | An assembly the pipeline declined is shown as a result, with the target, its depth as a bar against the depth needed and the reason in words. | RH _declined_rows, _decision_target | open |  |
| REP-13 | The decline reason is one of a closed set (attempt, insufficient depth, insufficient bases, no reads, no reference, low-depth override) and the page shows the pipeline's own reason text. | RH _declined_rows | open |  |
| REP-14 | A produced assembly shows contigs, total length in bp, largest contig, N50, whether circular, and median depth. | RH _assembly_block | open |  |
| REP-15 | A median depth below 10x says the contigs are fragments and not a genome; 30x is stated as the depth usable for a draft. | RH _assembly_coverage, LOW_COVERAGE_ASSEMBLY, USABLE_ASSEMBLY_DEPTH | open |  |
| REP-16 | An assembly made with the low-depth override carries the word "fragments" in its reason. Correction: Dash's produced block does not read the decision record and drops the override; the view matches the record to the assembly and states it. The stats name no attempt, so the note is kept when any record of the target carries the override (a later attempt's record cannot remove it). | RH _assembly_block | ported with correction | tests/test_viewmodels_reports.py::test_a_low_depth_override_artifact_says_fragments; tests/test_viewmodels_reports.py::test_an_override_without_the_pipelines_text_still_says_fragments; tests/test_viewmodels_reports.py::test_an_override_survives_a_later_attempts_record |
| REP-17 | Each produced assembly lists at most 10 contigs. | RH _assembly_block | open |  |
| REP-18 | In real time a newer assembly attempt supersedes the earlier one for the same sample. | RH _assembly_block, core/utils/assembly_loader.py | open |  |
| REP-19 | A Pipeline Reports card lists the Run Report, MultiQC, the Nextflow Execution Report, the Execution Timeline and the Execution Trace. | RH build_pipeline_reports_card, RL REPORT_SPECS | open |  |
| REP-20 | Each listed report has an Open link that opens it in a new tab, or a "Not produced" badge when the file does not exist. | RH build_pipeline_reports_card, APP /reports/key | open |  |
| REP-21 | Where a report exists in several timestamped copies, the newest is the one opened. | RL detect_reports | open |  |
| REP-22 | The MultiQC report is embedded in the page, 70 percent of the window height. | RH build_multiqc_embed | open |  |
| REP-23 | The embedded report cannot reach the page around it, and the page sends no external request. | plan 3b, global constraints | open |  |
| REP-24 | A report is served only from inside the results folder, and a path that leaves it is refused. | RL resolve_report_path | open |  |
| REP-25 | The reports shown belong to the results folder of the session, and a second tab on another folder does not change them. | RL set_reports_dir | open |  |
| REP-26 | The Run Report is the exported report and follows the same wording rules for not screened, insufficient reads and the run clause. | core/export/report_generator.py | open |  |
| REP-27 | The Nextflow reports and the trace are read from `pipeline_info/`, where the GUI names its own trace file. | RL REPORT_SPECS, core/workflow/nextflow_manager.py _run_trace_path | open |  |
| REP-28 | A report that does not exist yet is shown as not produced and not as an error. | RH build_pipeline_reports_card | open |  |
| REP-29 | The trace file, when large, is opened as text without loading the whole file into the page. | plan 3b, global constraints | open |  |
| REP-30 | The page has no control that writes on the server; Export Results is on the Dashboard. | RT render_reports_content | left out: Phase 4 | Export Results is a state-changing action of the Dashboard and belongs to Phase 4. |
| REP-31 | The page covers the whole run and does not follow the selected sample. | RT render_reports_content | open |  |
| REP-32 | Every part of the page shows a loading, an empty, a not-current and an error state in words. | plan 3b, global constraints | open |  |
| REP-33 | A taxpasta table of 96 samples is readable without the page growing beyond its element budget. | RH build_taxpasta_panel | open |  |
| REP-34 | Miniasm is not offered as an assembler, and the page shows the assemblies the pipeline wrote whichever assembler a configuration file named. | RH build_assembly_panel, CLAUDE.md Assembly Stage 1 | open |   |
| REP-35 | A failed assembly still shows the targets the pipeline declined, introduced as declined with their count and the declined card's explanation. Correction: Dash's failed card drops them. | RH _assembly_absent_panel | ported with correction | tests/test_viewmodels_reports.py::test_a_failed_assembly_keeps_its_declines |
| REP-36 | The Live Performance alerts beyond the first 25 are counted and the page states how many are not listed, and how many entries of the alert file could not be read. Correction: Dash drops both without saying so. | RH build_realtime_performance_panel | ported with correction | tests/test_viewmodels_reports.py::test_hidden_performance_alerts_are_counted_and_stated; tests/test_viewmodels_reports.py::test_no_alert_hidden_states_nothing; tests/test_viewmodels_reports.py::test_unreadable_performance_alerts_are_counted_and_stated |
| REP-37 | An assembly decision record outside the closed vocabulary is stated as not recognised, naming its target and with the pipeline's text, never dropped and never as a bare code word. Correction: Dash shows an unknown reason as its raw word and drops an unknown decision. | RH _declined_rows, _assembly_absent_panel | ported with correction | tests/test_viewmodels_reports.py::test_an_unrecognised_record_is_stated_never_dropped; tests/test_viewmodels_reports.py::test_an_unrecognised_record_without_text_is_still_a_sentence |
| REP-38 | The reads-per-batch chart numbers its batches from the session's batch count and states the batches it covers ("Batches 151 to 250 of 250") and why earlier ones are missing (the pipeline keeps the last 100; at most 2,000 are drawn). Correction: Dash numbers the kept points from 1. | RH build_realtime_performance_panel | ported with correction | tests/test_viewmodels_reports.py::test_the_chart_window_follows_the_sessions_batches; tests/test_viewmodels_reports.py::test_batch_reads_are_capped_and_the_cap_is_stated |
| REP-39 | In real time each assembly attempt writes its own decision record; per target only the latest attempt's record is listed, a target with a produced assembly lists no decline, and records without an attempt number are all kept. Correction: Dash lists every attempt's decline, beside the assembly that superseded it. | RH _declined_rows, _assembly_outcome_blocks | ported with correction | tests/test_viewmodels_reports.py::test_a_produced_target_lists_no_earlier_decline; tests/test_viewmodels_reports.py::test_five_declined_attempts_list_the_latest; tests/test_viewmodels_reports.py::test_records_without_an_attempt_are_all_kept; tests/test_viewmodels_reports.py::test_batch_mode_records_are_listed_per_target |
