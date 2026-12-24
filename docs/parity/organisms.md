---
page: Organisms
dash_tab: main-tab
state: complete
---

# Organisms page parity checklist

Source: `docs/parity/inventory-2026-11-28-organisms.md` (sections 1 and 6). Dash paths are
relative to `nanometa_live/`; MT = `app/tabs/main_tab.py`, MH = `app/tabs/main_tab_helpers.py`,
ML = `app/layouts/main_layout.py`, OC = `app/components/organism_components.py`.

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| ORG-01 | A warning banner counts watched organisms with reads and names the first five, with "(+N more)" beyond that. | MH create_species_alert_banner | ported | frontend/src/organisms/WatchedBanner.test.tsx > "renders headline, names, the more-phrase and the footnote verbatim" |
| ORG-02 | The banner states that it lists every watchlist hit (species rows, and the own row of a watched family or genus; corrected 2026-12-11) while the Dashboard banner counts only pathogens above their alert threshold. | MH create_species_alert_banner | ported | frontend/src/organisms/WatchedBanner.test.tsx > "renders headline, names, the more-phrase and the footnote verbatim" |
| ORG-03 | With two or more samples, each sample shows its own age-since-last-data pill (seconds, minutes, "1h+" or "--"); in `/v2` above 12 samples they are counted by age, with the pills behind a button. | MT update_organisms_freshness_row | ported with correction | frontend/src/organisms/FreshnessRow.test.tsx > "labels each sample's age from last_data_at and server_time with the shared rule"; frontend/src/organisms/FreshnessRow.test.tsx > "shows nothing for fewer than two samples"; frontend/src/organisms/FreshnessRow.test.tsx > "an unknown age reads -- and carries the unknown band" |
| ORG-04 | With no results folder or no data, the summary shows "No Organism Data" with its instruction. | MT update_main_results | ported | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim" |
| ORG-05 | The summary shows organisms found, DNA sequences analysed, sequences identified (%) and the most abundant organism with its share. | OC OrganismSummaryCard | ported | frontend/src/organisms/OrganismSummary.test.tsx > "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row"; frontend/src/organisms/OrganismsPage.test.tsx > "names the first selected row as the most abundant organism" |
| ORG-06 | The sequences-identified figure carries the explanation that values below 50% may indicate database limits or novel organisms. | OC OrganismSummaryCard | ported | frontend/src/organisms/OrganismSummary.test.tsx > "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row" |
| ORG-07 | A failed load is shown as an error message, not as an empty page. | MT update_main_results | ported | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim" |
| ORG-08 | The Organism Results heading carries a count of the rows listed. | ML create_main_layout | ported | frontend/src/organisms/OrganismsPage.test.tsx > "renders the sections in order for the all-samples fixture" |
| ORG-09 | The operator can export the listed rows as TXT, CSV or XLSX. | ML create_main_layout, MT toggle_export_modal | ported | frontend/src/organisms/ExportMenu.test.tsx > "each format links to the export route with the current sample and filters" |
| ORG-10 | The export dialog asks for a format and a file name and downloads what the table currently lists. | MT export_organism_data, MH build_organism_export | ported with correction | frontend/src/organisms/ExportMenu.test.tsx > "each format links to the export route with the current sample and filters"; frontend/src/organisms/ExportMenu.test.tsx > "names the sample in the route, and sends only what differs from the defaults"; frontend/src/organisms/ExportMenu.test.tsx > "is disabled, with the Not current sentence as its title, while the view is not current"; tests/e2e/test_v2_organisms.py::test_export_downloads_what_the_page_shows |
| ORG-11 | The Watched Organisms card shows a detected/total badge and the BLAST colour thresholds in an info tooltip. | ML create_main_layout | ported with correction | frontend/src/organisms/WatchedSection.test.tsx > "carries the API's BLAST legend in the information tooltip"; tests/test_validation_levels.py::test_label_legend_is_worded_by_badge_label_from_the_constants |
| ORG-12 | An empty watchlist and a sample with no watched organisms each show their own empty-state words. | MT update_main_results | ported with correction | frontend/src/organisms/WatchedSection.test.tsx > "says the watchlist is empty in Dash's words when it has no entries"; frontend/src/organisms/WatchedSection.test.tsx > "does not call a sample with entries but no detections an empty watchlist"; frontend/src/organisms/WatchedSection.test.tsx > "says the sample is not measured and lists nothing" |
| ORG-13 | A "Detected (N)" heading counts the watched organisms with reads and agrees with the cards below it. | MT update_main_results, MH get_all_watchlist_with_detection | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the count as detected/total from the API" |
| ORG-14 | Detected watched organisms show as cards, at most 20 at first. | MT update_main_results | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows 20 detected cards and a Show N more control that mounts the rest" |
| ORG-15 | Watched cards beyond the first 20 appear on "Show N more watched organisms" and can be hidden again. | MT wrap_cards_with_overflow, toggle_show_more_watched | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows 20 detected cards and a Show N more control that mounts the rest" |
| ORG-16 | The depth caveat (too few reads to rule these organisms out) is shown above the closed Not Detected list when total reads are below the floor. | MH not_detected_caveat | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the depth caveat above the closed not-detected list" |
| ORG-17 | A closed "Not Detected (N)" list can be opened. | MT toggle_not_detected_collapse | ported | frontend/src/organisms/WatchedSection.test.tsx > "mounts not-detected cards only when opened and removes them when closed" |
| ORG-18 | Opening the Not Detected list shows one grey card per watched organism with no reads. | MT _not_detected_card_cols | ported | frontend/src/organisms/WatchedSection.test.tsx > "mounts not-detected cards only when opened and removes them when closed"; frontend/src/organisms/OrganismCard.test.tsx > "a detected watched card carries the watched (red) edge and an undetected one does not" |
| ORG-19 | The Top Organisms Found heading carries a count and points to the Taxonomy tab for charts. | ML create_main_layout | ported | frontend/src/organisms/TopOrganisms.test.tsx > "the count is the number of selected rows"; frontend/src/organisms/TopOrganisms.test.tsx > "cards are the selected rows that are not watched" |
| ORG-20 | Before results the cards area says results are awaited; with filters that match nothing it says "No Matches" and what to adjust. | MT update_main_results | ported with correction | frontend/src/organisms/TopOrganisms.test.tsx > "shows the No Matches sentence when the filters select nothing"; frontend/src/organisms/OrganismsPage.test.tsx > "shows a view without rows in its own words and offers no cards, filters or table" |
| ORG-21 | Non-watched organisms show as cards, at most 20 at first, with a "Show N more organisms" control for the rest. | MT toggle_show_more_organisms | ported | frontend/src/organisms/TopOrganisms.test.tsx > "Show N more mounts the cards past the cap" |
| ORG-22 | Show Top, Minimum Abundance and Taxonomic Rank (species, subspecies, genus, family) can be set, with species and genus on by default. | ML _main_advanced_filters | ported with correction | frontend/src/organisms/OrganismFilters.test.tsx > "offers the ranks the API offers, with its labels"; frontend/src/organisms/OrganismFilters.test.tsx > "Reset returns to the API's defaults and clears the parameters" |
| ORG-23 | Filter changes take effect only on Apply Filters. | MT gate_main_results | ported with correction | frontend/src/organisms/OrganismFilters.test.tsx > "a change writes the URL and redraws without a request"; frontend/src/organisms/OrganismsPage.test.tsx > "applies the filters of the URL to the loaded rows without another request"; tests/e2e/test_v2_organisms.py::test_filter_change_is_local_and_fast |
| ORG-24 | A detailed table lists name, classification level, DNA sequences and abundance, sortable and paged, with the same rows as the cards and the export. | ML _main_detailed_table | ported | frontend/src/organisms/OrganismTable.test.tsx > "lists the selected rows with name, rank word, reads and abundance text"; frontend/src/organisms/OrganismTable.test.tsx > "sorts by reads and by abundance as numbers"; frontend/src/organisms/OrganismsPage.test.tsx > "lists every selected row in the table, watched ones included, 25 to a page" |
| ORG-25 | A help card lists how to read the watched section, the abundance bar, the sequence count, read support and BLAST validation, and links to the operator guide. The BLAST line ends with the legend the API sends worded by badge label, in place of Dash's colour legend ("Green = 80%+ verified, amber = ..."), because this page tells the levels apart by word and icon. | ML help card | ported with correction | frontend/src/organisms/HelpCard.test.tsx > "the help texts are the cited Dash words"; tests/test_frontend_words_match_dash.py::test_every_entry_cites_a_dash_file_and_its_text_is_there |
| ORG-26 | The operator guide dialog explains the workflow and gives tips, in Dash's words; the workflow names tabs and controls of the current interface (Configuration, Watchlist & Preparation, Start Analysis), reached from the top bar's link. Step 6 ("Download reports using Export menu") is about this page: its Export menu (ExportMenu, the "Export" button with "Export Report (TXT)", CSV and XLSX) is ported (ORG-09, ORG-10, ORG-70), so the step is kept verbatim. Its colour key and its keyboard shortcut are not shown (ORG-78, ORG-79). | ML _main_operator_guide_modal | ported with correction | frontend/src/organisms/HelpCard.test.tsx > "the help texts are the cited Dash words" |
| ORG-27 | The on-demand validation dialog lets the operator choose a method, start a validation run and see its progress and result. Corrections, in both interfaces: Cancel ends the pipeline it started, where Dash's ended its worker only; closing the dialog leaves the validation running and says so; the outcome gives the figures of the pipeline's published files, never of a record of the dialog's own; one validation runs at a time on the installation. | app/tabs/on_demand_dialog.py; core/workflow/on_demand_validator.py | ported with correction | frontend/src/organisms/ValidateDialog.test.tsx > "the dialog sends the method and the sample in view"; frontend/src/organisms/ValidateDialog.test.tsx > "Close leaves the validation running and says so; Cancel validation asks for a cancel"; frontend/src/organisms/ValidateDialog.test.tsx > "the outcome links to the result on the Validation page"; tests/e2e/test_v2_on_demand.py::test_a_validation_runs_and_its_result_is_on_the_card; tests/e2e/test_v2_on_demand.py::test_cancel_leaves_no_nextflow_process; tests/test_on_demand_run.py::test_an_earlier_record_supplies_no_figure |
| ORG-28 | A card shows a star (filled when detected), the name, and a DETECTED or NOT DETECTED badge for watched organisms. | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows a filled star for a detected watched row and an empty one for an undetected row" |
| ORG-29 | A watched card shows a threat-level badge with its meaning on hover, and the entry annotation when there is one. | OC OrganismCard, app/utils/threat_display.py | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows the annotation when the row has one" |
| ORG-30 | A card shows an abundance bar and the text "N% of all DNA sequences", or "Not detected" when there are no reads. | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "an undetected watched row says Not detected and shows no bar value" |
| ORG-31 | A card states the number of DNA sequences identified, or "Not detected in this sample". | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "an undetected watched row says Not detected and shows no bar value" |
| ORG-32 | A read-support badge (high, moderate, low, not detected) carries the note that it counts reads only and does not confirm identification. | OC OrganismCard, core/utils/read_support.py | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows read support by its word and icon in a neutral or caution tone" |
| ORG-33 | A card states the taxonomic level at which the organism was identified. | OC _rank_to_plain_language | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "a subspecies row reads Subspecies" |
| ORG-34 | A card shows the BLAST validation badge (verified, partial, low match, not verified) with percent and read counts when BLAST validation is on. | OC BlastValidationBadge | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "validation badges show method, label and detail for each level"; frontend/src/components/ValidationBadge.test.tsx > "prints the detail beside the badge as visible text when asked" |
| ORG-35 | When minimap2 results exist the card shows a badge per method with rate, counts and mapping quality. | OC _render_validation_badges | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "validation badges show method, label and detail for each level" |
| ORG-36 | A card has a Details action that opens the pathogen report: a watched card by its entry key (none when the watchlist manager holds no such entry), any other card by its report taxid. | OC OrganismCard | ported | frontend/src/report/PathogenReportDialog.test.tsx > "opens from an alert card and from an organism card with the same report"; frontend/src/report/PathogenReportDialog.test.tsx > "traps focus, closes on Escape and returns focus to the control that opened it" |
| ORG-37 | A card has a star that adds the organism to the watchlist or switches its entry on or off. Corrections, in both interfaces: the request carries the state asked for and the server decides from the live watchlist; a switched-off entry of the organism is switched on, not added a second time; switching on never lowers the alarm of the row; switching off stops its alerts, also one that is shown now: an organism behind ACTION REQUIRED is switched off only after a question (Keep watching, Switch off), worded by the same Python function in both, and the notice then says that the alert is no longer raised; where the results cannot be read for such an alert the star asks as well; a row above species rank that no entry counts has no star, and its refusal names Add Custom Species on the Watchlist page (corrected 2026-12-11, when such an entry began to raise alerts); an added species related to a watched entry takes that entry's threat level. | app/tabs/main_tab.py toggle_watch_species; viewmodels/organism_watch.py | ported with correction | frontend/src/organisms/WatchStar.test.tsx > "the star sends the state it asks for"; frontend/src/organisms/WatchStar.test.tsx > "a watched card's star switches its entry"; frontend/src/organisms/WatchStar.test.tsx > "asks first, with the focus on Keep watching"; tests/test_api_organisms_watch.py::test_the_star_asks_before_it_ends_a_present_alert; tests/test_api_organisms_watch.py::test_the_star_asks_when_no_alert_can_be_ruled_out; tests/e2e/test_v2_watch_star.py::test_the_star_of_dash_asks_the_same; frontend/src/organisms/WatchStar.test.tsx > "a row above species rank has no star"; tests/test_api_organisms_watch.py::test_the_star_adds_a_custom_species_once; tests/test_api_organisms_watch.py::test_a_press_never_lowers_an_alarm; tests/test_api_organisms_watch.py::test_dash_and_the_route_add_the_same_entry; tests/e2e/test_v2_watch_star.py::test_the_star_off_and_on_restores_the_entry_and_the_verdict |
| ORG-38 | A species with enough reads has a Validate button that opens the on-demand dialog. Correction, in both interfaces: a watched organism has it too, at the rank its entry matched; both need validation switched on in the configuration and at least the configured minimum of reads. | viewmodels/organisms.py can_validate; app/tabs/on_demand_dialog.py | ported with correction | frontend/src/organisms/ValidateDialog.test.tsx > "Validate is drawn where the row says it can be"; frontend/src/organisms/ValidateDialog.test.tsx > "an unavailable validation keeps the button and states the reason in the dialog"; tests/test_on_demand_results_shown.py::test_where_validate_is_offered |
| ORG-39 | Watched cards have an amber border and background; undetected cards are grey and dimmed. | OC OrganismCard | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched card carries the watched (red) edge and an undetected one does not" |
| ORG-40 | Sequences analysed is root plus unclassified reads, not the sum of the per-rank read column. | callback_helpers get_classification_stats | ported | tests/test_viewmodels_organisms.py::test_reads_are_cumulative_and_total_is_root_plus_unclassified; frontend/src/organisms/OrganismSummary.test.tsx > "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row" |
| ORG-41 | In the all-samples view the total comes from the same figure the Dashboard shows. | MT update_main_results | ported | tests/test_api_organisms.py::test_the_all_samples_total_is_the_dashboards_figure; tests/test_api_organisms.py::test_the_all_samples_total_follows_the_hubs_verdict; tests/test_viewmodels_organisms.py::test_aggregate_total_comes_from_the_caller |
| ORG-42 | A subspecies (S1 to S3) counts as species when matching watched organisms, and the S1 rank filter is off by default. | core/taxonomy/ranks.py, MH filter_detected_species | ported | tests/test_viewmodels_organisms.py::test_a_watched_subspecies_is_matched_as_a_species; tests/test_api_organisms.py::test_filters_block_states_the_python_defaults_and_limits; frontend/src/organisms/OrganismFilters.test.tsx > "Reset returns to the API's defaults and clears the parameters" |
| ORG-43 | A species is not summed with its subspecies; the export notes that a rank's reads include those of ranks below it. | MH build_organism_export | ported | tests/test_api_organisms_export.py::test_a_species_is_not_summed_with_its_subspecies; tests/test_viewmodels_organisms.py::test_reads_are_cumulative_and_total_is_root_plus_unclassified |
| ORG-44 | Per-taxon reads are cumulative reads (the taxon and its descendants), on cards, table and export. | MT update_main_results, MH get_all_watchlist_with_detection | ported | tests/test_viewmodels_organisms.py::test_reads_are_cumulative_and_total_is_root_plus_unclassified; tests/test_viewmodels_organisms.py::test_watched_reads_are_cumulative_reads; tests/test_api_organisms_export.py::test_export_equals_what_dash_downloads |
| ORG-45 | "Organisms Found" counts species with cumulative reads plus genera identified without a species beneath. | core/taxonomy/ranks.py count_organisms_found | ported | tests/test_viewmodels_organisms.py::test_organisms_found_uses_the_one_rule; tests/test_api_organisms.py::test_the_all_samples_total_is_the_dashboards_figure |
| ORG-46 | The depth caveat floor is min_reads_for_validation, the same floor the verdict uses, and unknown depth gives no caveat. | MH not_detected_caveat | ported | tests/test_viewmodels_organisms.py::test_caveat_below_the_floor; frontend/src/organisms/WatchedSection.test.tsx > "shows the depth caveat above the closed not-detected list" |
| ORG-47 | A Not Detected list is never presented as a negative result at shallow depth. | MH not_detected_caveat | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the depth caveat above the closed not-detected list" |
| ORG-48 | An organism grafted into the database under a different name than the watchlist still shows its BLAST result on its card. | core/taxonomy/validation_taxids.py; core/utils/validation_loaders.py | ported with correction | tests/test_viewmodels_organisms.py::test_watched_row_and_badge_resolve_by_db_taxid; tests/test_organisms_dual_rendering.py::test_a_grafted_watched_organism_shows_its_blast_result; tests/test_on_demand_results_shown.py::test_the_taxids_a_result_is_looked_up_by |
| ORG-49 | An organism renamed in the taxonomy is still found as its watched entry, so it is not reported as not detected. | MH get_all_watchlist_with_detection | ported | tests/test_viewmodels_organisms.py::test_a_renamed_or_reclassified_organism_is_found_as_its_entry; tests/test_watched_organisms_count_matches_cards.py::TestBadgeAndCardsAgreeOnNameOnlyMatch::test_name_match_only |
| ORG-50 | There is one card per watchlist entry, keyed by NCBI taxid and database taxid. | MH get_all_watchlist_with_detection | ported | tests/test_viewmodels_organisms.py::test_watched_rows_one_per_entry_detected_first; tests/test_watchlist_cards_variant_entries.py::test_each_variant_entry_gets_its_own_card; tests/test_organisms_dual_rendering.py::test_dash_and_api_show_the_same_cards |
| ORG-51 | The detected count in the badge equals the Detected section. | MH get_all_watchlist_with_detection | ported with correction | tests/test_viewmodels_organisms.py::test_badge_count_equals_detected_rows; tests/test_organisms_dual_rendering.py::test_the_watched_badge_counts_the_detected_cards; frontend/src/organisms/WatchedSection.test.tsx > "takes the Detected and Not Detected counts and the badge from the API's fields" |
| ORG-52 | One read-support rule: 100 or more is high, 20 to 99 moderate, fewer low. | core/utils/read_support.py | ported | tests/test_viewmodels_organisms.py::test_read_support_follows_the_one_rule_at_its_boundaries; frontend/src/organisms/OrganismCard.test.tsx > "shows read support by its word and icon in a neutral or caution tone" |
| ORG-53 | Watched organisms are matched from the watchlist snapshot, since a Dash worker process has an empty watchlist singleton. | MT update_main_results, core/watchlist/snapshot.py | not ported: dissolves with Dash (spec, Invariants) | The React page reads the server's watchlist; there is no worker process. |
| ORG-54 | Per-tick work sits behind a synchronous gate and not behind a background callback input. | MT gate_main_results | not ported: dissolves with Dash (spec, Invariants) | The page refetches on an event; there are no per-tick callbacks. |
| ORG-55 | The redundancy memo of the background callback lives in a Store. | MT main-results-rendered-fp | not ported: dissolves with Dash (spec, Invariants) | The query cache replaces the memo. |
| ORG-56 | Cards past the first 20 and the Not Detected cards are not in the page until the operator opens them. | MT wrap_cards_with_overflow, _not_detected_card_cols | ported | frontend/src/organisms/WatchedSection.test.tsx > "mounts not-detected cards only when opened and removes them when closed"; frontend/src/organisms/WatchedSection.test.tsx > "shows 20 detected cards and a Show N more control that mounts the rest"; frontend/src/organisms/TopOrganisms.test.tsx > "Show N more mounts the cards past the cap"; tests/e2e/test_v2_organisms.py::test_dom_budget_with_lists_closed |
| ORG-57 | Lazily added pattern-matching buttons do not fire their callbacks spuriously. | MT toggle_watch_species | not ported: there are no such callbacks in React | A React control sends its request only when it is pressed, so adding a card fires nothing. Dash's added cards are pinned by tests/test_on_demand_dash.py::test_added_cards_open_nothing. |
| ORG-58 | A threat level has one definition, with its meaning on hover. | core/config/threat_levels.py | ported | tests/test_viewmodels_organisms.py::test_watched_rows_one_per_entry_detected_first; tests/test_organisms_dual_rendering.py::test_dash_and_api_show_the_same_cards; tests/test_threat_levels.py::TestCoreDefinition::test_every_level_carries_a_meaning_and_action; frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word" |
| ORG-59 | A typed minimum abundance of 0 means 0, and values below 0.1 can be entered. | MH resolve_min_abundance | ported | frontend/src/organisms/OrganismFilters.test.tsx > "keeps a typed 0 as 0 and accepts a value below 0.1" |
| ORG-60 | The watchlist is loaded when the page opens, so a detection on the Dashboard is also watched here. | MT sync_watchlist | ported | tests/test_viewmodels_organisms.py::test_the_page_loads_the_watchlist_its_configuration_names |
| ORG-61 | The report-view button of an organism has its own id type apart from the pathogen button. | OC OrganismCard | not ported: dissolves with Dash (spec, Invariants) | It is a Dash component id rule. |
| ORG-62 | The banner footnote distinguishes any reads of a watchlist hit from the Dashboard alert threshold. | MH create_species_alert_banner | not ported: duplicate of ORG-02 | Same sentence and same Dash source as ORG-02, which carries the evidence. |
| ORG-63 | On-demand validation is unavailable while a run is active and reads the result folder the writer uses. Corrections: the server refuses it, not only the dialog, also for an analysis of another instance in the same results folder; and Start Analysis is refused while a validation runs. | viewmodels/on_demand.py; viewmodels/run_control.py | ported with correction | tests/test_viewmodels_on_demand.py::test_each_refusal_has_its_own_sentence_and_names_no_path; tests/test_api_on_demand.py::test_a_run_started_after_the_route_check_stops_the_validation; tests/test_validation_lock.py::test_a_start_and_a_validation_at_once_never_both_launch; tests/e2e/test_v2_on_demand.py::test_start_and_validation_refuse_each_other |
| ORG-64 | The on-demand results cache is cleared with the other caches at a run boundary. | core/utils/loader_utils.py | not ported: the cache was removed in both interfaces | Since plan 4g the results come from the pipeline's files through the shared parser, whose cache both reset paths clear; the separate cache of on-demand results no longer exists. |
| ORG-65 | The organisms listed are those of the selected ranks at or above the minimum abundance (Kraken2 percentage of all reads), without root and unclassified, ordered by cumulative reads, the first N. | MT update_main_results | ported | frontend/src/organisms/OrganismsPage.test.tsx > "applies the filters of the URL to the loaded rows without another request"; frontend/src/organisms/filter.test.ts > "reproduces every case of rules.organism_filter.json" |
| ORG-66 | Watched organisms are taken out of the Top Organisms cards after the top-N cut, so fewer than N cards can show, while the table and the count still include them. | MT update_main_results | ported | frontend/src/organisms/TopOrganisms.test.tsx > "cards are the selected rows that are not watched"; frontend/src/organisms/TopOrganisms.test.tsx > "the count is the number of selected rows"; frontend/src/organisms/OrganismsPage.test.tsx > "lists every selected row in the table, watched ones included, 25 to a page" |
| ORG-67 | A watched card's rank line reads "Species" whatever rank the match had (carried over as it is today). | MT update_main_results, OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word" |
| ORG-68 | The validation badge is absent, not "Not Verified", when BLAST validation is off. | MT update_main_results | ported | tests/test_viewmodels_organisms.py::test_no_validation_badge_when_blast_is_off; tests/test_viewmodels_organisms.py::test_watched_row_and_badge_resolve_by_db_taxid |
| ORG-69 | Reads show thousands separators; abundance has one decimal on cards and summary and two in the table; validation rates have no decimals. | OC, MT update_main_results | ported with correction | frontend/src/organisms/OrganismTable.test.tsx > "lists the selected rows with name, rank word, reads and abundance text"; frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word" |
| ORG-70 | Export offers CSV, XLSX (falling back to CSV when unavailable) and a text report with a header, a total-sequences line and a note that a rank's reads include those of the ranks below. | MH build_organism_export | ported | frontend/src/organisms/ExportMenu.test.tsx > "each format links to the export route with the current sample and filters"; tests/test_api_organisms_export.py::test_export_equals_what_dash_downloads |
| ORG-71 | Samples that are negative controls are not marked on this page today; the React page adds a note that says so. | MT update_main_results | added in React | frontend/src/organisms/OrganismSummary.test.tsx > "shows every note" |
| ORG-72 | Each pill reads seconds, minutes, "1h+" or "--", in one of three colour bands (under 60 s, under 300 s, older) or neutral when unknown. | app/components/freshness_pill.py | ported with correction | frontend/src/organisms/FreshnessRow.test.tsx > "an old age is told by its band and a word, not by colour alone"; frontend/src/organisms/FreshnessRow.test.tsx > "ages advance with the clock without a request"; frontend/src/organisms/FreshnessRow.test.tsx > "an unknown age reads -- and carries the unknown band" |
| ORG-73 | The table has the columns name, classification level, DNA sequences and abundance, sorts on each, and shows 25 rows per page. | ML _main_detailed_table | ported | frontend/src/organisms/OrganismTable.test.tsx > "sorts by reads and by abundance as numbers"; frontend/src/organisms/OrganismTable.test.tsx > "pages by 25" |
| ORG-74 | The page shows the selected sample, or all samples together when "All Samples" is selected. | MT update_main_results | ported | frontend/src/organisms/OrganismsPage.test.tsx > "an unknown sample shows the server's sentence and a link to All Samples"; frontend/src/organisms/OrganismsPage.test.tsx > "marks the view not current when a refetch fails and keeps the sample's own rows" |
| ORG-75 | A watchlist that fails to load is announced, and the page does not then read as "no watched organisms". | MT sync_watchlist | ported | tests/test_viewmodels_organisms.py::test_a_watchlist_that_fails_to_load_is_stated_not_shown_as_empty; frontend/src/organisms/WatchedSection.test.tsx > "shows no empty-watchlist sentence when the watchlist failed to load"; frontend/src/organisms/OrganismsPage.test.tsx > "states a watchlist that failed to load and shows no empty-watchlist sentence" |
| ORG-76 | A sample with no output is told apart from a sample with no organisms; the Dash tab did not before this plan, and states it since 8ec639a. A sample whose report loads is shown whatever the manifest says (fix wave after the final review). | MT update_main_results | ported with correction | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim"; tests/test_api_organisms.py::test_states_are_data_not_errors; tests/test_organisms_dual_rendering.py::test_a_sample_without_output_reads_as_the_api_states; tests/test_api_organisms.py::test_a_manifest_failed_sample_with_a_report_is_shown; tests/test_organisms_dual_rendering.py::test_a_manifest_failed_sample_with_a_report_shows_its_rows; tests/test_organisms_dual_rendering.py::test_a_sample_only_under_batch_reports_is_never_no_output |
| ORG-77 | A disabled watchlist entry is not shown as watched. | core/watchlist/snapshot.py, MH _entries_from_snapshot | ported | tests/test_viewmodels_organisms.py::test_a_disabled_entry_is_not_watched |
| ORG-78 | The operator guide's Status Indicators key says that green means the system is running normally, yellow that attention is needed, red critical, gray paused or no data and blue information or processing. | ML _main_operator_guide_modal | not ported: the colours of this interface follow other rules | Here green marks only an earned ALL CLEAR and red only ACTION REQUIRED and watched organisms, a running pipeline is blue and a stop or failure amber, and every state is named in words, so the key would describe colours wrongly. |
| ORG-79 | The operator guide's Keyboard Shortcuts section says that Esc dismisses notifications. | ML _main_operator_guide_modal | not ported: this interface shows no dismissible notifications | Escape closes the open dialog here (the report, the help and the guide), which the dialogs themselves provide; there is no notification for it to dismiss. |

