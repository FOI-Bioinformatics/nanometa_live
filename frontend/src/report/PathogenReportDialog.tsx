import { Button, Modal } from '@mantine/core'
import { IconExclamationCircle, IconFileText, IconPrinter, IconShieldCheck } from '@tabler/icons-react'
import { Link } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { ApiError, type PathogenReportResponse } from '../api/client'
import { isGone, usePathogenReport } from '../api/queries'
import { formatCount } from '../components/format'
import { QueryFrame } from '../components/QueryFrame'
import { StateFrame } from '../components/StateFrame'
import { AcknowledgeNotices, Acknowledgement } from '../dashboard/Acknowledgement'
import { readSupportStyle, reportToneStyle } from '../theme/tone'
import { toValidation } from '../validation/resultLink'
import { DetectionMeta } from './DetectionMeta'
import type { Opening } from './opening'
import { ReferenceLinks } from './ReferenceLinks'
import { OWN_WORDS, WORDS } from './words'
import './report.css'

export interface PathogenReportDialogProps {
  /** The opening to show; null: the dialog is closed. */
  opening: Opening | null
  /** The selected sample; undefined: All Samples. */
  sample: string | undefined
  onClose: () => void
}

/**
 * The Pathogen Report, in the order of the current interface: the threat
 * banner, the organism with its category and biosafety level beside the
 * read count, the detection details, the recommended action, the notes with
 * the detection metadata, and the references; for an organism of the
 * verdict's ACTION REQUIRED, the reads its alert counts (in all samples, also
 * when the report is one sample's), its acknowledgement and the button the
 * server offers; then View in Validation, Print Report and Close.
 * Every text is the API's (report/words.ts holds the fixed labels). The
 * dialog is modal: focus stays inside it, Escape closes it, and focus returns
 * to the control that opened it. Printing prints the dialog alone
 * (report.css). View in Validation is a link: it leaves the dialog with the
 * page, for the Validation page with the sample in view and the result the
 * report names selected.
 */
export function PathogenReportDialog({ opening, sample, onClose }: PathogenReportDialogProps) {
  // The opening shown: the current one, or after a close the last one until
  // the close animation has ended, so the dialog does not empty as it fades.
  const [shown, setShown] = useState<Opening | null>(opening)
  if (opening !== null && (shown === null || shown.kind !== opening.kind || shown.key !== opening.key)) {
    setShown(opening)
  }
  return (
    <Modal
      opened={opening !== null}
      onClose={onClose}
      onExitTransitionEnd={() => setShown(null)}
      size="lg"
      withCloseButton={false}
      title={<span className="nm-report-title"><IconFileText size={20} aria-hidden="true" />{WORDS.title}</span>}
      classNames={{ root: 'nm-report-root', inner: 'nm-report-inner', overlay: 'nm-report-overlay', content: 'nm-report-print' }}
    >
      {shown !== null ? <PathogenReportBody opening={shown} sample={sample} /> : null}
      <AcknowledgeNotices place="report" />
      <div className="nm-report-actions">
        {shown !== null ? <ValidationLink opening={shown} sample={sample} /> : null}
        <Button variant="default" leftSection={<IconPrinter size={16} aria-hidden="true" />} onClick={() => window.print()}>
          {WORDS.printReport}
        </Button>
        <Button variant="default" onClick={onClose}>{WORDS.close}</Button>
      </div>
    </Modal>
  )
}

/** The way to the Validation page; before the report is in, or without a result there, to the page for the sample. */
function ValidationLink({ opening, sample }: { opening: Opening; sample: string | undefined }) {
  const result = usePathogenReport(opening, sample).data?.report.result ?? null
  return (
    <Link {...toValidation(sample, result)} className="nm-report-validation">
      <IconShieldCheck size={16} aria-hidden="true" />
      {WORDS.goToValidation}
    </Link>
  )
}

/**
 * The dialog's content for one opening, in the states of its query; also
 * drawn alone, outside a dialog, by the catalogue.
 */
