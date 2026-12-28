// The words of PlotlyFigure, which Dash has no counterpart for: Dash's
// graphs are drawn by dcc.Graph, whose plotly.js is part of the page.
export const FIGURE_WORDS = {
  // plotly.js rejected the figure.
  drawFailed: 'The figure could not be drawn.',
  // The chunk that holds plotly.js did not load. The browser keeps the
  // failed import for the page's lifetime, so only a reload tries again.
  loadFailed: 'The figure could not be drawn: the chart code did not load. Reload the page to try again.',
}
