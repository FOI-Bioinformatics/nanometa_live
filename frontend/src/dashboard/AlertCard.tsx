import { useId } from 'react'

import type { AlertsResponse } from '../api/client'
import { Count } from '../components/Count'
import { ValidationBadge } from '../components/ValidationBadge'
import { alertTierStyle } from '../theme/tone'
import { SampleAttribution } from './SampleAttribution'
import { MATCHES_WORDS, TIER_WORDS, WORDS, percentText } from './words'

type Card = AlertsResponse['panel']['cards'][number]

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
          {TIER_WORDS[card.tier]}
        </span>
        {card.validation ? (
          <ValidationBadge status={card.validation.status} label={card.validation.label} detail={card.validation.detail} />
        ) : null}
      </div>
      <div className="nm-card-name">
        <Heading id={nameId} className="nm-card-organism">{name}</Heading>
        {card.common_name ? <span className="nm-card-common">({card.common_name})</span> : null}
      </div>
      <p className="nm-card-metrics">
        <span><Count value={card.reads} /> {MATCHES_WORDS[card.tier]}</span>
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
