import { IconAlertTriangle, IconDna2 } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { formatCount } from '../components/format'
import { assemblyStateStyle, toneStyle } from '../theme/tone'
import { KpiRow } from './Kpis'
import { WORDS } from './words'

type Assembly = components['schemas']['AssemblyViewModel']
type Block = components['schemas']['AssemblyBlockView']
type Declined = components['schemas']['DeclinedTargetView']

/** A caution that is always shown in full: never folded away or put in a tooltip. */
function Caution({ title, text, mark }: { title?: string; text: string; mark: 'depth' | 'override' | 'failed' }) {
  const s = toneStyle('caution')
  return (
    <p
      className="nm-rep-caution"
      data-tone="caution"
      {...{ [`data-${mark}-note`]: '' }}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <IconAlertTriangle size={16} aria-hidden="true" style={{ flex: 'none' }} />
      <span>
        {title ? <strong className="nm-rep-caution-title">{title}</strong> : null}
        {text ? <span>{text}</span> : null}
      </span>
    </p>
  )
}

/**
 * One produced assembly: its target, its figures (median depth among them),
 * the depth caveat below 10x and the low-depth override's note (each always
 * visible when sent), and its longest contigs.
 */
function AssemblyBlock({ block: b }: { block: Block }) {
  const id = useId()
  return (
    <article aria-labelledby={id} className="nm-rep-assembly">
      <h3 id={id} className="nm-rep-subheading">{b.target}</h3>
      <KpiRow kpis={b.kpis} />
      {b.depth_note ? <Caution text={b.depth_note} mark="depth" /> : null}
      {b.low_depth_override || b.override_note ? <Caution text={b.override_note} mark="override" /> : null}
      {b.contigs.length > 0 ? (
        <div className="nm-rep-scroll">
          <table className="nm-rep-table" aria-labelledby={id}>
            <thead>
              <tr>
                <th scope="col">{WORDS.columnContig}</th>
                <th scope="col" data-numeric="">{WORDS.columnLength}</th>
                <th scope="col" data-numeric="">{WORDS.columnDepth}</th>
                <th scope="col">{WORDS.columnCircular}</th>
              </tr>
            </thead>
            <tbody>
              {b.contigs.map((c) => (
                <tr key={c.name}>
                  <td>{c.name}</td>
                  <td data-numeric="">{formatCount(c.length)}</td>
                  <td data-numeric="">{c.depth_text}</td>
                  <td>{c.circular ? WORDS.yes : WORDS.no}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="nm-rep-detail">{b.contigs_note}</p>
      )}
    </article>
  )
}

/**
 * The targets the pipeline measured and declined: each its target, its
 * reason, the depth reached as a bar against the depth needed (no bar when
 * the record states no depth) and the pipeline's own text, which states the
 * depth and the shortfall. The bar is decorative to assistive technology:
 * the text carries the numbers.
 */
function DeclinedList({ title, message, rows }: { title: string; message: string; rows: readonly Declined[] }) {
  const id = useId()
  return (
    <div className="nm-rep-declined">
      {title ? <h3 id={id} className="nm-rep-subheading">{title}</h3> : null}
      {message ? <p className="nm-rep-detail">{message}</p> : null}
      <ul className="nm-rep-list" aria-labelledby={title ? id : undefined}>
        {rows.map((d, i) => (
          // Records without an attempt number are all listed, so a target may repeat.
          <li key={`${i}|${d.target}`} className="nm-rep-declined-row">
            <div className="nm-rep-declined-head">
              <strong>{d.target}</strong>
              <span className="nm-rep-badge">{d.reason_label}</span>
            </div>
            {d.depth_percent !== null && d.depth_tone !== null ? <DepthBar percent={d.depth_percent} tone={d.depth_tone} /> : null}
            <p className="nm-rep-detail">{d.detail}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The depth reached as a bar, in the tone the API decided (short of the depth needed, or at it). */
function DepthBar({ percent, tone }: { percent: number; tone: NonNullable<Declined['depth_tone']> }) {
  const s = toneStyle(tone)
  return (
    <div className="nm-rep-bar" data-depth-bar="" data-tone={tone} aria-hidden="true" style={{ background: s.bg, borderColor: s.border }}>
      <div className="nm-rep-bar-fill" data-depth-fill="" style={{ width: `${percent}%`, background: s.border }} />
    </div>
  )
}

/** The state's title and message as sent, with its icon and tone. */
function StateLine({ assembly: a }: { assembly: Assembly }) {
  if (!a.title && !a.message) return null
  const s = assemblyStateStyle(a.state)
  return (
    <div className="nm-rep-state" data-tone={s.tone} style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        {a.title ? <strong className="nm-rep-state-title">{a.title}</strong> : null}
        {a.message ? <p className="nm-rep-state-message">{a.message}</p> : null}
      </div>
    </div>
  )
}

/**
 * The assembly card, in every state the API sends (off, awaiting, unknown,
 * failed, declined, produced): never an empty card, a failure never reads
 * as "not enabled", and a set of fragments never reads as a genome. Beside
 * produced assemblies, the declined targets and the failed tasks; in every
 * state, the decision records the pipeline wrote that this version does not
 * recognise.
 */
export function AssemblyPanel({ assembly: a }: { assembly: Assembly }) {
  const headingId = useId()
  const unrecognisedId = useId()
  return (
    <section aria-labelledby={headingId} className="nm-rep-card" data-assembly-state={a.state}>
      <h2 id={headingId} className="nm-rep-heading">
        <IconDna2 size={18} aria-hidden="true" />
        <span>{WORDS.assembly}</span>
      </h2>
      <div className="nm-rep-body">
        <StateLine assembly={a} />
        {a.assemblies.map((b, i) => <AssemblyBlock key={`${i}|${b.target}`} block={b} />)}
        {a.declined.length > 0 ? <DeclinedList title={a.declined_title} message={a.declined_message} rows={a.declined} /> : null}
        {a.failed_title || a.failed_message ? (
          <Caution title={a.failed_title} text={a.failed_message} mark="failed" />
        ) : null}
        {a.unrecognised.length > 0 ? (
          <div className="nm-rep-unrecognised">
            <h3 id={unrecognisedId} className="nm-rep-subheading">{a.unrecognised_title}</h3>
            <ul className="nm-rep-list" aria-labelledby={unrecognisedId}>
              {a.unrecognised.map((u, i) => <li key={`${i}|${u.target}`}>{u.text}</li>)}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  )
}
