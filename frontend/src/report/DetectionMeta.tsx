import type { ReactNode } from 'react'

import type { PathogenReportResponse } from '../api/client'
import { formatCount } from '../components/format'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { OWN_WORDS, WORDS } from './words'

type Report = PathogenReportResponse['report']

function Row({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="nm-report-row">
      <dt>{term}</dt>
      <dd>{children}</dd>
    </div>
  )
}

/**
 * The report's detection metadata, in the order of the current interface:
 * when the report was generated, the name check, the samples that carry the
 * organism (each negative control among them named again with its mark), the
 * total across samples, the lineage, and the confirmatory validation badge
 * the alert card shows. Each text is the API's; a row the report does not
 * carry is left out.
 */
export function DetectionMeta({ report: r }: { report: Report }) {
  const controls = r.samples.filter((s) => s.negative_control)
  return (
    <dl className="nm-report-meta">
      <Row term={OWN_WORDS.reportGenerated}>{r.generated_at_text}</Row>
      {r.taxid_validation_label !== null ? (
        <Row term={WORDS.nameCheck}><span className="nm-report-chip">{r.taxid_validation_label}</span></Row>
      ) : null}
      {r.detected_in_text !== null ? (
        <Row term={WORDS.detectedIn}>
          <span>{r.detected_in_text}</span>
          {controls.map((s) => (
            <span key={s.name} className="nm-report-control">
              <SampleMark text={SAMPLE_WORDS.negativeControl} />
              <span>{WORDS.sampleReads(s.display_name, formatCount(s.reads))}</span>
            </span>
          ))}
        </Row>
      ) : null}
      {r.across_samples_text !== null ? <Row term={WORDS.acrossSamples}>{r.across_samples_text}</Row> : null}
      {r.lineage_text !== null ? <Row term={WORDS.lineage}>{r.lineage_text}</Row> : null}
      {r.gtdb_lineage_text !== null ? <Row term={WORDS.gtdbLineage}>{r.gtdb_lineage_text}</Row> : null}
      {r.validation.length > 0 ? (
        <Row term={OWN_WORDS.validation}>
          {r.validation.map((v) => (
            <span key={`${v.label}|${v.detail}`} className="nm-report-validation">
              <span className="nm-report-chip">{v.label}</span>
              <span>{v.detail}</span>
            </span>
          ))}
        </Row>
      ) : null}
    </dl>
  )
}
