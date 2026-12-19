import type { ValidationResponse } from '../api/client'
import { BarChart } from '../charts/BarChart'
import { WORDS } from './words'

type View = ValidationResponse['view']

/**
 * "Match Quality by Species": one bar per BLAST result Python chose for the
 * chart (chart_keys: every result whose mean identity was measured, in the
 * order of the results, up to 100; past that the 100 lowest, with the API's
 * sentence on the rest, chart_remainder_text), labelled by species and sample
 * (the current interface labels by species alone, so two samples' results of
 * one species could not be told apart). A bar carries its minimum to maximum
 * range only when both were measured, and the line at the view's reference
 * identity carries the label the API sends. A bar is a caution when Python
 * says its mean identity is below the line (identity_below_reference); the
 * sentence under the chart states how many are, so colour is not the only
 * signal. A bar's title and the hidden table write the mean and the range in
 * the API's texts (identity_text, identity_range_text). Without a bar, the
 * API's sentence says why.
 */
export function MatchQualityChart({ view }: { view: View }) {
  const byKey = new Map(view.rows.map((r) => [r.key, r]))
  // The results Python chose for the chart, in its order (ruling T9-b): every
  // measured result up to 100, otherwise the 100 lowest mean identities.
  const measured = view.chart_keys.flatMap((key) => {
    const r = byKey.get(key)
    return r !== undefined && r.identity_mean !== null ? [r] : []
  })
  if (measured.length === 0) {
    return <p className="nm-val-chart-empty" data-chart-empty="">{view.identity_chart_empty_text ?? ''}</p>
  }
  const bars = measured.map((r) => ({
    key: r.key,
    label: `${r.species} (${r.sample_id})`,
    value: r.identity_mean,
    tone: r.identity_below_reference === true ? 'caution' as const : 'neutral' as const,
    // Python's identity texts, never the browser's formatting of the numbers.
    text: r.identity_text,
    rangeText: r.identity_range_text,
  }))
  const ranges = measured.map((r) => (r.identity_min !== null && r.identity_max !== null
    ? { low: r.identity_min, high: r.identity_max }
    : null))
  return (
    <div className="nm-val-chart">
      <BarChart
        title={WORDS.chartTitle}
        caption={WORDS.chartTitle}
        yLabel={WORDS.chartY}
        xLabel={WORDS.chartX}
        bars={bars}
        ranges={ranges}
        reference={{ value: view.reference_identity, label: view.reference_label }}
      />
      {view.chart_remainder_text ? (
        <p className="nm-val-muted" data-chart-remainder="">{view.chart_remainder_text}</p>
      ) : null}
      {view.identity_below_reference_text ? (
        <p className="nm-val-below" data-below-reference="">{view.identity_below_reference_text}</p>
      ) : null}
    </div>
  )
}
