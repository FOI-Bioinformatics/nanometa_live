import { IconAlertTriangle, IconShieldOff } from '@tabler/icons-react'
import { useId } from 'react'

import type { ValidationResponse } from '../api/client'
import {
  toneStyle, validationBlastStateStyle, validationDiagnosisStyle, validationStatusStyle,
} from '../theme/tone'
import { WORDS } from './words'

type View = ValidationResponse['view']
type Diagnosis = NonNullable<View['diagnosis']>

/**
 * Why there are no results: the diagnosis's title, headline and detail as
 * the API sends them, in the tone of its severity and with the icon of its
 * code. Dash shows the same diagnosis twice (an alert in the summary and the
 * empty-state panel); it is said once here.
 */
export function DiagnosisNotice({ diagnosis }: { diagnosis: Diagnosis }) {
  const s = validationDiagnosisStyle(diagnosis.code, diagnosis.severity)
  return (
    <div
      className="nm-val-notice"
      data-diagnosis={diagnosis.code}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <p className="nm-val-notice-title"><strong>{diagnosis.title}</strong></p>
        <p>{diagnosis.headline}</p>
        {diagnosis.detail ? <p className="nm-val-notice-detail">{diagnosis.detail}</p> : null}
      </div>
    </div>
  )
}

/** The BLAST section without a BLAST result: the title and sentence the API sends. */
function BlastStateNotice({ state, title, message }: {
  state: Exclude<View['blast_state'], 'results'>
  title: string
  message: string
}) {
  const s = validationBlastStateStyle(state)
  return (
    <div
      className="nm-val-notice"
      data-blast-state={state}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <p className="nm-val-notice-title"><strong>{title}</strong></p>
        <p>{message}</p>
      </div>
    </div>
  )
}

/** A failed read of the validation results: the view's message, a caution and an alert. */
export function ErrorNotice({ message }: { message: string }) {
  const s = toneStyle('caution')
  return (
    <div className="nm-val-notice" data-tone="caution" style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <IconAlertTriangle size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <p role="alert">{message}</p>
    </div>
  )
}

const COUNTS = [
  { status: 'confirmed', label: WORDS.confirmed },
  { status: 'partial', label: WORDS.partial },
  { status: 'low', label: WORDS.low },
  { status: 'no_data', label: WORDS.noData },
] as const

/**
 * The summary of one method class's results (the BLAST results here, the
 * coverage results on the Genome Coverage sub-tab): the four status counts, the failure
 * line when a check failed, the checks and species line (correction V1) and
 * the reads line, each as the API words it. The counts are told by their
 * words; none is green or red (ruling 4).
 */
export function SummaryCard({ summary }: { summary: View['blast'] }) {
  const titleId = useId()
  const failed = validationStatusStyle('failed')
  return (
    <section className="nm-val-summary" aria-labelledby={titleId}>
      <h3 id={titleId} className="nm-val-section-title">{WORDS.summaryTitle}</h3>
      <div className="nm-val-counts">
        {COUNTS.map(({ status, label }) => {
          const s = validationStatusStyle(status)
          return (
            <div key={status} className="nm-val-count" data-count={status} data-tone={s.tone}>
              <span className="nm-val-count-value" style={{ color: s.fg }}>{summary[status]}</span>
              <small className="nm-val-muted">{label}</small>
            </div>
          )
        })}
      </div>
      {summary.failed_text ? (
        <p className="nm-val-failed" data-failed data-tone={failed.tone} style={{ color: failed.fg }}>
          <IconShieldOff size={16} aria-hidden="true" style={{ flex: 'none' }} />
          <span>{summary.failed_text}</span>
        </p>
      ) : null}
      <hr className="nm-val-rule" />
      <div className="nm-val-summary-lines">
        <span>{summary.checks_text}</span>
        <span>{summary.reads_text}</span>
      </div>
    </section>
  )
}

/**
 * The summary place of the BLAST section, by the view's state: a failed
 * read, a diagnosis, the BLAST state's sentence when no BLAST result exists
 * (BLAST Not Run, No BLAST Results, a sample without results, V5), or the
 * summary of the results.
 */
export function BlastSummary({ view }: { view: View }) {
  if (view.state === 'error') return <ErrorNotice message={view.message} />
  if (view.state === 'diagnostic' && view.diagnosis !== null) return <DiagnosisNotice diagnosis={view.diagnosis} />
  if (view.blast_state !== 'results') {
    return <BlastStateNotice state={view.blast_state} title={view.blast_title ?? ''} message={view.blast_message ?? view.message} />
  }
  return <SummaryCard summary={view.blast} />
}