export function PathogenReportBody({ opening, sample }: { opening: Opening; sample: string | undefined }) {
  const query = usePathogenReport(opening, sample)
  if (query.data === undefined && isGone(query.error)) {
    // The view this control belongs to no longer shows the number: the
    // server's sentence says which, and asking again cannot change it.
    const detail = query.error instanceof ApiError ? query.error.detail : null
    return <StateFrame state="error" errorText={detail ?? OWN_WORDS.gone}>{null}</StateFrame>
  }
  return (
    <QueryFrame query={query} errorText={OWN_WORDS.loadError}>
      {(data) => <ReportContent data={data} />}
    </QueryFrame>
  )
}

function ReportContent({ data }: { data: PathogenReportResponse }) {
  const r = data.report
  const level = reportToneStyle(r.tone)
  const support = readSupportStyle(r.read_support)
  const nameId = useId()
  const detailsId = useId()
  const actionId = useId()
  const notesId = useId()
  const tone = (s: { bg: string; border: string; fg: string }) => ({ background: s.bg, borderColor: s.border, color: s.fg })
  return (
    <div className="nm-report">
      <div className="nm-report-threat" data-tone={level.tone} style={tone(level)}>
        <level.Icon size={20} aria-hidden="true" />
        <div>
          <strong title={r.threat_meaning === '' ? undefined : r.threat_meaning}>{r.threat_label}</strong>
          {r.threat_meaning !== '' ? <p>{r.threat_meaning}</p> : null}
        </div>
      </div>

      <div className="nm-report-head">
        <div className="nm-report-organism">
          <h3 id={nameId} className="nm-report-name">{r.name}</h3>
          {r.common_name !== '' ? <p className="nm-report-common">{r.common_name}</p> : null}
          {r.annotation !== '' ? <p className="nm-report-annotation">{r.annotation}</p> : null}
          <p className="nm-report-chips">
            <span className="nm-report-chip">{r.category}</span>
            <span className="nm-report-chip" title={WORDS.bslTitle}>{r.bsl}</span>
          </p>
        </div>
        <div className="nm-report-reads">
          <span className="nm-report-count">{r.reads === null ? WORDS.notAvailable : formatCount(r.reads)}</span>
          <span>{WORDS.sequencesDetected}</span>
          <span className="nm-report-sample">{OWN_WORDS.sampleOf(data.sample)}</span>
        </div>
      </div>

      <section className="nm-report-section" aria-labelledby={detailsId}>
        <h3 id={detailsId} className="nm-report-heading">{WORDS.detectionDetails}</h3>
        <dl className="nm-report-details">
          <div><dt>{WORDS.abundance}</dt><dd>{r.abundance_text}</dd></div>
          <div>
            <dt title={r.read_support_tooltip}>{WORDS.readSupport}</dt>
            <dd>
              <span className="nm-report-support" data-read-support={r.read_support} data-tone={support.tone} style={tone(support)}>
                <support.Icon size={14} aria-hidden="true" />
                {r.read_support_label}
              </span>
            </dd>
          </div>
          <div><dt>{WORDS.taxonomyId}</dt><dd>{r.shown_taxid === null ? WORDS.notAvailable : r.shown_taxid}</dd></div>
        </dl>
      </section>

      {r.action !== null ? (
        <section className="nm-report-action" aria-labelledby={actionId} data-tone={level.tone} style={tone(level)}>
          <h3 id={actionId} className="nm-report-heading">
            <IconExclamationCircle size={18} aria-hidden="true" />
            {WORDS.recommendedAction}
          </h3>
          <p>{r.action}</p>
        </section>
      ) : null}

      <section className="nm-report-section" aria-labelledby={notesId}>
        <h3 id={notesId} className="nm-report-heading">{WORDS.additionalInformation}</h3>
        {r.notes.map((note, i) => <p key={`${i}|${note}`} className="nm-report-note">{note}</p>)}
        <DetectionMeta report={r} />
      </section>

      <ReferenceLinks links={r.references} />

      {data.acknowledgement !== null && data.entry !== null && data.alert_reads !== null ? (
        <div className="nm-report-ack">
          <Acknowledgement
            state={data.acknowledgement}
            lead={data.alert_reads_text ?? ''}
            request={{ results_dir: data.results_dir, entry: data.entry, reads: data.alert_reads }}
            describedBy={nameId}
            className="nm-report-ack-control"
          />
        </div>
      ) : null}
    </div>
  )
}
