import { RiskIntelligenceWorkspace } from '../components/RiskIntelligenceWorkspace'

export function PortfolioPage() {
  return (
    <div>
      <div className="markets-hero">
        <div>
          <p className="eyebrow">PORTFOLIO &amp; RISK ANALYTICS</p>
          <h1>Portfolio Workspace</h1>
          <p>
            Evaluate multi-asset weights, cash assumptions, covariance shrinkage, Euler risk attribution, historical stress windows,
            and rebalancing drag. Research tool only — no brokerage execution or demat integration.
          </p>
        </div>
      </div>

      <div className="card" style={{ borderColor: 'var(--warning-border)', background: 'var(--warning-bg)', padding: '10px 14px' }}>
        <span className="small" style={{ color: 'var(--warning)' }}>
          No account database is connected on Preview. Portfolio inputs are evaluated on-demand and are not stored durably across sessions.
        </span>
      </div>

      <RiskIntelligenceWorkspace />
    </div>
  )
}
