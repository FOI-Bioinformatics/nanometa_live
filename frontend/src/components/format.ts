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
