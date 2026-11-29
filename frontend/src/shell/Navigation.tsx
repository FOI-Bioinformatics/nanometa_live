import { Link } from '@tanstack/react-router'
import { useId } from 'react'

const HINT = 'in the current interface'

// Each group's pages in the order of the current interface's tabs: `later`
// are the pages that exist only there; the Monitoring group (`dashboard`)
// links the Dashboard and Organisms before them and Reports after them.
const GROUPS: { name: string; later: string[]; dashboard?: boolean }[] = [
  { name: 'Monitoring', dashboard: true, later: ['Taxonomy', 'Quality Control', 'Validation'] },
  { name: 'Set-up', later: ['Configuration', 'Watchlist', 'Preparation', 'Deployment'] },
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

function NavGroup({ name, later, dashboard }: (typeof GROUPS)[number]) {
  const heading = useId()
  return (
    <div role="group" aria-labelledby={heading} className="nm-nav-group">
      <div id={heading} className="nm-nav-heading">{name}</div>
      {dashboard ? (
        <Link
          to="/"
          search={(prev) => prev}
          className="nm-nav-item nm-nav-link"
          activeOptions={{ exact: true, includeSearch: false }}
        >
          Dashboard
        </Link>
      ) : null}
      {dashboard ? (
        <Link to="/organisms" search={(prev) => prev} className="nm-nav-item nm-nav-link">
          Organisms
        </Link>
      ) : null}
      {later.map((page) => <Later key={page} name={page} />)}
      {dashboard ? (
        <Link to="/reports" search={(prev) => prev} className="nm-nav-item nm-nav-link">
          Reports
        </Link>
      ) : null}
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
