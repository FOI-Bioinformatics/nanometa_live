import { useId } from 'react'

import { validationStatusStyle } from '../theme/tone'
import { WORDS } from './words'

const STATUSES = [
  ['confirmed', WORDS.helpConfirmedLabel, WORDS.helpConfirmed],
  ['partial', WORDS.helpPartialLabel, WORDS.helpPartial],
  ['low', WORDS.helpLowLabel, WORDS.helpLow],
  ['no_data', WORDS.helpNoDataLabel, WORDS.helpNoData],
] as const

const TODO = [
  [WORDS.todoConfirmedLabel, WORDS.todoConfirmed],
  [WORDS.todoPartialLabel, WORDS.todoPartial],
  [WORDS.todoLowLabel, WORDS.todoLow],
  [WORDS.todoNoDataLabel, WORDS.todoNoData],
] as const

/**
 * The help card, in the words of the current interface: what each status
 * means (each with the icon of its card, never green or red) and what to
 * do, and the caution that a confirmed result is read beside other
 * evidence. As in the current interface it has no line for Failed.
 */
export function ValidationHelp() {
  const titleId = useId()
  return (
    <section className="nm-val-help" aria-labelledby={titleId}>
      <h2 id={titleId} className="nm-val-section-title">{WORDS.helpTitle}</h2>
      <div className="nm-val-help-columns">
        <div>
          <h3 className="nm-val-help-heading">{WORDS.helpStatusHeading}</h3>
          <ul>
            {STATUSES.map(([status, label, text]) => {
              const s = validationStatusStyle(status)
              return (
                <li key={status}>
                  <s.Icon size={16} aria-hidden="true" style={{ color: s.fg, flex: 'none' }} />
                  <span><strong>{label}</strong>{text}</span>
                </li>
              )
            })}
          </ul>
        </div>
        <div>
          <h3 className="nm-val-help-heading">{WORDS.helpTodoHeading}</h3>
          <ul>
            {TODO.map(([label, text]) => <li key={label}><span><strong>{label}</strong>{text}</span></li>)}
          </ul>
        </div>
      </div>
      <hr className="nm-val-rule" />
      <p className="nm-val-muted"><strong>{WORDS.importantLabel}</strong>{WORDS.important}</p>
    </section>
  )
}
