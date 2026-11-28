# Phase 3 survey: Taxonomy, QC, Validation, Reports, Dashboard remainder

Paths are relative to `/Users/andreassjodin/Code/nanometa_live/nanometa_live/` unless they start with `CLAUDE.md`
(CLAUDE.md line numbers are those of `/Users/andreassjodin/Code/nanometa_live/CLAUDE.md`).
Counts are from an AST/regex pass over the files, so "callbacks" = `@app.callback` decorators. Nothing was run.
"Pure" below means: decided in a function with no Dash component and no file I/O of its own (it may still return a plotly figure).

Cross-cutting facts (apply to A to E):
- Every results-driven callback takes `results-fingerprint` + `update-interval` (backstop) and is debounced by `interval_tick_is_redundant` / `mark_rendered`
  (`app/utils/debounce.py`). Taxonomy, QC plots/cards/table, Reports are additionally gated on `tabs.active_tab` (CLAUDE.md:803).
- All of them read `app-config` (for the results dir via `resolve_outdir_for_fingerprint`) and `selected-sample` as Inputs/States. A React page therefore needs
  the same "which results dir, which sample" the hub already holds (`ActiveSession`, `/samples`).
- The hub today computes only verdict, alerts, samples, run status, readiness. None of the data below is on the API yet.

---------------------------------------------------------------------------------------------------

## A. Taxonomy (Sankey + Sunburst)

### 1. Sizes
| module | lines |
|---|---|
| `app/layouts/classification_layout.py` | 324 (one function, `create_classification_layout:16`, 309 lines) |
| `app/tabs/classification_tab.py` | 482 (6 callbacks, 0 background) |
| `app/tabs/classification_helpers.py` | 1472 (39 functions, chart builders) |
| `app/tabs/kraken2_helpers.py` | 480 (6 functions: `load_kraken2_taxonomy:146`, `build_parent_map:319`, `filter_by_domains:377`, `apply_authoritative_taxonomy`) |
| loaders used | `core/utils/classification_loaders.py` (`load_kraken_data`), `core/taxonomy/ranks.py` |

- Callbacks: `scale_min_reads_default` (:94), `update_levels_from_preset` (:~150), `update_classification_plot` (:218), `update_help_section`, `toggle_export_modal`, `export_classification_plot`.
- `dcc.Store` ids owned: 1 (`classification-autoscale-applied`, layout :29).
- Three largest functions: `create_sunburst_data` (237 lines, helpers :1236), `create_sankey_data` (208, :819), `_calculate_hierarchical_y_positions` (159, :282; Sankey node y layout).

### 2. What the operator sees
- Title + chart-type radio `classification-view-type` (Flow View Sankey / Ring View Sunburst), layout :41.
- Colour select `classification-color-scheme` (By lineage default; Viridis/Tableau/Dark by rank), :56.
- Min reads input `classification-filter-input` + Apply button `apply-classification-settings` (:80-88); placeholder says "N recommended at M samples".
- `classification-max-taxa` select (5/10/15/20/30/50/All), :103; `classification-chart-height` select (auto/600..2000), :126.
- Export button `export-classification-button` (:146) -> modal `classification-export-modal` (dir + filename inputs, writes an HTML file server-side).
- Collapsed accordion `classification-filters-accordion` (:243): domains multi-select `classification-domains-input` (Bacteria/Archaea/Eukaryota/Viruses),
  level preset `classification-level-preset` (standard/overview/species_focus/clinical/full/subspecies_focus/custom), levels multi-select `classification-levels-input` (D,K,P,C,O,F,G,S,S1).
