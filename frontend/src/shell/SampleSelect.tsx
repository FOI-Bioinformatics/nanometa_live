import { Select, Text, type ComboboxItem, type OptionsFilter } from '@mantine/core'
import { Fragment } from 'react'

import type { SamplesResponse } from '../api/client'
import { useSamples } from '../api/queries'
import { middleCut } from '../components/middleCut'
import { QueryFrame } from '../components/QueryFrame'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS, sampleMarks } from '../components/sampleWords'
import { useSelectedSample } from './useSelectedSample'

type Sample = SamplesResponse['samples'][number]

// The value that stands for All Samples. A sample is a folder name, and a
// folder name cannot contain '/', so no sample can collide with it.
const ALL = '/'

// The closed input is one line of a fixed width: a longer name is shown cut
// in its middle there. The list and the title hold the whole name.
const SHOWN = 28

// The selector's own words; the marks are shared with the sample list.
const WORDS = {
  ...SAMPLE_WORDS,
  notInFolder: 'not in this results folder',                  // selected name absent from the list
}

interface Mark { text: string; tone?: 'caution' | 'danger' }

/** A sample's marks; first how many of the run's alerts it raises on its own. */
function marksFor(s: Sample): Mark[] {
  const alerts: Mark[] = s.alert_count > 0
    ? [{ text: WORDS.alerts(s.alert_count), tone: s.alert_tone === 'danger' ? 'danger' : 'caution' }] : []
  return [...alerts, ...sampleMarks(s).map((text) => ({ text }))]
}

// A name and its marks, read as "barcode07, no data": the separators are
// text of the option itself, so they are part of its accessible name.
function withMarks(name: string, marks: Mark[]) {
  return <>{name}{marks.map((m) => <Fragment key={m.text}>{', '}<SampleMark {...m} /></Fragment>)}</>
}

function marksOnly(marks: Mark[]) {
  return <>{marks.map((m, i) => <Fragment key={m.text}>{i > 0 ? ', ' : null}<SampleMark {...m} /></Fragment>)}</>
}

// The options carry the name alone, so the closed input shows the name (the
// selected one cut in its middle when long); each option renders with its whole
// name and its marks, and the marks of the selected sample are shown beside the
// input.
function options(samples: Sample[], selected: string | null) {
  const data = [{ value: ALL, label: WORDS.all }, ...samples.map((s) => ({ value: s.name, label: s.display_name }))]
  const marksOf = new Map(samples.map((s) => [s.name, marksFor(s)]))
  // A sample chosen earlier (or named in the link) that this results folder
  // does not hold stays selected and says so, rather than silently becoming
  // All Samples.
  if (selected !== null && !marksOf.has(selected)) {
    data.push({ value: selected, label: selected })
    marksOf.set(selected, [{ text: WORDS.notInFolder }])
  }
  const names = new Map(data.map((o) => [o.value, o.label]))
  const shown = data.map((o) => (o.value === (selected ?? ALL) ? { ...o, label: middleCut(o.label, SHOWN) } : o))
  // Typing searches the whole names, also the one shown cut.
  const filter: OptionsFilter = ({ options: items, search }) => {
    const wanted = search.trim().toLowerCase()
    return (items as ComboboxItem[]).filter((o) => (names.get(o.value) ?? o.label).toLowerCase().includes(wanted))
  }
  return { data: shown, marksOf, names, filter }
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
        staleMark="compact"
        emptyText={WORDS.empty}
        isEmpty={(d) => d.samples.length === 0 && selected === null}
      >
        {(d) => {
          const { data, marksOf, names, filter } = options(d.samples, selected)
          const selectedMarks = selected === null ? [] : (marksOf.get(selected) ?? [])
          return (
            <Select
              aria-label="Sample"
              // A long name is shortened in the input; the whole name is its title.
              title={selected ?? WORDS.all}
              size="sm"
              searchable
              allowDeselect={false}
              maxDropdownHeight={420}
              nothingFoundMessage="No sample matches"
              data={data}
              filter={filter}
              renderOption={({ option }) => withMarks(names.get(option.value) ?? option.label, marksOf.get(option.value) ?? [])}
              value={selected ?? ALL}
              onChange={(value) => setSelected(value === null || value === ALL ? null : value)}
              // The selected sample's marks sit beside the input as its
              // description, visible without opening the list.
              description={selectedMarks.length > 0 ? marksOnly(selectedMarks) : undefined}
              inputWrapperOrder={['input', 'description']}
              classNames={{ root: 'nm-sample-root', wrapper: 'nm-sample-input', option: 'nm-sample-option', description: 'nm-sample-marks' }}
            />
          )
        }}
      </QueryFrame>
    </span>
  )
}
