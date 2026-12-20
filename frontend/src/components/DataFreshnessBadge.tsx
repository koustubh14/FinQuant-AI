import type { FreshnessState } from '../types'

const CLASS_MAP: Record<FreshnessState, string> = {
  Live: 'fresh-badge fresh-live',
  Delayed: 'fresh-badge fresh-delayed',
  'End-of-day': 'fresh-badge fresh-eod',
  Historical: 'fresh-badge fresh-hist',
  Stale: 'fresh-badge fresh-stale',
  Unavailable: 'fresh-badge fresh-unavail',
}

export function DataFreshnessBadge({ state }: { state: FreshnessState }) {
  return (
    <span className={CLASS_MAP[state] ?? 'fresh-badge fresh-unavail'} title={`Data freshness: ${state}`}>
      <span className="fresh-dot" aria-hidden="true" />
      {state}
    </span>
  )
}
