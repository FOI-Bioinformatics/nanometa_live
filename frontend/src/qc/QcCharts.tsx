import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'

import type { QcChartsResponse } from '../api/client'
import { useQcCharts } from '../api/queries'
import { BarChart } from '../charts/BarChart'
import { LineChart } from '../charts/LineChart'
import { QueryFrame } from '../components/QueryFrame'
import { qcSectionStateStyle } from '../theme/tone'
import { ExportPlots } from './ExportPlots'
import { saveQcPlots } from './plotFiles'
import { OWN_WORDS, WORDS } from './words'

type Charts = QcChartsResponse['charts']

/** One chart under its title. */
function ChartBlock({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <div className="nm-qc-chart" data-qc-chart={id}>
      <h4>{title}</h4>
      {children}
    </div>
  )
}

/**
 * A base-pair chart whose bases were not measured (correction C1): the
 * sentence the API sends in place of the chart, with no bar, line or zero
 * drawn.
 */
function NotMeasured({ note }: { note: string }) {
  return <p className="nm-qc-chart-note" data-bases-note="">{note}</p>
}

/**
 * The four charts of the current interface, from the series sent: the two
 * cumulative charts with one point per sample at its file time, the two per
 * sample with one bar per sample, labelled by its display name. The API's
 * caption (C6: the source, that the charts cover all samples, and what a
 * point is) is stated once, above the four. When the API says why base pairs
 * were not measured, the two base-pair charts state that instead (C1).
 */
function ChartGrid({ charts }: { charts: Charts }) {
  const { caption, bases_note: basesNote } = charts
  // A point is keyed by its sample and named by the sample's display name (the
  // bars carry one per sample) beside its time: two samples may share a file time.
  const names = new Map(charts.bars.map((b) => [b.sample, b.display_name]))
  const cumul = (pick: (p: Charts['points'][number]) => number | null) =>
    charts.points.map((p) => ({ key: p.sample, label: names.get(p.sample) ?? p.sample, x: p.at, xText: p.at_text, y: pick(p) }))
  const bars = (pick: (b: Charts['bars'][number]) => number | null) =>
    charts.bars.map((b) => ({ key: b.sample, label: b.display_name, value: pick(b) }))
  return (
    <>
      {caption ? <p className="nm-qc-chart-caption">{caption}</p> : null}
      <div className="nm-qc-chart-grid">
        <ChartBlock id="cumul-reads" title={WORDS.chartCumulReads}>
          <LineChart title={WORDS.chartCumulReads} points={cumul((p) => p.cumul_reads)}
            yLabel={WORDS.axisCumulReads} xLabel={WORDS.axisTime} />
        </ChartBlock>
        <ChartBlock id="cumul-bases" title={WORDS.chartCumulBases}>
          {basesNote !== null ? <NotMeasured note={basesNote} /> : (
            <LineChart title={WORDS.chartCumulBases} points={cumul((p) => p.cumul_bases)}
              yLabel={WORDS.axisCumulBases} xLabel={WORDS.axisTime} />
          )}
        </ChartBlock>
        <ChartBlock id="reads" title={WORDS.chartReads}>
          <BarChart title={WORDS.chartReads} bars={bars((b) => b.reads)}
            yLabel={WORDS.axisReads} xLabel={WORDS.axisSample} />
        </ChartBlock>
        <ChartBlock id="bases" title={WORDS.chartBases}>
          {basesNote !== null ? <NotMeasured note={basesNote} /> : (
            <BarChart title={WORDS.chartBases} bars={bars((b) => b.bases)}
              yLabel={WORDS.axisBases} xLabel={WORDS.axisSample} />
          )}
        </ChartBlock>
      </div>
    </>
  )
}