## Differences from the Dash tab

The rows above compare the React page with the Dash tab as it was when this plan began
(`23c2f87`). This section lists every behaviour that differs, in three groups: corrections
that both interfaces now share (Dash received them in Tasks 2, 3 and 10, when it began to
render from the same view model), behaviours in which the React page differs from the Dash
tab of today, and behaviours carried over as they are. The last list names what the page
leaves out and the plan that takes it.

### Corrections both interfaces share

Each is pinned in `tests/test_organisms_dual_rendering.py` unless another test is named.

- Rank wording (ORG-33): a rank code `S1`, `S2` or `S3` is worded "Subspecies" on a card
  ("Identified at Subspecies level"). Before Task 2 (`82cce42`) the Dash card read
  "Identified at S1 level". Dash's detailed table still shows the raw code (see the next
  list).
- One definition of the validation thresholds (80 and 50 percent,
  `core/utils/validation_levels.py`): the tooltip, the help line, the results card and the
  badges take their numbers from it (Task 2). No Dash wording changed.
- Tied rows (ORG-65): rows with equal reads are listed in report order, so the rows shown
  at the top-N cut are defined. Dash's sort was not stable (Task 10,
  `test_tied_rows_at_the_cut_are_in_report_order`).
- The watched badge's numerator (ORG-51) is the number of detected watched cards.
  For a watched genus with reads Dash read "0/1" beside "Detected (1)" (Task 10).
