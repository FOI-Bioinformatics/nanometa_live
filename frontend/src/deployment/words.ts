// The Deployment page's fixed words. WORDS are Dash's, each cited to the
// Python file that writes the same text (tests/test_frontend_words_match_dash.py
// holds them to it). OWN_WORDS are this page's own, each with its reason.
// Every sentence about the data (the engines' labels and platform notes, the
// estimate, the refusals, the outcomes, the warnings, the running and
// interrupted sentences) comes from the API.

export const WORDS = {
  // dash: nanometa_live/app/layouts/deployment_layout.py
  page: 'Deployment',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  exportTitle: 'Export Bundle',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  exportHelp: 'Package all prepared data into a portable archive for transfer to a field computer. The species database is not included due to size -- transfer it separately.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  saveTo: 'Save to',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  browseFolder: 'Browse for directory',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  folderPlaceholder: '/path/to/save/directory',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  filename: 'Filename',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  replace: 'Replace the existing file',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  containerization: 'Containerization:',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  preWarm: 'Pre-warm conda environments before export (downloads ~5 GB and adds ~30 min) -- leave off on restricted internet; the field machine can build the environments itself on first run',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  targetPlatform: 'Image platform (field machine CPU):',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  exportNote: 'Large exports take several minutes; conda pre-warm adds ~30 min. Stage progress appears below while it runs.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  cancel: 'Cancel',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  cannotExport: 'Cannot export. ',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  criticalFirst: 'Critical issues must be resolved first:',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  setupIncomplete: 'Setup is incomplete. ',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  notPrepared: 'The following items are not fully prepared:',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  understandIncomplete: 'I understand the bundle is incomplete',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  exportIncomplete: 'Export Incomplete Bundle',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  mayBeIncomplete: 'The bundle may be incomplete -- review before shipping:',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importTitle: 'Import Bundle',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importHelp: 'Import a bundle built on another machine onto this one.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  bundlePath: 'Bundle Path',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  bundlePlaceholder: '/path/to/bundle.tar.gz',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  browseBundle: 'Browse for the bundle .tar.gz file',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  speciesDb: 'Species DB',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  krakenPlaceholder: '/path/to/kraken2/database',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  browseKraken: 'Browse for the Kraken2 database folder',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  krakenNote: 'The species (Kraken2) database is not included in the bundle. Copy it across from the source machine -- e.g. on the same USB drive -- and point here at the folder where you placed it.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  force: 'Force import past non-fatal problems (accepts an incomplete or modified bundle -- use only when a re-transfer is impossible)',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  verify: 'Verify Bundle (dry run)',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  notImportable: 'This bundle would NOT import cleanly:',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  fixIssues: 'Fix the issues (usually: re-transfer or re-export the bundle) before importing.',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  importableWithWarnings: 'Bundle is importable, with warnings:',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  actionRequired: 'Action required: ',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  warningsLabel: 'Warnings: ',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  nextStepsLabel: 'Next steps: ',
}

export const OWN_WORDS = {
  // Dash's line names its own tabs ("Watchlist & Preparation tab"); this
  // interface has a Preparation page with Run All.
  pageHelp: 'Prepare this machine on the Preparation page (Run All), then export a bundle here.',
  // Accessible name of the export section's notice regions (polite and assertive).
  exportNotices: 'Export notices',
  // The confirmation of readiness warnings: the spec's "Export anyway" is
  // Dash's checkbox and button (WORDS.understandIncomplete, exportIncomplete);
  // this is the accessible name of the list of warnings it shows.
  warningsList: 'Readiness warnings',
  // Accessible name of the list of critical problems; Dash has no list name.
  blockersList: 'Critical problems',
  // The offer after an exists refusal: send the export again replacing the file
  // (the pattern of the Watchlist page's import); Dash has a checkbox only.
  replaceOffer: 'Replace it',
  // Label of the written bundle's file on this machine; Dash puts the path in one sentence.
  bundleFile: 'Bundle file',
  // Label of the written bundle's size; Dash puts the size in one sentence.
  bundleSize: 'Size',
  // Accessible name of the list of export warnings; Dash has no list name.
  exportWarnings: 'Export warnings',
  // The page's error text when its view cannot be read; Dash has no such state.
  viewError: 'The Deployment page could not be read.',
  // The export defaults could not be read and the server gave no sentence; Dash fills them in process.
  defaultsError: 'The export folder and file name could not be read.',
  // Closes a notice; Dash's alerts stay until the next action.
  closeNotice: 'Close notice',
  // No answer, or an answer that is neither a job nor a refusal; Dash exports in process.
  requestFailed: 'The request could not be completed. Reload the page to see the deployment as it is.',
  // A job's record could not be read and the server gave no sentence; Dash follows its jobs in process.
  jobUnreadable: 'The state of this task could not be read.',
  // Accessible name of the import section's notice regions (polite and assertive).
  importNotices: 'Import notices',
  // Accessible name of the verification's notice regions (polite and assertive).
  verifyNotices: 'Verification notices',
  // What Verify does, beside its button; Dash says it only in a code comment.
  verifyHelp: 'Checks the checksums, the platform, the tool versions and the warnings recorded at export, without installing anything.',
  // Label of the Kraken2 folder a verification compared the bundle with; Dash names none.
  folderChecked: 'Kraken2 folder',
  // In place of that folder when none was given; Dash names none.
  noFolderChecked: 'none given, so the database was not compared',
  // Accessible name of the list of what would stop an import; Dash has no list name.
  verifyBlockers: 'Problems that stop an import',
  // Accessible name of a verification's or an import's warnings; Dash has no list name.
  bundleWarnings: 'Bundle warnings',
  // Accessible name of an import's items to act on; Dash has no list name.
  actionItems: 'Items to act on',
  // Before the links to the stages that rebuild the index and the mappings after a
  // database mismatch; Dash offers its own button ("Regenerate mappings for this database").
  rebuildStages: 'Rebuild them on the Preparation page:',
  // Dash's next steps name its "Watchlist & Preparation tab"; this interface has a Preparation page.
  nextSteps: 'open the Preparation page, check the readiness rows, then start the analysis.',
}
