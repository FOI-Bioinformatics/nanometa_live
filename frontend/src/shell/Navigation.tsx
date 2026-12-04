import { Link } from '@tanstack/react-router'
import { useId } from 'react'

const HINT = 'in the current interface'

type Page = { name: string; to?: '/' | '/organisms' | '/taxonomy' | '/qc' | '/validation' | '/reports' | '/configuration' | '/watchlist' | '/preparation' }

// Each group's pages in the order of the current interface's tabs. A page
// with `to` is a page of this interface; one without exists only in the
// current interface.
const GROUPS: { name: string; pages: Page[] }[] = [
  {
    name: 'Monitoring',
    pages: [
      { name: 'Dashboard', to: '/' },
      { name: 'Organisms', to: '/organisms' },
      { name: 'Taxonomy', to: '/taxonomy' },
      { name: 'Quality Control', to: '/qc' },
      { name: 'Validation', to: '/validation' },
      { name: 'Reports', to: '/reports' },
    ],
  },
  {
    name: 'Set-up',
    pages: [
      { name: 'Configuration', to: '/configuration' },
      { name: 'Watchlist', to: '/watchlist' },
      { name: 'Preparation', to: '/preparation' },
      { name: 'Deployment' },
    ],
  },
]

// A page that exists only in the current interface: a real disabled control
// whose hint is visible text and is also its description.
function Later({ name }: { name: string }) {
  const hint = useId()
  return (
    <button type="button" className="nm-nav-item" disabled aria-describedby={hint}>
      <span>{name}</span>
      <span id={hint} className="nm-nav-hint">{HINT}</span>
    </button>
  )
}

function NavGroup({ name, pages }: (typeof GROUPS)[number]) {
  const heading = useId()
  return (
    <div role="group" aria-labelledby={heading} className="nm-nav-group">
      <div id={heading} className="nm-nav-heading">{name}</div>
      {pages.map((page) => (page.to === undefined ? <Later key={page.name} name={page.name} /> : (
        <Link
          key={page.name}
          to={page.to}
          search={(prev) => prev}
          className="nm-nav-item nm-nav-link"
          // The Dashboard is the root path: only an exact match marks it current.
          activeOptions={page.to === '/' ? { exact: true, includeSearch: false } : undefined}
        >
          {page.name}
        </Link>
      )))}
    </div>
  )
}

// The catalogue of components is review material, not an operator's page:
// one small link at the foot, outside the page groups.
export function Navigation() {
  return (
    <nav aria-label="Pages" className="nm-nav">
      {GROUPS.map((g) => <NavGroup key={g.name} {...g} />)}
      <div className="nm-nav-foot">
        <Link to="/catalogue" search={(prev) => prev} className="nm-nav-foot-link">Component catalogue</Link>
      </div>
    </nav>
  )
}
