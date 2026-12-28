import { useId, useState } from 'react'

import type { AlertsResponse } from '../api/client'
import { useConnection } from '../api/connection'
import { isGone, useAlertSamples } from '../api/queries'
import { Count } from '../components/Count'
import { formatCount } from '../components/format'
import { QueryFrame } from '../components/QueryFrame'
import { SampleMark } from '../components/SampleMark'
import { StaleMark, StateFrame } from '../components/StateFrame'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { OWN_WORDS, WORDS, percentText } from './words'

type Card = AlertsResponse['panel']['cards'][number]
type Validation = NonNullable<Card['validation']>

/**
 * Where a detection was found: the samples the card carries, each a chip
 * with its display name (as sent; `sample` is the key) and reads (a negative control says so in words), then
 * "+N more" when the card counts more samples than it carries. Opening it
 * fetches every sample of the card (GET /alerts/{attribution_taxid}/samples)
 * then, not before, and lists them in a scrollable region the keyboard can
 * reach. Without an attribution key the full list cannot be fetched, and the
 * row states the count instead. A card without samples has no row.
 */
export function SampleAttribution({ card }: { card: Card }) {
  const [open, setOpen] = useState(false)
  const listId = useId()
  if (card.samples.length === 0) return null
  const hidden = card.sample_count - card.samples.length
  const taxid = card.attribution_taxid
  return (
    <div className="nm-attr">
      <div role="group" aria-label={WORDS.detectedInName} className="nm-attr-row">
        <span className="nm-attr-label" aria-hidden="true">{WORDS.detectedIn}</span>
        <ul className="nm-chips">
          {card.samples.map((s, i) => (
            <li key={s.sample} className="nm-chip">
              {/* The title sits inside the item, so the item is not named by it. */}
              <span className="nm-chip-body" title={WORDS.chipTitle(formatCount(s.reads), percentText(s.abundance), i + 1)}>
                <span className="nm-chip-name">{s.display_name}</span>
                {s.is_negative_control ? <>{' '}<SampleMark text={SAMPLE_WORDS.negativeControl} /></> : null}
                {' '}
                <span className="nm-chip-reads"><Count value={s.reads} /> {WORDS.reads}</span>
              </span>
            </li>
          ))}
        </ul>
        {hidden > 0 && taxid !== null ? (
          <button
            type="button"
            className="nm-chip nm-chip-more"
            aria-expanded={open}
            aria-controls={open ? listId : undefined}
            onClick={() => setOpen((o) => !o)}
          >
            {WORDS.more(hidden)}
          </button>
        ) : null}
        {hidden > 0 && taxid === null ? <span className="nm-attr-count">{OWN_WORDS.inAll(card.sample_count)}</span> : null}
      </div>
      {open && taxid !== null ? <AllSamples id={listId} taxid={taxid} validation={card.validation} /> : null}
    </div>
  )
}

function AllSamples({ id, taxid, validation }: { id: string; taxid: number; validation: Validation | null }) {
  const query = useAlertSamples(taxid, true)
  const connection = useConnection()
  // A lost connection is marked once, at the top of the alert panel. The list
  // marks itself (compactly) only when its own request failed while the
  // connection is up, which nothing else on the page would show.
  const ownFailure = query.isError && connection !== 'lost'
  return (
    <div id={id} className="nm-attr-all">
      {validation ? <p className="nm-attr-detail">{validation.detail}</p> : null}
      {isGone(query.error) ? (
        // The card has left the server's panel: asking again cannot help.
        <StateFrame state="error" errorText={OWN_WORDS.alertSamplesGone}>{null}</StateFrame>
      ) : <QueryFrame query={query} marksStale errorText={OWN_WORDS.alertSamplesError}>
        {(d) => (
          <>
            {ownFailure ? <StaleMark receivedAt={query.dataUpdatedAt} mark="compact" /> : null}
            <div
              role="region"
              aria-label={WORDS.allSamples(d.samples.length)}
              tabIndex={0}
              className="nm-attr-scroll"
            >
              <div className="nm-attr-caption" aria-hidden="true">{WORDS.allSamples(d.samples.length)}</div>
              <table className="nm-attr-table">
                <thead>
                  <tr>
                    <th scope="col" className="nm-num">{OWN_WORDS.columnRank}</th>
                    <th scope="col">{WORDS.columnSample}</th>
                    <th scope="col" className="nm-num">{OWN_WORDS.columnPopoverReads}</th>
                    <th scope="col" className="nm-num">{WORDS.ofSample}</th>
                  </tr>
                </thead>
                <tbody>
                  {d.samples.map((s, i) => (
                    <tr key={s.sample}>
                      <td className="nm-num">{i + 1}</td>
                      <td>
                        {s.display_name}
                        {s.is_negative_control ? <>{' '}<SampleMark text={SAMPLE_WORDS.negativeControl} /></> : null}
                      </td>
                      <td className="nm-num"><Count value={s.reads} /></td>
                      <td className="nm-num nm-count">{percentText(s.abundance)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </QueryFrame>}
    </div>
  )
}
