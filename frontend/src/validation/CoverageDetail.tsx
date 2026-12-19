import { VisuallyHidden } from '@mantine/core'
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import type { Ref } from 'react'

import type { ValidationCoverageDetailResponse } from '../api/client'
import { useValidationCoverageDetail } from '../api/queries'
import { BarChart } from '../charts/BarChart'
import { LineChart } from '../charts/LineChart'
import { formatCount } from '../components/format'
import { QueryFrame } from '../components/QueryFrame'
import { coverageInterpretationStyle, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Detail = ValidationCoverageDetailResponse['detail']
type Series = NonNullable<Detail['depth']>

/** A detail without plots (no PAF, every alignment filtered out, a file that could not be read): the API's sentence. */
function DetailNotice({ detail }: { detail: Detail }) {
  const error = detail.state === 'error'
  const s = toneStyle(error ? 'caution' : 'neutral')
  const Icon = error ? IconAlertTriangle : IconInfoCircle
  return (
    <div className="nm-val-notice" data-cov-state={detail.state} data-tone={error ? 'caution' : 'neutral'}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <p role={error ? 'alert' : undefined}>{detail.message}</p>
    </div>
  )
}

/** The statistics in the API's order, each with its tooltip, its label and value as sent. */
function Stats({ detail }: { detail: Detail }) {
  return (
    <div className="nm-val-figures nm-val-cov-stats" data-cov-stats="">
      {detail.stats.map((s) => (
        <div key={s.label} className="nm-val-figure" title={s.tooltip}>
          <small className="nm-val-muted">{s.label}</small>
          <strong className="nm-val-figure-value">{s.value_text}</strong>
        </div>
      ))}
    </div>
  )
}

/**
 * The interpretation sentence the API sends, in the tone of its level:
 * good coverage neutral, partial, low and no coverage cautions (plan 3f
 * ruling 3; Dash draws green and red).
 */
function Interpretation({ detail }: { detail: Detail }) {
  if (!detail.interpretation_text) return null
  const s = coverageInterpretationStyle(detail.interpretation_level)
  return (
    <div className="nm-val-notice" data-interpretation={detail.interpretation_level} data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <s.Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <p>{detail.interpretation_text}</p>
    </div>
  )
}

/** The conserved-region caveat the API sends for confirmation on a short locus, a caution. */
function Caveat({ text }: { text: string }) {
  const s = toneStyle('caution')
  return (
    <div className="nm-val-notice" data-cov-caveat="" data-tone="caution"
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <IconInfoCircle size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <p>{text}</p>
    </div>
  )
}

const points = (series: Series) =>
  series.x.map((x, i) => ({ key: String(i), x, xText: formatCount(x), y: series.y[i] ?? null }))

/** Why a series' points are not rows of its hidden table, in the API's words, for assistive technology. */
function TableNote({ series }: { series: Series }) {
  return series.table_note ? <VisuallyHidden data-cov-table-note="">{series.table_note}</VisuallyHidden> : null
}

/**
 * The depth along the genome: a filled line of the API's points (at most
 * about 5,000; listed as table rows only when the API says so), the
 * stretches the API marks below the threshold (at most 50) as amber bands
 * named by its label with its sentence on how they were joined or capped,
 * the threshold line at the depth applied, and the amplicon zoom as the
 * drawn x-range when sent.
 */
function DepthPlot({ series, depth }: { series: Series; depth: number }) {
  const s = toneStyle('caution')
  return (
    <div className="nm-val-cov-plot" data-cov-plot="depth">
      <h4 className="nm-val-subheading">{series.title}</h4>
      <LineChart
        title={series.title}
        points={points(series)}
        yLabel={series.y_label}
        xLabel={series.x_label}
        filled
        listed={series.listed}
        marked={series.below.map((r) => ({ from: r.start, to: r.end, text: series.below_label }))}
        xRange={series.x_range ? [series.x_range.start, series.x_range.end] : undefined}
        references={series.threshold_label ? [{ axis: 'y', value: depth, label: series.threshold_label }] : []}
      />
      <span className="nm-val-xlabel">{series.x_label}</span>
      <ul className="nm-val-cov-legend" data-cov-legend="">
        <li><span className="nm-val-cov-swatch nm-val-cov-swatch-line" aria-hidden="true" /><span>{WORDS.depthLegend}</span></li>
        {series.below_label ? (
          <li>
            <span className="nm-val-cov-swatch" aria-hidden="true" style={{ background: s.bg, borderColor: s.border }} />
            <span>{series.below_label}</span>
          </li>
        ) : null}
      </ul>
      {series.below_note ? <p className="nm-val-muted" data-cov-below-note="">{series.below_note}</p> : null}
      <TableNote series={series} />
    </div>
  )
}

/** The share of the genome (or of the covered region) at each minimum depth, with the API's title, labels and notes. */
function CumulativePlot({ series }: { series: Series }) {
  return (
    <div className="nm-val-cov-plot" data-cov-plot="cumulative">
      <h4 className="nm-val-subheading">{series.title}</h4>
      <LineChart title={series.title} points={points(series)} yLabel={series.y_label} xLabel={series.x_label} filled
        listed={series.listed} />
      <span className="nm-val-xlabel">{series.x_label}</span>
      {series.note ? <p className="nm-val-muted" data-cov-note="">{series.note}</p> : null}
      <TableNote series={series} />
    </div>
  )
}

/**
 * The histogram of depth over covered positions: a bar per bin the API
 * sends, labelled by its text, the mean line with its label, and the note on
 * what the bins leave out (V16).
 */
function DepthHistogram({ detail }: { detail: Detail }) {
  const bars = detail.histogram_counts.map((n, i) => ({ key: String(i), label: detail.histogram_labels[i] ?? '', value: n }))
  const edges = detail.histogram_edges
  const domain: [number, number] | undefined = edges.length > 1 ? [edges[0], edges[edges.length - 1]] : undefined
  return (
    <div className="nm-val-cov-plot" data-cov-plot="histogram">
      <h4 className="nm-val-subheading">{WORDS.depthHistogramTitle}</h4>
      <BarChart
        title={WORDS.depthHistogramTitle}
        bars={bars}
        yLabel={WORDS.depthHistogramY}
        xLabel={WORDS.depthHistogramX}
        xDomain={domain}
        marker={detail.histogram_mean === null ? undefined : { value: detail.histogram_mean, label: detail.histogram_mean_label }}
      />
      <span className="nm-val-xlabel">{WORDS.depthHistogramX}</span>
      {detail.histogram_note ? <p className="nm-val-muted" data-cov-note="">{detail.histogram_note}</p> : null}
    </div>
  )
}

function DetailBody({ detail }: { detail: Detail }) {
  return (
    <div className="nm-val-detail-body" data-cov-detail-key={detail.key}>
      {detail.reference_text ? <p className="nm-val-muted" data-cov-reference="">{detail.reference_text}</p> : null}
      {detail.horizon_note ? <p className="nm-val-muted" data-horizon-note="">{detail.horizon_note}</p> : null}
      {detail.state !== 'ok' ? <DetailNotice detail={detail} /> : (
        <>
          <Stats detail={detail} />
          <Interpretation detail={detail} />
          {detail.caveat ? <Caveat text={detail.caveat} /> : null}
          {detail.depth ? <DepthPlot series={detail.depth} depth={detail.applied_depth} /> : null}
          <div className="nm-val-cov-plots">
            {detail.cumulative ? <CumulativePlot series={detail.cumulative} /> : null}
            {detail.histogram_counts.length ? <DepthHistogram detail={detail} /> : null}
          </div>
        </>
      )}
    </div>
  )
}

export interface CoverageDetailProps {
  /** The chosen result's key, sample and taxid (from the section's card). */
  resultKey: string
  sample: string
  taxid: number
  /** The region's accessible name: the result's label in the choice. */
  label: string
  /** The query of the view the section applied and the URL's two numbers (validationCoverageDetailQuery). */
  query: string
  /** The region View Coverage scrolls to and focuses. */
  regionRef: Ref<HTMLDivElement>
}

/**
 * The chosen coverage result's plots and statistics, from
 * GET .../{taxid}/coverage: the statistics, the interpretation and the
 * conserved-region caveat as the API words them, the depth plot, the
 * cumulative curve and the histogram, or the API's sentence when there is
 * nothing to draw. Another view, filter or threshold of the same result
 * keeps the previous plots under an "Updating" mark; another result starts
 * from loading. The detail follows the results, the configuration and the
 * sample list (V20), not the run status.
 */
export function CoverageDetail({ resultKey, sample, taxid, label, query, regionRef }: CoverageDetailProps) {
  const answer = useValidationCoverageDetail(sample, taxid, query, true)
  const updating = answer.isPlaceholderData
  return (
    <div
      ref={regionRef}
      data-val-part="coverage-detail"
      data-coverage-key={resultKey}
      className="nm-val-cov-detail"
      role="region"
      aria-label={label}
      aria-busy={updating}
      tabIndex={-1}
    >
      {updating ? <p role="status" className="nm-val-updating">{OWN_WORDS.updating}</p> : null}
      <QueryFrame query={answer} errorText={OWN_WORDS.coverageDetailError} staleMark="compact">
        {(data) => <DetailBody detail={data.detail} />}
      </QueryFrame>
    </div>
  )
}
