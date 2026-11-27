import { createTheme, type CSSVariablesResolver } from '@mantine/core'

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
  for (const [tone, c] of Object.entries(p.tone)) {
    out[`--nm-tone-${tone}-bg`] = c.bg
    out[`--nm-tone-${tone}-border`] = c.border
    out[`--nm-tone-${tone}-fg`] = c.fg
  }
  return out
}

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: variables(tokens.color.light),
  dark: variables(tokens.color.dark),
})
