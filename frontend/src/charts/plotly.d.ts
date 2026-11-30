// The few parts of plotly.js the wrapper uses (PlotlyFigure.tsx), written by
// hand for the partial bundle in plotly.ts; no @types package is installed.
// The modules are CommonJS: their default export is module.exports.

declare module 'plotly.js/lib/core' {
  /** The element plotly has drawn into; plotly adds `on` to it on the first draw. */
  export interface PlotlyElement extends HTMLElement {
    on(event: 'plotly_afterplot', handler: () => void): void
  }

  export interface PlotlyCore {
    react(
      root: HTMLElement,
      data: unknown[],
      layout: Record<string, unknown>,
      config: Record<string, unknown>,
    ): Promise<PlotlyElement>
    purge(root: HTMLElement): void
    register(modules: unknown[]): void
    Plots: { resize(root: HTMLElement): Promise<unknown> }
  }

  const Plotly: PlotlyCore
  export default Plotly
}

declare module 'plotly.js/lib/sankey' {
  const trace: unknown
  export default trace
}

declare module 'plotly.js/lib/sunburst' {
  const trace: unknown
  export default trace
}
