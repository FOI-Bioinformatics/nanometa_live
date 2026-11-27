import { IconCheck } from '@tabler/icons-react'
import { Fragment, useId, useRef, useState, type KeyboardEvent } from 'react'

import type { SamplesResponse } from '../api/client'
import { useSamples } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS, sampleMarks } from '../components/sampleWords'
import { useSelectedSample } from '../shell/useSelectedSample'
import { WORDS } from './words'

type Sample = SamplesResponse['samples'][number]

interface Item {
  name: string | null
  label: string
  marks: string[]
}

const STEP: Record<string, (i: number, last: number) => number> = {
  ArrowDown: (i, last) => Math.min(i + 1, last),
  ArrowRight: (i, last) => Math.min(i + 1, last),
  ArrowUp: (i) => Math.max(i - 1, 0),
  ArrowLeft: (i) => Math.max(i - 1, 0),
  Home: () => 0,
  End: (_i, last) => last,
}

/**
 * Every sample, first All Samples, each with its marks in words (no data,
 * negative control, unreadable reports). A listbox with one tab stop: the
 * arrow keys, Home and End move between samples, Enter or Space selects,
 * and a click selects. The selected one is highlighted and carries a check
 * mark and aria-selected, so it is not told by colour alone.
 */
export function SampleList({ samples, selected, onSelect }:
  { samples: Sample[]; selected: string | null; onSelect: (sample: string | null) => void }) {
  const items: Item[] = [
    { name: null, label: SAMPLE_WORDS.all, marks: [] },
    ...samples.map((s) => ({ name: s.name, label: s.display_name, marks: sampleMarks(s) })),
  ]
  const selectedIndex = items.findIndex((it) => it.name === selected)
  // The option that holds the tab stop: the one last focused while focus is
  // in the list, otherwise the selected one (All Samples when none is).
  const [cursor, setCursor] = useState<number | null>(null)
  const stop = cursor ?? Math.max(selectedIndex, 0)
  const refs = useRef<(HTMLLIElement | null)[]>([])

  function onKeyDown(event: KeyboardEvent<HTMLLIElement>, index: number) {
    const step = STEP[event.key]
    if (step) {
      event.preventDefault()
      const next = step(index, items.length - 1)
      setCursor(next)
      refs.current[next]?.focus()
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(items[index].name)
    }
  }

  return (
    <ul
      role="listbox"
      aria-label={WORDS.samples}
      className="nm-samples"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setCursor(null)
      }}
    >
      {items.map((it, i) => {
        const isSelected = i === selectedIndex
        return (
          <li
            key={it.name === null ? 'all' : `sample:${it.name}`}
            ref={(el) => {
              refs.current[i] = el
            }}
            role="option"
            aria-selected={isSelected}
            tabIndex={i === stop ? 0 : -1}
            className="nm-sample-row"
            onClick={() => {
              setCursor(i)
              onSelect(it.name)
            }}
            onFocus={() => setCursor(i)}
            onKeyDown={(e) => onKeyDown(e, i)}
          >
            {isSelected ? <IconCheck size={14} aria-hidden="true" className="nm-sample-check" /> : null}
            <span className="nm-sample-name">{it.label}</span>
            {/* The space is a text node of the option, so its name reads "barcode07 no data". */}
            {it.marks.map((m) => <Fragment key={m}>{' '}<SampleMark text={m} /></Fragment>)}
          </li>
        )
      })}
    </ul>
  )
}

/** The sample list on the Dashboard: the samples query and the `sample` search parameter. */
export function DashboardSamples() {
  const query = useSamples()
  const [selected, setSelected] = useSelectedSample()
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className="nm-section">
      <h2 id={headingId} className="nm-section-heading">{WORDS.samples}</h2>
      <QueryFrame
        query={query}
        retry={false}
        errorText={WORDS.samplesError}
        staleText=""
        // The banner and the alert panel carry the prominent marks; the list
        // takes the compact one.
        staleMark="compact"
        emptyText={SAMPLE_WORDS.empty}
        isEmpty={(d) => d.samples.length === 0}
      >
        {(d) => <SampleList samples={d.samples} selected={selected} onSelect={setSelected} />}
      </QueryFrame>
    </section>
  )
}
