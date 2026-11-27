import { Select, Text } from '@mantine/core'

import type { SamplesResponse } from '../api/client'
import { useSamples } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { NOT_CURRENT } from './texts'
import { useSelectedSample } from './useSelectedSample'

type Sample = SamplesResponse['samples'][number]

// The value that stands for All Samples. A sample is a folder name, and a
// folder name cannot contain '/', so no sample can collide with it.
const ALL = '/'

// Every word this selector writes, each from the field named. A mark is text,
// so that a sample is never told by colour alone. "no data" is the word the
// current interface's selector uses for a sample without output.
const WORDS = {
  all: 'All Samples',
  noData: 'no data',                                          // has_output: false
  negativeControl: 'negative control',                        // negative_control: true
  unreadable: (n: number) => `${n} unreadable report${n === 1 ? '' : 's'}`,  // unreadable_reports > 0
  notInFolder: 'not in this results folder',                  // selected name absent from the list
  empty: 'No samples in this results folder yet',             // samples: []
}

function marks(s: Sample): string[] {
  const out: string[] = []
  if (!s.has_output) out.push(WORDS.noData)
  if (s.negative_control) out.push(WORDS.negativeControl)
  if (s.unreadable_reports > 0) out.push(WORDS.unreadable(s.unreadable_reports))
  return out
}

const label = (name: string, qualifiers: string[]) => [name, ...qualifiers].join(', ')

function options(samples: Sample[], selected: string | null) {
  const data = [
    { value: ALL, label: WORDS.all },
    ...samples.map((s) => ({ value: s.name, label: label(s.display_name, marks(s)) })),
  ]
  // A sample chosen earlier (or named in the link) that this results folder
  // does not hold stays selected and says so, rather than silently becoming
  // All Samples.
  if (selected !== null && !samples.some((s) => s.name === selected)) {
    data.push({ value: selected, label: label(selected, [WORDS.notInFolder]) })
  }
  return data
}

/** The sample shown by the pages; the choice lives in the URL search parameter `sample`. */
export function SampleSelect() {
  const query = useSamples()
  const [selected, setSelected] = useSelectedSample()
  return (
    <span className="nm-sample">
      <Text size="sm" span aria-hidden="true" c="var(--nm-text-muted)">Sample</Text>
      <QueryFrame
        query={query}
        inline
        errorText="Sample list unavailable"
        staleText={NOT_CURRENT}
        emptyText={WORDS.empty}
        isEmpty={(d) => d.samples.length === 0 && selected === null}
      >
        {(d) => (
          <Select
            aria-label="Sample"
            size="sm"
            w={260}
            searchable
            allowDeselect={false}
            maxDropdownHeight={420}
            nothingFoundMessage="No sample matches"
            data={options(d.samples, selected)}
            value={selected ?? ALL}
            onChange={(value) => setSelected(value === null || value === ALL ? null : value)}
          />
        )}
      </QueryFrame>
    </span>
  )
}
