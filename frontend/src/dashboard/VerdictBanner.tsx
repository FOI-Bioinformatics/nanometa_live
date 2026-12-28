import type { CSSProperties } from 'react'

import type { VerdictResponse } from '../api/client'
import { useVerdict } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, type Stale } from '../components/StateFrame'
import { useFlashOnChange } from '../components/useFlashOnChange'
import { toneStyle } from '../theme/tone'
import { AcknowledgementLine } from './Acknowledgement'
import { OWN_WORDS, WORDS } from './words'

type Verdict = VerdictResponse['verdict']

/**
 * The verdict for all samples, in full: the tone's icon and word, the title,
 * the subtitle, the pathogens above threshold (every name, after "Above
 * threshold:", as the current interface writes them, also when attribution
 * failed), the attribution label and one line per attribution phrase, the
 * failed-attribution
 * sentence (in the caution tone) and the unmeasured-samples note, each shown
 * whenever it is sent, in the order the current interface uses, exactly as
 * sent and wrapping, never cut. It composes no sentence of its own (the one
 * fixed word is the label "Above threshold:", which the current interface
 * writes) and does not follow the selected sample. When `stale` it keeps its
 * tone, is led by the "Not current" mark with the time the verdict was
 * received, and has a dashed thin border with a solid thick edge. A changed title is highlighted for 1.5 s (never on the
 * first render, never with reduced motion). It is not a live region: the
 * verdict strip announces the verdict.
 */
export function VerdictBanner({ verdict, stale }: { verdict: Verdict; stale: Stale }) {
  const t = toneStyle(verdict.tone)
  const flash = useFlashOnChange(verdict.title)
  const phrases = verdict.attribution.map((a) => a.phrase).filter((p): p is string => p !== null)
  const style = {
    background: t.bg,
    color: t.fg,
    borderColor: t.border,
    borderStyle: stale !== null ? 'dashed dashed dashed solid' : 'solid',
    '--nm-flash-ring': t.border,
  } as CSSProperties
  return (
    <section
      aria-label={OWN_WORDS.banner}
      className="nm-verdict"
      data-tone={verdict.tone}
      data-flash={flash ? 'true' : undefined}
      style={style}
    >
      {stale !== null ? (
        <div className="nm-verdict-stale"><StaleMark receivedAt={stale.receivedAt} size="lg" /></div>
      ) : null}
      <div className="nm-verdict-mark">
        <t.Icon size={24} aria-hidden="true" />
        <span className="nm-verdict-word">{t.word}</span>
      </div>
      <div className="nm-verdict-text" data-testid="verdict-text">
        <h2 className="nm-verdict-title">{verdict.title}</h2>
        <p className="nm-verdict-subtitle">{verdict.subtitle}</p>
        {verdict.triggering_pathogens.length > 0 ? (
          <p className="nm-verdict-pathogens" data-testid="verdict-pathogens">
            <strong>{WORDS.aboveThreshold}</strong> {verdict.triggering_pathogens.join(', ')}
          </p>
        ) : null}
        {verdict.attribution_label ? <p className="nm-verdict-attr-label">{verdict.attribution_label}</p> : null}
        {phrases.length > 0 ? (
          <ul className="nm-verdict-attribution">
            {phrases.map((phrase, i) => <li key={i}>{phrase}</li>)}
          </ul>
        ) : null}
        {verdict.attribution_failed_note ? <FailedAttribution text={verdict.attribution_failed_note} /> : null}
        {verdict.attribution_note ? <p className="nm-verdict-note">{verdict.attribution_note}</p> : null}
      </div>
    </section>
  )
}

/** Attribution did not resolve: a caution inside the banner, with its icon. */
function FailedAttribution({ text }: { text: string }) {
  const { Icon, bg, border, fg } = toneStyle('caution')
  return (
    <p className="nm-verdict-failed" data-tone="caution" style={{ background: bg, color: fg, borderColor: border }}>
      <Icon size={16} aria-hidden="true" />
      {text}
    </p>
  )
}

/**
 * The banner on the Dashboard, from the verdict query, and below it, outside
 * the verdict, the line on its acknowledgements. The strip above offers the
 * Retry.
 */
export function DashboardVerdict() {
  const query = useVerdict()
  return (
    <QueryFrame query={query} marksStale retry={false} errorText={OWN_WORDS.verdictError}>
      {({ verdict, acknowledgements }, stale) => (
        <>
          <VerdictBanner verdict={verdict} stale={stale} />
          <AcknowledgementLine text={acknowledgements} />
        </>
      )}
    </QueryFrame>
  )
}
