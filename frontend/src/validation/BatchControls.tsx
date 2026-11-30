import { useId } from 'react'

import type { ValidationResponse, ValidationSettingsText } from '../api/client'
import { OWN_WORDS, WORDS } from './words'

type Batch = ValidationResponse['view']['batch']

/**
 * The cumulative or single-batch choice, drawn only when the results folder
 * holds per-batch files (`batch.available`). It shows what the server
 * applied (`mode`, `batch`) and writes the URL: the single-batch view with
 * no batch named (the server takes the newest), a chosen batch, or the
 * cumulative view, which leaves both parameters out. The batch list is the
 * server's, newest first; `overflow_text` states how many it leaves out.
 */
export function BatchControls({ batch, onChange }: { batch: Batch; onChange: (patch: ValidationSettingsText) => void }) {
  const name = useId()
  const noteId = useId()
  return (
    <div className="nm-val-view">
      <fieldset className="nm-val-fieldset">
        <legend className="nm-val-label">{WORDS.view}</legend>
        <label className="nm-val-radio">
          <input
            type="radio"
            name={name}
            value="cumulative"
            checked={batch.mode === 'cumulative'}
            onChange={() => onChange({ view: undefined, batch: undefined })}
          />
          {WORDS.viewCumulative}
        </label>
        <label className="nm-val-radio">
          <input
            type="radio"
            name={name}
            value="batch"
            checked={batch.mode === 'batch'}
            onChange={() => onChange({ view: 'batch', batch: undefined })}
          />
          {WORDS.viewBatch}
        </label>
      </fieldset>
      {batch.mode === 'batch' ? (
        <div className="nm-val-field">
          <select
            aria-label={OWN_WORDS.batchChoice}
            className="nm-val-select"
            value={batch.batch ?? ''}
            aria-describedby={batch.overflow_text ? noteId : undefined}
            onChange={(e) => onChange({ view: 'batch', batch: e.currentTarget.value })}
          >
            {batch.batch === null ? <option value="" disabled>{WORDS.batchPlaceholder}</option> : null}
            {batch.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          {batch.overflow_text ? <small id={noteId} className="nm-val-muted">{batch.overflow_text}</small> : null}
        </div>
      ) : null}
    </div>
  )
}
