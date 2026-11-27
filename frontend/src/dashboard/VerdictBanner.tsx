import type { CSSProperties } from 'react'

import type { VerdictResponse } from '../api/client'
import { useVerdict } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark } from '../components/StateFrame'
import { useFlashOnChange } from '../components/useFlashOnChange'
import { toneStyle } from '../theme/tone'
import { WORDS } from './words'

type Verdict = VerdictResponse['verdict']

/**
 * The verdict for all samples, in full: the tone's icon and word, the title,
 * the subtitle, one line per attribution phrase and the attribution note,
 * each exactly as sent and wrapping, never cut. It composes no sentence of
 * its own and does not follow the selected sample. When `stale` it keeps its
 * tone, is led by the "Not current" mark and has a dashed thin border with
 * a solid thick edge. A changed title is highlighted for 1.5 s (never on the
 * first render, never with reduced motion). It is not a live region: the
 * verdict strip announces the verdict.
 */
export function VerdictBanner({ verdict, stale }: { verdict: Verdict; stale: boolean }) {
  const t = toneStyle(verdict.tone)
  const flash = useFlashOnChange(verdict.title)
  const phrases = verdict.attribution.map((a) => a.phrase).filter((p): p is string => p !== null)
  const style = {
    background: t.bg,
    color: t.fg,
    borderColor: t.border,
    borderStyle: stale ? 'dashed dashed dashed solid' : 'solid',
    '--nm-flash-ring': t.border,
  } as CSSProperties
  return (
    <section
      aria-label={WORDS.banner}
      className="nm-verdict"
      data-tone={verdict.tone}
      data-flash={flash ? 'true' : undefined}
      style={style}
    >
      {stale ? <div className="nm-verdict-stale"><StaleMark text="" size="lg" /></div> : null}
      <div className="nm-verdict-mark">
        <t.Icon size={24} aria-hidden="true" />
        <span className="nm-verdict-word">{t.word}</span>
      </div>
      <div className="nm-verdict-text" data-testid="verdict-text">
        <h2 className="nm-verdict-title">{verdict.title}</h2>
        <p className="nm-verdict-subtitle">{verdict.subtitle}</p>
        {phrases.length > 0 ? (
          <ul className="nm-verdict-attribution">
            {phrases.map((phrase, i) => <li key={i}>{phrase}</li>)}
          </ul>
        ) : null}
        {verdict.attribution_note ? <p className="nm-verdict-note">{verdict.attribution_note}</p> : null}
      </div>
    </section>
  )
}

/** The banner on the Dashboard, from the verdict query. The strip above offers the Retry. */
export function DashboardVerdict() {
  const query = useVerdict()
  return (
    <QueryFrame query={query} marksStale retry={false} errorText={WORDS.verdictError} staleText="">
      {({ verdict }, stale) => <VerdictBanner verdict={verdict} stale={stale} />}
    </QueryFrame>
  )
}