- Grafted organisms (ORG-48): the BLAST badge of a watched organism grafted into the
  database under another taxid resolves. Dash's validation lookup never carried the
  database taxid, so the badge was missing (Task 10). A grafted entry without a result
  file now reads "Not Verified" where Dash showed no badge.
- Grafted watched organisms in a background worker: `filter_detected_species` compared the
  snapshot's identity keys with NCBI taxids, so a grafted entry (B. anthracis at database
  node 4005020) was missing from the banner and from the watched badge's numerator when the Dash
  callback ran in a worker (Task 3, `76c62d2`,
  `tests/test_viewmodels_organisms.py::test_species_hits_find_a_grafted_entry_through_the_snapshot`).
- A forked entry (one of several entries sharing NCBI taxid 562) whose report row carries
  another name reaches the banner (Task 3,
  `tests/test_viewmodels_organisms.py::test_a_forked_entry_under_another_report_name_reaches_the_banner`).
- The results folder is the one the verdict reads (`resolve_outdir_for_fingerprint`, then
  a check that it exists). Dash took the first existing folder among three configuration
  keys; the two differ only when an earlier key names a missing folder and a later one an
  existing folder (Task 10, `test_the_results_folder_is_the_one_the_verdict_reads`).
- States without rows have their own words (ORG-04, ORG-07, ORG-76): `no_results` keeps
  "No Organism Data" with "Select a sample or start an analysis to view organism results";
  `no_output` reads "This sample has produced no output." (new in Dash in `8ec639a`);
  `not_measured` reads "No report could be read for this sample yet." where Dash read the
  `no_results` instruction; `error` reads "Organism data could not be read" with the
  exception's text where Dash read "Error loading organism data: ...". In these states the
  watched badge counts the entries ("0/3" where Dash read "0"); the section is hidden there.
  `no_output` is decided only when the load gave no rows, the sample list says the sample has
  no output and no report of the sample is on disk; a sample whose report loads is `ok`
  (fix wave after the final review, below). Dash's cards area says "Organism cards will
  appear here once analysis is complete" only for `no_results` and `not_measured`; beside
  `no_output` and `error` it repeats the state's words
  (`test_the_awaiting_sentence_only_where_a_result_can_come`).
