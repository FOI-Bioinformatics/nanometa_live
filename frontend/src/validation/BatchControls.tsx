import { useId, useState } from 'react'

import type { ValidationResponse, ValidationSettingsText } from '../api/client'
import { OWN_WORDS, WORDS } from './words'

type Batch = ValidationResponse['view']['batch']
type Mode = Batch['mode']

/**
 * The cumulative or single-batch choice, drawn only when the results folder
 * holds per-batch files (`batch.available`). It shows what the server
 * applied (`mode`, `batch`) and writes the URL: Single batch sets the view
 * and keeps a batch already named (none: the server takes the newest), a
 * chosen batch names it, and Cumulative leaves both parameters out. The
 * batch list is the server's, newest first; `overflow_text` states how many
 * it leaves out.
 *
 * The controls stay mounted while the chosen view is requested (`updating`:
 * the previous view is shown), so focus stays on them. Only while that
 * request is in flight and the answer it was made on is still the one shown,
 * they show the choice just made, not the applied one, so that stepping
 * through the batches with the arrow keys moves on from the batch requested;
 * a new answer, or a failed request, ends it. The radios act on click, so
 * Cumulative can be chosen again when the view shown is cumulative but the
 * requested one failed.
 */
export function BatchControls({ batch, updating, onChange }: {
  batch: Batch
  updating: boolean
  onChange: (patch: ValidationSettingsText) => void
}) {
  const name = useId()
  const noteId = useId()
  const [requested, setRequested] = useState<{ on: Batch; mode: Mode; batch: string | null } | null>(null)
  const pending = updating && requested !== null && requested.on === batch ? requested : null
  const mode = pending?.mode ?? batch.mode
  const chosenBatch = pending === null ? batch.batch : pending.batch
  const choose = (next: Mode, nextBatch: string | null, patch: ValidationSettingsText) => {
    setRequested({ on: batch, mode: next, batch: nextBatch })
    onChange(patch)
  }
  return (
    <div className="nm-val-view">
      <fieldset className="nm-val-fieldset">
        <legend className="nm-val-label">{WORDS.view}</legend>
        <label className="nm-val-radio">
          <input
            type="radio"
            name={name}
            value="cumulative"
            checked={mode === 'cumulative'}
            readOnly
            onClick={() => choose('cumulative', null, { view: undefined, batch: undefined })}
          />
          {WORDS.viewCumulative}
        </label>
        <label className="nm-val-radio">
          <input
            type="radio"
            name={name}
            value="batch"
            checked={mode === 'batch'}
            readOnly
            onClick={() => choose('batch', chosenBatch, { view: 'batch' })}
          />
          {WORDS.viewBatch}
        </label>
      </fieldset>
      {mode === 'batch' ? (
        <div className="nm-val-field">
          <select
            aria-label={OWN_WORDS.batchChoice}
            className="nm-val-select"
            value={chosenBatch ?? ''}
            aria-describedby={batch.overflow_text ? noteId : undefined}
            onChange={(e) => {
              const value = e.currentTarget.value
              choose('batch', value, { view: 'batch', batch: value })
            }}
          >
            {chosenBatch === null ? <option value="" disabled>{WORDS.batchPlaceholder}</option> : null}
            {batch.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          {batch.overflow_text ? <small id={noteId} className="nm-val-muted">{batch.overflow_text}</small> : null}
        </div>
      ) : null}
      <span role="status" className={updating ? 'nm-val-updating' : undefined}>{updating ? OWN_WORDS.updating : ''}</span>
    </div>
  )
}
