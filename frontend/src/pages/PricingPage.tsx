import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getCommercialPlans, submitWaitlist } from '../services/api'
import type { CommercialPlansResponse } from '../types'

export function PricingPage() {
  const [data, setData] = useState<CommercialPlansResponse | null>(null)
  const [annual, setAnnual] = useState(true)
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState('Independent Analyst')
  const [consent, setConsent] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [waitlistMsg, setWaitlistMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)

  useEffect(() => {
    getCommercialPlans().then(setData).catch(() => {})
  }, [])

  const onWaitlist = async (e: FormEvent) => {
    e.preventDefault()
    if (!consent) {
      setWaitlistMsg({ kind: 'err', text: 'Please confirm consent to join the early-access list.' })
      return
    }
    setSubmitting(true)
    setWaitlistMsg(null)
    try {
      const res = await submitWaitlist({ email: email.trim(), name: name.trim() || undefined, role, consent })
      setWaitlistMsg({ kind: 'ok', text: res.message })
      if (res.persistence !== 'ephemeral_serverless_unpersisted') {
        setEmail('')
        setName('')
      }
    } catch (err) {
      setWaitlistMsg({ kind: 'err', text: err instanceof Error ? err.message : 'Unable to register interest.' })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">PRICING · DRAFT HYPOTHESES (NOT LIVE CHECKOUT)</p>
          <h1>Built for Serious Equity Research</h1>
          <p>
            Planned subscription tiers in INR. Checkout is intentionally disabled until market-data licensing,
            SEBI regulatory review, and merchant onboarding are completed.
          </p>
        </div>
        <div className="range-group" role="group" aria-label="Billing period">
          <button type="button" className={`range-btn${!annual ? ' active' : ''}`} onClick={() => setAnnual(false)}>
            Monthly
          </button>
          <button type="button" className={`range-btn${annual ? ' active' : ''}`} onClick={() => setAnnual(true)}>
            Annual
          </button>
        </div>
      </div>

      {data ? (
        <div className="pricing-grid">
          {data.plans.map((p) => {
            const price = annual ? p.price_annual_inr : p.price_monthly_inr
            const suffix = price === 0 ? '/ forever' : annual ? '/ year' : '/ month'
            return (
              <article key={p.id} className={`pricing-card${p.id === 'pro' ? ' featured' : ''}`}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <h2 style={{ margin: 0, fontSize: 18 }}>{p.name}</h2>
                  <span className="tiny tag">{p.price_status}</span>
                </div>
                <p className="small muted" style={{ margin: 0 }}>{p.tagline}</p>
                <div className="num" style={{ fontSize: 32, fontWeight: 700, letterSpacing: '-0.02em' }}>
                  ₹{price.toLocaleString('en-IN')}{' '}
                  <span className="tiny muted" style={{ fontWeight: 500 }}>{suffix}</span>
                </div>
                <ul style={{ listStyle: 'none', padding: 0, margin: '6px 0', display: 'grid', gap: 8 }}>
                  {p.features.map((f) => (
                    <li key={f} className="small" style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                      <Check size={14} color="var(--positive)" style={{ marginTop: 3, flexShrink: 0 }} />
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>
                <div className="tiny muted" style={{ borderTop: '1px solid var(--border)', paddingTop: 10, marginTop: 'auto' }}>
                  Watchlist limit: {p.watchlist_limit} · Research queries/mo: {p.monthly_research_queries} · Exports/mo: {p.monthly_report_exports} · Portfolios: {p.max_portfolios}
                </div>
                <button type="button" className="btn btn-ghost" disabled>
                  Checkout not available yet
                </button>
              </article>
            )
          })}
        </div>
      ) : (
        <div className="skeleton" style={{ height: 240, marginBottom: 24 }} />
      )}

      {/* Early-Access Waitlist */}
      <section className="card" style={{ maxWidth: 680 }}>
        <h2 className="section-title" style={{ marginBottom: 6 }}>Join Early Access</h2>
        <p className="small muted" style={{ marginTop: 0 }}>
          No credit card required and no fake checkout. Share your email if you'd like to participate in an analyst design-partner pilot.
        </p>
        <form onSubmit={(e) => void onWaitlist(e)} style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="analyst@example.com"
              aria-label="Email address"
              style={{ flex: '1 1 220px' }}
            />
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Name (optional)"
              aria-label="Your name"
              style={{ flex: '1 1 160px' }}
            />
            <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
              <option value="Independent Analyst">Independent Analyst</option>
              <option value="Boutique Research Team">Boutique Research Team</option>
              <option value="Serious Retail Investor">Serious Retail Investor</option>
              <option value="Finance Student / Faculty">Finance Student / Faculty</option>
            </select>
          </div>
          <label className="small muted" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            I consent to FinQuant contacting me about the early-access pilot (draft privacy terms apply).
          </label>
          <div>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Submitting…' : 'Request Early Access'}
            </button>
          </div>
          {waitlistMsg ? (
            <div className={waitlistMsg.kind === 'ok' ? 'loading' : 'error-box'} role="status" style={{ marginBottom: 0 }}>
              {waitlistMsg.text}
            </div>
          ) : null}
        </form>
      </section>

      <section className="card">
        <h2 className="section-title" style={{ marginBottom: 12 }}>Frequently Asked Questions</h2>
        <div style={{ display: 'grid', gap: 12 }} className="small">
          <div>
            <strong>Why is checkout disabled right now?</strong>
            <p className="muted" style={{ margin: '2px 0 0' }}>
              FinQuant will only accept payments after commercial market-data licensing, SEBI RA/IA legal review, durable Postgres persistence, and Razorpay merchant onboarding are complete.
            </p>
          </div>
          <div>
            <strong>Are the INR prices final?</strong>
            <p className="muted" style={{ margin: '2px 0 0' }}>
              No — all listed prices are unvalidated draft hypotheses pending customer discovery and unit-economics verification.
            </p>
          </div>
        </div>
      </section>
    </div>
  )
}
