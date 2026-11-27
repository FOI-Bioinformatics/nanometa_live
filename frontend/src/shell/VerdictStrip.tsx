import { VisuallyHidden } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useVerdict } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark } from '../components/StateFrame'
import { toneStyle } from '../theme/tone'

/**
 * The verdict on one line, on every page: the tone icon and word, the
 * verdict title, the first triggering pathogen with "+N more", and the
 * subtitle. It may be cut short with an ellipsis; the title attribute then
 * holds the title, every triggering pathogen and the subtitle. It describes
 * all samples and does not follow the selected sample. The whole strip links
 * to the Dashboard.
 *
 * Only the title is a live region (polite, atomic), so a change of verdict is
 * announced once and nothing else in the strip is. A verdict that is not
 * current keeps its tone, is led by a caution mark at the title's size, and
 * has a dashed border.
 */
export function VerdictStrip() {
  const query = useVerdict()
  return (
    <div className="nm-strip">
      <QueryFrame
        query={query}
        inline
        marksStale
        errorText="The verdict could not be loaded"
        staleText="last verdict received"
      >
        {({ verdict }, stale) => {
          const t = toneStyle(verdict.tone)
          const [first, ...rest] = verdict.triggering_pathogens
          const full = [verdict.title, ...(first !== undefined ? [verdict.triggering_pathogens.join(', ')] : []),
            verdict.subtitle].join(' - ')
          return (
            <Link
              to="/"
              search={(prev) => prev}
              className="nm-strip-link"
              title={full}
              style={{ background: t.bg, color: t.fg, borderColor: t.border, borderStyle: stale ? 'dashed' : 'solid' }}
            >
              <VisuallyHidden>Verdict for all samples:</VisuallyHidden>
              {stale ? <StaleMark text="last verdict received" size="lg" /> : null}
              <t.Icon size={20} aria-hidden="true" className="nm-strip-icon" />
              <span className="nm-strip-word">{t.word}</span>
              <span className="nm-strip-text">
                <span className="nm-strip-title" aria-live="polite" aria-atomic="true">{verdict.title}</span>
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
          )
        }}
      </QueryFrame>
    </div>
  )
}
