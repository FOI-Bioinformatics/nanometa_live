// The words of the folder browser (FolderDialog.tsx), which the Configuration
// page and the Dashboard's Export Results dialog both open, so they live
// beside the component rather than in one page's words. Words that the
// current (Dash) interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not
// in the file it cites. Keep one entry per line: the fence reads line by line.

export const WORDS = {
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
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // Accessible name of the path box in the folder dialog; Dash's box has a placeholder only.
  folderPath: 'Folder path',
  // Accessible name of the folder list in the folder dialog; Dash's tree has none.
  folderList: 'Folders',
  // The folder listing request failed and nothing was received; Dash lists in process.
  folderError: 'The folders could not be listed.',
  // Marks a listed folder that is a symbolic link; Dash's tree does not list links apart.
  folderLink: 'symbolic link',
  // Title of the browser in archive mode (a genome import's archive); Dash's archive path is typed only.
  archiveTitle: 'Select Archive',
  // What archive mode lists and accepts; Dash's archive path is typed only.
  archiveHelp: 'Open a folder, choose a .tar.gz, .tgz, .tar or .zip archive in it, then Select.',
  // Accessible name of the archive list in archive mode; Dash has no such list.
  archiveList: 'Archives',
  // Archive mode: a folder that holds neither folders nor archives; Dash has no such list.
  archiveEmpty: 'No folders or archives',
  // Title of the browser in bundle mode (a bundle to verify or import); Dash opens a native file picker.
  bundleTitle: 'Select Bundle',
  // What bundle mode lists and accepts; Dash opens a native file picker.
  bundleHelp: 'Open a folder, choose a .tar.gz or .tgz bundle in it, then Select.',
  // Accessible name of the bundle list in bundle mode; Dash has no such list.
  bundleList: 'Bundles',
  // Bundle mode: a folder that holds neither folders nor bundles; Dash has no such list.
  bundleEmpty: 'No folders or bundles',
}
