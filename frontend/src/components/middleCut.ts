/**
 * A long name shortened in its middle, for a one-line field that would
 * otherwise cut its end: sample names often differ only there (a replicate
 * number). The whole name must be available beside it (a title or a list).
 */
export function middleCut(name: string, max: number): string {
  if (name.length <= max) return name
  const head = Math.floor((max - 1) / 3)
  return `${name.slice(0, head)}…${name.slice(name.length - (max - 1 - head))}`
}
