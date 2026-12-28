// The number grammars of the Configuration form (plan 4b, Task 2): how a
// text typed into a number field is read before Apply. Stated once in Python
// (number_accepted in nanometa_live/viewmodels/configuration_fields.py) and
// held to tests/fixtures/api/rules.config_numbers.json. The field's kind and
// bounds come from the configuration view; the sentence a refusal reads is
// the view's (FieldView.refusal), never composed here.

export type NumberKind = 'integer' | 'integer_or_empty' | 'decimal'

/**
 * A number field's grammar and bounds, as the view states them; with
 * `minimumExclusive` the minimum itself is refused (the E-value's 0).
 */
export type NumberField = {
  kind: NumberKind
  minimum: number
  minimumExclusive: boolean
  maximum: number | null
}

/** Whether Apply takes a text, and the value it reads (null: no value). */
export type NumberReading = { accepted: true; value: number | null } | { accepted: false }

// Only the six ASCII whitespace characters are stripped (space, tab, line
// feed, carriage return, vertical tab, form feed); trim() strips more.
const SPACE = '[ \\t\\n\\r\\v\\f]*'
// A whole number: an optional sign and one to nine ASCII digits.
const INTEGER = new RegExp(`^${SPACE}([+-]?[0-9]{1,9})${SPACE}$`)
// A decimal: an optional sign, ASCII digits with an optional point (or a
// point and digits), and an optional exponent.
const DECIMAL = new RegExp(
  `^${SPACE}([+-]?(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?)${SPACE}$`,
)
const BLANK = new RegExp(`^${SPACE}$`)

/**
 * Read `text` as the number field `field` reads it: integer, integer or
 * empty (empty is no value), or a finite decimal, within the bounds (a
 * whole number without a maximum is bounded by its nine digits). -0 reads
 * as 0. Anything else is refused.
 */
export function readNumber(field: NumberField, text: string): NumberReading {
  if (field.kind === 'integer_or_empty' && BLANK.test(text)) return { accepted: true, value: null }
  const match = (field.kind === 'decimal' ? DECIMAL : INTEGER).exec(text)
  if (match === null) return { accepted: false }
  const value = Number(match[1]) + 0
  if (!Number.isFinite(value)) return { accepted: false }
  const below = field.minimumExclusive ? value <= field.minimum : value < field.minimum
  if (below || (field.maximum !== null && value > field.maximum)) {
    return { accepted: false }
  }
  return { accepted: true, value }
}
