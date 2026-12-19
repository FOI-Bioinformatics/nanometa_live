import { formatCount } from '../components/format'
import { WORDS } from '../dashboard/words'

export const NO_VALUE = WORDS.noValue

export function valueText(v: number | null): string {
  return v === null ? NO_VALUE : formatCount(v)
}
