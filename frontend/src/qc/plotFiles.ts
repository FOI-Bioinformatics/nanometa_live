// The names and order of the QC plot files, as Dash's Export Plots writes
// them (app/tabs/qc_tab.py, _write_plot_images): one file per figure,
// f"{base}_{name}_{timestamp}.png", base "qc_plots" when none is typed.

import { figureForExport, saveBlob, svgToPng } from '../charts/savePng'

/** Dash's figure names, in its order: cumul-reads-graph, cumul-bp-graph, reads-graph, bp-graph. */
export const QC_PLOT_NAMES = ['cumul_reads', 'cumul_bp', 'batch_reads', 'batch_bp'] as const
export type QcPlotName = (typeof QC_PLOT_NAMES)[number]

/** Dash's base name when none is typed. */
export const DEFAULT_PLOT_BASE = 'qc_plots'

/**
 * The drawn chart (QcCharts' `data-qc-chart`) that each Dash figure is: the
 * two charts over time (cumulative sequences, cumulative base pairs), then
 * the two per sample (sequences, base pairs). The titles agree
 * (viewmodels/qc_charts.py CHART_TITLES, in the same order).
 */
export const QC_PLOT_CHART: Record<QcPlotName, string> = {
  cumul_reads: 'cumul-reads',
  cumul_bp: 'cumul-bases',
  batch_reads: 'reads',
  batch_bp: 'bases',
}

/**
 * The four file names, in Dash's order. A base of spaces only is taken as
 * none (Dash would have used the spaces).
 */
export function qcPlotFileNames(base: string, stamp: string): Record<QcPlotName, string> {
  const b = base.trim() || DEFAULT_PLOT_BASE
  return Object.fromEntries(QC_PLOT_NAMES.map((n) => [n, `${b}_${n}_${stamp}.png`])) as Record<QcPlotName, string>
}

const two = (n: number) => String(n).padStart(2, '0')

/** The time stamp of the names, as Dash's strftime("%Y%m%d_%H%M%S"), in local time. */
export function plotStamp(at: Date): string {
  return `${at.getFullYear()}${two(at.getMonth() + 1)}${two(at.getDate())}_${two(at.getHours())}${two(at.getMinutes())}${two(at.getSeconds())}`
}

/** The pause between two of the four downloads (see `saveQcPlots`). */
export const DOWNLOAD_SPACING_MS = 300

/**
 * Make and save the four PNG files from the charts drawn in `charts` (the
 * element that holds QcCharts' chart grid): each chart under its title, with
 * the axis text the page draws and `caption` (what the charts measure) at
 * the foot; a chart not measured is its title and the sentence the page shows
 * in its place. Every image is made before any is saved, so a failure saves
 * none. The files are handed over `DOWNLOAD_SPACING_MS` apart. Returns the
 * names saved, in Dash's order.
 */
export async function saveQcPlots(charts: HTMLElement, base: string, caption: string, at: Date): Promise<string[]> {
  const names = qcPlotFileNames(base, plotStamp(at))
  const figures = QC_PLOT_NAMES.map((n) => {
    const block = charts.querySelector(`[data-qc-chart="${QC_PLOT_CHART[n]}"]`)
    return {
      name: names[n],
      svg: figureForExport({
        title: block?.querySelector('h4')?.textContent ?? '',
        figure: block?.querySelector<HTMLElement>('figure.nm-chart') ?? null,
        note: block?.querySelector('[data-bases-note]')?.textContent ?? undefined,
        caption: caption || undefined,
      }),
    }
  })
  const files: { name: string; blob: Blob }[] = []
  for (const f of figures) files.push({ name: f.name, blob: await svgToPng(f.svg, { scale: 2, background: '#FFFFFF' }) })
  // One download at a time: WebKit (Safari) keeps only the last of several
  // downloads started in one task, so four clicks in a row saved one file.
  for (const [i, f] of files.entries()) {
    if (i > 0) await new Promise((resolve) => window.setTimeout(resolve, DOWNLOAD_SPACING_MS))
    saveBlob(f.blob, f.name)
  }
  return files.map((f) => f.name)
}
