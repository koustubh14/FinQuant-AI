import { Shield } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getPlatformRuntimeCapabilities } from '../services/api'
import type { RuntimeCapabilities } from '../types'

export function AccountPage({ navigate }: { navigate: (to: string) => void }) {
  const [caps, setCaps] = useState<RuntimeCapabilities | null>(null)

  useEffect(() => {
    getPlatformRuntimeCapabilities().then(setCaps).catch(() => {})
  }, [])

  return (
    <div style={{ maxWidth: 760 }}>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">ACCOUNT &amp; INFRASTRUCTURE</p>
          <h1>Account Settings</h1>
          <p>
            Cloud authentication (Supabase Auth) and durable PostgreSQL user storage are architected in the backend
            but not yet connected on this deployment.
          </p>
        </div>
      </div>

      <section className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
          <Shield size={16} color="var(--accent)" />
          <h2 className="section-title">Authentication Status</h2>
        </div>
        <p className="small muted">
          FinQuant never hand-rolls insecure password storage or stores long-lived auth tokens in browser localStorage.
          To enable sign-up, sign-in, synced watchlists, and saved portfolios, configure <code>SUPABASE_URL</code>,{' '}
          <code>SUPABASE_JWT_SECRET</code>, and <code>DATABASE_URL</code> in the server environment.
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10, marginTop: 12 }}>
          <div className="metric">
            <span>Runtime Environment</span>
            <strong style={{ fontSize: 14 }}>{caps?.runtime_environment || 'Checking…'}</strong>
          </div>
          <div className="metric">
            <span>Server Persistence</span>
            <strong style={{ fontSize: 14 }}>{caps ? String(caps.persistence_enabled) : '—'}</strong>
          </div>
          <div className="metric">
            <span>Fact Review Mode</span>
            <strong style={{ fontSize: 14 }}>{caps?.review_auth_mode || '—'}</strong>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary" onClick={() => navigate('/pricing')}>
            View Plans &amp; Early Access
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => navigate('/watchlist')}>
            Device-Local Watchlist
          </button>
        </div>
      </section>
    </div>
  )
}
