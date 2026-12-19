import { useId } from 'react'

import type { TaxonomyResponse } from '../api/client'
import { PlotlyFigure, type PlotlyFigureProps } from '../charts/PlotlyFigure'
import { qcStateStyle, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type View = TaxonomyResponse['view']

/**
 * A view that is not "ok", in its own words: the message as the API sent it,
 * in the tone and with the icon of its state (the Quality Control page's
 * states: a missing results folder and a sample without output are plain,
 * not measured and a failed build are cautions); a failure is also an alert.
 */
export function TaxonomyStateNotice({ state, message }: { state: Exclude<View['state'], 'ok'>; message: string }) {
  const s = qcStateStyle(state)
  return (
    <p
      className="nm-tax-notice"
      data-view-state={state}
      data-tone={s.tone}
      role={state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span>{message}</span>
    </p>
  )
}

/**
 * What the chart leaves out (a report that could not be read, C2; watched
 * marking unavailable, C4; a watched organism whose rank the levels do not draw,
 * ruling T8-a), as the API words it: a caution, never red, which
 * is kept for watched organisms.
 */
function Notes({ notes }: { notes: readonly string[] }) {
  if (notes.length === 0) return null
  const { Icon, bg, border, fg } = toneStyle('caution')
  return (
    <div className="nm-tax-notes" data-tone="caution" style={{ background: bg, color: fg, borderColor: border }}>
      <Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <ul>
        {notes.map((n) => <li key={n}>{n}</li>)}
      </ul>
    </div>
  )
}

/**
 * The legend the API sends: each item a swatch of its colour and its label.
 * The watched item's label carries the warning glyph and the words "on the
 * watchlist", so colour is never the only cue.
 */
function Legend({ title, items }: { title: string; items: View['legend'] }) {
  const id = useId()
  if (items.length === 0) return null
  return (
    <div className="nm-tax-legend">
      <p id={id} className="nm-tax-legend-title">{title}</p>
      <ul aria-labelledby={id}>
        {items.map((item) => (
          <li key={`${item.label}|${item.color}`} data-watched={item.watched ? 'true' : 'false'}
            className={item.watched ? 'nm-tax-legend-watched' : undefined}>
            <span data-swatch aria-hidden="true" className="nm-tax-swatch" style={{ background: item.color }} />
            {item.label}
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * The chart of one view: its title (the title Dash draws inside the figure)
 * with the caption under it, the notes, the figure drawn as it is sent, and
 * the legend; or the empty text when nothing is left to draw, or the view's
 * state. While the chart of new settings is requested (`updating`), the
 * previous chart stays under an "Updating" mark.
 */
export function TaxonomyChart({ view, updating }: { view: View; updating: boolean }) {
  const titleId = useId()
  if (view.state !== 'ok') {
    return (
      <div className="nm-tax-chart">
        <TaxonomyStateNotice state={view.state} message={view.message} />
        <Notes notes={view.notes} />
      </div>
    )
  }
  return (
    <section className="nm-tax-chart" aria-labelledby={titleId}>
      <div className="nm-tax-chart-head">
        <h3 id={titleId}>{WORDS.chartTitle}</h3>
        {/* Outside the busy part: a live region inside a busy element is not announced. */}
        <span role="status" className={updating ? 'nm-tax-updating' : undefined}>{updating ? OWN_WORDS.updating : ''}</span>
      </div>
      <div className="nm-tax-chart-body" aria-busy={updating}>
        {view.figure === null ? (
          <>
            <p className="nm-tax-empty">{view.empty_text}</p>
            <Notes notes={view.notes} />
          </>
        ) : (
          <>
            <p className="nm-tax-caption">{view.caption}</p>
            <Notes notes={view.notes} />
            <PlotlyFigure
              figure={view.figure as PlotlyFigureProps['figure']}
              title={WORDS.chartTitle}
              className="nm-tax-figure"
            />
            <Legend title={view.legend_title} items={view.legend} />
          </>
        )}
      </div>
    </section>
  )
}
