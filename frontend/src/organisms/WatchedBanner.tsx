import { toneStyle } from '../theme/tone'
import type { components } from '../api/schema'
import './organisms.css'

type Banner = components['schemas']['WatchedBannerView']

/**
 * The line above the page that counts watched organisms with reads: the
 * headline, the names, the "more" phrase and the footnote, each as the API
 * sent it. Nothing without a banner.
 */
export function WatchedBanner({ banner }: { banner: Banner | null }) {
  if (banner === null) return null
  const s = toneStyle('caution')
  return (
    <div
      role="note"
      data-watched-banner
      data-tone="caution"
      className="nm-org-notice"
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <p className="nm-org-line">
          <strong>{banner.headline}</strong>
          {banner.names.join(', ')}
          {banner.more !== null ? ` ${banner.more}` : ''}
        </p>
        <small>{banner.footnote}</small>
      </div>
    </div>
  )
}