/** A chart set with nothing to draw, in the words the API sent; a failed build is an alert. */
function ChartsNotice({ charts }: { charts: Charts }) {
  const s = qcSectionStateStyle(charts.state)
  return (
    <p
      className="nm-qc-notice"
      data-view-state={charts.state}
      data-tone={s.tone}
      role={charts.state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span>{charts.message}</span>
    </p>
  )
}

/** An Export Plots request: the base the operator typed. One object per press. */
type ExportRequest = { base: string }

/** What an Export Plots press came to, stated below the section's title. */
type ExportOutcome =
  | { kind: 'saved'; names: string[] }
  | { kind: 'said'; text: string }
  | { kind: 'failed'; text: string }

function outcomeText(outcome: ExportOutcome | null, busy: boolean): string {
  if (busy) return OWN_WORDS.plotsSaving
  if (outcome === null) return ''
  if (outcome.kind === 'saved') return `${OWN_WORDS.plotsSaved} ${outcome.names.join(', ')}`
  return outcome.text
}

/**
 * The open section: mounting it is what requests GET /qc/charts. An Export
 * Plots request is carried out once the charts are drawn: from the charts
 * as drawn when the answer holds charts, else the answer's own words (or the
 * request's failure) are the outcome.
 */
function ChartsBody({ request, onDone }: { request: ExportRequest | null; onDone: (outcome: ExportOutcome) => void }) {
  const query = useQcCharts()
  const drawn = useRef<HTMLDivElement>(null)
  const started = useRef<ExportRequest | null>(null)
  useEffect(() => {
    if (request === null || started.current === request) return
    const data = query.data
    if (data === undefined) {
      if (query.isError) {
        started.current = request
        onDone({ kind: 'failed', text: `${WORDS.exportFailed}${OWN_WORDS.chartsError}` })
      }
      return
    }
    const element = drawn.current
    if (element === null) return
    started.current = request
    if (data.charts.state !== 'ok') {
      onDone({ kind: 'said', text: data.charts.message })
      return
    }
    saveQcPlots(element, request.base, data.charts.caption, new Date()).then(
      (names) => onDone({ kind: 'saved', names }),
      (e: unknown) => onDone({ kind: 'failed', text: `${WORDS.exportFailed}${e instanceof Error ? e.message : String(e)}` }),
    )
  }, [request, query.data, query.isError, onDone])
  return (
    <>
      <h3 className="nm-qc-chart-heading">{WORDS.chartsHeading}</h3>
      <p className="nm-qc-lead">{WORDS.chartsLead}</p>
      <div ref={drawn} className="nm-qc-chart-set">
        <QueryFrame query={query} errorText={OWN_WORDS.chartsError}>
          {(d) => (d.charts.state === 'ok' ? <ChartGrid charts={d.charts} /> : <ChartsNotice charts={d.charts} />)}
        </QueryFrame>
      </div>
    </>
  )
}

/**
 * The processing charts: a closed section, as in the current interface,
 * whose content (and its request) exists only while it is open. The answer
 * is kept, so opening it again draws it without a new request until an event
 * marks it stale. The charts cover the whole run, whatever sample is selected.
 *
 * Export Plots, beside the title, saves the four charts as PNG files made in
 * the browser from the charts as drawn (plan 4c, D7), named as Dash names
 * them. The charts are drawn only while the section is open, so the export
 * opens it first. Closing the section before the charts arrive drops the
 * request. `exportPlots` false leaves Export Plots out: the catalogue's
 * charts are example data, and a PNG of them would carry no example mark.
 */
export function QcCharts({ exportPlots = true }: { exportPlots?: boolean } = {}) {
  const [open, setOpen] = useState(false)
  const [request, setRequest] = useState<ExportRequest | null>(null)
  const [outcome, setOutcome] = useState<ExportOutcome | null>(null)
  const buttonId = useId()
  const panelId = useId()
  const Chevron = open ? IconChevronDown : IconChevronRight
  const onDone = useCallback((o: ExportOutcome) => {
    setRequest(null)
    setOutcome(o)
  }, [])
  const onExport = useCallback((base: string) => {
    setOutcome(null)
    setRequest({ base })
    setOpen(true)
  }, [])
  return (
    <section className="nm-qc-disclosure">
      <div className="nm-qc-disclosure-head">
        <h2 className="nm-qc-disclosure-heading">
          <button
            type="button"
            id={buttonId}
            aria-expanded={open}
            aria-controls={open ? panelId : undefined}
            onClick={() => {
              if (open) setRequest(null)
              setOpen((o) => !o)
            }}
          >
            <Chevron size={16} aria-hidden="true" />
            <span>{WORDS.chartsTitle}</span>
          </button>
        </h2>
        {exportPlots ? <div className="nm-qc-plots-export"><ExportPlots busy={request !== null} onExport={onExport} /></div> : null}
      </div>
      {exportPlots ? <p role="status" className="nm-qc-plots-status">{outcomeText(outcome, request !== null)}</p> : null}
      {open ? (
        <div id={panelId} role="region" aria-labelledby={buttonId} className="nm-qc-disclosure-body">
          <ChartsBody request={request} onDone={onDone} />
        </div>
      ) : null}
    </section>
  )
}
