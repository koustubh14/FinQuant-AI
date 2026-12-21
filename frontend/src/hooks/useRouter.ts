import { useCallback, useEffect, useState } from 'react'

export type RouteMatch =
  | { page: 'markets' }
  | { page: 'discover' }
  | { page: 'equity'; ticker: string }
  | { page: 'watchlist' }
  | { page: 'research'; ticker?: string }
  | { page: 'portfolio' }
  | { page: 'quant'; ticker?: string }
  | { page: 'pricing' }
  | { page: 'account' }
  | { page: 'legal'; doc: 'terms' | 'privacy' | 'methodology' | 'risk' }

export function parseRoute(pathname: string, search = ''): RouteMatch {
  const clean = pathname.replace(/\/+$/, '') || '/'
  const params = new URLSearchParams(search)
  if (clean === '/' || clean === '/markets') return { page: 'markets' }
  if (clean === '/discover') return { page: 'discover' }
  if (clean === '/watchlist') return { page: 'watchlist' }
  if (clean === '/research') return { page: 'research', ticker: params.get('ticker')?.toUpperCase() || undefined }
  if (clean === '/portfolio') return { page: 'portfolio' }
  if (clean === '/quant' || clean === '/quant-lab') return { page: 'quant', ticker: params.get('ticker')?.toUpperCase() || undefined }
  if (clean === '/pricing') return { page: 'pricing' }
  if (clean === '/account' || clean === '/signin' || clean === '/signup') return { page: 'account' }
  if (clean.startsWith('/equity/')) {
    const t = decodeURIComponent(clean.slice('/equity/'.length)).trim().toUpperCase()
    if (t) return { page: 'equity', ticker: t }
  }
  if (clean.startsWith('/legal/')) {
    const doc = clean.slice('/legal/'.length).toLowerCase()
    if (doc === 'terms' || doc === 'privacy' || doc === 'methodology' || doc === 'risk') {
      return { page: 'legal', doc }
    }
  }
  return { page: 'markets' }
}

export function useRouter() {
  const [loc, setLoc] = useState(() => ({
    pathname: typeof window !== 'undefined' ? window.location.pathname : '/',
    search: typeof window !== 'undefined' ? window.location.search : '',
  }))

  useEffect(() => {
    const onPop = () => setLoc({ pathname: window.location.pathname, search: window.location.search })
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const navigate = useCallback((to: string) => {
    if (typeof window === 'undefined') return
    window.history.pushState(null, '', to)
    const u = new URL(to, window.location.origin)
    setLoc({ pathname: u.pathname, search: u.search })
    window.scrollTo({ top: 0, behavior: 'auto' })
  }, [])

  return { route: parseRoute(loc.pathname, loc.search), pathname: loc.pathname, navigate }
}
