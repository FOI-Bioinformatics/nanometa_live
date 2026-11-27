import { VisuallyHidden } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useVerdict } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { toneStyle } from '../theme/tone'
import { NOT_CURRENT } from './texts'

/**
 * The verdict on one line, on every page: the tone icon and word, the
 * verdict title, the first triggering pathogen with "+N more", and the
 * subtitle. It may be cut short with an ellipsis; the full title and
 * subtitle are then in its title attribute. It describes all samples and
 * does not follow the selected sample. The whole strip links to the
 * Dashboard. The region is polite and atomic, so a change is announced
 * without moving focus.
 */
export function VerdictStrip() {
  const query = useVerdict()
  return (
    <div className="nm-strip" aria-live="polite" aria-atomic="true">
      <QueryFrame query={query} inline errorText="The verdict could not be loaded" staleText={NOT_CURRENT}>
        {({ verdict }) => {
          const t = toneStyle(verdict.tone)
          const [first, ...rest] = verdict.triggering_pathogens
          return (
            <Link
              to="/"
              search={(prev) => prev}
              className="nm-strip-link"
              title={`${verdict.title} - ${verdict.subtitle}`}
              style={{ background: t.bg, color: t.fg, borderColor: t.border }}
            >
              <VisuallyHidden>Verdict for all samples:</VisuallyHidden>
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
          )
        }}
      </QueryFrame>
    </div>
  )
}
