import { formatCount } from './format'

export function Count({ value }: { value: number }) {
  return <span className="nm-count">{formatCount(value)}</span>
}
