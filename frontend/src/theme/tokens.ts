// One token file feeds both themes. Tone colours follow the design rules:
// red only for danger, green only for ok, amber for caution; the rest neutral.
// Text on each tone background meets 4.5:1 (checked in tone.test.ts).

export type ToneColors = { bg: string; border: string; fg: string }

export type HeaderColors = { green: string; red: string; blue: string; orange: string; gray: string }

export type Palette = {
  background: string
  surface: string
  text: string
  textMuted: string
  border: string
  // Foreground values for the run-status dot and its text, per header colour
  // name Python sends. Red and green are reserved for a detection and an
  // earned ALL CLEAR, so the names resolve to families that keep that rule:
  // green (running) and blue (viewing, complete) to info, red (error) and
  // orange (stopped) to caution, gray to neutral. The word beside the dot
  // carries the distinction.
  header: HeaderColors
  tone: {
    danger: ToneColors
    caution: ToneColors
    ok: ToneColors
    info: ToneColors
    neutral: ToneColors
  }
}

const light: Palette = {
  background: '#f6f7f9',
  surface: '#ffffff',
  text: '#1a1d21',
  textMuted: '#495057',
  border: '#ced4da',
  header: { green: '#2a5aa0', red: '#8a5200', blue: '#2a5aa0', orange: '#8a5200', gray: '#565e66' },
  tone: {
    danger: { bg: '#fdecea', border: '#c62828', fg: '#8e1b1b' },
    caution: { bg: '#fff3d1', border: '#a86a00', fg: '#5e3b00' },
    ok: { bg: '#e4f4e9', border: '#2b7a4b', fg: '#11502c' },
    info: { bg: '#e6effb', border: '#3463a8', fg: '#1b3a73' },
    neutral: { bg: '#eef0f2', border: '#6c757d', fg: '#2b3036' },
  },
}

const dark: Palette = {
  background: '#14161a',
  surface: '#1c1f24',
  text: '#e9ecef',
  textMuted: '#adb5bd',
  border: '#3a3f46',
  header: { green: '#8fb8ee', red: '#f0b255', blue: '#8fb8ee', orange: '#f0b255', gray: '#adb5bd' },
  tone: {
    danger: { bg: '#3d1717', border: '#ef5350', fg: '#ffc2bd' },
    caution: { bg: '#3a2a06', border: '#e0a030', fg: '#ffd98a' },
    ok: { bg: '#0f2e1c', border: '#4caf7a', fg: '#a9e6c1' },
    info: { bg: '#14263f', border: '#6a9bdc', fg: '#b6d1f6' },
    neutral: { bg: '#262a30', border: '#7b838c', fg: '#dee2e6' },
  },
}

export const tokens = {
  color: { light, dark },
  // 8 px grid.
  space: [0, 8, 16, 24, 32, 48] as const,
  radius: { sm: 4, md: 8 },
  fontSize: { sm: 12, md: 14, lg: 18 },
  fontFamily:
    "'Inter Variable', system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
}
