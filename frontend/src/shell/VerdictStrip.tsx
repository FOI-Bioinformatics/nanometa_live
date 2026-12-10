import { VisuallyHidden } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useVerdict } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark } from '../components/StateFrame'
import { AcknowledgementLine } from '../dashboard/Acknowledgement'
import { toneStyle } from '../theme/tone'

/**
 * The verdict on one line, on every page: the tone icon and word, the
 * verdict title, the first triggering pathogen with "+N more", and the
 * subtitle. It may be cut short with an ellipsis; the title attribute then
 * holds the title, every triggering pathogen and the subtitle. It describes
 * all samples and does not follow the selected sample. The whole strip links
 * to the Dashboard. Below it, on a line of its own, stands how many of the
 * alerts are acknowledged; it is no part of the link or the verdict. The
 * Dashboard has that line under its banner, and the strip there has none
 * (`acknowledged` false).
 *
 * One visually hidden region (polite, atomic), mounted before any data,
 * holds the verdict title alone, so the first verdict and each change of
 * verdict are announced once and nothing else in the strip is. A verdict that is not
 * current keeps its tone, is led by a caution mark at the title's size, and
 * has a dashed border.
 */
export function VerdictStrip({ acknowledged = true }: { acknowledged?: boolean }) {
  const query = useVerdict()
  return (
    <div className="nm-strip">
      {/* Mounted before any data and kept through every state, so the first
          verdict and each change of title are announced; empty without data. */}
      <VisuallyHidden aria-live="polite" aria-atomic="true">{query.data?.verdict.title ?? ''}</VisuallyHidden>
      <QueryFrame
        query={query}
        inline
        marksStale
        errorText="The verdict could not be loaded"
      >
        {({ verdict, acknowledgements }, stale) => {
          const t = toneStyle(verdict.tone)
          const [first, ...rest] = verdict.triggering_pathogens
          const full = [verdict.title, ...(first !== undefined ? [verdict.triggering_pathogens.join(', ')] : []),
            verdict.subtitle].join(' - ')
          return (
            <>
            <Link
              to="/"
              search={(prev) => prev}
              className="nm-strip-link"
              title={full}
              // While stale the thin border is dashed; the thick left edge stays solid.
              style={{ background: t.bg, color: t.fg, borderColor: t.border,
                borderStyle: stale !== null ? 'dashed dashed dashed solid' : 'solid' }}
            >
              <VisuallyHidden>Verdict for all samples:</VisuallyHidden>
              {stale !== null ? <StaleMark receivedAt={stale.receivedAt} size="lg" /> : null}
              <t.Icon size={20} aria-hidden="true" className="nm-strip-icon" />
              <span className="nm-strip-word">{t.word}</span>
              <span className="nm-strip-text">
                <span className="nm-strip-title">{verdict.title}</span>
                {first !== undefined ? (
                  <>
                    {' '}
                    <span className="nm-strip-pathogen">{first}</span>
                    {rest.length > 0 ? <>{' '}<span className="nm-strip-more">+{rest.length} more</span></> : null}
                  </>
                ) : null}
                {' '}
                <span className="nm-strip-subtitle">{verdict.subtitle}</span>
              </span>
            </Link>
            <AcknowledgementLine text={acknowledged ? acknowledgements : null} />
            </>
          )
        }}
      </QueryFrame>
    </div>
  )
}
