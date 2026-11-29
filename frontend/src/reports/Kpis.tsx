import type { components } from '../api/schema'

type Kpi = components['schemas']['KpiView']

/**
 * A row of figures, each its label and the text the API sent ("--" when it
 * holds no number; never a 0 made here). A figure the pipeline estimated
 * carries the estimate note as its title, as in the current interface.
 */
export function KpiRow({ kpis, estimateNote }: { kpis: readonly Kpi[]; estimateNote?: string }) {
  return (
    <div className="nm-rep-kpis">
      {kpis.map((k) => (
        <div
          key={k.key}
          className="nm-rep-kpi"
          data-kpi={k.key}
          data-estimated={k.estimated ? '' : undefined}
          title={k.estimated && estimateNote ? estimateNote : undefined}
        >
          <p className="nm-rep-kpi-value">{k.text}</p>
          <p className="nm-rep-kpi-label">{k.label}</p>
        </div>
      ))}
    </div>
  )
}
