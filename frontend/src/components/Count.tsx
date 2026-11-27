const formatter = new Intl.NumberFormat('en-US')

export function Count({ value }: { value: number }) {
  return <span className="nm-count">{formatter.format(value)}</span>
}
