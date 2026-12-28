import { createTheme, localStorageColorSchemeManager, Modal, type CSSVariablesResolver } from '@mantine/core'

import { tokens, type Palette } from './tokens'

export const theme = createTheme({
  primaryColor: 'dark',
  fontFamily: tokens.fontFamily,
  fontSizes: {
    xs: `${tokens.fontSize.sm}px`,
    sm: `${tokens.fontSize.sm}px`,
    md: `${tokens.fontSize.md}px`,
    lg: `${tokens.fontSize.lg}px`,
    xl: `${tokens.fontSize.lg}px`,
  },
  headings: {
    fontFamily: tokens.fontFamily,
    fontWeight: '600',
    sizes: {
      h1: { fontSize: `${tokens.fontSize.lg}px`, lineHeight: '1.3' },
      h2: { fontSize: `${tokens.fontSize.lg}px`, lineHeight: '1.3' },
      h3: { fontSize: `${tokens.fontSize.md}px`, lineHeight: '1.4' },
      h4: { fontSize: `${tokens.fontSize.md}px`, lineHeight: '1.4' },
      h5: { fontSize: `${tokens.fontSize.sm}px`, lineHeight: '1.4' },
      h6: { fontSize: `${tokens.fontSize.sm}px`, lineHeight: '1.4' },
    },
  },
  spacing: {
    xs: `${tokens.space[1]}px`,
    sm: `${tokens.space[1]}px`,
    md: `${tokens.space[2]}px`,
    lg: `${tokens.space[3]}px`,
    xl: `${tokens.space[4]}px`,
  },
  radius: { xs: `${tokens.radius.sm}px`, sm: `${tokens.radius.sm}px`, md: `${tokens.radius.md}px`, lg: `${tokens.radius.md}px`, xl: `${tokens.radius.md}px` },
  defaultRadius: 'sm',
  focusRing: 'always',
  components: {
    // A dialog's title row is a <header> in a portal at the end of <body>,
    // which is a banner landmark beside the page's own unless marked; inside
    // a dialog it is not the page's banner.
    Modal: Modal.extend({ defaultProps: { attributes: { header: { role: 'presentation' } } } }),
  },
})

function variables(p: Palette): Record<string, string> {
  const out: Record<string, string> = {
    '--nm-bg': p.background,
    '--nm-surface': p.surface,
    '--nm-text': p.text,
    '--nm-text-muted': p.textMuted,
    '--nm-border': p.border,
    '--mantine-color-body': p.background,
    '--mantine-color-text': p.text,
  }
  for (const [name, colour] of Object.entries(p.header)) out[`--nm-header-${name}`] = colour
  for (const [tone, c] of Object.entries(p.tone)) {
    out[`--nm-tone-${tone}-bg`] = c.bg
    out[`--nm-tone-${tone}-border`] = c.border
    out[`--nm-tone-${tone}-fg`] = c.fg
  }
  return out
}

/**
 * The theme's CSS variables of one scheme, as the page sets them. A chart
 * saved as an image takes the light scheme's (charts/savePng.ts), whatever
 * scheme the page is in.
 */
export function schemeVariables(scheme: 'light' | 'dark'): Record<string, string> {
  return variables(tokens.color[scheme])
}

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: variables(tokens.color.light),
  dark: variables(tokens.color.dark),
})

// The light or dark choice is remembered in this browser only; it is a view
// preference, not server state.
export const colorSchemeManager = localStorageColorSchemeManager({ key: 'nanometa-color-scheme' })
