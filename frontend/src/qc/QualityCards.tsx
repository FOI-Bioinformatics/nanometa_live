import { VisuallyHidden } from '@mantine/core'
import { IconArrowDown, IconArrowUp, IconGauge, IconInfoCircle, IconRuler2 } from '@tabler/icons-react'
import { useId, type ReactNode } from 'react'

import type { QcResponse } from '../api/client'
import { Sparkline } from '../charts/Sparkline'
import { qcLevelStyle, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type View = QcResponse['view']
type Banded = NonNullable<View['base_quality']>['q20']
type ReadSet = NonNullable<View['base_quality']>['read_set']

/** The scale and the reference lines of the quality curve, as the current interface draws them. */
const CURVE_MAX = 45
const CURVE_REFS = [{ y: 20, label: WORDS.refQ20 }, { y: 30, label: WORDS.refQ30 }] as const

/** A figure with its band: the level's icon, the text and the band word, as sent. */
function BandedMetric({ name, title, qualifier, banded, bar = false }: {
  name: string
  title: string
  qualifier?: string
  banded: Banded
  bar?: boolean
}) {
  const s = qcLevelStyle(banded.level)
  return (
    <div className="nm-qc-metric" data-qc-metric={name} data-level={banded.level} data-tone={s.tone}>
      <div className="nm-qc-metric-title">
        {title}
        {qualifier ? <span className="nm-qc-qualifier">{qualifier}</span> : null}
      </div>
      <div className="nm-qc-metric-value" style={{ color: s.fg }}>
        <s.Icon size={14} aria-hidden="true" />
        <span>{banded.text}</span>
      </div>
      {bar ? (
        <div className="nm-qc-bar" aria-hidden="true">
          <div style={{ width: `${Math.min(100, Math.max(0, banded.value ?? 0))}%`, background: s.border }} />
        </div>
      ) : null}
      <div className="nm-qc-band" style={{ color: s.fg }}>{banded.label}</div>
    </div>
  )
}

/** The reads a SeqKit-fed card describes and, when Kraken2 counted another set, the line that says so. */
function ReadSetNote({ note }: { note: ReadSet }) {
  if (note === null) return null
  const caution = toneStyle('caution')
  return (
    <div className="nm-qc-readset">
      <p className="nm-qc-readset-caption">{note.caption}</p>
      {note.mismatch ? (
        <p className="nm-qc-readset-mismatch" data-qc-mismatch="" data-tone="caution" style={{ color: caution.fg }}>
          <caution.Icon size={14} aria-hidden="true" style={{ flex: 'none' }} />
          <span>{note.mismatch}</span>
        </p>
      ) : null}
    </div>
  )
}

/** A card's left accent: the name drawn into `data-accent` and the border colour. */
type Accent = { name: string; border: string }

function Card({ title, question, icon, accent, children }: {
  title: string
  question: string
  icon: ReactNode
  accent?: Accent
  children: ReactNode
}) {
  const id = useId()
  return (
    <section
      className="nm-qc-card"
      aria-labelledby={id}
      data-accent={accent?.name}
      style={accent === undefined ? undefined : { borderLeftColor: accent.border }}
    >
      <div className="nm-qc-card-heading">
        {icon}
        <h3 id={id}>{title}</h3>
        <span className="nm-qc-qualifier">{question}</span>
      </div>
      {children}
    </section>
  )
}

/**
 * The Read Statistics card's accent: the informational tone whatever the
 * values, as the current interface draws it (its info blue; the card states
 * no severity). Blue is not a reserved colour.
 */
const READ_STATISTICS_ACCENT: Accent = { name: 'info', border: toneStyle('info').border }

function EmptyCard({ title, question, icon, emptyTitle, emptyMessage }: {
  title: string
  question: string
  icon: ReactNode
  emptyTitle: string
  emptyMessage: string
}) {
  return (
    <Card title={title} question={question} icon={icon}>
      <p className="nm-qc-card-empty"><strong>{emptyTitle}</strong> {emptyMessage}</p>
    </Card>
  )
}

function BaseQualityCard({ bq }: { bq: View['base_quality'] }) {
  const icon = <IconGauge size={18} aria-hidden="true" />
  if (bq === null) {
    return <EmptyCard title={WORDS.baseQuality} question={WORDS.baseQualityQuestion} icon={icon}
      emptyTitle={WORDS.noBaseQualityTitle} emptyMessage={WORDS.noBaseQualityMessage} />
  }
  return (
    <Card title={WORDS.baseQuality} question={WORDS.baseQualityQuestion} icon={icon}
      accent={{ name: bq.accent, border: qcLevelStyle(bq.accent).border }}>
      <div className="nm-qc-metrics">
        <BandedMetric name="q20" title={WORDS.q20} qualifier={WORDS.q20Accuracy} banded={bq.q20} bar />
        <BandedMetric name="q30" title={WORDS.q30} qualifier={WORDS.q30Accuracy} banded={bq.q30} bar />
        <div className="nm-qc-metric" data-qc-metric="total">
          <div className="nm-qc-metric-title">{WORDS.totalBases}</div>
          <div className="nm-qc-metric-value">{bq.total_bases_text}</div>
          <div className="nm-qc-band">{bq.total_bases_detail}</div>
        </div>
      </div>
      {bq.curve.length > 0 ? (
        <div className="nm-qc-curve"><Sparkline values={bq.curve} refs={CURVE_REFS} max={CURVE_MAX} /></div>
      ) : bq.curve_note ? (
        <p className="nm-qc-curve-note">
          <IconInfoCircle size={14} aria-hidden="true" style={{ flex: 'none' }} />
          <span>{bq.curve_note}</span>
        </p>
      ) : null}
      <ReadSetNote note={bq.read_set} />
    </Card>
  )
}

function ReadStatisticsCard({ rs }: { rs: View['read_statistics'] }) {
  const icon = <IconRuler2 size={18} aria-hidden="true" />
  if (rs === null) {
    return <EmptyCard title={WORDS.readStatistics} question={WORDS.readStatisticsQuestion} icon={icon}
      emptyTitle={WORDS.noReadStatisticsTitle} emptyMessage={WORDS.noReadStatisticsMessage} />
  }
  const change = rs.length_change_pct
  const Arrow = change !== null && change < 0 ? IconArrowDown : IconArrowUp
  return (
    <Card title={WORDS.readStatistics} question={WORDS.readStatisticsQuestion} icon={icon} accent={READ_STATISTICS_ACCENT}>
      <div className="nm-qc-metrics">
        <div className="nm-qc-metric" data-qc-metric="mean">
          <div className="nm-qc-metric-title">{WORDS.meanLength}</div>
          <div className="nm-qc-metric-value">{rs.mean_length_text}</div>
          {change !== null && rs.length_change_text ? (
            <div className="nm-qc-band">
              <Arrow size={12} aria-hidden="true" />
              <span>{rs.length_change_text}</span>
              <VisuallyHidden>{change < 0 ? OWN_WORDS.shorterThanRaw : OWN_WORDS.longerThanRaw}</VisuallyHidden>
            </div>
          ) : (
            <div className="nm-qc-band">{rs.mean_length_detail}</div>
          )}
        </div>
        <BandedMetric name="n50" title={WORDS.n50} qualifier={WORDS.n50Metric} banded={rs.n50} />
        <BandedMetric name="gc" title={WORDS.gcContent} banded={rs.gc} />
      </div>
      <ReadSetNote note={rs.read_set} />
    </Card>
  )
}

/**
 * The heading "After filtering" with the source the API names beside it,
 * and the Base Quality and Read Statistics cards. Every figure, band word
 * and note is the API's; a band is told by its word and icon, never by green
 * or red; the Base Quality card's accent is its own level as sent, the Read
 * Statistics card's the informational tone, as in the current interface. The
 * quality curve is drawn only when the API sends one (fastp). A card the
 * view holds no data for shows the empty state of the current interface.
 */
export function QualityCards({ view }: { view: View }) {
  const headingId = useId()
  return (
    <section className="nm-qc-cards" aria-labelledby={headingId}>
      <h2 id={headingId} className="nm-qc-heading">
        {WORDS.afterFiltering}
        {view.after_filtering_heading ? <span className="nm-qc-qualifier"> {view.after_filtering_heading}</span> : null}
      </h2>
      <div className="nm-qc-card-row">
        <BaseQualityCard bq={view.base_quality} />
        <ReadStatisticsCard rs={view.read_statistics} />
      </div>
    </section>
  )
}
