import './qc.css'

import { VisuallyHidden } from '@mantine/core'
import { IconCircleDashed, IconHourglass } from '@tabler/icons-react'
import { Link } from '@tanstack/react-router'

import { ApiError, type QcResponse } from '../api/client'
import { useQc } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { useServerNow } from '../components/serverClock'
import { useSelectedSample } from '../shell/useSelectedSample'
import { toneStyle } from '../theme/tone'
import { Guidance } from './Guidance'
import { QcHelp } from './QcHelp'
import { QualityCards } from './QualityCards'
import { StageStrip } from './StageStrip'
import { TechnicalStats } from './TechnicalStats'
import { OWN_WORDS, WORDS } from './words'

type View = QcResponse['view']

/**
 * A view that is not "ok", in its own words: the title and the message as
 * the API sent them. Not measured and a failed read are cautions (a failed
 * read is also an alert); no results and no output are neutral.
 */
function QcStateNotice({ view }: { view: View }) {
  const caution = view.state === 'error' || view.state === 'not_measured'
  const s = toneStyle(caution ? 'caution' : 'neutral')
  const Glyph = view.state === 'not_measured' ? IconHourglass : view.state === 'error' ? s.Icon : IconCircleDashed
  return (
    <p
      className="nm-qc-notice"
      data-view-state={view.state}
      data-tone={caution ? 'caution' : 'neutral'}
      role={view.state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <Glyph size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span><strong>{view.title}</strong> {view.message}</span>
    </p>
  )
}

/**
 * The page's parts in the order of the current interface: the stage strip,
 * the guidance banner, the two cards under their heading (or the view's own
 * words when it is not "ok") and the technical statistics. The Sample
 * Breakdown and the charts come between the cards and the statistics.
 */
export function QcLoaded({ view, serverNow }: { view: View; serverNow: number | null }) {
  return (
    <>
      <div data-qc-part="strip"><StageStrip stage={view.stage} serverNow={serverNow} /></div>
      <div data-qc-part="guidance"><Guidance guidance={view.guidance} /></div>
      <div data-qc-part="cards">
        {view.state === 'ok' ? <QualityCards view={view} /> : <QcStateNotice view={view} />}
      </div>
      <div data-qc-part="technical"><TechnicalStats lines={view.technical} /></div>
    </>
  )
}

function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-qc-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      <Link to="/qc" search={(prev) => ({ ...prev, sample: undefined })}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

/**
 * The Quality Control page of the selected sample (the root search
 * parameter `sample`; absent means All Samples). Each sample has its own
 * query, so a new sample starts from the skeleton, never from the previous
 * sample's view. The help card is static and is drawn in every state.
 */
export function QcPage() {
  const [sample] = useSelectedSample()
  const query = useQc(sample ?? undefined)
  const serverNow = useServerNow()
  const error = query.error
  const unknown = query.data === undefined && error instanceof ApiError && error.status === 404
  return (
    <div className="nm-qc-page">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <QueryFrame query={query} errorText={OWN_WORDS.qcError}>
          {(data) => <QcLoaded view={data.view} serverNow={serverNow} />}
        </QueryFrame>
      )}
      <div data-qc-part="help"><QcHelp /></div>
    </div>
  )
}