- The chart `classification-plot` (dcc.Graph in `classification-loading`, :257), an info/empty message `classification-info-message`, and a how-to-read accordion `classification-help-section` (built in `update_help_section`, classification_tab.py:~170).
- Hidden div `classification-label-reposition`: a MutationObserver in `assets/custom.js` repositions Sankey labels (workaround for plotly.js#7445). A React port must reproduce this or accept the label bug.

### 3. Charts
| chart | trace | built at | size at a large run | what changes it |
|---|---|---|---|---|
| Sankey | `go.Sankey` (node + link, customdata, hovertemplate) | `create_sankey_data` helpers :819 (frames :505, nodes :551, links :588, colours :682/:687, y-positions :282) | default cap 10 per level x up to 8 levels = about 80 nodes, 80 links; "All" cap = up to thousands (GTDB ~3100 species) | everything below, server side |
| Sunburst | `go.Sunburst`, `branchvalues="total"`, `maxdepth=len(levels)+1` | `create_sunburst_data` :1236 (nodes :1129, parent resolve :1073, consistency :1211) | same cap; uncapped ~3100 nodes, 57 ms build (CLAUDE.md:406) | same |

- Every control (view, colour, domains, levels, preset, max taxa, chart height, min reads via Apply, sample) re-runs `update_classification_plot` (classification_tab.py:218) and rebuilds the figure from `load_kraken_data(main_dir, sample)`.
  Nothing is client-side. In principle they only re-filter one Kraken frame, so a port can ship one tree (taxid, parent, rank, name, cumul_reads, watched flag) per sample and filter in the browser; this is a design choice, not what Dash does.
- Server work per render: `load_kraken_data`, `load_kraken2_taxonomy(kraken_db)` + `apply_authoritative_taxonomy` (reads `inspect.txt` of the DB; `kraken2_helpers.py:146`), `_watched_taxa` (classification_tab.py:47, uses the watchlist singleton and `filter_detected_species`).
- Sankey layout is a hand-computed y position per node (`_calculate_hierarchical_y_positions`) and a manual `node.x`; a React plotly.js port would receive the same figure JSON, so this is free if figures are served as JSON, expensive if re-implemented.
- Caption (second title line) and the legend text are annotations inside the figure (`_chart_caption` :184, `_lineage_legend` :140).

### 4. Tables
None.

### 5. Controls that change server state
- `export_classification_plot` (writes `<results>/reports/<name>.html` via `pio.write_html`) and its modal: out of scope for a read-only port.
- Nothing else writes. The min-reads `scale_min_reads_default` rewrites a control value but not server state.

### 6. Where decisions live
About 85% in pure helper functions, but they return `go.Figure`, so "decision" and "rendering" are fused inside the figure builders.
- Pure, in `classification_helpers.py`: lineage colours `_lineage_colors:75` + `LINEAGE_PALETTE:35` (red reserved for watched, `WATCHED_COLOR:55`), caption wording `_chart_caption:184`,
  watched hover note `_watch_note:194`, nearest displayed ancestor `_nearest_displayed_ancestor:155`, min-reads keep rule `_keep_rows:217` (watched exempt), per-level cap `_cap_level:229` (watched exempt), `CHART_TITLE:58`, Sankey/Sunburst parent resolution.
- Inline in callbacks (small but real): the preset -> levels dict (`update_levels_from_preset`), "max taxa 0 -> 9999", default hierarchy fallback, the aggregate min-reads floor `max(configured, 5N)` when N>=12 (`scale_min_reads_default`, :94-150),
  the help text. About 10% of the rules; trivially movable.
- Not pure: `_watched_taxa` (classification_tab.py:47) reaches into the watchlist singleton. In a worker process that singleton is empty (CLAUDE.md:168). The hub runs in the main process, so it is fine there.

### 7. Truthfulness rules from CLAUDE.md
- :269 authoritative taxonomy from `inspect.txt` corrects `parent_taxid` for Sankey/Sunburst.
- :271 sequences-analyzed uses root + unclassified cumulative, never `reads.sum()`.
- :375-405 species includes subspecies (`SPECIES_RANKS`); S1 level and "Subspecies Focus" preset are OFF by default because the species node already contains its children.
- :406 sunburst node cap, top-N by recalculated cumulative reads per rank, orphans reparent to nearest ancestor.
- :420-431 one selection rule for both charts: nearest DISPLAYED ancestor; watched taxa and their ancestors exempt from cap and min-reads; lineage colour, red reserved for watched; Sankey cannot outline nodes so a watched node is FILLED red.
- :803 tab gating is display-only (Sankey/Sunburst skip while hidden).
- :654-664 `default_reads_per_level` seeds the min-reads control (a control must do something).

### 8. Dependencies
- Reads: `results-fingerprint`, `selected-sample`, `available-samples`, `app-config` (also `kraken_db`), `backend-status`, `update-interval`, `tabs.active_tab`.
- Shared loaders: `load_kraken_data` (also used by verdict, organisms, QC); watchlist singleton for `_watched_taxa`; `filter_detected_species` from `main_tab_helpers.py` (the Organisms tab, which Phase 3's other survey covers).
- The "All Samples" aggregate is used when no sample is selected (here the chart follows the selection, unlike the verdict banner).

### 9. Risks for a port
- Figures with thousands of nodes at "All": the cap is the only guard; plotly.js in the browser handles it but the Sankey layout is slow.
- Sankey y/x positions are computed in Python; Sankey labels use a DOM workaround; light-weight React-side re-implementation would be a large rewrite. Serving figure JSON from the API (react-plotly) avoids that.
- Colours are hex literals in Python (`LINEAGE_PALETTE`), not tokens. The React rule "red and green are reserved" plus the `no_state_literal` fence concern states, not chart colours, but the palette would need to be shared.
- Large JSON: a figure with ~3000 Sankey nodes plus customdata is MBs; needs the same cap on the API.
- `classification-label-reposition` MutationObserver and `toImageButtonOptions` (SVG export at 1200x800) are Dash/browser details to carry over.
- The Dash export button writes a file on the server; a read-only page would drop it (plotly's own camera button remains).

---------------------------------------------------------------------------------------------------

## B. Quality Control

### 1. Sizes
| module | lines |
|---|---|
| `app/layouts/qc_layout.py` | 651 (8 functions; `_qc_per_sample_table:84` is 223 lines of AG Grid column defs) |
| `app/tabs/qc_tab.py` | 1154 (12 callbacks, 2 `background=True`: `update_qc_stats:317`, `export_qc_plots:531`) |
| `app/tabs/qc_tab_helpers.py` | 665 (15 functions) |
| `core/utils/qc_loaders.py` | 1360 (29 functions) |
| cards | `BaseQualityCard:584`, `ReadStatisticsCard:913` in `app/components/organism_components.py` |

- `dcc.Store` ids owned: 1 (`qc-stats-rendered-fp`, layout :606) + `qc-stats-due` (Store defined elsewhere, written by `gate_qc_stats:267`). Also `dcc.Download` `download-qc-report`.
- Three largest functions: `register_qc_callbacks` (1049, the closure holding all callbacks), `update_qc_stats` (164, :320), `update_qc_plots` (112, :140); in helpers `_build_stage_strip` (132, :254), `build_qc_figures` (118, :87), `compute_qc_stat_lines` (112, :419).

### 2. What the operator sees (layout order, `create_qc_layout` qc_layout.py:587)
- Stage strip `qc-stage-strip` (Raw -> Quality-filtered -> Classified; built by `_build_stage_strip` qc_tab_helpers.py:254; callback `update_stage_strip` qc_tab.py:870).
- Action guidance banner `qc-action-guidance-container` (callback :1051; wording `qc_guidance_issues` helpers :554).
- Two cards: `base-quality-card-container` (Q20/Q30 rates + mean quality sparkline; callback :668, builder `BaseQualityCard`) and `read-statistics-card-container` (mean length, N50, GC; callback :778, `ReadStatisticsCard`), button `export-qc-report` (CSV download).
- Sample Breakdown AG Grid `per-sample-table` (layout :100; callback `update_per_sample_table` :619).
- Accordion "Detailed plots": four `dcc.Graph`: `cumul-reads-graph`, `cumul-bp-graph`, `reads-graph`, `bp-graph` (layout :347-382; callback `update_qc_plots` :140; builder `build_qc_figures` helpers :87) + `export-qc-plots` button.
- Accordion "Technical stats": 10 text lines (`qc-reads-pre-filtering`, `qc-reads-passed`, `qc-reads-removed`, `qc-low-quality`, `qc-too-short`, `qc-low-complexity`, `qc-classified-reads`, `qc-unclassified-reads`, `qc-processed-files`, `qc-waiting-files`); one background callback `update_qc_stats` (:320) fills them.
- Help card + `qc-help-modal`, export modal `qc-export-modal`.

### 3. Charts
| chart | trace | built at | points | controls |
|---|---|---|---|---|
| cumulative reads / cumulative bp | `px.line` + fill (`tozeroy`) | `build_qc_figures` qc_tab_helpers.py:87 | one point per sample file/batch row of fastp/seqkit/kraken (tens to a few hundred) | sample selector is NOT an input to the data (see below), only fingerprint |
| reads per sample / bp per sample | `px.bar` | same | one bar per sample (up to 96) | none |
| sparkline in BaseQualityCard | `go.Scatter` of `quality_curves.mean` (fastp only) | organism_components.py:~700 | hundreds | none |

- Note: `update_qc_plots` (qc_tab.py:140) takes `selected_sample` as Input but does not use it: the four charts are always run-wide. Verify before porting; it matters for "does the sample selector affect this chart".
- No chart control. All four figures are re-filtered only by new server data.

### 4. Tables
- `per-sample-table`, AG Grid (`dag.AgGrid`), columns: Sample (pinned), group "Cumulative (since run start)": Filtered reads, Classification rate; group "Latest batch": Filtered reads, Classification rate; Avg. Q score; N50/Read length; Pass rate; Status (cellStyle colours) + hidden numeric columns for sorting. Pagination 25 (10/25/50/100). Sorting and filtering are AG Grid client side.
- Typical 1-24 rows; worst 96 rows (one per barcode). Row dict built by `get_sample_statistics_summary` (qc_loaders.py:1078, 201 lines). The loader makes about 3 loads per sample (cumulative, latest batch, seqkit/NanoPlot), which is why it was optimised (CLAUDE.md:343).
- Status strings `"✓ Complete"`, `"⚠ Review"`, `"✗ Issue"`, `"○ No Data"` are produced in the loader (qc_loaders.py:1226-1235) with Unicode glyphs (the user's CLAUDE.md forbids Unicode only in nextflow files; relevant to React rendering of state words: the frontend fence `test_no_state_literal_in_component_code` would need the status as a code + label).

### 5. Controls that change server state
- `export_qc_plots` (background; writes image files, `qc_tab.py:531`), `export-qc-report` (CSV via `dcc.Download`, `export_qc_report` :957: a client download, no server state), `qc-export-modal`. Out of scope for read-only, though the CSV is a pure function of the same data.
- No launch/config controls on this tab.

### 6. Where decisions live
About 55% pure.
- Pure: `build_qc_figures` (helpers :87), `qc_guidance_issues` (:554, wording and the 60/75 % pass-rate and 40 % classified and <1000 sequence rules), `compute_qc_stat_lines` (:419), `_build_stage_strip` (:254, slot wording, "N/A" rules, removed %), `read_set_note` (:388), `fastp_quality_rates` (:639), `aggregate_fastp_read_stats` (:39), `seqkit_plot_rows` (:598), `summarize_seqkit_rows` (qc_loaders.py:543).
- In callbacks/component builders: (a) the data-source fallback chain fastp -> seqkit -> kraken for the plots (qc_tab.py:~150-240; includes an estimate `reads * 1500` for bp when only Kraken exists, which is an invented number shown as "Base Pairs"), and fastp -> seqkit for the two cards (:700-760, :800-850); (b) the guidance banner colours and "Data quality looks good" sentence (:1110-1153, hex literals); (c) Q20/Q30 band thresholds and "Good/Fair/Poor" words inside `BaseQualityCard` (organism_components.py:584-~700; amplicon-mode thresholds differ); (d) per-sample status thresholds (70/50 % classification rate) in the loader (qc_loaders.py:1226).
- Words decided in the loader and in the layout cell styles (`qc_layout.py` cellStyle at :135, :180, :211, :233) need to be unified into one view model.

### 7. Truthfulness rules from CLAUDE.md
- :271 classified + unclassified for read totals; the stage strip's "filtered" is derived from it.
- :575-600 one read filter across three QC tools (chopper/filtlong/fastp); chopper and filtlong record no pre-filter count, so no pass rate is shown (see `qc_guidance_issues` docstring: "judged only when measured"; live test 2026-11-24).
- :785 (slim stores); :1662 (Sample Quality card must not be debounced).
- :803 QC figures, per-sample table and cards skip while the tab is hidden; the stage strip and guidance are not gated.
- :839 no background callback takes a per-tick Input: `update_qc_stats` runs behind `qc-stats-due` (a main-process gate).
- :1887 the QC tab's latest-batch load must not build an unreadable-reports list (list belongs to the load that wanted it).
- `Q2` audit rule (in code comments, qc_tab.py:~700): a QC output without q20/q30 renders "not recorded", not 0.0 % "Poor".
- Barcelona feedback 2026-11-24 (memory): chopper counts, estimate labels.

### 8. Dependencies
- Reads `results-fingerprint`, `selected-sample`, `app-config`, `backend-status`, `tabs`, `update-interval`; writes `qc-stats-due` / `qc-stats-rendered-fp` (its own).
- Shared loaders: `qc_loaders`, `classification_loaders.load_kraken_data`, `get_classification_stats`; `_is_amplicon_mode(config)` also used by the Validation tab (`validation_tab.py:~900`) and the dashboard.
- Shares the "Sample Quality" and Q-score concepts with the Dashboard (section E): three different "quality" notions exist (see E).

### 9. Risks for a port
- The 10 "technical stats" lines are produced by a background callback; the worker is a separate process, so the loaders must be called from the hub (main process) instead; the hub never parses reports per tick today (CLAUDE.md:~2590, "A quiet hub tick is one check_data_freshness call"), so these need the same epoch/cache rules.
- AG Grid with 2-level column groups, cell styles driven by strings, `d3.format` value formatter. A React table (TanStack or AG Grid React) must render the same grouping; state words must come as codes.
- `build_qc_figures` uses `template="nanometa"` (`app/utils/plotly_theme.py`), a Dash-side plotly template; React needs the same theme.
- The estimate `Bp = reads * 1500` fallback must be labelled or dropped in a view model.
- `quality_curve` sparkline only exists for fastp; the GUI no longer offers fastp (CLAUDE.md:575-600), so for chopper runs the sparkline never shows.

---------------------------------------------------------------------------------------------------

## C. Validation (BLAST, Coverage, Consensus)

### 1. Sizes
| module | lines |
|---|---|
| `app/layouts/validation_layout.py` | 1105 (`create_validation_layout:678`, `_create_blast_tab:134` 288 lines, `create_validation_result_card:880` 226 lines, `create_validation_status_card:17`) |
| `app/tabs/validation_tab.py` | 1138 (26 callbacks, 0 background) |
| `app/tabs/validation_tab_helpers.py` | 793 (23 functions) |
| `app/tabs/validation_status_helpers.py` | 243 (pure: `ValidationStatus`, `compute_validation_status:87`) |
| `app/components/coverage_plots.py` | 441 (7 functions); `app/components/blast_detail_plots.py` 107 |
| `core/parsers/` | `blast_validation_parser.py` 1309, `paf_coverage_parser.py` 334, `minimap2_stats.py` 173, `validation_batch.py` 91, `consensus_parser.py` 143, `blast_confidence.py` 108, `blast_stats.py` 99, `validation_guards.py` 197 |

- `dcc.Store` ids: `validation-data-store`, `consensus-data-store`, `validation-rendered-fp`, `consensus-rendered-fp` (layout :778-790) + `blast-show-all`, `coverage-show-all` (card list expanders).
- Three largest functions: `register_validation_callbacks` (1037), `update_blast_identity_plot` (100, :365), `update_coverage_empty_state` (75, :585); helpers `_build_coverage_selector_options` (76, :156), `build_validation_store` (58, :518); parser `determine_status` (blast_validation_parser.py:189).

### 2. What the operator sees
- Scope note `validation-sample-scope-note` + `validation-criteria-note` (identity, hit-rate, mapq floors; `_format_scope_text:413`, `_format_criteria_text:423`).
- View toggle `validation-view-mode` (Cumulative / Single batch) with `validation-batch-selector` (cap 100, `BATCH_DROPDOWN_CAP:702`), hidden unless `validation/**/batch/` exists (`validation-view-controls`, callback `populate_validation_batch_selector:207`).
- Sub-tabs `validation-sub-tabs` (:794): BLAST, Genome Coverage, Consensus (`_create_consensus_tab:609`).
- BLAST sub-tab: summary card `blast-summary-container` (`create_validation_status_card:17`: confirmed / partial / low / no data counts + failed line + reads validated), empty state `blast-empty-message`, filter `blast-status-filter` + sort `blast-sort-select` + export `export-blast-button`, result cards `blast-results-container` (cap 30 then "Show all N", `_CARD_LIST_INITIAL_LIMIT:61`), bar chart `blast-identity-plot`, stats table `blast-stats-table`, and a per-read detail accordion (selector `blast-detail-selector`, `blast-confidence-container`, three histograms `blast-identity-hist` / `blast-length-hist` / `blast-bitscore-hist`, `blast-top-subjects-table`, `blast-perread-table`, `blast-perread-note`, `export-perread-button`).
- Coverage sub-tab: summary card `coverage-summary-container`, species selector `coverage-species-selector`, mapq filter `coverage-mapq-filter`, depth threshold `coverage-depth-threshold`, cards `coverage-results-container` (with "View coverage" buttons that jump to the plots), `coverage-stats-container`, three plots `coverage-depth-plot`, `coverage-cumulative-plot`, `coverage-histogram-plot`, `export-coverage-button`.
- Consensus sub-tab: `consensus-species-selector`, `consensus-stats-container`, `download-consensus-button` (FASTA).

### 3. Charts
| chart | trace | built at | points | controls |
|---|---|---|---|---|
| Match quality by species | `go.Bar` with asymmetric error bars + 90 % hline; bar colours by mean identity (>=95 green, >=90 amber, else red) | `update_blast_identity_plot` validation_tab.py:365 (inline in callback) | one bar per (sample, taxid) BLAST result; with 129 watchlist x 24 samples worst case in the thousands; names cut at 30 chars | data store only (re-filtered by sample on load) |
| Coverage depth | `go.Scatter` (rolling mean; window = len/5000 or /1000; downsampled to `max_points=5000` by stride) + threshold line | `create_coverage_depth_figure` coverage_plots.py:26 | <= 5000 | selected species, mapq filter, depth threshold, view mode, batch: server-side re-parse of the PAF each time |
| Cumulative coverage | `go.Scatter` (breadth vs depth) | :150 | <= a few hundred | same |
| Depth histogram | `go.Bar` of `np.histogram` (50 bins) | :226 | 50 | same |
| Identity / length / bitscore histograms | `go.Histogram`-like via `blast_detail_plots._histogram:21` | blast_detail_plots.py | binned | selected organism; parses the BLAST TSV lazily (`parse_blast_per_read`, max_rows 5000, blast_validation_parser.py:1210) |

- Coverage plots need server data per control change: mapq filter and species change which PAF alignments are used (`_load_real_coverage` validation_tab_helpers.py:608 -> `parse_paf_coverage` with `min_mapq`); depth threshold only moves a line and could be client-side. PAF parse allocates a depth array per reference up to `MAX_GENOME_SIZE` 500 MB (paf_coverage_parser.py:20).
- A PAF parse can take seconds on a large file; Dash runs it in the request thread (not background).

### 4. Tables
| table | columns | rows |
|---|---|---|
| `blast-stats-table` (AG Grid, layout :243) | Species, Sample, Total Seqs, Confirmed, Confirmed %, Match %, Identity range, Mean align (bp), Read Alignment %, Reference, Genome (bp), Status | one per BLAST result: typically < 50, worst (129 entries x 96 samples) thousands, though real runs rarely exceed a few hundred |
| `blast-top-subjects-table` | top subjects per organism | <= tens |
| `blast-perread-table` | per-read hit records | capped 5000 (`max_rows`), note says "top N by bitscore of M" |
- Sorting/filtering: AG Grid client side; cards use server-side status filter + sort (`sort_results_validated_first`, `status_rank`, `_STATUS_RANK` helpers :69-117; confirmed first).

### 5. Controls that change server state
None launch pipelines on this tab. Downloads only: `export-blast-button` (CSV), `export-coverage-button` (CSV), `export-perread-button` (TSV), `download-consensus-button` (FASTA read lazily from disk). The "On-demand validation" launcher lives elsewhere (Organisms/modal; `OnDemandValidator`), plus `pathogen-modal-goto-validation` jumps here. Config toggles (validation_method, thresholds) are on the Configuration tab. All out of scope.

### 6. Where decisions live
About 65% pure.
- Pure and well placed: status (`ValidationResult.determine_status`, blast_validation_parser.py:189; `MIN_READS_FOR_CONFIRMED=10`:104, `MIN_BREADTH_FOR_CONFIRMED=0.05`:110, 80 %/90 % identity/50 % rules), empty-state diagnosis (`compute_validation_status` validation_status_helpers.py:87, a dataclass `ValidationStatus` with `code/severity/headline/detail`), `_compute_summary:468`, `sort_results_validated_first`, `build_validation_store:518` (pure of Dash), `empty_validation_payload:588`, `_batch_selector_state:667`, `classification_confidence` (core/parsers/blast_confidence.py).
- Mixed into callbacks/builders: empty-state wording for BLAST not-run vs coverage not-run (validation_tab.py:260-308, :585-660; branches on `validation_method`), the identity-plot colours and the 90 % line (:365-460), `create_validation_result_card` status -> colour/badge/explanation dict (validation_layout.py:880-1105; badge words Confirmed/Partial/Low Confidence/No Data/Failed and the plain-language explanations), the Summary card text (:17-134; "Confirmed", "Species checked", "N reads of M validated").
- `validation_badge_text` is already shared with the API (CLAUDE.md:2704-2709), which suggests a half-built view model exists.

### 7. Truthfulness rules from CLAUDE.md
- :443-450 `paf_breadth` per target, not pooled; the 5 % breadth downgrade and `is_concentrated` (amplicon exemption).
- :1114-1160 result-loading priority: the aggregate is authoritative for tuples it lists but never short-circuits the on-disk scan; a minimap2-only aggregate must not hide on-disk BLAST (BLAST empty while Coverage populated).
- :1163-1189 realtime cumulative vs per-batch layout; aggregate `validation_results.json` is written only at session end by default.
- :1190-1260 on-demand results supersede pipeline results for the same (sample, taxid, method); `_save_results` uses `determine_status`.
- :1120 inline BLAST badge matches `db_taxid` then NCBI taxid (flextaxd).
- Status semantic: "examined but nothing validated" = Low confidence, not No Data (parser comment :195); `failed` is not No Data (`_compute_summary`).
- :1232 determine_status single source; :2709 `validation_badge_text` shared.
- Test fences: `tests/test_blast_validation_parser.py::TestAggregateWinsHidesBlast`, `tests/validation/` fixtures (CLAUDE.md:1155).
- :839 / :785 store slimness: `_slim_result_dict:578` drops empty fields (store payload budget).

### 8. Dependencies
- Reads `results-fingerprint`, `selected-sample`, `update-interval`, `app-config`, `backend-status`; writes `validation-data-store` consumed by 15 callbacks. The data store is built on the main-process thread by `get_validation_parser(results_dir)` (shared per results dir; construct `BlastValidationParser` directly only in tests, CLAUDE.md:~795).
- Watchlist singleton: `watchlist_species_by_taxid:141` (species names for selectors).
- `_is_amplicon_mode` from `qc_tab_helpers`. Tab jump `validation-sub-tabs.active_tab` is set by `handle_view_coverage_click` (`view-coverage-btn` pattern ids).
- Cross-tab consumers of the same parser: Organisms tab inline badge (`validation_loaders`, a separate loader), alert panel validation overlay (`_load_validation_lookup` dashboard_helpers.py:2610; `_summarise_validation_for_taxid:2693`).

### 9. Risks for a port
- Largest single page. Three sub-tabs, 26 callbacks, and the heaviest on-disk parsing: PAF files (hundreds of MB) and BLAST TSVs (`parse_blast_per_read` O(reads)); must stay lazy and explicitly requested, not on the hub tick (the hub never parses per tick).
- Download buttons (CSV, TSV, FASTA) rely on `dcc.Download`; a read-only API can serve them as GET endpoints.
- The `validation-data-store` shape (`results`, `summary`, `message`, `status`) is an ad-hoc dict; it has to become a typed pydantic model.
- Empty states have six or more causes (disabled, no dir, no species, missing DB/genome, running, ran-and-found-nothing, method not selected) and each must be reproduced exactly (2026-08-18 audit).
- Realtime: results appear through per-pair files, not the aggregate JSON; the API cache key must track in-place rewrites like the parser's fingerprint does.
- On-demand results must supersede pipeline results; any new reader must reuse `ValidationParser.get_validation_results`, never reimplement.
- Cumulative/batch toggle adds a second axis (`batch_id`), a dropdown capped at 100 batches.

---------------------------------------------------------------------------------------------------

## D. Reports

### 1. Sizes
| module | lines |
|---|---|
| `app/layouts/reports_layout.py` | 32 (1 function) |
| `app/tabs/reports_tab.py` | 119 (1 callback `render_reports_content`, 0 background, 0 Stores) |
| `app/tabs/reports_helpers.py` | 452 (14 functions, all pure builders) |
| loaders | `core/utils/reports_loader.py` 144, `realtime_stats_loader.py` 56, `assembly_loader.py` 92, `taxpasta_loader.py` 83 |
| serve route | `app/app.py:346` `/reports/<key>` (Flask route on the Dash server) |

- Three largest functions: `build_realtime_performance_panel` (64, helpers :94), `build_pipeline_reports_card` (48, :44), `_assembly_block` (46, :284); in the tab `register_reports_callbacks` (76 lines, a single callback).

### 2. What the operator sees (all inside `reports-content`, built by `render_reports_content` reports_tab.py:86)
1. "Live Performance (realtime run)" card: KPI tiles (Est. reads/sec, Files/sec, Batches/min, Reads (estimated), Batches), per-batch read trend line chart, alerts list (<= 25, badge by level) - `build_realtime_performance_panel` reports_helpers.py:94. Empty string in batch mode.
2. Standardized abundance (taxpasta): taxon x sample matrix, top 25 taxa - `build_taxpasta_panel:388`.
3. Assembly card - `build_assembly_panel:358`: four states (off / failed / declined / produced), per-assembly KPI row (contigs, total bp, largest, N50, circular, median depth), low-depth warning, top-10 contigs table, declined-target rows with depth progress bar.
4. Pipeline Reports card - `build_pipeline_reports_card:44`: list from `REPORT_SPECS` (reports_loader.py:28): Run Report (`report/report.html`), MultiQC, Nextflow Execution Report, Execution Timeline, Execution Trace; each "Open" link (`/reports/<key>`, new tab) or "Not produced" badge.
5. MultiQC embedded: `html.Iframe` 70 vh (`build_multiqc_embed:435`) pointing at `/reports/multiqc`.
- There is no export control on this tab itself; Export Results is the Dashboard's (`dashboard-export-btn`, E).

### 3. Charts
- One: the per-batch read trend, `go.Scatter` lines+markers, 220 px (reports_helpers.py:~120). Points = number of batches in the run (hundreds to a few thousand in a long real-time run; the loader passes the full `trends.batch_read_counts`, uncapped). No controls.

### 4. Tables
- Contigs (<= 10 rows per assembly, `html.Table` via `dbc.Table`), taxpasta matrix (<= 25 rows x S sample columns; 96 columns worst case, `responsive=True`), alerts list (<= 25). No sorting or pagination.
- Assemblies: one block per assembly (sample or sample+taxid), up to ~25 targets (assembly audit: 25 targets).

### 5. Controls that change server state
None that write. The "Open" links are GET. `set_reports_dir(results_dir)` (reports_loader.py:59) writes a module-level global that the Flask route reads: a side effect of rendering, process-wide, "last tab to render wins" (see risks).

### 6. Where decisions live
About 85% pure (the best of the five).
- Pure: all `build_*` functions, `_assembly_coverage:169` (median per-contig depth), constants `USABLE_ASSEMBLY_DEPTH=30`, `LOW_COVERAGE_ASSEMBLY=10` (:165-166), `ESTIMATE_NOTE:19`, `_fmt:34`, `_declined_rows:206`, `_assembly_absent_panel:243`, `_decision_target:200`.
- Mixed in the tab: `_assembly_failed_tasks` (reports_tab.py:52; uses `read_lost_inputs` and matches `FLYE`/`MINIASM`/`MINIMAP2_AVA`), `_name_by_taxid:34` (taxpasta names from a Kraken load), `enabled = config["enable_assembly"]`. All small.
- Rendering decisions in builders (not view model): level -> colour mapping for alert badges (`_level_color`), `warning if pct < 100 else success` progress colour, wording ("Not enough sequence to assemble", "Assembly failed", "Assembly not enabled", "Not produced", "Assembly is enabled; no results yet.").

### 7. Truthfulness rules from CLAUDE.md
- :2348-2372 Assembly Stage 1: depth shown beside shape (median per-contig coverage KPI, <10x says fragments rather than genome); `build_assembly_panel` never returns "" (four distinguishable states); miniasm withdrawn from GUI; `load_canonical_assembly` removed.
- :2384-2398 Stage 3: real-time assembly attempts supersede earlier ones.
- :2399-2436 Stage 2: decision record `<sample>[.taxid<N>].assembly_decision.json` is the contract; `reason` is a closed vocabulary (`attempt`, `insufficient_depth`, `insufficient_bases`, `no_reads`, `no_reference`, `low_depth_override`); a decline is a result, not an absence; `low_depth_override` artifacts must carry "fragments" wording.
- :471 trace/report/timeline live under `pipeline_info/`; the GUI names its own `execution_trace_<ts>.txt` (:471 text).
- Barcelona feedback (memory, 2026-11-24): estimated reads must be labelled as estimates (`ESTIMATE_NOTE`).
- :2220 lost-input markers (`read_lost_inputs`) name failed tasks.
- :2479 the Run Report is the exported report (`report/report.html`), covered by the report-generator rules (NOT_SCREENED/INSUFFICIENT READS wording, run clause).

### 8. Dependencies
- Reads `tabs.active_tab`, `results-fingerprint`, `update-interval`, `app-config` (`enable_assembly`, results dir). No `selected-sample` (run-wide).
- `load_kraken_data` for taxpasta names; `core/export/run_status.read_lost_inputs`; Flask route `/reports/<key>` in `app/app.py:346`, which depends on the process-global `_current_dir` set by the last render (reports_loader.py:55-66).

### 9. Risks for a port
- File serving: the HTML reports (MultiQC, Nextflow execution report, timeline, trace, Run Report) are served by a Flask route on the Dash mount, not by FastAPI. The server is composed with Dash mounted at "/" (CLAUDE.md:2659), and `/v2` has its own CSP. Serving self-contained report HTML from the API means new routes with their own path-traversal guard (`resolve_report_path` has one) and a decision about CSP/iframe: the MultiQC report is an iframe of another origin-less page; it needs `frame-src`/`frame-ancestors` in the CSP that `api/frontend.py` sets.
- The directory is a server-global (`set_reports_dir`), not per request. Two tabs on two results dirs overwrite each other. A typed API route must take the dir from the session (`ActiveSession`), not from render side effects.
- Iframe of a multi-MB MultiQC page, `70vh` fixed height.
- Report file existence is polled by glob (`detect_reports`); newest match wins for timestamped files.
- Trace file is text; the API could stream it with a size cap.
- Assembly JSON is read by `assembly_loader` (not canonical loaders); contig lists can be long (capped to 10 in the view).

---------------------------------------------------------------------------------------------------

## E. Dashboard remainder (everything not yet ported)

Already ported and excluded: verdict banner, pathogen alert panel, sample selector, header status.

### 1. Sizes
| module | lines |
|---|---|
| `app/layouts/dashboard_layout.py` | 647 (`create_dashboard_layout:56` 453 lines; `create_alerts_list:537` 111 lines) |
| `app/tabs/dashboard_tab.py` | 1293 (21 callbacks, 1 `background=True`: `generate_export` :978; `register_dashboard_callbacks` 1146 lines) |
| `app/tabs/dashboard_helpers.py` | 2747 (71 functions; verdict logic ~900 lines, ported) |
| `core/utils/alert_engine.py` | 621 (17 functions, `AlertEngine` class :108) |
| `app/components/waiting_banner.py` | 54 |
| `app/utils/throughput.py` | helpers `compute_rates:36`, `advance_throughput:116`, `format_age_seconds:153` |
| modal layout | `app/app.py:685-798` (`pathogen-report-modal`, not in the layout module) |

- `dcc.Store` ids owned: `dashboard-data-cache`, `dashboard-last-updated`, `dashboard-overall-status-cache` (layout :65-67); plus `pathogen-report-data` and `throughput-buffer` in `app/app.py` (:685, :385).
- Three largest functions: `_make_banner_content` (132, ported), `_generate_alerts` (130, helpers :1814), `_collect_samples_data` (128, :1684); in the tab `update_verdict_banner` (91, ported) and `update_quality_card` (71, :331).

### 2. What the operator sees (not yet ported)
- Sequences Analyzed tile `dashboard-sequences-count` (layout :187; `update_dashboard_metrics` dashboard_tab.py:441; total = root + unclassified, per selected sample or aggregate).
- Sample Quality card `dashboard-quality-card-content` (layout :199; `update_quality_card` :331; level Excellent/Good/Fair/Poor from mean Q 20/15/10 + "Q17.3").
- Organisms Found tile `dashboard-organisms-count` (layout :215; same callback; `count_organisms_found` `core/taxonomy/ranks.py:55`).
- Time elapsed `dashboard-time-elapsed` + run-state badge `dashboard-run-state-badge` (written by `update_verdict_banner`, which is ported; the two ids ride with it).
- Last-updated badge `dashboard-last-updated-badge` (`update_data_freshness` :908; `LastUpdatedBadge`; stale when age > 2x poll interval, computed on the server clock).
- Sample table `dashboard-sample-table` (AG Grid, layout :261; `update_dashboard_sample_table` :499) + count `dashboard-sample-count`.
- General alerts list `dashboard-alerts-panel` + count badge `dashboard-alerts-count` (layout :398-411; `update_dashboard_alerts` :528; `create_alerts_list` layout :537; engine `AlertEngine.generate_alerts` alert_engine.py:159).
- Waiting-for-first-batch banner `waiting-banner-container` / `waiting-banner-elapsed` (`waiting_for_first_batch_banner` waiting_banner.py:16; `toggle_waiting_banner` :1130; shows only while running and before `first_batch_seen`, hidden after 10 min).
- Throughput tile in the header `throughput-tile` (header.py:97; `update_throughput_tile` :1184; `advance_throughput`; states idle / normal / stalled).
- Pathogen report modal `pathogen-report-modal` (app.py:~700-798; opened by `handle_view_report` :774 from `pathogen-view-report` / `organism-view-report` pattern buttons; ids `pathogen-modal-name`, `-common-name`, `-annotation`, `-category`, `-bsl`, `-reads`, `-abundance`, `-confidence`, `-taxid`, `-action`, `-action-alert`, `-notes`, `-references`, `-threat-banner`, `-detection-meta`; buttons `pathogen-modal-goto-validation`, `pathogen-modal-acknowledge`, `pathogen-modal-print`, `pathogen-modal-close`).
- Dashboard help modal `dashboard-help-modal` (layout :15-113; static text), refresh button `dashboard-refresh-btn`, export button `dashboard-export-btn` + export modal `report-export-modal`.

### 3. Charts
- None in this part (the Sample Quality card has no figure; the throughput tile is text). The dashboard has no plotly figure.

### 4. Tables
- `dashboard-sample-table` (AG Grid, layout :261): columns Sample (pinned), Status (cellStyle colour), Sample Quality, Sequences Analyzed, Species, Data Size, Read Length (N50), Match Rate; pagination 25 (10/25/50/100); single-row selection drives the sample selector (`handle_sample_selection:552`, `sync_table_selection_to_selector:593`).
  Typical 1-24 rows; worst 96. Row dict from `_collect_samples_data` (dashboard_helpers.py:1684), which does 3-4 loader calls per sample (Kraken, seqkit or NanoPlot) each poll that the cache covers.
  The row values are display strings already: `reads: "12,345"`, `bases: "1.2 Mb"`, `n50: "12.3k"`, `class_rate: "92.1%"`, `pass_rate` - the numbers are formatted in Python, so sorting is by string in the grid unless the cell uses a numeric field.
  Status vocabulary: Processing, No reads, Complete, Needs Review, Issue Detected, Error; quality vocabulary: Pending, No reads, Good, Fair, Poor, Error.
- General alerts list: grouped Pathogen / Quality / Pipeline, sorted by severity, each with icon + message + timestamp; unbounded count (typical <10).

### 5. Controls that change server state
- `generate_export` (background; writes the report folder; modal `report-export-modal`; progress bar), `handle_acknowledge_pathogen` (:838) and `handle_dismiss_pathogen` (:872) write to the notification trigger and log (`PATHOGEN ALERT ACKNOWLEDGED`) but persist nothing beyond the log, `pathogen-modal-acknowledge` (logs a WARNING), `dashboard-refresh-btn` (bumps `update-interval`), `pathogen-modal-print` (`window.print()` client side), `pathogen-modal-goto-validation` (tab switch). Out of scope for read-only; acknowledge/dismiss/Export are already planned for Phase 4 (CLAUDE.md:2798).
- Row click selects a sample (UI state, in scope as URL param `sample`).

### 6. Where decisions live
About 50% pure; the lowest share of the five apart from the (ported) verdict.
- Pure: `select_verdict` family (ported), `build_reference_links:367`, `compute_detection_confidence:401` (read support bands 100 / 20 in `core/utils/read_support.py:14-15`), `build_detection_meta:434` (returns Dash HTML, not data), `_unwatched_payload:723`, `_pathogen_payload:743` (return 17-element positional lists matched to the 17 Outputs of `handle_view_report`), `advance_throughput` / `compute_rates` (app/utils/throughput.py), `AlertEngine` rules (alert_engine.py:127-155: critical pass rate 40, warning 55, classified 20/40, min reads per sample 100, stalled 15 min, low yield 1000, max errors 5, max pending files 50), `run_status_for_alerts:1432`.
- In callbacks: the Sample Quality thresholds and words (dashboard_tab.py:371-386, hex colours, duplicate of `QualityScoreBadge` thresholds in `modern_components.py:544`), the waiting-banner rule (10 min cut-off, `first_batch_seen`) (:1130), `_render_throughput_tile` (:1252, strings), `update_data_freshness` stale rule (:908), sample-count wording ("N samples").
- Heuristic decisions inside helpers that deserve a view model review:
  - `_collect_samples_data` (:1684): quality "Good/Fair/Poor" is derived from the UNCLASSIFIED percentage (<30 % Good, <50 % Fair, else Poor) and status "Complete/Needs Review/Issue Detected" from the same cut; it is not a read-quality measure although the column is called "Sample Quality".
  - `_generate_alerts` (:1814-1944) maps that quality WORD back to a pass rate (Excellent 95, Good 80, Fair 65, Poor 40, unknown 100) and feeds it to the engine as `pass_rate`; the engine then says "Overall quality is X% (target >55%)" from `_estimate_pass_rate_from_quality(quality_score)`. Those are estimates presented as percentages.
  - `_estimate_quality_score` (:1465) builds a 0-100 score from seqkit Q20 % or NanoPlot mean Q with bonuses/penalties for read length and unclassified share (`score +5 / -10`).
  - So three different "quality" quantities share one screen: mean Q level (Sample Quality card), unclassified-share grade (table), estimated pass-rate (alerts).
- `build_detection_meta` "Reported" is `datetime.now()` at click time (`_build_report_payload_inner` :~820), not the time of detection.

### 7. Truthfulness rules from CLAUDE.md
- :271 Sequences-analyzed = root + unclassified `cumul_reads` (`get_classification_stats`).
- :2465-2477 Pathogen Report modal: references built dynamically, never a wrong or dead link (NCBI only for a real taxid or resolved link; GTDB only when resolved; Select Agents always; no CDC bioterrorism URL); confidence is read-support bands, not a statistical CI; the "validated" flag is labelled "Taxonomy ID" validation (not BLAST/minimap2).
- :2000-2030 attribution has one resolver; `cumul_reads` not `reads`; `samples_for_detection`.
- :1720-1770 verdict must not claim a result it did not earn (aggregate-scoped); applies to the modal's "action" text and to the tiles.
- :1662 Sample Quality card: only Input is the fingerprint and must not be debounced (settled refresh must not be dropped).
- :1598 Alerts status cache bypasses its redundant-interval gate on run-state change; keep `backend-status` a State.
- :2704 words decided once in Python and sent as data (read support, attribution label, header status).
- :785 slim stores; the dashboard cache Store `dashboard-overall-status-cache` carries `_samples_data`, so it is the same data the table shows (payload budget test `tests/test_payload_budgets.py`).
- Throughput buffer keyed to the results dir (audit C9) and `last_progress` stall tracking are documented only in code comments (dashboard_tab.py:1203-1245, app/utils/throughput.py), not in CLAUDE.md.
- "Starting" is decided once in `gather_verdict` (CLAUDE.md:~1640-1700, search "starting"); the waiting banner is a separate Dash-side rule using `first_batch_seen` from the fingerprint Store and is not described in CLAUDE.md.
- :2437-2470 negative controls reported never acted on (modal's sample breakdown includes them; check `_lookup_sample_breakdown:630`).
- :803 tab gating: the dashboard's detection chain (status cache, banner, alerts) is NEVER gated.

### 8. Dependencies
- Stores read from elsewhere: `results-fingerprint`, `run-state`, `backend-status`, `available-samples`, `selected-sample`, `app-config`, `watchlist-tab-state`, `sample-selector` (component value), `update-interval`, `notification-trigger`, `tabs`.
- Shared state: `dashboard-overall-status-cache` is the one status dict computed once per tick (`_calculate_overall_status:1364`, `_collect_samples_data`) for tiles, table and alerts; the hub already computes the verdict and sample list but NOT this dict, so Python-side there would be two computations unless the hub's `/samples` is extended.
- Shared loaders and memos: `load_kraken_data`, `organisms_memo.get_per_sample_organisms_cached`, `qc_loaders`, `alert_engine` singleton `get_alert_engine()` (keeps `alert_history` in process memory: alerts have history/`resolved` flag; React reading `/alerts` from a hub gets a different engine instance state than Dash).
- The report modal is opened from two surfaces: the Dashboard alert cards and the Organisms tab cards (pattern ids `pathogen-view-report`, `organism-view-report`).

### 9. Risks for a port
- Alert engine has process-global state (history, `_last_pathogen_log_sig`, resolved flags). Two consumers (Dash and the hub) would diverge unless the list is computed once and shared.
- The modal payload is a positional list of 17 Dash components and values; it must become a typed model (`PathogenReport`) before the API can serialise it. `build_detection_meta` and `_pathogen_payload` return HTML components today.
- Heuristic quality (see 6) will be carried over unchanged if the view model is a straight lift; this is the place to decide whether to keep three notions or unify.
- The sample table's display strings (formatted numbers) block client-side sorting by value; the view model should send numbers plus a format.
- Throughput state machine is stateful across ticks (`throughput-buffer` Store, client-held); a server-side view model needs its own buffer per results dir; a hub tick every 2 to 10 s is coarser than Dash's 10 s idle/active cadence, so rates differ.
- Print (`window.print()`) of the modal and the help modal are static text.
- `update_data_freshness` is computed with the server clock and a per-tab Store; the React rule "each mark dates its own data" (CLAUDE.md:2750) already covers this.

---------------------------------------------------------------------------------------------------

## Suggested order and rough relative size (the only section with opinion)

Sizes (rough, in "Dash lines that need a typed model + a page"; roughly 1 = Reports):
| tab | relative size | why |
|---|---|---|
| D Reports | 1 | one callback, pure builders, small loaders; main new work is file-serving routes and the CSP/iframe question |
| E1 Dashboard tiles + sample table + waiting banner + throughput + last-updated | 1.5 | small, but each carries a Dash-only rule and they need `/samples` extended or a new `/dashboard` view model; table needs numbers not strings |
| E2 General alerts list | 1 | small UI, but depends on the alert engine singleton and on deciding the quality heuristics |
| E3 Pathogen report modal | 2 | needs a typed `PathogenReport`, a new per-taxid endpoint, and the 17-output positional payload reworked; touches CLAUDE.md:2465 rules; two surfaces open it |
| B QC | 3 | many small pieces (stage strip, guidance, two cards, table, four charts, 10 lines); data-source fallbacks to pull out of callbacks; one background callback to turn into a hub computation |
| A Taxonomy | 3 (low risk, high effort if figures are re-implemented; 1 if figure JSON is served) | everything is already pure but returns plotly figures; one callback; the work is the API size cap and shipping/rendering plotly |
| C Validation | 5 (largest) | 3 sub-tabs, 26 callbacks, parsers up to 1300 lines, lazy per-read and PAF parsing, downloads, six empty states, cumulative/batch axis |

Suggested order and reasons:
1. D Reports first. Smallest, almost fully pure already, adds the one infrastructure piece the others share (serving report files through FastAPI with the right CSP and a per-session results dir instead of a process-global). It also exercises the assembly four-state card, the best template for "Python decides the words".
2. E (Dashboard remainder), in this order: tiles + sample table + waiting banner + throughput (extend `/samples` or add one `/dashboard` view model; settle the three "quality" notions first, because they leak into the alert text), then the general alerts list (needs one shared alert-engine instance), then the pathogen report modal (typed model, new endpoint). These share `_calculate_overall_status` and `_collect_samples_data`, so do them as one slice; they are what an operator sees on the page that is already half ported, so React's Dashboard becomes complete.
3. B QC next. Mostly numbers, tables and four simple charts; the work is lifting the fastp -> seqkit -> kraken fallbacks and the card thresholds into a view model, and the one background callback into the hub's epoch/cache discipline. It depends on E only for the shared Q-score wording.
4. A Taxonomy. Cheapest to get working if the API serves the same plotly figure JSON (the figure builders are already pure and tested by `tests/test_taxonomy_charts_structure.py`), most expensive if charts are re-implemented in React (Sankey layout and the label workaround). Decide figure-JSON vs data-model before starting; I would serve figure JSON with the existing node cap and keep the controls server-side for the first version. It has no dependence on the other pages.
5. C Validation last. Biggest by far and the one with the most truthfulness rules (CLAUDE.md:1114-1260, 443-450); it needs typed models for the store payload, per-sub-tab endpoints, lazy PAF/BLAST detail endpoints, downloads, and the cumulative/single-batch axis. Doing it last lets the earlier pages settle the conventions (typed view model, empty-state codes, number-plus-format fields, file serving).

Dependencies between them: D's file serving is reused by C's downloads; E's quality wording is used by B; A, C and B do not depend on each other. E3 (modal) links to C (`pathogen-modal-goto-validation`) and is opened from the Organisms tab (the other survey, `p3-inv-organisms`), so the modal endpoint should be designed together with that survey's result.
