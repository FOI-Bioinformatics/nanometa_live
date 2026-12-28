import type { SamplesResponse } from '../api/client'

type Sample = SamplesResponse['samples'][number]

// The words that describe a sample, each from the field named, shared by the
// sample selector and the Dashboard's sample list. A mark is text, so that a
// sample is never told by colour alone. "no data" is the word the current
// interface's selector uses for a sample without output.
export const SAMPLE_WORDS = {
  all: 'All Samples',
  noData: 'no data',                                          // has_output: false
  negativeControl: 'negative control',                        // negative_control: true
  unreadable: (n: number) => `${n} unreadable report${n === 1 ? '' : 's'}`,  // unreadable_reports > 0
  alerts: (n: number) => `${n} alert${n === 1 ? '' : 's'}`,    // alert_count > 0: watched organisms above threshold
  empty: 'No samples in this results folder yet',             // samples: []
}

/** The marks of one sample, in a fixed order. */
export function sampleMarks(s: Sample): string[] {
  const out: string[] = []
  if (!s.has_output) out.push(SAMPLE_WORDS.noData)
  if (s.negative_control) out.push(SAMPLE_WORDS.negativeControl)
  if (s.unreadable_reports > 0) out.push(SAMPLE_WORDS.unreadable(s.unreadable_reports))
  return out
}
