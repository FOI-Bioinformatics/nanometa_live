// Fixed words of the Configuration page that the current (Dash) interface
// writes, each under a line `// dash: <file>` naming the file that writes it
// (tests/test_frontend_words_match_dash.py). Every field's label, help,
// tooltip, placeholder, badge, options and notes, the group titles and their
// sentences, every refusal and feedback sentence, the notice of an Apply and
// the stale sentence come from the API and are shown as sent. Keep one entry
// per line: the fence reads line by line.

export const WORDS = {
  // dash: nanometa_live/app/layouts/config_layout.py
  page: 'Configuration',
  // dash: nanometa_live/app/layouts/config_layout.py
  intro: 'Tell the system where your sequencing data is and where to find the species database. Most users only need to fill in the two required fields below -- everything else has sensible defaults.',
  // dash: nanometa_live/app/layouts/config_layout.py
  current: 'Current Configuration: ',
  // dash: nanometa_live/app/layouts/config_layout.py
  modified: 'Modified',
  // dash: nanometa_live/app/layouts/config_layout.py
  apply: 'Apply Settings',
  // dash: nanometa_live/app/layouts/config_layout.py
  applyTitle: 'Apply these settings. A run starts with Start Analysis; a running run keeps its settings until the next Start.',
  // dash: nanometa_live/app/layouts/config_layout.py
  footnote: 'Click \'Apply Settings\' to save and use these parameters; the applied configuration is kept as \'Last Session\', which Load restores after a restart. Unsaved edits are kept while you switch tabs but are only persisted when you click \'Apply Settings\'. Use \'Save for Later\' to store named presets.',
  /** The check of the number fields before anything is sent (apply_config_changes). */
  // dash: nanometa_live/app/tabs/config_tab.py
  invalidTitle: 'Validation Error',
  // dash: nanometa_live/app/tabs/config_tab.py
  invalidMessage: 'Nothing was applied. These values are outside the field\'s allowed range:',
  /** Unsaved edits made on a configuration that has since changed (mark_stale_draft). */
  // dash: nanometa_live/app/utils/config_follow.py
  staleDraft: 'This page\'s values are based on an older configuration. Applying them is refused; review the current values and apply again.',
  // dash: nanometa_live/app/components/config_form.py
  browse: 'Browse',
  /** The folder browser (the Select Directory dialog). */
  // dash: nanometa_live/app/layouts/config_layout.py
  folderTitle: 'Select Directory',
  // dash: nanometa_live/app/layouts/config_layout.py
  folderPlaceholder: 'Type path or browse...',
  // dash: nanometa_live/app/layouts/config_layout.py
  folderHome: 'Go to home directory',
  // dash: nanometa_live/app/layouts/config_layout.py
  folderParent: 'Go to parent directory',
  // dash: nanometa_live/app/layouts/config_layout.py
  folderSelect: 'Select',
  // dash: nanometa_live/app/layouts/config_layout.py
  folderCancel: 'Cancel',
  // dash: nanometa_live/app/tabs/config_tab.py
  folderEmpty: 'No subdirectories',
  /** The Database Settings item of the advanced settings, which holds no field. */
  // dash: nanometa_live/app/components/config_form.py
  databaseTitle: 'Database Settings',
  // dash: nanometa_live/app/components/config_form.py
  databaseNote: 'Taxonomy mapping is handled automatically. Database downloads are available in the Watchlist & Preparation tab.',
  /** The page's actions beside Apply, with Dash's tooltips. */
  // dash: nanometa_live/app/layouts/config_layout.py
  load: 'Load',
  // dash: nanometa_live/app/layouts/config_layout.py
  loadButtonTitle: 'Load a previously saved configuration',
  // dash: nanometa_live/app/layouts/config_layout.py
  save: 'Save for Later',
  // dash: nanometa_live/app/layouts/config_layout.py
  saveButtonTitle: 'Save these settings as a named preset you can load later',
  // dash: nanometa_live/app/layouts/config_layout.py
  reset: 'Reset',
  // dash: nanometa_live/app/layouts/config_layout.py
  resetTitle: 'Reset all settings to default values',
  /** The Reset confirmation (reset-config-modal). */
  // dash: nanometa_live/app/layouts/config_layout.py
  resetQuestion: 'Reset All Settings?',
  // dash: nanometa_live/app/layouts/config_layout.py
  resetWarning: 'This will discard all your current settings and restore factory defaults. Any unsaved changes will be lost.',
  // dash: nanometa_live/app/layouts/config_layout.py
  resetPresets: 'Saved presets will not be affected.',
  // dash: nanometa_live/app/layouts/config_layout.py
  resetCancel: 'Cancel',
  // dash: nanometa_live/app/layouts/config_layout.py
  resetConfirm: 'Reset to Defaults',
  /** The Load dialog (load-config-modal) and its list of saved configurations. */
  // dash: nanometa_live/app/layouts/config_layout.py
  loadTitle: 'Load Configuration',
  // dash: nanometa_live/app/layouts/config_layout.py
  loadWaiting: 'Loading available configurations...',
  // dash: nanometa_live/app/tabs/config_tab.py
  loadNone: 'No saved configurations found.',
  // dash: nanometa_live/app/tabs/config_tab_helpers.py
  created: (date: string) => `Created: ${date}`,
  // dash: nanometa_live/app/tabs/config_tab_helpers.py
  loadOne: 'Load',
  // dash: nanometa_live/app/tabs/config_tab_helpers.py
  deleteOne: 'Delete this preset',
  // dash: nanometa_live/app/layouts/config_layout.py
  loadClose: 'Close',
  /** The Save dialog (save-config-modal). */
  // dash: nanometa_live/app/layouts/config_layout.py
  saveTitle: 'Save Configuration',
  // dash: nanometa_live/app/layouts/config_layout.py
  saveName: 'Configuration Name',
  // dash: nanometa_live/app/layouts/config_layout.py
  savePlaceholder: 'Enter a name for this configuration',
  // dash: nanometa_live/app/layouts/config_layout.py
  saveConfirm: 'Save',
  // dash: nanometa_live/app/layouts/config_layout.py
  saveCancel: 'Cancel',
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // GET /config failed and nothing was received; Dash builds its form in process.
  configError: 'The configuration could not be read.',
  // Dash states the derived results folder only inside the override's placeholder; the page states the folder Python derived.
  resultsFolder: 'Results are written to:',
  // No answer, or an answer that is neither a view, a refusal nor a stale answer; Dash applies in process.
  requestFailed: 'The request could not be completed. Reload the page to see the configuration as it is.',
  // Closes the page's notice; Dash's toasts close by themselves.
  dismiss: 'Close notice',
  // Accessible name of the page's notice region; Dash's toasts have none.
  notices: 'Configuration notices',
  // Accessible name of the path box in the folder dialog; Dash's box has a placeholder only.
  folderPath: 'Folder path',
  // Accessible name of the folder list in the folder dialog; Dash's tree has none.
  folderList: 'Folders',
  // The folder listing request failed and nothing was received; Dash lists in process.
  folderError: 'The folders could not be listed.',
  // Marks a listed folder that is a symbolic link; Dash's tree does not list links apart.
  folderLink: 'symbolic link',
  // Accessible name of the list of saved configurations; Dash's list group has none.
  presetList: 'Saved configurations',
  // GET /config/presets failed and nothing was received; Dash lists in process.
  presetsError: 'The saved configurations could not be listed.',
  // Accessible name of a dialog's notice region; Dash's toasts have none.
  dialogNotices: 'Notices of this dialog',
  // The mode the configuration holds, and where it is switched (ruling 8): Dash shows the mode in its header only.
  offlineOn: 'Offline mode is on: no network calls are made. It is switched with Offline in the header.',
  // As offlineOn, for the mode off.
  offlineOff: 'Offline mode is off. It is switched with Offline in the header.',
}
