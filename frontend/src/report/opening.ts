// What the URL parameter `report` names: the control that opened the
// Pathogen Report and the number that control carries. `alert:<taxid>` is an
// alert card (its taxid as the API's card carries it), `organism:<taxid>` an
// Organisms row (a report taxid, which is a database taxid), and
// `watched:<entry_key>` a watched card (the watchlist manager's key). Each
// opening asks its own route; which organism the report is about is decided
// by the server. Any other text names no opening: nothing opens and nothing
// is requested.

export type ReportKind = 'alert' | 'organism' | 'watched'

export interface Opening {
  kind: ReportKind
  key: number
}

// Up to 15 digits: every such number is an exact integer in JavaScript.
const OPENING = /^(alert|organism|watched):(\d{1,15})$/

/** The opening the text names, or null when it names none. */
export function parseOpening(text: string | undefined): Opening | null {
  const m = text === undefined ? null : OPENING.exec(text)
  return m ? { kind: m[1] as ReportKind, key: Number(m[2]) } : null
}

/** The parameter's text for an opening; parseOpening reads it back. */
export function openingText(o: Opening): string {
  return `${o.kind}:${o.key}`
}
