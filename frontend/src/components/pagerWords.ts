// The words of the page controls of a long table (Pager.tsx, and the
// Organisms table's own previous/next controls). They are shared by several
// pages, so they live beside the components rather than in one page's words.
// tests/test_frontend_words_match_dash.py checks that each entry has a reason
// and is not text a Dash page writes. Keep one entry per line.

export const PAGER_WORDS = {
  // The page controls of a table; the grids of Dash draw their own.
  rowsPerPage: 'Rows per page',
  // The grids of Dash page themselves; these tables have their own controls.
  previousPage: 'Previous page',
  // As above.
  nextPage: 'Next page',
  // As above.
  pageOf: (page: number, pages: number) => `Page ${page} of ${pages}`,
}