- Filter inputs follow one normalisation rule (`normalise_organism_filters`, ruling of
  Task 3, grammar of Task 7): unknown rank codes are dropped and an empty selection gives the
  default ranks; a number is read only when, after stripping space, tab, line feed, carriage
  return, form feed and vertical tab, it is an optional sign, ASCII digits with an optional
  decimal point (or a point followed by digits) and an optional exponent, and is finite; an
  unreadable value gives the default and a readable one is brought to the nearest limit
  (Show Top 5 to 100, Minimum Abundance 0 to 100). The browser reproduces the rule from
  `tests/fixtures/api/rules.organism_filter.json`. Every value Dash's controls can send
  gives the rows it gave before, apart from the order of tied rows
  (`test_the_dash_controls_give_todays_rows`, 256 combinations). A Show Top of 10.5 passed to the callback directly gives the default where
  the callback raised; the browser does not send such a value (see the phase note's
  correction).
- The banner's names are stripped of the report's indentation (Task 10). HTML collapsed the
  whitespace already, so the screen does not change.
- A negative age (a file dated in the future) has the unknown band, matching its "--" label
  (`077d146`, `tests/fixtures/api/rules.age_label.json`). Dash's pill receives ages clamped
  at 0, so its colour does not change today.

### Where the React page differs from the Dash tab of today

