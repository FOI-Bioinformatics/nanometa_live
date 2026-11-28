---
page: Organisms
dash_tab: main-tab
state: in progress
---

# Organisms page parity checklist

Source: `docs/parity/inventory-2026-11-28-organisms.md` (sections 1 and 6). Dash paths are
relative to `nanometa_live/`; MT = `app/tabs/main_tab.py`, MH = `app/tabs/main_tab_helpers.py`,
ML = `app/layouts/main_layout.py`, OC = `app/components/organism_components.py`.

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| ORG-01 | A warning banner counts watched species with reads and names the first five, with "(+N more)" beyond that. | MH create_species_alert_banner | ported | frontend/src/organisms/WatchedBanner.test.tsx > "renders headline, names, the more-phrase and the footnote verbatim" |
| ORG-02 | The banner states that it lists every watchlist hit at species rank while the Dashboard banner counts only pathogens above their alert threshold. | MH create_species_alert_banner | ported | frontend/src/organisms/WatchedBanner.test.tsx > "renders headline, names, the more-phrase and the footnote verbatim" |
| ORG-03 | With two or more samples, each sample shows its own age-since-last-data pill (seconds, minutes, "1h+" or "--"). | MT update_organisms_freshness_row | open |  |
| ORG-04 | With no results folder or no data, the summary shows "No Organism Data" with its instruction. | MT update_main_results | ported | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim" |
| ORG-05 | The summary shows organisms found, DNA sequences analysed, sequences identified (%) and the most abundant organism with its share. | OC OrganismSummaryCard | ported | frontend/src/organisms/OrganismSummary.test.tsx > "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row" |
| ORG-06 | The sequences-identified figure carries the explanation that values below 50% may indicate database limits or novel organisms. | OC OrganismSummaryCard | ported | frontend/src/organisms/OrganismSummary.test.tsx > "shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row" |
| ORG-07 | A failed load is shown as an error message, not as an empty page. | MT update_main_results | ported | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim" |
| ORG-08 | The Organism Results heading carries a count of the rows listed. | ML create_main_layout | open |  |
| ORG-09 | The operator can export the listed rows as TXT, CSV or XLSX. | ML create_main_layout, MT toggle_export_modal | open |  |
| ORG-10 | The export dialog asks for a format and a file name and downloads what the table currently lists. | MT export_organism_data, MH build_organism_export | open |  |
| ORG-11 | The Watched Organisms card shows a detected/total badge and the BLAST colour thresholds in an info tooltip. | ML create_main_layout | open |  |
| ORG-12 | An empty watchlist and a sample with no watched organisms each show their own empty-state words. | MT update_main_results | open |  |
| ORG-13 | A "Detected (N)" heading counts the watched organisms with reads and agrees with the cards below it. | MT update_main_results, MH get_all_watchlist_with_detection | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the count as detected/total from the API" |
| ORG-14 | Detected watched organisms show as cards, at most 20 at first. | MT update_main_results | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows 20 detected cards and a Show N more control that mounts the rest" |
| ORG-15 | Watched cards beyond the first 20 appear on "Show N more watched organisms" and can be hidden again. | MT wrap_cards_with_overflow, toggle_show_more_watched | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows 20 detected cards and a Show N more control that mounts the rest" |
| ORG-16 | The depth caveat (too few reads to rule these organisms out) is shown above the closed Not Detected list when total reads are below the floor. | MH not_detected_caveat | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the depth caveat above the closed not-detected list" |
| ORG-17 | A closed "Not Detected (N)" list can be opened. | MT toggle_not_detected_collapse | ported | frontend/src/organisms/WatchedSection.test.tsx > "mounts not-detected cards only when opened and removes them when closed" |
| ORG-18 | Opening the Not Detected list shows one grey card per watched organism with no reads. | MT _not_detected_card_cols | ported | frontend/src/organisms/WatchedSection.test.tsx > "mounts not-detected cards only when opened and removes them when closed"; frontend/src/organisms/OrganismCard.test.tsx > "a detected watched card carries the watched (red) edge and an undetected one does not" |
| ORG-19 | The Top Organisms Found heading carries a count and points to the Taxonomy tab for charts. | ML create_main_layout | open |  |
| ORG-20 | Before results the cards area says results are awaited; with filters that match nothing it says "No Matches" and what to adjust. | MT update_main_results | open |  |
| ORG-21 | Non-watched organisms show as cards, at most 20 at first, with a "Show N more organisms" control for the rest. | MT toggle_show_more_organisms | open |  |
| ORG-22 | Show Top, Minimum Abundance and Taxonomic Rank (species, subspecies, genus, family) can be set, with species and genus on by default. | ML _main_advanced_filters | open |  |
| ORG-23 | Filter changes take effect only on Apply Filters. | MT gate_main_results | open |  |
| ORG-24 | A detailed table lists name, classification level, DNA sequences and abundance, sortable and paged, with the same rows as the cards and the export. | ML _main_detailed_table | open |  |
| ORG-25 | A help card lists how to read support, BLAST validation colours and links to the operator guide. | ML help card | left out: plan 3b | The help card and the operator guide are built in plan 3b. |
| ORG-26 | The operator guide dialog explains status colours, workflow and tips. | ML _main_operator_guide_modal | left out: plan 3b | The operator guide dialog is built in plan 3b. |
| ORG-27 | The on-demand validation dialog lets the operator choose a method, start a validation run and see its progress and result. | ML _main_on_demand_validation_modal, MT run_on_demand_validation | left out: Phase 4 | Starting a validation changes server state and needs the write endpoints of Phase 4. |
| ORG-28 | A card shows a star (filled when detected), the name, and a DETECTED or NOT DETECTED badge for watched organisms. | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows a filled star for a detected watched row and an empty one for an undetected row" |
| ORG-29 | A watched card shows a threat-level badge with its meaning on hover, and the entry annotation when there is one. | OC OrganismCard, app/utils/threat_display.py | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows the annotation when the row has one" |
| ORG-30 | A card shows an abundance bar and the text "N% of all DNA sequences", or "Not detected" when there are no reads. | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "an undetected watched row says Not detected and shows no bar value" |
| ORG-31 | A card states the number of DNA sequences identified, or "Not detected in this sample". | OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "an undetected watched row says Not detected and shows no bar value" |
| ORG-32 | A read-support badge (high, moderate, low, not detected) carries the note that it counts reads only and does not confirm identification. | OC OrganismCard, core/utils/read_support.py | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word"; frontend/src/organisms/OrganismCard.test.tsx > "shows read support by its word and icon in a neutral or caution tone" |
| ORG-33 | A card states the taxonomic level at which the organism was identified. | OC _rank_to_plain_language | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "a subspecies row reads Subspecies" |
| ORG-34 | A card shows the BLAST validation badge (verified, partial, low match, not verified) with percent and read counts when BLAST validation is on. | OC BlastValidationBadge | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "validation badges show method, label and detail for each level"; frontend/src/components/ValidationBadge.test.tsx > "prints the detail beside the badge as visible text when asked" |
| ORG-35 | When minimap2 results exist the card shows a badge per method with rate, counts and mapping quality. | OC _render_validation_badges | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "validation badges show method, label and detail for each level" |
| ORG-36 | A card has a Details action that opens the pathogen report. | OC OrganismCard | left out: plan 3b | The pathogen report dialog is built in plan 3b. |
| ORG-37 | A card has a Watch / Watching button that adds the organism to the watchlist or toggles it. | MT toggle_watch_species | left out: Phase 4 | It changes the watchlist on the server and needs the write endpoints of Phase 4. |
| ORG-38 | A non-watched species with enough reads has a Validate button that opens the on-demand dialog. | OC OrganismCard, MT open_validation_modal | left out: Phase 4 | It opens a dialog that can launch a pipeline run, which Phase 4 provides. |
| ORG-39 | Watched cards have an amber border and background; undetected cards are grey and dimmed. | OC OrganismCard | ported with correction | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched card carries the watched (red) edge and an undetected one does not" |
| ORG-40 | Sequences analysed is root plus unclassified reads, not the sum of the per-rank read column. | callback_helpers get_classification_stats | open |  |
| ORG-41 | In the all-samples view the total comes from the same figure the Dashboard shows. | MT update_main_results | open |  |
| ORG-42 | A subspecies (S1 to S3) counts as species when matching watched organisms, and the S1 rank filter is off by default. | core/taxonomy/ranks.py, MH filter_detected_species | open |  |
| ORG-43 | A species is not summed with its subspecies; the export notes that a rank's reads include those of ranks below it. | MH build_organism_export | open |  |
| ORG-44 | Per-taxon reads are cumulative reads (the taxon and its descendants), on cards, table and export. | MT update_main_results, MH get_all_watchlist_with_detection | open |  |
| ORG-45 | "Organisms Found" counts species with cumulative reads plus genera identified without a species beneath. | core/taxonomy/ranks.py count_organisms_found | open |  |
| ORG-46 | The depth caveat floor is min_reads_for_validation, the same floor the verdict uses, and unknown depth gives no caveat. | MH not_detected_caveat | open |  |
| ORG-47 | A Not Detected list is never presented as a negative result at shallow depth. | MH not_detected_caveat | ported | frontend/src/organisms/WatchedSection.test.tsx > "shows the depth caveat above the closed not-detected list" |
| ORG-48 | An organism grafted into the database under a different name than the watchlist still shows its BLAST result on its card. | core/utils/validation_loaders.py _candidate_taxids | open |  |
| ORG-49 | An organism renamed in the taxonomy is still found as its watched entry, so it is not reported as not detected. | MH get_all_watchlist_with_detection | open |  |
| ORG-50 | There is one card per watchlist entry, keyed by NCBI taxid and database taxid. | MH get_all_watchlist_with_detection | open |  |
| ORG-51 | The detected count in the badge equals the Detected section. | MH get_all_watchlist_with_detection | open |  |
| ORG-52 | One read-support rule: 100 or more is high, 20 to 99 moderate, fewer low. | core/utils/read_support.py | open |  |
| ORG-53 | Watched organisms are matched from the watchlist snapshot, since a Dash worker process has an empty watchlist singleton. | MT update_main_results, core/watchlist/snapshot.py | not ported: dissolves with Dash (spec, Invariants) | The React page reads the server's watchlist; there is no worker process. |
| ORG-54 | Per-tick work sits behind a synchronous gate and not behind a background callback input. | MT gate_main_results | not ported: dissolves with Dash (spec, Invariants) | The page refetches on an event; there are no per-tick callbacks. |
| ORG-55 | The redundancy memo of the background callback lives in a Store. | MT main-results-rendered-fp | not ported: dissolves with Dash (spec, Invariants) | The query cache replaces the memo. |
| ORG-56 | Cards past the first 20 and the Not Detected cards are not in the page until the operator opens them. | MT wrap_cards_with_overflow, _not_detected_card_cols | open |  |
| ORG-57 | Lazily added pattern-matching buttons do not fire their callbacks spuriously. | MT toggle_watch_species | left out: Phase 4 | It concerns the mutation buttons, which Phase 4 provides. |
| ORG-58 | A threat level has one definition, with its meaning on hover. | core/config/threat_levels.py | open |  |
| ORG-59 | A typed minimum abundance of 0 means 0, and values below 0.1 can be entered. | MH resolve_min_abundance | open |  |
| ORG-60 | The watchlist is loaded when the page opens, so a detection on the Dashboard is also watched here. | MT sync_watchlist | open |  |
| ORG-61 | The report-view button of an organism has its own id type apart from the pathogen button. | OC OrganismCard | not ported: dissolves with Dash (spec, Invariants) | It is a Dash component id rule. |
| ORG-62 | The banner footnote distinguishes any reads at species rank from the Dashboard alert threshold. | MH create_species_alert_banner | not ported: duplicate of ORG-02 | Same sentence and same Dash source as ORG-02, which carries the evidence. |
| ORG-63 | On-demand validation is unavailable while a run is active and reads the result folder the writer uses. | MT open_validation_modal | left out: Phase 4 | On-demand validation is part of Phase 4. |
| ORG-64 | The on-demand results cache is cleared with the other caches at a run boundary. | core/utils/loader_utils.py | left out: Phase 4 | The cache belongs to on-demand validation, which Phase 4 provides, and nothing on this page reads it. |
| ORG-65 | The organisms listed are those of the selected ranks at or above the minimum abundance (Kraken2 percentage of all reads), without root and unclassified, ordered by cumulative reads, the first N. | MT update_main_results | open |  |
| ORG-66 | Watched organisms are taken out of the Top Organisms cards after the top-N cut, so fewer than N cards can show, while the table and the count still include them. | MT update_main_results | open |  |
| ORG-67 | A watched card's rank line reads "Species" whatever rank the match had (carried over as it is today). | MT update_main_results, OC OrganismCard | ported | frontend/src/organisms/OrganismCard.test.tsx > "a detected watched row shows its status, threat label with its meaning, reads and support word" |
| ORG-68 | The validation badge is absent, not "Not Verified", when BLAST validation is off or the watchlist is empty. | MT update_main_results | open |  |
| ORG-69 | Reads show thousands separators; abundance has one decimal on cards and summary and two in the table; validation rates have no decimals. | OC, MT update_main_results | open |  |
| ORG-70 | Export offers CSV, XLSX (falling back to CSV when unavailable) and a text report with a header, a total-sequences line and a note that a rank's reads include those of the ranks below. | MH build_organism_export | open |  |
| ORG-71 | Samples that are negative controls are not marked on this page today; the React page adds a note that says so. | MT update_main_results | added in React | frontend/src/organisms/OrganismSummary.test.tsx > "shows every note" |
| ORG-72 | Each pill reads seconds, minutes, "1h+" or "--", in one of three colour bands (under 60 s, under 300 s, older) or neutral when unknown. | app/components/freshness_pill.py | open |  |
| ORG-73 | The table has the columns name, classification level, DNA sequences and abundance, sorts on each, and shows 25 rows per page. | ML _main_detailed_table | open |  |
| ORG-74 | The page shows the selected sample, or all samples together when "All Samples" is selected. | MT update_main_results | open |  |
| ORG-75 | A watchlist that fails to load is announced, and the page does not then read as "no watched organisms". | MT sync_watchlist | open |  |
| ORG-76 | A sample with no output is told apart from a sample with no organisms; today's tab does not, the React page adds it. | MT update_main_results | added in React | frontend/src/organisms/OrganismSummary.test.tsx > "renders each state's title and message verbatim" |
| ORG-77 | A disabled watchlist entry is not shown as watched. | core/watchlist/snapshot.py, MH _entries_from_snapshot | open |  |

## Differences from the Dash tab

Rows marked `ported with correction` differ from Dash on purpose:

- ORG-33: a subspecies reads "Subspecies" where Dash reads "Identified at S1 level".
- ORG-34, ORG-35: the level of a validation badge is told by its word and icon in info, caution or neutral tones; Dash colours the same levels green, amber and red. Green and red are reserved for an earned ALL CLEAR and for ACTION REQUIRED and watched organisms. The label and detail are printed as the API sends them.
- ORG-39: a detected watched card has a red edge where Dash has an amber border; an undetected card stays grey and dimmed.

