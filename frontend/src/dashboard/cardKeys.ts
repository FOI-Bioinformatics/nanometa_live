import type { AlertsResponse } from '../api/client'

type Card = AlertsResponse['panel']['cards'][number]

/**
 * A key per card that does not depend on its position, so a card inserted
 * above another does not remount it (an opened sample list stays open): the
 * attribution taxid, unique within a panel, else the taxid and the name; a
 * repeat of the same key is numbered in order of appearance.
 */
export function cardKeys(cards: Card[]): Map<Card, string> {
  const seen = new Map<string, number>()
  const keys = new Map<Card, string>()
  for (const c of cards) {
    const base = c.attribution_taxid !== null ? `a:${c.attribution_taxid}` : `t:${c.taxid ?? ''}:${c.name}`
    const n = (seen.get(base) ?? 0) + 1
    seen.set(base, n)
    keys.set(c, n === 1 ? base : `${base}#${n}`)
  }
  return keys
}
