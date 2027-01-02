import { Link } from '@tanstack/react-router'
import { useId, type MouseEvent } from 'react'

type Page = { name: string; to: '/' | '/organisms' | '/taxonomy' | '/qc' | '/validation' | '/reports' | '/configuration' | '/watchlist' | '/preparation' | '/deployment' }

// Each group's pages in the order of the current interface's tabs.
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
      { name: 'Deployment', to: '/deployment' },
    ],
  },
]

function NavGroup({ name, pages }: (typeof GROUPS)[number]) {
  const heading = useId()
  return (
    <div role="group" aria-labelledby={heading} className="nm-nav-group">
      <div id={heading} className="nm-nav-heading">{name}</div>
      {pages.map((page) => (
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
      ))}
    </div>
  )
}

// The catalogue of components is review material, not an operator's page:
// one small link at the foot, outside the page groups.
export function Navigation({ id, onClick }: { id?: string; onClick?: (e: MouseEvent) => void }) {
  return (
    <nav id={id} aria-label="Pages" className="nm-nav" onClick={onClick}>
      {GROUPS.map((g) => <NavGroup key={g.name} {...g} />)}
      <div className="nm-nav-foot">
        <Link to="/catalogue" search={(prev) => prev} className="nm-nav-foot-link">Component catalogue</Link>
      </div>
    </nav>
  )
}
