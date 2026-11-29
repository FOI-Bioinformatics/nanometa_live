---
page: Dashboard
dash_tab: dashboard-tab
state: in progress
---

# Dashboard remainder parity checklist

Source: `docs/parity/inventory-2026-11-28-other-tabs.md`, section E (sections 2, 5, 6 and 7). Dash paths
are relative to `nanometa_live/`; DT = `app/tabs/dashboard_tab.py`, DH = `app/tabs/dashboard_helpers.py`,
DL = `app/layouts/dashboard_layout.py`, AE = `core/utils/alert_engine.py`, TP = `app/utils/throughput.py`,
APP = `app/app.py`. The verdict banner, the pathogen alert panel, the sample selector and the header status
were ported in Phase 2 and are not rows here. This plan ports the rest of the Dashboard, the pathogen
report dialog and the help dialog. Rows for the corrections named in the plan's constraints carry the
status `open` until the page is built. The status of every row is settled in the later tasks of plan 3b.

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| DASH-01 | A Sequences Analyzed tile shows the total number of reads for the selected sample, or for all samples together. | DT update_dashboard_metrics, DL create_dashboard_layout | open |  |
| DASH-02 | A Sample Quality card shows a level word (Excellent, Good, Fair or Poor) with the mean read quality as "Q" and one decimal, taken from the NanoPlot mean read quality of the results folder, or from the QC statistics when NanoPlot has none. | DT update_quality_card | open |  |
| DASH-03 | The Sample Quality levels begin at mean Q 20 (Excellent), 15 (Good) and 10 (Fair), and a lower value reads Poor. | DT update_quality_card | open |  |
| DASH-04 | An Organisms Found tile counts the species with reads plus the genera identified without a species beneath. | DT update_dashboard_metrics, core/taxonomy/ranks.py count_organisms_found | open |  |
| DASH-05 | A Time Elapsed figure and a run-state badge describe the current run. | DT update_verdict_banner | open |  |
| DASH-06 | A last-updated badge states how long ago the data changed and reads as stale when the age exceeds twice the polling interval. | DT update_data_freshness | open |  |
| DASH-07 | A sample table lists one row per sample with the columns Sample, Status, Sample Quality, Sequences Analyzed, Species, Data Size, Read Length (N50) and Match Rate. | DT update_dashboard_sample_table, DL create_dashboard_layout | open |  |
| DASH-08 | The sample table shows 25 rows per page, with 10, 25, 50 and 100 offered, and keeps the Sample column in view. | DL create_dashboard_layout | open |  |
| DASH-09 | The sample table orders its numeric columns by value, not by the text shown. | DH _collect_samples_data | open |  |
| DASH-10 | The Status column uses the words Processing, No reads, Complete, Needs Review, Issue Detected and Error, each with its own icon and colour. | DH _collect_samples_data | open |  |
| DASH-11 | The Sample Quality column uses the words Pending, No reads, Good, Fair, Poor and Error. | DH _collect_samples_data | open |  |
| DASH-12 | A count beside the table reads "N samples". | DT update_dashboard_sample_table | open |  |
| DASH-13 | Selecting a table row selects that sample for the whole page, and selecting a sample in the selector marks its row. | DT handle_sample_selection, sync_table_selection_to_selector | open |  |
| DASH-14 | A general alerts list shows the alerts ordered by severity and grouped by the engine's category: "Pathogen Alerts" and "Quality Alerts" first, then each other category (system, data, analysis, completion) in its order of appearance under "System Alerts", "Data Alerts" and so on; each alert has an icon, a message and the time the list was computed. The "Pipeline Alerts" heading appears only for the error alert, which has no category. | DT update_dashboard_alerts, DL create_alerts_list, AE AlertEngine.generate_alerts | open |  |
| DASH-15 | A count badge states the number of general alerts. | DT update_dashboard_alerts | open |  |
| DASH-16 | The alert thresholds are a critical pass rate of 40, a warning at 55, classified share 20 and 40, at least 100 reads per sample, a stall after 15 minutes, a low yield below 1,000, at most 5 errors and at most 50 pending files. | AE AlertEngine | open |  |
| DASH-17 | The general alerts list never marks an alert resolved: the list draws a resolved alert differently, but the engine never sets the flag; each computation lists the alerts that hold at that moment and appends them to a history that no screen reads. | AE AlertEngine alert_history, DL create_alerts_list | open |  |
| DASH-18 | The general alerts' quality message states its percentage as an estimate and names its source ("estimated from the sample's classification grade"). | DH _generate_alerts, AE _estimate_pass_rate_from_quality | open |  |
| DASH-19 | A waiting-for-first-batch banner with elapsed time shows while a run is active and before the first batch is seen, and is hidden after 10 minutes. | DT toggle_waiting_banner, app/components/waiting_banner.py | open |  |
| DASH-20 | The header carries a throughput tile in the states idle, normal and stalled, with reads per second and the age of the last progress. | DT update_throughput_tile, TP advance_throughput, compute_rates | open |  |
| DASH-21 | The throughput figures are kept per results folder, so a new folder does not inherit the previous folder's rates. | TP advance_throughput, DT throughput-buffer | open |  |
| DASH-22 | A pathogen report dialog opens from an alert card, and from a card on the Organisms page, and shows the organism name, common name, category and biosafety level. | APP pathogen-report-modal, DT handle_view_report | open |  |
| DASH-23 | The report states reads, abundance, a confidence band with its read-support basis, and the taxid. | DH compute_detection_confidence, _pathogen_payload | open |  |
| DASH-24 | The report states the recommended action, a threat banner and notes, as the verdict logic decides them. | DH _pathogen_payload, _unwatched_payload | open |  |
| DASH-25 | The report lists the samples in which the organism was found, with their reads, and names a negative control that carries it. | DH _lookup_sample_breakdown | open |  |
| DASH-26 | The report lists references to NCBI Taxonomy, GTDB and the Federal Select Agent Program, each only when it points to a real record. | DH build_reference_links | open |  |
| DASH-27 | The report's detection details state the validation flag as "Taxonomy ID" validation, apart from BLAST and minimap2 results. | DH build_detection_meta | open |  |
| DASH-28 | The report states the time at which it was generated, labelled "Report generated" (Dash labels the time the dialog was opened as "Reported"). | DH build_detection_meta, _build_report_payload_inner | open |  |
| DASH-29 | The report dialog has a print control that prints the report. | APP pathogen-modal-print | open |  |
| DASH-30 | The report dialog has a close control, and an organism that is not watched opens a report that says so. | APP pathogen-modal-close, DH _unwatched_payload | open |  |
| DASH-31 | The report dialog has a Go to Validation control that switches to the Validation tab. | APP pathogen-modal-goto-validation | not ported: the Validation page is plan 3e | The control only changes the visible tab and writes nothing on the server, and the Validation page does not exist in React yet. |
| DASH-32 | The report dialog has an Acknowledge control that records the acknowledgement in the log. | DT handle_acknowledge_pathogen, APP pathogen-modal-acknowledge | left out: Phase 4 | It writes a record on the server, which needs the write endpoints of Phase 4. |
| DASH-33 | An alert card has a Dismiss control. | DT handle_dismiss_pathogen | left out: Phase 4 | It writes a record on the server, which needs the write endpoints of Phase 4. |
| DASH-34 | A Dashboard help dialog explains the tiles, the verdict states and the colours. | DL dashboard-help-modal | open |  |
| DASH-35 | A refresh button asks for the data to be read again at once. | DT dashboard-refresh-btn | left out: Phase 4 | It acts on the server's polling and belongs with the write endpoints of Phase 4. |
| DASH-36 | An Export Results button opens a dialog that writes the report folder and shows its progress. | DT generate_export, DL dashboard-export-btn | left out: Phase 4 | Writing the report folder changes server state and belongs to Phase 4. |
| DASH-37 | The Sequences Analyzed figure is the root plus the unclassified cumulative reads, never the sum of the per-rank read column. | callback_helpers get_classification_stats | open |  |
| DASH-38 | The Dashboard shows three different quality measures, each computed from a different source: the Sample Quality card from the mean read quality (Q), the sample table from the share of unclassified reads, and the general alerts from a 0 to 100 score (seqkit Q20 share, or a scaled NanoPlot mean Q) for the run and from the table grade for each sample. | DT update_quality_card, DH _collect_samples_data, _estimate_quality_score, _generate_alerts | open |  |
| DASH-39 | The Sample Quality card does not use the alerts score: its level and its Q value both come from the one mean read quality, for the whole results folder and not for the selected sample. | DT update_quality_card | open |  |
| DASH-40 | The sample table's Sample Quality grade is Good below 30 percent unclassified, Fair below 50 percent and Poor otherwise, and its Status follows the same cut; it is not a read-quality measure. | DH _collect_samples_data | open |  |
| DASH-41 | The alerts use two estimates: the run-wide quality score (seqkit Q20 percent, else NanoPlot mean Q scaled so that Q10 is 70, Q15 is 85 and Q20 is 100, adjusted for read length and unclassified share) is the pass rate in "Overall quality is X% (target: >N%)", and each sample's table grade maps to a pass rate (Excellent 95, Good 80, Fair 65, Poor 40, unknown 100). | DH _estimate_quality_score, _estimate_pass_rate_from_quality, _generate_alerts, AE | open |  |
| DASH-42 | The project owner has not decided whether the three quality measures stay as they are or become one; the port carries them over unchanged and the decision is open. | DH _collect_samples_data, _generate_alerts, DT update_quality_card | open |  |
| DASH-43 | A tile or table for a sample with no output is told apart from one that was measured and holds nothing. | DH _collect_samples_data | open |  |
| DASH-44 | The tiles, the table and the general alerts are computed from one status per tick, so they agree with each other. | DT compute_overall_status_cache, DH _calculate_overall_status | open |  |
| DASH-45 | The attribution of a detection to samples counts cumulative reads and resolves a detection by its report taxid, as the alert panel does. | core/utils/attribution.py samples_for_detection | open |  |
| DASH-46 | The report dialog's action text does not claim a result the verdict did not earn, and the verdict stays aggregate-scoped. | DH select_verdict, _pathogen_payload | open |  |
| DASH-47 | The confidence in the report is a read-support band and is not presented as a statistical interval. | DH compute_detection_confidence, core/utils/read_support.py | open |  |
| DASH-48 | A negative control that carries a detection is reported and never acted on, in the report's sample breakdown too. | DH _lookup_sample_breakdown, core/utils/attribution.py | open |  |
| DASH-49 | The detection chain (status, banner, alerts) is never held back because its tab is hidden. | DT compute_overall_status_cache | open |  |
| DASH-50 | A run-state change reaches the tiles and the general alerts at once and is not dropped as a redundant tick. | DT compute_overall_status_cache, app/callbacks/status.py derive_run_state | open |  |
| DASH-51 | The Sample Quality card refreshes when the results settle and is not held back by a debounce. | DT update_quality_card | open |  |
| DASH-52 | The same label words (read support, the "Triggered by" label, the header status) read identically on the Dash page and the React page. | CLAUDE.md, API and state hub | open |  |
| DASH-53 | The waiting-for-first-batch rule is its own rule, apart from the verdict's "starting" state, which is decided in the verdict. | DT toggle_waiting_banner, viewmodels/verdict.py gather_verdict | open |  |
| DASH-54 | A tile that cannot be read shows an error message and not a zero. | DT update_dashboard_metrics | open |  |
| DASH-55 | Every part of the page shows a loading, an empty, a not-current and an error state in words. | plan 3b, global constraints | open |  |
| DASH-56 | The sample table with 96 samples keeps the page at 3,000 elements or fewer with the report dialog closed. | plan 3b, global constraints | open |  |
| DASH-57 | A change of the reports on disk reaches the Dashboard's tiles within 3 seconds on a small tree. | plan 3b, global constraints | open |  |
| DASH-58 | The report dialog shows the entry's annotation when the watchlist entry has one. | APP pathogen-modal-annotation, DH _pathogen_payload | open |   |
| DASH-59 | The report dialog shows an action alert that states what the operator should do, in the words of the verdict logic. | APP pathogen-modal-action-alert, DH _pathogen_payload | open |   |
| DASH-60 | The general alerts list is the same in the Dash page and the React page, because the alert history and the resolved state are held once per process and shared. | AE get_alert_engine, alert_history | open |   |
| DASH-61 | The status the tiles, table and alerts read stays small enough to ship to the browser at 96 samples. | DT dashboard-overall-status-cache, tests/test_payload_budgets.py | open |   |
| DASH-62 | The general alerts' pathogen group lists at most the alert panel's 30 notices (ALERT_PANEL_CARD_CAP), in threat order, and states how many it hides and the first three hidden names in the alert panel's overflow sentence ("...and N more watched organisms above threshold (...). The exported report lists every detection."); the count badge counts every notice, the other groups are not capped, and the verdict banner stays uncapped. Dash lists every pathogen notice; it takes the same cap in Task 11. | DH _generate_alerts, DL create_alerts_list, viewmodels/notices.py _capped_group, viewmodels/alerts.py overflow_sentence | ported with correction | tests/test_viewmodels_notices.py::test_the_pathogen_group_is_capped_with_the_panels_words |

## Differences from the Dash tab

To be written when the page is built (Task 13). Three corrections are planned and are rows above:
the general alerts' quality estimate is worded as an estimate (DASH-18), the report's time is
labelled "Report generated" (DASH-28), and the general alerts' pathogen group is capped at the alert
panel's 30 with the count of the rest (DASH-62; ruled in Task 6, the 96-sample size budget). The three quality measures (DASH-38 to DASH-42) are carried over
as they are and stay an open question for the project owner.
