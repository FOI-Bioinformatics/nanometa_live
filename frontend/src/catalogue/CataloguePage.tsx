// The component catalogue at /v2/catalogue: every component in every state,
// for review of how the interface looks and reads, and for development. It
// is loaded only when opened (router.tsx), so it adds nothing to the
// Dashboard's first load. The page's own chrome is plain, so that it does not
// compete with what it shows.

import './catalogue.css'

import { Button, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { useEffect } from 'react'

import { entries, groups, type Entry } from './entries'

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
      <h3 id={`${entry.id}-title`} className="nm-cat-entry-title">{entry.title}</h3>
      <p className="nm-cat-meta">
        <a href={`#${entry.id}`} className="nm-cat-id">{entry.id}</a>
        <span>{entry.source}</span>
        <span>Connection: {entry.connection}</span>
      </p>
      {entry.caption !== undefined ? (
        <p className="nm-cat-caption"><strong>Catalogue note:</strong> {entry.caption}</p>
      ) : null}
      <div data-entry-frame className={`nm-cat-frame nm-cat-frame-${entry.width}`}>{entry.render()}</div>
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

  return (
    <div className="nm-catalogue">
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
          <h2 id={`${g.id}-heading`} className="nm-cat-h2">{g.title}</h2>
          <p className="nm-cat-intro">{g.description}</p>
          {entries.filter((e) => e.group === g.id).map((e) => <EntryFrame key={e.id} entry={e} />)}
        </section>
      ))}
    </div>
  )
}