- Validation and read-support levels (ORG-32, ORG-34, ORG-35) are told by their word and
  an icon in info, caution or neutral tones; Dash colours the same levels green, amber and
  red. Green is reserved for an earned ALL CLEAR and red for ACTION REQUIRED and watched
  organisms. The validation detail (for example "90% verified (90 of 100 reads)") is visible text on the
  card.
- The BLAST legend (ORG-11) is worded by badge label ("BLAST Verified = 80%+ of reads
  verified, Partial Match = 50-80%, Low Match = below 50%", built in Python from the same
  thresholds); Dash's tooltip names the colours green, amber and red, which this page's
  badges do not use.
- A detected watched card (ORG-39) has a red edge where Dash has an amber border; an
  undetected card stays grey and dimmed.
- The freshness bands (ORG-72): a fresh sample is plain, an ageing or old one amber with an
  icon, an unknown age plain and muted; Dash colours them green, amber and red. Each entry
  carries "sample: label since last data" as text.
- Filters apply at once (ORG-22, ORG-23): a change is written to the URL and the loaded
  rows are selected again in the browser, without a request. Dash applies them on "Apply
  Filters". The controls are not in a collapsed accordion, a "Reset" control returns the
  defaults, and a value typed outside the limits is shown normalised when the field loses
  focus.
