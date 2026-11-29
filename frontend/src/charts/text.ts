import { formatCount } from '../components/format'

export const NO_VALUE = 'No value'

export function valueText(v: number | null): string {
  return v === null ? NO_VALUE : formatCount(v)
}
