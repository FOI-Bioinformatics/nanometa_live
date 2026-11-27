const formatter = new Intl.NumberFormat('en-US')

/** A count with thousands separators ("5,400"), as Count shows it. */
export function formatCount(value: number): string {
  return formatter.format(value)
}
