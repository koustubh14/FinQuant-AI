import { Menu, User, X } from 'lucide-react'
import { useState } from 'react'
import type { ReactNode } from 'react'
import type { RouteMatch } from '../hooks/useRouter'
import { GlobalSearch } from './GlobalSearch'
import { ThemeToggle } from './ThemeToggle'

interface AppShellProps {
  route: RouteMatch
  navigate: (to: string) => void
  watchlistCount: number
  devDataNotice?: string | null
  children: ReactNode
}

const PRIMARY_NAV: Array<{ page: RouteMatch['page']; path: string; label: string }> = [
  { page: 'markets', path: '/', label: 'Markets' },
  { page: 'discover', path: '/discover', label: 'Discover' },
  { page: 'watchlist', path: '/watchlist', label: 'Watchlist' },
  { page: 'research', path: '/research', label: 'Research' },
  { page: 'portfolio', path: '/portfolio', label: 'Portfolio' },
  { page: 'quant', path: '/quant', label: 'Quant Lab' },
]

export function AppShell({
  route,
  navigate,
  watchlistCount,
  devDataNotice,
  children,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false)

  const go = (path: string) => {
    setMobileOpen(false)
    navigate(path)
  }

  return (
    <div className="fq-shell">
      <header className="fq-header">
        <div className="fq-header-inner">
          <a
            href="/"
            className="fq-brand"
            onClick={(e) => {
              e.preventDefault()
              go('/')
            }}
          >
            <span className="fq-brand-mark" aria-hidden="true">FQ</span>
            <span className="fq-brand-name">FinQuant</span>
          </a>

          <nav className="fq-nav" aria-label="Primary navigation">
            {PRIMARY_NAV.map((item) => {
              const active =
                route.page === item.page ||
                (item.page === 'markets' && route.page === 'equity')
              return (
                <a
                  key={item.path}
                  href={item.path}
                  className={`fq-nav-link${active ? ' active' : ''}`}
                  aria-current={active ? 'page' : undefined}
                  onClick={(e) => {
                    e.preventDefault()
                    go(item.path)
                  }}
                >
                  {item.label}
                  {item.page === 'watchlist' && watchlistCount > 0 ? (
                    <span className="nav-count">{watchlistCount}</span>
                  ) : null}
                </a>
              )
            })}
          </nav>

          <div className="fq-header-right">
            <GlobalSearch onSelect={(sym) => go(`/equity/${encodeURIComponent(sym)}`)} />
            <a
              href="/pricing"
              className={`fq-nav-link fq-pricing-link${route.page === 'pricing' ? ' active' : ''}`}
              onClick={(e) => {
                e.preventDefault()
                go('/pricing')
              }}
            >
              Pricing
            </a>
            <ThemeToggle />
            <button
              type="button"
              className="icon-btn"
              title="Account & Settings"
              aria-label="Account and Settings"
              onClick={() => go('/account')}
            >
              <User size={16} strokeWidth={1.9} />
            </button>
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen((v) => !v)}
            >
              {mobileOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>

        {mobileOpen ? (
          <nav className="fq-mobile-nav" aria-label="Mobile navigation">
            <div style={{ padding: '4px 0 8px' }}>
              <GlobalSearch onSelect={(sym) => go(`/equity/${encodeURIComponent(sym)}`)} />
            </div>
            {PRIMARY_NAV.map((item) => (
              <a
                key={item.path}
                href={item.path}
                className={`fq-mobile-link${route.page === item.page ? ' active' : ''}`}
                onClick={(e) => {
                  e.preventDefault()
                  go(item.path)
                }}
              >
                {item.label}
                {item.page === 'watchlist' && watchlistCount > 0 ? ` (${watchlistCount})` : ''}
              </a>
            ))}
            <a
              href="/pricing"
              className={`fq-mobile-link${route.page === 'pricing' ? ' active' : ''}`}
              onClick={(e) => {
                e.preventDefault()
                go('/pricing')
              }}
            >
              Pricing
            </a>
            <a
              href="/account"
              className={`fq-mobile-link${route.page === 'account' ? ' active' : ''}`}
              onClick={(e) => {
                e.preventDefault()
                go('/account')
              }}
            >
              Account
            </a>
          </nav>
        ) : null}
      </header>

      <div className="fq-notice-bar" role="note">
        <div className="fq-container fq-notice-inner">
          <span className="fq-status-dot" aria-hidden="true" />
          <span>
            {devDataNotice ||
              'Development data source, not licensed for commercial redistribution. Research & analytics only — not investment advice.'}
          </span>
        </div>
      </div>

      <main className="fq-main">
        <div className="fq-container">{children}</div>
      </main>

      <footer className="fq-footer">
        <div className="fq-container fq-footer-inner">
          <div className="small muted">
            <strong>FinQuant</strong> — Evidence-first Indian equity research &amp; quantitative analytics. Not SEBI-registered; not investment advice.
          </div>
          <div className="fq-footer-links small">
            <a href="/legal/methodology" onClick={(e) => { e.preventDefault(); go('/legal/methodology') }}>Methodology</a>
            <a href="/legal/risk" onClick={(e) => { e.preventDefault(); go('/legal/risk') }}>Risk Disclosure (Draft)</a>
            <a href="/legal/terms" onClick={(e) => { e.preventDefault(); go('/legal/terms') }}>Terms (Draft)</a>
            <a href="/legal/privacy" onClick={(e) => { e.preventDefault(); go('/legal/privacy') }}>Privacy (Draft)</a>
            <a href="/pricing" onClick={(e) => { e.preventDefault(); go('/pricing') }}>Pricing</a>
            <a href="/docs" target="_blank" rel="noreferrer">API Docs</a>
          </div>
        </div>
      </footer>
    </div>
  )
}
