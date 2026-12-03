// Fixed words of the Watchlist page that the current (Dash) interface
// writes, each under a line `// dash: <file>` naming the file that writes it
// (tests/test_frontend_words_match_dash.py). Every sentence about the data
// (the lists' names and descriptions, an entry's threat, safety, database,
// name-check and genome words, the notes of the page, the outcome of a change
// and every refusal) comes from the API and is shown as sent. Keep one entry
// per line: the fence reads line by line.

export const WORDS = {
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  page: 'Watchlist',
  // dash: nanometa_live/app/layouts/watchlist_preparation_layout.py
  intro: 'Choose which organisms to watch for. Select a pre-built list below, or add individual species. Enabled organisms will trigger alerts when detected during analysis.',
  /** The stats bar (_create_stats_bar, update_stats). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  total: ' total',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  active: ' active',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nameChecked: ' name-checked',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nameCheckedTitle: 'Names looked up in public taxonomy services (optional, needs network). Not a measure of detectability -- scan the database for that.',
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  critical: (n: number) => `Critical: ${n}`,
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  high: (n: number) => `High: ${n}`,
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  moderate: (n: number) => `Moderate: ${n}`,
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  low: (n: number) => `Low: ${n}`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  criticalTitle: 'Select agents and BSL-3+ pathogens - immediate action on detection',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  highTitle: 'High-risk pathogens - prompt review on detection',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  moderateTitle: 'Common clinical or environmental pathogens - monitor in context',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lowTitle: 'Low-virulence or commensal organisms - logged for completeness',
  /** The quick-start card (_create_quick_start_section). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  quickStartTitle: 'Quick Start -- Select a Watchlist',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  quickStartHelp: 'Click a button to enable or disable a pre-built watchlist. Active lists are shown with a solid background.',
  /** The Monitored Pathogens table (_create_pathogens_table_section, create_pathogen_row). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  tableTitle: 'Monitored Pathogens',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  searchPlaceholder: 'Search by name, taxid, or category...',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bulk: 'Bulk:',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  enableAll: 'Enable All',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  disableAll: 'Disable All',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  organism: 'Organism',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  risk: 'Risk',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  riskTitle: 'Threat level of the organism. Critical: select agents and BSL-3+ pathogens - immediate action on detection. High risk: prompt review. Moderate: monitor in context. Low: logged for completeness. Hover any badge for the full meaning.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  safety: 'Safety',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  safetyTitle: 'Biosafety containment level required for handling this organism (BSL-1 = low risk, BSL-4 = highest risk)',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  inDatabase: 'In Database',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nameCheck: 'Name check',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nameCheckTitle: 'Optional: whether this organism\'s name was looked up in public taxonomy services (NCBI/GTDB). It records naming only -- it does NOT mean the organism is present in your database or detectable in a run; see \'In Database\' for that. Requires network access, so it stays blank on an offline machine.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  genome: 'Genome/BLAST',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  actions: 'Actions',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  id: (taxid: number) => `ID: ${taxid}`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  idTitle: 'NCBI Taxonomy identifier',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  mappingTitle: 'Kraken2 mapping status',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  dbTaxid: (taxid: number) => `(taxid: ${taxid})`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  edit: 'Edit',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  editTitle: (name: string) => `Edit ${name}`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeTitle: (name: string) => `Remove ${name}`,
  /** The edit dialog (_create_entry_edit_modal). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  editTitleModal: 'Edit Pathogen Entry',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  referenceId: 'Reference ID',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  databaseId: 'Database ID',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nameInDatabase: 'Name in Database',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  scientificName: 'Scientific Name',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  commonName: 'Common Name',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  organismType: 'Organism Type',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  unspecified: 'Unspecified',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threatLevel: 'Threat Level',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threatCritical: 'Critical',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threatHigh: 'High',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threatModerate: 'Moderate',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threatLow: 'Low',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  safetyLevel: 'Safety Level',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  safetyLevelTitle: 'Biosafety containment level. BSL-1 = minimal risk, BSL-4 = highest risk (e.g. Ebola). Determines lab handling procedures.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bslNone: 'Not specified',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bsl1: 'BSL-1 (Minimal risk)',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bsl2: 'BSL-2 (Moderate risk)',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bsl3: 'BSL-3 (High risk)',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  bsl4: 'BSL-4 (Extreme risk)',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  alertThreshold: 'Alert Threshold',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  enabled: 'Enabled',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  annotation: 'Annotation',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  annotationTitle: 'Short note shown next to the species name wherever it appears (for example, the toxin a producer secretes). Use Notes for longer context.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  annotationPlaceholder: 'e.g., produces enterotoxin B',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  notes: 'Notes',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  save: 'Save',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  cancel: 'Cancel',
  /** The Remove confirmation (_create_remove_custom_modal); the name is shown between the two parts. */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeModalTitle: 'Remove Custom Species',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeLead: 'This removes ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeTail: ' from the watchlist. It is no longer screened, and its settings are not kept.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeNote: 'Entries of a watchlist file cannot be removed; they can be switched off.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  remove: 'Remove',
  /** The startup note (_create_startup_note). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  startupLead: 'Watchlist state file: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  dismiss: 'Dismiss',
  /** The Databases choice and Verify Taxonomy IDs (_create_stats_bar, create_pathogen_row). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  databases: 'Databases: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  databasesTitle: 'Select which taxonomy databases to query when validating species names',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  ncbi: 'NCBI',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  gtdb: 'GTDB',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  verifyAll: 'Verify Taxonomy IDs',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  verifyAllTitle: 'Verify that species names and taxonomy IDs are valid in NCBI/GTDB databases',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  verifyProgressTitle: 'Validating Entries',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  verify: 'Verify',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  verifyTitle: (name: string) => `Validate ${name} against NCBI/GTDB taxonomy`,
  /** The validated badge's dialog (_create_api_details_modal, create_api_details_content). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  detailsTitle: 'Validation Details',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  apiVerifiedName: 'API Verified Name: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  detailsCommonName: 'Common Name: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  taxonomicRank: 'Taxonomic Rank: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lineage: 'Lineage: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  notAvailable: 'N/A',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  gtdbTaxonomy: 'GTDB Taxonomy: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  externalLinks: 'External Links: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  ncbiTaxonomy: 'NCBI Taxonomy',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  validatedOn: 'Validated: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  unknown: 'Unknown',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  close: 'Close',
  /** The Watchlist Files section (_create_collapsible_watchlist_files, create_watchlist_file_item). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  filesTitle: 'Watchlist Files',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  builtIn: 'Built-in',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  custom: 'Custom',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  listActive: 'Active',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  listOff: 'Off',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  pathogens: (n: number) => `${n} pathogens`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  removeListTitle: 'Remove custom watchlist',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  noPathogens: 'No pathogens in this watchlist.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nestedName: 'Name',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  nestedThreat: 'Threat',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  threshold: 'Threshold',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  importYaml: 'Import YAML Watchlist',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  downloadYaml: 'Download as YAML',
  // dash: nanometa_live/app/tabs/watchlist_tab.py
  replaceExisting: 'Replace existing',
  /** The help on writing a watchlist file, its YAML example one line per entry. */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSummary: 'How to create a custom watchlist',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpUploaded: 'Uploaded watchlists appear here alongside built-in lists and can be enabled, expanded, and toggled in the same way.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSavedLead: 'Custom YAML files are saved to the watchlist directory of this installation (',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSavedDir: '<data-dir>/watchlists/',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSavedDefault: ', by default ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSavedHome: '~/.nanometa/watchlists/',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpSavedTail: ') and persist across sessions.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpDownloadLead: 'To start from the current selection instead, ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpDownloadUse: 'use ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpDownloadTail: ' and edit the file.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpFormat: 'Expected YAML format:',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml01: 'version: "2.0"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml02: 'taxonomy_support: ["ncbi", "gtdb"]',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml03: 'metadata:',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml04: '  name: "My Watchlist"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml05: '  description: "Custom pathogens"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml06: 'pathogens:',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml07: '  - name: "Listeria monocytogenes"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml08: '    taxid_ncbi: 1639',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml09: '    threat_level: "critical"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml10: '    bsl_level: 2',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml11: '    alert_threshold: 5',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml12: '  - name: "Salmonella enterica"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml13: '    taxid_ncbi: 28901',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml14: '    threat_level: "high"',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  yaml15: '    alert_threshold: 10',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  helpOptional: 'Optional fields per pathogen: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  opt_names_alt: 'names_alt',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  opt_common_name: 'common_name',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  opt_category: 'category',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  opt_action_required: 'action_required',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  opt_notes: 'notes',
  /** Add custom species (_create_collapsible_add_species, create_api_lookup_result). */
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addTitle: 'Add Custom Species',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addSubtitle: '  -  add one organism by name/taxid, or import a YAML list',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addIntroLead: 'Add individual species to the active watchlist. Use ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lookup: 'Lookup',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addIntroMiddle: ' to verify the name against NCBI/GTDB before adding. ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addIntroImport: 'To import many species at once, use ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addIntroTail: ' in the Watchlist Files section above.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  speciesName: 'Species Name',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  speciesPlaceholder: 'e.g., Bacillus anthracis',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  taxonomyId: 'Taxonomy ID',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  taxonomyIdTitle: 'Optional numeric identifier from the NCBI taxonomy database. If unsure, leave blank and use the Lookup button.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  taxonomyIdPlaceholder: 'e.g. 1639',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  dbTaxidLabel: 'DB taxid',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  dbTaxidTitle: 'Optional. The organism\'s taxid in your Kraken2 database. GTDB / custom databases assign their own integers, unrelated to NCBI. Set this when the database taxid differs from the NCBI taxid so detection and validation filter correctly without running Scan Database.',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  optional: 'optional',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  add: 'Add',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  addAnnotationTitle: 'Optional short note shown next to the species name wherever it appears (for example, the toxin a producer secretes).',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  useThis: 'Use This',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lookupTaxid: (taxid: number) => ` (taxid: ${taxid})`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lookupCommonName: 'Common name: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lookupRank: 'Rank: ',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  lookupTaxonomy: 'Taxonomy: ',
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  showAll: (total: number) => `Show all ${total}`,
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // GET /watchlist failed and nothing was received; Dash reads the watchlist in process.
  watchlistError: 'The watchlist could not be read.',
  // Enable All acts on every entry (ruling B), so Dash's title ("Enable all listed organisms") would say less than it does (ruling K).
  enableAllTitle: 'Switch on every organism on the watchlist, whatever the search shows',
  // As above; Dash's Disable All also asks nothing, this one asks first (ruling K).
  disableAllTitle: 'Switch off every organism on the watchlist, whatever the search shows; asks first',
  // Accessible name of the stats bar; Dash's row of counts has none.
  stats: 'Watchlist counts',
  // Accessible name of the startup note; Dash's alert has none.
  startupNote: 'Watchlist state file note',
  // Accessible name of the search box; Dash's input has a placeholder only.
  search: 'Search the watchlist',
  // Accessible name of an entry's switch; Dash's toggle button carries its title only.
  screen: (name: string) => `Screen ${name}`,
  // Accessible name of the page's notice region; Dash's toasts have none.
  notices: 'Watchlist notices',
  // Accessible name of the edit dialog's notice region; Dash's feedback alert has none.
  dialogNotices: 'Notices of this dialog',
  // Closes a notice; Dash's toasts close by themselves.
  closeNotice: 'Close notice',
  // No answer, or an answer that is neither a change nor a refusal; Dash changes the watchlist in process.
  requestFailed: 'The request could not be completed. Reload the page to see the watchlist as it is.',
  // A value the entry does not hold (no taxid, no database node); Dash writes '-' inside a code span.
  none: '--',
  // The organism types Dash offers, which it composes with str.capitalize() from ORGANISM_TYPES (watchlist_manager.py); tests/test_frontend_watchlist_vocabulary.py holds the keys to that tuple.
  bacteria: 'Bacteria',
  // As above.
  virus: 'Virus',
  // As above.
  fungi: 'Fungi',
  // As above.
  archaea: 'Archaea',
  // As above.
  parasite: 'Parasite',
  // As above.
  other: 'Other',
  // Accessible name of the Databases choice; Dash's checklist has a visible caption only.
  databasesGroup: 'Databases to query',
  // Accessible name of Verify's notice region; Dash shows a progress dialog and toasts.
  verifyNotices: 'Verification notices',
  // Accessible name of the import's notice region; Dash's feedback line has none.
  importNotices: 'Import notices',
  // Accessible name of the lookup's region; Dash's results area has none.
  lookupNotices: 'Lookup notices',
  // Accessible name of Add's notice region; Dash's feedback alert has none.
  addNotices: 'Add notices',
  // A job's record could not be read and the server gave no sentence; Dash follows its jobs in process.
  jobUnreadable: 'The state of this task could not be read.',
  // The replace offer: the server's sentence names the folder, which this page does not show (brief of Task 11).
  existsSentence: (name: string) => `A watchlist file named ${name} is already among your watchlists. Replace it, or rename the file and import it again.`,
  // Accessible name of a list's switch; Dash's checkbox has none.
  screenList: (name: string) => `Screen the organisms of ${name}`,
  // Accessible name of a list's delete control; Dash's trash button carries the title only.
  removeList: (name: string) => `Remove the custom watchlist ${name}`,
  // Dash deletes a custom list at once; this page asks first, and says what the deletion does (delete_list).
  removeListLead: 'This switches the list ',
  // As above.
  removeListTail: ' off and deletes its file. Its organisms are no longer screened unless another switched-on list holds them.',
  // Accessible name of the opened list's entries; Dash's nested rows have none.
  listEntries: (name: string) => `Organisms of ${name}`,
  // The hidden end of a validated badge's accessible name; Dash's icon carries the title only.
  detailsOf: (name: string) => `, details of ${name}`,
  // Accessible name of a row's Verify; Dash's button reads "Verify" in every row.
  verifyEntry: (name: string) => `Verify ${name}`,
}

/** The organism types, in Dash's order, as the values the API takes and their labels. */
export const ORGANISM_TYPE_OPTIONS = [
  ['bacteria', OWN_WORDS.bacteria], ['virus', OWN_WORDS.virus], ['fungi', OWN_WORDS.fungi],
  ['archaea', OWN_WORDS.archaea], ['parasite', OWN_WORDS.parasite], ['other', OWN_WORDS.other],
] as const

/** The threat levels, in Dash's order, as the values the API takes and their labels. */
export const THREAT_OPTIONS = [
  ['critical', WORDS.threatCritical], ['high', WORDS.threatHigh], ['moderate', WORDS.threatModerate], ['low', WORDS.threatLow],
] as const

/** The safety levels, in Dash's order: '' is none. */
export const BSL_OPTIONS = [
  ['', WORDS.bslNone], ['1', WORDS.bsl1], ['2', WORDS.bsl2], ['3', WORDS.bsl3], ['4', WORDS.bsl4],
] as const
