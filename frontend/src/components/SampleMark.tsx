import { toneStyle } from '../theme/tone'

/**
 * One sample mark (no data, negative control, unreadable reports, and the
 * selector's "not in this results folder"), always in words and in the
 * caution colour: each says the sample is not measured as the others are.
 * The words come from SAMPLE_WORDS (sampleWords.ts).
 */
export function SampleMark({ text }: { text: string }) {
  const { bg, fg, border } = toneStyle('caution')
  return (
    <span data-sample-mark data-tone="caution" className="nm-mark" style={{ background: bg, color: fg, borderColor: border }}>
      {text}
    </span>
  )
}
