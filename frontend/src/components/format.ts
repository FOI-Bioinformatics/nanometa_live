const formatter = new Intl.NumberFormat('en-US')

/** A count with thousands separators ("5,400"), as Count shows it. */
export function formatCount(value: number): string {
  return formatter.format(value)
}

const pad = (n: number) => String(n).padStart(2, '0')

/** HH:MM:SS in the browser's local time, 24-hour. */
export function clock(at: number): string {
  const d = new Date(at)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

/** The word that leads every stale mark. */
export const STALE_WORD = 'Not current'

/** ", received HH:MM:SS" for a known time, else nothing. */
export function receivedWords(receivedAt: number): string {
  return receivedAt > 0 ? `, received ${clock(receivedAt)}` : ''
}

/** The stale mark's sentence, "Not current, received HH:MM:SS", as plain text. */
export function staleWords(receivedAt: number): string {
  return `${STALE_WORD}${receivedWords(receivedAt)}`
}
