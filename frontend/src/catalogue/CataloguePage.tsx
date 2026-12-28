// The component catalogue at /v2/catalogue: every component in every state,
// for review of how the interface looks and reads, and for development. It
// is loaded only when opened (router.tsx), so it adds nothing to the
// Dashboard's first load. The page's own chrome is plain, so that it does not
// compete with what it shows.

import './catalogue.css'

import { Button, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { useEffect } from 'react'

import { toneStyle } from '../theme/tone'
import { entries, groups, type Entry } from './entries'

const TITLE = 'Component catalogue (examples) - Nanometa Live'

// The catalogue sits inside the live shell: an example must never be taken for
// a result of the current run, on screen or on paper.
const NOTICE_LEAD = 'Examples only.'
const NOTICE_BODY = 'Everything below this line is built from fixed example data to show how the interface looks. '
  + 'Nothing here comes from the current run.'
// On paper the live bar is not printed (catalogue.css), so the print copies
// leave out the sentence that points to it.
const NOTICE_BAR = 'The run\'s own state is in the bar above.'

// The notice at the top of every printed page, in the page's margin. A rule
// in a style sheet would outlive the catalogue (the chunk's CSS stays loaded
// after navigating away), so it lives in a <style> element that exists only
// while this page is shown. Where page-margin boxes are not supported, the
// copies at the start of every group and the tag on every frame remain.
const PRINT_PAGE_CSS = `@media print {
  @page {
    margin: 22mm 12mm 14mm;
    @top-left {
      content: "(i) EXAMPLES ONLY - built from fixed example data to show how the interface looks. Nothing here comes from the current run.";
      font-family: sans-serif;
      font-size: 9pt;
      font-weight: 600;
      color: #1c4f8c;
      vertical-align: bottom;
      padding-bottom: 3mm;
      border-bottom: 0.5pt solid #1c4f8c;
    }
  }
}`

/**
 * The examples notice. On screen it opens the page and stays in view while
 * the page scrolls; it is not printed. A copy without the sentence about the
 * live bar opens every group in print only (hidden from assistive
 * technology, which reads the first one).
 */
function Notice({ print = false }: { print?: boolean }) {
  const t = toneStyle('info')
  return (
    <div
      data-catalogue-notice={print ? 'print' : 'top'}
      aria-hidden={print ? 'true' : undefined}
      role={print ? undefined : 'note'}
      className={print ? 'nm-cat-notice nm-cat-notice-print' : 'nm-cat-notice'}
      style={{ background: t.bg, color: t.fg, borderColor: t.border }}
    >
      <t.Icon size={20} aria-hidden="true" className="nm-cat-notice-icon" />
      <p><strong>{NOTICE_LEAD}</strong> {NOTICE_BODY}{print ? null : ` ${NOTICE_BAR}`}</p>
    </div>
  )
}

function ThemeSwitch() {
  const { setColorScheme } = useMantineColorScheme()
  const current = useComputedColorScheme('light', { getInitialValueInEffect: false })
  const next = current === 'dark' ? 'light' : 'dark'
  return (
    <p className="nm-cat-theme">
      <span>Shown in the {current} theme.</span>{' '}
      <Button variant="default" size="xs" className="nm-cat-toggle" onClick={() => setColorScheme(next)}>
        Show the {next} theme
      </Button>
    </p>
  )
}

function EntryFrame({ entry }: { entry: Entry }) {
  return (
    <article id={entry.id} className="nm-cat-entry" aria-labelledby={`${entry.id}-title`}>
      {/* Not a heading: the framed component brings its own (an h2 for the banner), and an h3 here put it above them. */}
      <p id={`${entry.id}-title`} className="nm-cat-entry-title">{entry.title}</p>
      <p className="nm-cat-meta">
        <a href={`#${entry.id}`} className="nm-cat-id">{entry.id}</a>
        <span>{entry.source}</span>
        <span>Connection: {entry.connection}</span>
      </p>
      {entry.caption !== undefined ? (
        <p className="nm-cat-caption"><strong>Catalogue note:</strong> {entry.caption}</p>
      ) : null}
      <div data-entry-frame className={`nm-cat-frame nm-cat-frame-${entry.width}`}>
        {/* Catalogue chrome inside the border, so a cropped or printed frame still says what it is. */}
        <div className="nm-cat-frame-head"><span className="nm-cat-tag">Example</span></div>
        <div data-entry-content className="nm-cat-frame-body">{entry.render()}</div>
      </div>
    </article>
  )
}

export function CataloguePage() {
  // The entries are drawn after the page is opened, so a link to one of them
  // (#<id>) is followed here rather than by the browser on load.
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1))
    if (id !== '') document.getElementById(id)?.scrollIntoView()
  }, [])

  useEffect(() => {
    const previous = document.title
    document.title = TITLE
    return () => {
      document.title = previous
    }
  }, [])

  return (
    <div className="nm-catalogue">
      <Notice />
      <style>{PRINT_PAGE_CSS}</style>
      <div className="nm-cat-head">
        <h1 className="nm-cat-h1">Component catalogue</h1>
        <p className="nm-cat-intro">
          Every component of the new interface, in each state it is designed to show. Each entry is drawn from a
          response fixture written by the Python test suite (tests/fixtures/api/) or, where its source says so,
          from a state set up for the catalogue. Nothing on this page is read from the server: the entries are
          fixed, and only the top bar above the page is live.
        </p>
        <p className="nm-cat-intro">
          Each entry gives its id (also its link), what it is drawn from and the connection state it is shown in.
          A catalogue note is the catalogue's own explanation, never text of the interface. {entries.length} entries.
        </p>
        <ThemeSwitch />
      </div>
      <nav aria-label="Catalogue contents" className="nm-cat-toc">
        <ol>
          {groups.map((g) => (
            <li key={g.id}>
              <a href={`#${g.id}`}>{g.title}</a>{' '}
              <span className="nm-cat-count">({entries.filter((e) => e.group === g.id).length})</span>
            </li>
          ))}
        </ol>
      </nav>
      {groups.map((g) => (
        <section key={g.id} id={g.id} aria-labelledby={`${g.id}-heading`} className="nm-cat-group">
          <Notice print />
          <h2 id={`${g.id}-heading`} className="nm-cat-h2">{g.title}</h2>
          <p className="nm-cat-intro">{g.description}</p>
          {entries.filter((e) => e.group === g.id).map((e) => <EntryFrame key={e.id} entry={e} />)}
        </section>
      ))}
    </div>
  )
}
