// Fixed words of the run control that the current (Dash) interface writes,
// each under a line `// dash: <file>` naming the file that writes it
// (tests/test_frontend_words_match_dash.py). The control's labels and the
// reason Start is not available, the collision dialog's sections, settings
// rows and option texts, every refusal, and a job's progress and outcome
// come from the API and are shown as sent. Keep one entry per line: the
// fence reads line by line.

export const WORDS = {
  /** The Stop confirmation (stop-confirm-modal). */
  // dash: nanometa_live/app/components/header.py
  stopTitle: 'Stop Analysis?',
  // dash: nanometa_live/app/components/header.py
  stopQuestion: 'Are you sure you want to stop the analysis? This will terminate the running pipeline.',
  // dash: nanometa_live/app/components/header.py
  stopCancel: 'Cancel',
  // dash: nanometa_live/app/components/header.py
  stopConfirm: 'Stop Analysis',
  /** The collision dialog (collision-modal) and its body's fixed labels. */
  // dash: nanometa_live/app/components/collision_modal.py
  collisionTitle: 'Results already exist in this folder',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionOutdir: 'Output directory:',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionFound: 'The following result subdirectories already contain files from a previous run:',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionQuestion: 'What would you like to do?',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionArchive: 'Move existing & start fresh',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionResume: 'Continue (resume)',
  // dash: nanometa_live/app/components/collision_modal.py
  collisionCancel: 'Cancel',
  /** Between an option's name and its description. */
  // dash: nanometa_live/app/components/collision_modal.py
  optionSeparator: ' -- ',
  /** Cancel in the collision dialog (handle_collision_choice). */
  // dash: nanometa_live/app/callbacks/start_stop.py
  cancelledTitle: 'Run cancelled',
  // dash: nanometa_live/app/callbacks/start_stop.py
  cancelledMessage: 'Update the Nanometa Live Results Folder (output) in the Configuration tab and try again.',
  /** The offline switch in the header (offline-mode-toggle) and its badge. */
  // dash: nanometa_live/app/components/header.py
  offlineLabel: 'Offline',
  // dash: nanometa_live/app/components/header.py
  offlineTitle: 'Toggle offline (no network) mode',
  // dash: nanometa_live/app/components/header.py
  offlineHelp: 'Offline mode makes no network calls (no NCBI/GTDB taxonomy or genome downloads, no GitHub pipeline probe). Use it on air-gapped or field machines. The change takes effect immediately and is saved.',
  // dash: nanometa_live/app/components/header.py
  offlineBadge: 'OFFLINE',
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // Accessible name of the control's group; Dash's button has none of its own.
  control: 'Run control',
  // The run status request failed and nothing was received; Dash makes no such request.
  controlError: 'Run control unavailable',
  // The run status is not current (connection lost, or a refetch failed): Dash's button follows its own poll.
  staleReason: 'The run status is not current, so Start and Stop wait until the server can be reached.',
  // Offered under a 403 whose body does not say a reload cannot help (the write guard says it can for a restart or a page without its permission); Dash's toasts offer none.
  reload: 'Reload',
  // A 403 without a sentence in its body; the write guard always sends one.
  deniedFallback: 'The change was refused by the server. Reload the page to continue.',
  // No answer, or an answer that is neither a decision nor a refusal; Dash calls the backend in process.
  requestFailed: 'The request could not be completed. The run status above shows whether anything changed.',
  // The job a request started could not be read (not a 404, whose sentence the API sends).
  jobUnreadable: 'The progress of this request could not be read. The run status above shows the run as it is.',
  // Closes the notice region's notice; Dash's toasts close by themselves.
  dismiss: 'Close notice',
  // Accessible name of the notice region; Dash's toasts have none.
  notices: 'Run control notices',
  // Accessible name of the offline switch's notice region; Dash's toasts have none.
  offlineNotices: 'Offline mode notices',
  // No answer, or an answer that is neither a view nor a refusal; Dash switches in process.
  offlineFailed: 'The request could not be completed. The switch shows the mode the server holds.',
  // The run status is not current, so the switch cannot show the mode the server holds; Dash's switch follows its own tab.
  offlineStale: 'The run status is not current, so the offline switch waits until the server can be reached.',
}
