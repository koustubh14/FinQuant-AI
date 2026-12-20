import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { DataFreshnessBadge } from '../components/DataFreshnessBadge'
import { getMarketsQuotes } from '../services/api'
import type { MarketQuote } from '../types'

interface WatchlistPageProps {
  symbols: string[]
  add: (sym: string) => void
  remove: (sym: string) => void
  move: (sym: string, dir: -1 | 1) => void
  navigate: (to: string) => void
}

const SUGGESTIONS = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'TMPV', 'TMCV']

export function WatchlistPage({ symbols, add, remove, move, navigate }: WatchlistPageProps) {
  const [quotes, setQuotes] = useState<Record<string, MarketQuote>>({})
  const [input, setInput] = useState('')

  useEffect(() => {
    if (symbols.length === 0) {
      setQuotes({})
      return
    }
    getMarketsQuotes(symbols)
      .then((res) => {
        const m: Record<string, MarketQuote> = {}
        res.quotes.forEach((q) => {
          m[q.symbol] = q
        })
        setQuotes(m)
      })
      .catch(() => {})
  }, [symbols])

  const onAdd = (e: React.FormEvent) => {
    e.preventDefault()
    if (!input.trim()) return
    add(input.trim())
    setInput('')
  }

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">PERSONAL TRACKING · SAVED ON THIS DEVICE ONLY</p>
          <h1>Watchlist</h1>
          <p>
            Track Indian equities across sessions. Stored locally in your browser (not synced across accounts until cloud persistence is connected).
          </p>
        </div>
      </div>

      <form className="card" onSubmit={onAdd} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Add NSE ticker (e.g. RELIANCE, INFY)…"
          aria-label="Add ticker to watchlist"
          style={{ flex: '1 1 220px' }}
        />
        <button type="submit" className="btn btn-primary">
          <Plus size={14} /> Add
        </button>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {SUGGESTIONS.filter((s) => !symbols.includes(s)).map((s) => (
            <button key={s} type="button" className="filter-pill" onClick={() => add(s)}>
              + {s}
            </button>
          ))}
        </div>
      </form>

      {symbols.length === 0 ? (
        <section className="card" style={{ textAlign: 'center', padding: 48 }}>
          <h2 style={{ marginBottom: 8 }}>Your watchlist is empty</h2>
          <p className="muted small" style={{ marginBottom: 16 }}>
            Add companies from the tracked Indian universe to monitor daily movement and jump straight to their filings.
          </p>
          <button type="button" className="btn btn-primary" onClick={() => add('RELIANCE')}>
            Start with RELIANCE
          </button>
        </section>
      ) : (
        <section className="card">
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Security</th>
                  <th className="r">Price</th>
                  <th className="r">Daily %</th>
                  <th>Freshness</th>
                  <th className="r">Order / Actions</th>
                </tr>
              </thead>
              <tbody>
                {symbols.map((sym, idx) => {
                  const q = quotes[sym]
                  return (
                    <tr key={sym} className="clickable-row" onClick={() => navigate(`/equity/${encodeURIComponent(sym)}`)}>
                      <td>
                        <strong className="mono">{sym}</strong>
                        <div className="tiny muted">{q?.name || 'Loading quote…'}</div>
                      </td>
                      <td className="r num">{q?.price != null ? `₹${q.price.toLocaleString('en-IN', { minimumFractionDigits: 2 })}` : '—'}</td>
                      <td className="r">
                        <span className={`change-pill ${(q?.daily_change_pct ?? 0) > 0 ? 'up' : (q?.daily_change_pct ?? 0) < 0 ? 'down' : 'flat'}`}>
                          {q?.daily_change_pct != null ? `${q.daily_change_pct > 0 ? '+' : ''}${q.daily_change_pct.toFixed(2)}%` : '—'}
                        </span>
                      </td>
                      <td><DataFreshnessBadge state={q?.freshness || 'Unavailable'} /></td>
                      <td className="r" onClick={(e) => e.stopPropagation()}>
                        <div style={{ display: 'inline-flex', gap: 4 }}>
                          <button type="button" className="icon-btn" style={{ width: 28, height: 28 }} disabled={idx === 0} aria-label={`Move ${sym} up`} onClick={() => move(sym, -1)}>
                            <ArrowUp size={13} />
                          </button>
                          <button type="button" className="icon-btn" style={{ width: 28, height: 28 }} disabled={idx === symbols.length - 1} aria-label={`Move ${sym} down`} onClick={() => move(sym, 1)}>
                            <ArrowDown size={13} />
                          </button>
                          <button type="button" className="icon-btn" style={{ width: 28, height: 28, color: 'var(--negative)' }} aria-label={`Remove ${sym}`} onClick={() => remove(sym)}>
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
