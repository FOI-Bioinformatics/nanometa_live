import { useId } from 'react'

import type { AlertsResponse } from '../api/client'
import { Count } from '../components/Count'
import { ValidationBadge } from '../components/ValidationBadge'
import { useReportOpener } from '../report/opener'
import { alertTierStyle } from '../theme/tone'
import { Acknowledgement } from './Acknowledgement'
import { SampleAttribution } from './SampleAttribution'
import { MATCHES_WORDS, REPORT_CONTROL_WORDS, TIER_WORDS, WORDS, percentText } from './words'

type Card = AlertsResponse['panel']['cards'][number]

/**
 * One watched organism above its alert threshold, as the API sent it: the
 * tier's icon and word, the organism (with "or <name>" for each database
 * node it shares), its common name, reads, abundance, read support and the
 * recommendation where they are sent (read support as its label, with the
 * explanation of the bands as its tooltip), the validation badge, the samples
 * that carry it, what the server states of its acknowledgement with the
 * button it offers, which changes nothing else of the card, and the control
 * that opens its Pathogen Report (by the card's report key; only inside a
 * ReportHost and for a card with one). `resultsDir` is the folder of the
 * answer the card was drawn from, which an acknowledgement names; without it
 * the card shows no acknowledgement. A list
 * item, named by the organism, whose heading level is one below the heading
 * the card sits under (`headingLevel`).
 */
export function AlertCard({ card, resultsDir, headingLevel = 4 }: { card: Card; resultsDir?: string; headingLevel?: 3 | 4 }) {
  const Heading = headingLevel === 3 ? 'h3' : 'h4'
  const tier = alertTierStyle(card.tier)
  const nameId = useId()
  const name = [card.name, ...card.ambiguous_with].join(' or ')
  const openReport = useReportOpener()
  // The card's report key, decided in Python and unique across the panel:
  // the alert route matches a card by that field alone, so entries that
  // share an NCBI taxid (the E. coli forks, all 562), and a database node
  // equal to another card's NCBI taxid, each open their own card.
  const taxid = card.report_key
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
        {/* Which report row the reads were counted at, decided in Python
            (owner question 2 of plan 4g): one entry keeps one row, its own
            where it has one, so a watched subspecies is counted at its own
            row and its species' larger count is stated here. */}
        {card.counted_note !== null ? <span>{card.counted_note}</span> : null}
      </p>
      {card.recommendation !== null ? (
        <p className="nm-card-recommendation">
          <strong>{WORDS.recommendation}</strong> {card.recommendation}
        </p>
      ) : null}
      <SampleAttribution card={card} />
      {card.acknowledgement !== null && card.entry !== null && resultsDir !== undefined ? (
        <Acknowledgement
          state={card.acknowledgement}
          request={{ results_dir: resultsDir, entry: card.entry, reads: card.reads }}
          describedBy={nameId}
          className="nm-card-ack"
        />
      ) : null}
      {/* A plain button, one element per card: the page holds up to 30 cards
          within its element budget (DASH-56). */}
      {openReport !== null && taxid !== null ? (
        <button
          type="button"
          className="nm-report-control-button nm-card-report"
          aria-describedby={nameId}
          onClick={() => openReport({ kind: 'alert', key: taxid })}
        >
          {REPORT_CONTROL_WORDS[card.tier]}
        </button>
      ) : null}
    </li>
  )
}
