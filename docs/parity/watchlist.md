---
page: Watchlist
dash_tab: watchlist-tab
state: in progress
---

# Watchlist parity checklist

Source: every Dash Watchlist control as it is today, checked against the code and the inventory of 2026-12-03. Dash paths are relative to `nanometa_live/`. D6, D11 and D12 are the decisions of `docs/superpowers/specs/2026-12-03-react-migration-phase4d-watchlist-design.md`. Every row is open until the page is built.

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| WL-01 | The stats bar shows Total, Active, Validated (enabled entries only) and the counts Critical, High, Moderate and Low. | app/tabs/watchlist_tab.py update_stats; app/layouts/watchlist_layout.py _create_stats_bar | open |  |
| WL-02 | The stats bar's Databases checklist (NCBI, GTDB, both ticked by default) chooses which services Verify and Look up query; with none ticked a verification warns that no database is selected. | app/layouts/watchlist_layout.py _create_stats_bar; app/tabs/watchlist_tab.py validate_entries | open |  |
| WL-03 | Nine quick-start buttons (Clinical, Foodborne, Water, Respiratory, CDC, WHO, Nosocomial, Wastewater, Zoonotic) switch the matching built-in list on or off, with a feedback line; the persisted session keeps the choice. | app/tabs/watchlist_tab.py quick_start_watchlist; app/layouts/watchlist_layout.py _create_quick_start_section | open |  |
| WL-04 | Each quick-start button shows whether its list is enabled (filled or outline). | app/tabs/watchlist_tab.py update_quick_start_button_styles | open |  |
| WL-05 | The Monitored Pathogens table lists entries with name, risk, BSL, database match, validated, genome and enable columns and a count badge; it shows 25 rows per page. | app/tabs/watchlist_tab.py update_pathogens_table; app/layouts/watchlist_layout.py _create_pathogens_table_section | open |  |
| WL-06 | The table's search (debounced) filters by name, common name or taxid; a search returns to page 1. The placeholder also names category, which the filter does not match (design D12: the placeholder is corrected). | app/tabs/watchlist_tab.py update_pathogens_table; app/layouts/watchlist_layout.py _create_pathogens_table_section | open |  |
| WL-07 | The table is paginated (25 per page) and the page is clamped when the list shrinks. | app/tabs/watchlist_tab.py update_pathogens_table (WATCHLIST_TABLE_PAGE_SIZE) | open |  |
| WL-08 | Header help icons explain risk, BSL, database match, validated and genome. | app/layouts/watchlist_layout.py _create_pathogens_table_section | open |  |
| WL-09 | When the taxonomy index is empty or stale the table says so and points to Scan Database. | app/tabs/watchlist_tab.py update_pathogens_table | open |  |
| WL-10 | Enable All and Disable All switch every entry on or off in one write that is kept across restarts. | app/tabs/watchlist_tab.py toggle_all_pathogens | open |  |
| WL-11 | Each row has an Enable or Disable switch; the state is kept across restarts. | app/tabs/watchlist_tab.py toggle_pathogen_entry | open |  |
| WL-12 | Each row has an Edit button that opens the edit dialog. | app/tabs/watchlist_tab.py handle_edit_modal | open |  |
| WL-13 | The edit dialog holds the name (read only), common name, organism type, threat level, BSL, alert threshold (empty reads as 10), enabled, annotation and notes, and the read-only NCBI taxid, database taxid and database name. | app/layouts/watchlist_layout.py _create_entry_edit_modal; app/tabs/watchlist_tab.py handle_edit_modal | open |  |
| WL-14 | Save in the edit dialog changes the entry in memory and Cancel closes it. Dash keeps the change only until restart; design D11 decides whether `/v2` keeps it. | app/tabs/watchlist_tab.py handle_edit_modal | open |  |
| WL-15 | Each row has a Validate button that checks that entry against the chosen databases, with a progress dialog and a toast of the counts and per-host failures. | app/tabs/watchlist_tab.py request_validation, validate_entries, apply_background_validation_results | open |  |
| WL-16 | Verify Taxonomy IDs checks every entry against NCBI and GTDB, with a progress dialog and a result toast; it honours offline mode (cached data only, stated in the toast). | app/tabs/watchlist_tab.py request_validation, validate_entries; core/watchlist/watchlist_manager.py bulk_validate_entries | open |  |
| WL-17 | The validated badge of a row opens a dialog with the verification details (links, scientific name, lineage, date). | app/tabs/watchlist_tab.py show_api_details | open |  |
| WL-18 | The database-match badge of a row states operator-set, declared but absent, or the Kraken2 status; genome and BLAST database icons show what is on disk for the visible page. | app/tabs/watchlist_tab.py update_pathogens_table; app/layouts/watchlist_layout.py create_genome_item | open |  |
| WL-19 | The Watchlist Files accordion lists built-in lists (in quick-start order) and custom lists, and warns about files that cannot be read. | app/tabs/watchlist_tab.py update_watchlist_files; app/layouts/watchlist_layout.py _create_collapsible_watchlist_files | open |  |
| WL-20 | Each list has a switch that enables or disables the whole list and is kept in the session; a repeated value is ignored. | app/tabs/watchlist_tab.py toggle_watchlist_file | open |  |
| WL-21 | A list expands to show its entries and unmounts them when collapsed. | app/tabs/watchlist_tab.py toggle_watchlist_expand | open |  |
| WL-22 | Inside an expanded list each entry has its own switch (kept across restarts); spurious fires are ignored. | app/tabs/watchlist_tab.py toggle_nested_pathogen | open |  |
| WL-23 | The nested entry row has an edit icon and each list has a View in main table button; Dash registers no callback for either (design D11: the two inert controls). | app/layouts/watchlist_layout.py watchlist-nested-edit, watchlist-file-view (no callback) | open |  |
| WL-24 | A custom list can be deleted: the list is disabled and its file removed; built-in lists have no delete. | app/tabs/watchlist_tab.py handle_delete_watchlist | open |  |
| WL-25 | Import YAML Watchlist takes one .yaml or .yml file, checks it with a progress dialog, reports entries without a taxid, and loads the list. | app/tabs/watchlist_tab.py handle_upload, import_watchlist_worker, finalize_watchlist_import | open |  |
| WL-26 | An import whose name collides with an own file offers Replace or Cancel; a collision with a built-in list is refused. | app/tabs/watchlist_tab.py handle_upload, handle_replace_upload, handle_cancel_replace | open |  |
| WL-27 | Download as YAML downloads the active entries as a v2.0 watchlist file named `watchlist-<stamp>.yaml` (moved from EXP-29). | app/tabs/watchlist_tab.py handle_download_watchlist; core/watchlist/watchlist_loader.py build_watchlist_yaml | open |  |
| WL-28 | A help section explains how to write a custom watchlist, with a YAML example. | app/layouts/watchlist_layout.py _create_collapsible_watchlist_files | open |  |
| WL-29 | Add custom species holds the fields name, NCBI taxid, database taxid, threat level, alert threshold, organism type and annotation, each with help. | app/layouts/watchlist_layout.py _create_collapsible_add_species | open |  |
| WL-30 | Look up queries NCBI and GTDB for the typed name (background, button disabled while it runs, offline mode uses the cache) and shows the result. | app/tabs/watchlist_tab.py lookup_species | open |  |
| WL-31 | Use This (NCBI or GTDB) copies the looked-up name and taxid into the form. | app/tabs/watchlist_tab.py use_api_result | open |  |
| WL-32 | Add refuses invalid or duplicate entries (positive integers; duplicate by taxid pair or name) and adds the entry with the lookup data attached. Dash keeps it in memory only (design D11). | app/tabs/watchlist_tab.py add_custom_species; app/tabs/watchlist_add_helpers.py custom_species_problem | open |  |
| WL-33 | Remove custom species is not in Dash: an added entry cannot be removed except by restart (design D6 adds it). | not in Dash; core/watchlist/watchlist_manager.py remove_entry (not called from the tab) | open |  |
| WL-34 | A corrupt toggle-state file raises a one-shot toast that all entries were enabled. | app/tabs/watchlist_tab.py surface_toggle_restore_warning | open |  |
| WL-35 | Every changing control refuses a page from another computer with the C14 sentence. | app/tabs/watchlist_tab.py remote_refusal calls; app/utils/remote_gate.py | open |  |
| WL-36 | The Organisms tab's star on a row watches or unwatches that species: it toggles the existing entry or adds a custom entry (moderate, threshold 10). | app/tabs/main_tab.py toggle_watch_species | open |  |
| WL-37 | The star of a watched card toggles that entry on or off. | app/tabs/main_tab.py toggle_watched_entry | open |  |