- The detailed table (ORG-24, ORG-69) shows the rank word and the abundance text the API
  sends (one decimal). Dash's table shows the rank code and two decimals.
- Export (ORG-10) has no dialog and no file-name field: each format is a link that
  downloads at once, named by the server `organism_results.csv`, `.xlsx` or
  `organism_results_report.txt`, the names Dash gives when its file-name field is left empty.
  The items are disabled while the page is not current, with the "Not current, received
  HH:MM:SS" sentence as their title.
- Notes (ORG-71, ORG-75): the page states unreadable reports ("N reports could not be read
  ..."), a declared negative control ("This sample is declared a negative control.") and a
  watchlist that failed to load ("The watchlist could not be loaded: ..."); with the last,
  the empty-watchlist words are not shown. Dash renders no notes.
- The empty-watchlist guidance (ORG-12) reads "Add species on the Watchlist page,
  or with the star of an organism." Dash's sentence names a "Watchlist & Preparation"
  tab that this interface does not have.
- Cards in the Top Organisms section are headings one level below the section's heading
  (h3 under h2); Dash uses h4 (Task 11).
- In a state without rows (ORG-20) the page shows the view's title and message once and
  no cards, filters or table; Dash shows the same words in the summary and "Awaiting
  Results" in the cards area.

### Carried over as they are

- A watched card's rank line reads "Species" whatever rank the match had (ORG-67).
- The top-N cut is made before the watched rows are taken out of the Top Organisms cards,
  so fewer than N cards can show while the table and the counts still include them (ORG-66).
- The three counts: the Organism Results and Top Organisms Found headings both count the
  selected rows, watched ones included, and the Watched Organisms badge reads
  detected/total (ORG-08, ORG-13, ORG-19).
- "No Matches" whenever no card is left to draw (nothing selected, or only watched rows),
  as Dash does (ORG-20).
- The explanations of read support, threat level and sequences identified are in title
  attributes only (as in Dash; recorded Phase 2 limit M12).

### Left out, with the plan that takes them

- The Watch button, the Validate button and the on-demand validation dialog (ORG-27,
  ORG-37, ORG-38, ORG-63) were left to Phase 4, because they change state on the server, and
  are ported by plan 4g (2026-12-10). ORG-57 and ORG-64 have nothing to port.
- The Details action (pathogen report dialog), the help card and the operator guide
  (ORG-25, ORG-26, ORG-36) were left to plan 3b and are ported there (Task 10); the
  guide's colour key and keyboard shortcut are not ported (ORG-78, ORG-79).

## Fix wave after the whole-branch review (2026-11-28)

- **A sample with a report read "This sample has produced no output."** The whole-branch
  review found it before merge (Critical 1). From `8ec639a` the Dash tab, and the API from its
  start, decided `no_output` from `has_output` before loading the report, and `has_output`
  follows `_dataless_samples`, which trusts the manifest's `failed_samples`. After a Continue
  the manifest describes the previous run, so a barcode that failed then and has a report now
  read as without output, with its watched cards hidden, on both interfaces, while the
  Dashboard banner could name it under ACTION REQUIRED. The same followed for a barcode whose
  first report is under `batch_reports/` before the sample Stores list it. The view now always
  loads; the frame decides (ORG-76). The selector's "no output" mark and `/samples`
  `has_output` still follow the manifest; that is left as a deferred finding.
- The all-samples total of the API is the held verdict's (ORG-41); Dash already took the
  status cache's.
- An error with an empty message is named by its exception type.

