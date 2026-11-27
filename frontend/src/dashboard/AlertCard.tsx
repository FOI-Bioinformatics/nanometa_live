import { VisuallyHidden } from '@mantine/core'
import { useId } from 'react'

import type { AlertsResponse } from '../api/client'
import { Count } from '../components/Count'
import { alertTierStyle, validationStyle } from '../theme/tone'
import { SampleAttribution } from './SampleAttribution'
import { percentText, WORDS } from './words'

type Card = AlertsResponse['panel']['cards'][number]
type Validation = NonNullable<Card['validation']>

/**
 * One watched organism above its alert threshold, as the API sent it: the
 * tier's icon and word, the organism (with "or <name>" for each database
 * node it shares), its common name, reads, abundance, read support and the
 * recommendation where they are sent (read support as its label, with the
 * explanation of the bands as its tooltip), the validation badge, and the samples
 * that carry it. A list item, named by the organism, whose heading level is
 * one below the heading the card sits under (`headingLevel`).
 */
export function AlertCard({ card, headingLevel = 4 }: { card: Card; headingLevel?: 3 | 4 }) {
  const Heading = headingLevel === 3 ? 'h3' : 'h4'
  const tier = alertTierStyle(card.tier)
  const nameId = useId()
  const name = [card.name, ...card.ambiguous_with].join(' or ')
  return (
    <li
      aria-labelledby={nameId}
      className="nm-card"
      data-tone={tier.tone}
      style={{ borderLeftColor: tier.border, background: tier.filled ? tier.bg : undefined }}
    >
      <div className="nm-card-head">
        <span className="nm-card-tier" data-tier={card.tier} style={{ background: tier.bg, color: tier.fg, borderColor: tier.border }}>
          <tier.Icon size={16} aria-hidden="true" />
          {WORDS.tier[card.tier]}
        </span>
        {card.validation ? <ValidationBadge validation={card.validation} /> : null}
      </div>
      <div className="nm-card-name">
        <Heading id={nameId} className="nm-card-organism">{name}</Heading>
        {card.common_name ? <span className="nm-card-common">({card.common_name})</span> : null}
      </div>
      <p className="nm-card-metrics">
        <span><Count value={card.reads} /> {WORDS.matches[card.tier]}</span>
        <span>{percentText(card.abundance_pct)}{WORDS.ofSample}</span>
        {card.confidence_label !== null ? (
          <span title={card.confidence_detail ?? undefined}>{card.confidence_label}</span>
        ) : null}
      </p>
      {card.recommendation !== null ? (
        <p className="nm-card-recommendation">
          <strong>{WORDS.recommendation}</strong> {card.recommendation}
        </p>
      ) : null}
      <SampleAttribution card={card} />
    </li>
  )
}

/** The badge Python words (label, detail); its colour and icon follow the status. */
function ValidationBadge({ validation }: { validation: Validation }) {
  const s = validationStyle(validation.status)
  const detailId = useId()
  return (
    <>
      <span
        className="nm-validation"
        data-validation={validation.status}
        title={validation.detail}
        aria-describedby={detailId}
        style={{ background: s.bg, color: s.fg, borderColor: s.border }}
      >
        <s.Icon size={14} aria-hidden="true" />
        {validation.label}
      </span>
      <VisuallyHidden id={detailId}>{validation.detail}</VisuallyHidden>
    </>
  )
}
