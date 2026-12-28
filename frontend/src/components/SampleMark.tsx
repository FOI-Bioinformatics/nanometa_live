import { toneStyle } from '../theme/tone'

type MarkTone = 'caution' | 'danger'

/**
 * One sample mark (no data, negative control, unreadable reports, and the
 * selector's "not in this results folder"), always in words and in the
 * caution colour: each says the sample is not measured as the others are.
 * The selector's count of a sample's alerts takes the alerts' own tone.
 * The words come from SAMPLE_WORDS (sampleWords.ts).
 */
export function SampleMark({ text, tone = 'caution' }: { text: string; tone?: MarkTone }) {
  const { bg, fg, border } = toneStyle(tone)
  return (
    <span data-sample-mark data-tone={tone} className="nm-mark" style={{ background: bg, color: fg, borderColor: border }}>
      {text}
    </span>
  )
}
