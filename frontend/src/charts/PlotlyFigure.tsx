// A plotly figure built in Python, drawn as it is sent. The wrapper changes
// no trace: it makes the paper and plot backgrounds transparent and sets the
// layout's font colour to the theme's text colour (plan 3d, ruling 2), and
// sets the configuration of Dash's taxonomy graph (CHART_CONFIG in
// app/utils/plotly_theme.py with the graph's own image options in
// app/layouts/classification_layout.py). plotly.js is loaded on first use
// from its own chunk (plotly.ts).

import { useComputedColorScheme } from '@mantine/core'
import type { PlotlyCore } from 'plotly.js/lib/core'
import { useEffect, useRef, useState } from 'react'

import { tokens } from '../theme/tokens'
import { placeSankeyLabels } from './sankeyLabels'

export interface PlotlyFigureProps {
  /** plotly figure JSON: what plotly.io.to_json writes, parsed. */
  figure: { data: unknown[]; layout: Record<string, unknown> }
  /** The figure's accessible name. */
  title: string
  className?: string
  /** Called after each draw of a figure, once its labels are placed. */
  onDrawn?: () => void
}

const TRANSPARENT = 'rgba(0,0,0,0)'

// Dash's CHART_CONFIG with the taxonomy graph's toImageButtonOptions. The
// download button writes an image in the browser and nothing on the server.
const CONFIG = {
  displayModeBar: true,
  modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d'],
  displaylogo: false,
  responsive: true,
  toImageButtonOptions: {
    format: 'svg', filename: 'taxonomy_visualization', height: 800, width: 1200, scale: 2,
  },
}

const FAILED = 'The figure could not be drawn.'

// plotly moves the Sankey's nodes to their new positions by a 500 ms
// transition that starts after it reports the draw (plotly_afterplot), so
// labels placed at that moment use the old positions on a redraw. They are
// placed again once the transition has ended.
const TRANSITION_END_MS = 550

let loading: Promise<PlotlyCore> | null = null

/** The partial bundle, imported once and shared by every figure; a failed import is tried again. */
function loadPlotly(): Promise<PlotlyCore> {
  loading ??= import('./plotly').then((m) => m.default).catch((err: unknown) => {
    loading = null
    throw err
  })
  return loading
}

/** A copy of the layout with the transparent backgrounds and the theme's font colour. */
function themedLayout(layout: Record<string, unknown>, color: string): Record<string, unknown> {
  const copy = structuredClone(layout)
  const font = copy.font !== null && typeof copy.font === 'object' ? copy.font as Record<string, unknown> : {}
  return { ...copy, paper_bgcolor: TRANSPARENT, plot_bgcolor: TRANSPARENT, font: { ...font, color } }
}

export function PlotlyFigure({ figure, title, className, onDrawn }: PlotlyFigureProps) {
  const root = useRef<HTMLDivElement>(null)
  const scheme = useComputedColorScheme('light', { getInitialValueInEffect: false })
  const textColor = tokens.color[scheme].text
  const [plotly, setPlotly] = useState<PlotlyCore | null>(null)
  const [failed, setFailed] = useState(false)
  const drawnCallback = useRef(onDrawn)
  const listening = useRef(false)
  const drawn = useRef(false)
  const late = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(() => {
    drawnCallback.current = onDrawn
  }, [onDrawn])

  useEffect(() => {
    let live = true
    loadPlotly().then(
      (p) => { if (live) setPlotly(() => p) },
      (err: unknown) => {
        console.error('plotly.js could not be loaded', err)
        if (live) setFailed(true)
      },
    )
    return () => { live = false }
  }, [])

  // Resized with its container; purged when the component goes.
  useEffect(() => {
    const el = root.current
    if (plotly === null || el === null) return
    let width = el.clientWidth
    const observer = new ResizeObserver(() => {
      if (!drawn.current || el.clientWidth === width) return
      width = el.clientWidth
      // plotly rejects a resize of a hidden element; the next draw sizes it.
      plotly.Plots.resize(el).catch(() => {})
    })
    observer.observe(el)
    return () => {
      clearTimeout(late.current)
      observer.disconnect()
      plotly.purge(el)
      listening.current = false
      drawn.current = false
    }
  }, [plotly])

  useEffect(() => {
    const el = root.current
    if (plotly === null || el === null) return
    let live = true
    clearTimeout(late.current)          // a new draw places its own labels
    plotly.react(el, structuredClone(figure.data), themedLayout(figure.layout, textColor), CONFIG).then(
      (gd) => {
        if (!live) return
        if (!listening.current) {
          gd.on('plotly_afterplot', () => {
            placeSankeyLabels(el)
            clearTimeout(late.current)
            late.current = setTimeout(() => placeSankeyLabels(el), TRANSITION_END_MS)
          })
          listening.current = true
        }
        // The first draw's plotly_afterplot may come before the listener.
        placeSankeyLabels(el)
        drawn.current = true
        setFailed(false)
        drawnCallback.current?.()
      },
      (err: unknown) => {
        if (!live) return
        console.error('plotly.js could not draw the figure', err)
        setFailed(true)
      },
    )
    return () => { live = false }
  }, [plotly, figure, textColor])

  const height = typeof figure.layout.height === 'number' ? figure.layout.height : undefined
  return (
    <figure className={className} aria-label={title} style={{ margin: 0 }}>
      <div ref={root} data-plotly-root style={{ minHeight: failed ? undefined : height }} />
      {failed ? <p role="alert">{FAILED}</p> : null}
    </figure>
  )
}
