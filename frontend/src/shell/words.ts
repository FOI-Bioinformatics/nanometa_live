// Fixed words of the shell that the current (Dash) interface writes, each
// under a line `// dash: <file>` naming the file that writes it
// (tests/test_frontend_words_match_dash.py). The throughput tile's rates are
// sent by the API as texts and shown as sent; only the stalled tile's two
// fixed parts are written here, because the tile ages the stall itself.
// Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** _render_throughput_tile, the stalled state: the lead and the age's label. */
  // dash: nanometa_live/app/tabs/dashboard_tab.py
  throughputStalled: 'Throughput stalled',
  // dash: nanometa_live/app/tabs/dashboard_tab.py
  lastData: (age: string) => `last data ${age}`,
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // Accessible name of the throughput tile; Dash's tile has none.
  throughput: 'Throughput',
  // The run status request failed and nothing was received; Dash makes no such request.
  throughputError: 'Throughput unavailable',
  // The button that opens the navigation in a narrow window; Dash has none.
  pagesMenu: 'Pages menu',
}
