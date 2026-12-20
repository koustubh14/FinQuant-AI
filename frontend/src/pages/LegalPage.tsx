export function LegalPage({ doc }: { doc: 'terms' | 'privacy' | 'methodology' | 'risk' }) {
  const content: Record<typeof doc, { title: string; subtitle: string; body: string[] }> = {
    terms: {
      title: 'Terms of Service',
      subtitle: 'DRAFT — REQUIRES QUALIFIED LEGAL REVIEW BEFORE COMMERCIAL LAUNCH',
      body: [
        'FinQuant provides equity research organization, financial filing retrieval, and quantitative statistical analytics for informational and educational purposes only.',
        'Nothing on this platform constitutes personalized investment advice, a research report issued by a SEBI-registered Research Analyst, or an offer/solicitation to buy or sell any security.',
        'Legal entity name, registered address, CIN, grievance officer details, and governing jurisdiction must be finalized by the business owner and legal counsel prior to enabling paid subscriptions.',
      ],
    },
    privacy: {
      title: 'Privacy Policy',
      subtitle: 'DRAFT — REQUIRES QUALIFIED LEGAL REVIEW (DPDP Act 2023 assessment)',
      body: [
        'Watchlist preferences and theme settings are currently stored locally in your browser (localStorage) and are not transmitted to third-party advertising networks.',
        'Early-access waitlist emails require explicit user consent and are not shared with third parties. On serverless Preview deployments without a connected PostgreSQL database, submissions are not durably stored.',
        'No sensitive payment card data or API keys are logged or stored in client-side bundles.',
      ],
    },
    methodology: {
      title: 'Research & Quantitative Methodology',
      subtitle: 'Transparent Python-owned calculations and source lineage',
      body: [
        'Financial facts are extracted from official corporate filings and preserved with original raw values, normalized Decimal values, units, currency, reporting period, consolidated/standalone basis, and accounting standard.',
        'Forecast validation uses chronological walk-forward folds against naive/drift/mean-return baselines with Newey-West HAC / Harvey-Leybourne-Newbold Diebold-Mariano tests. "NO DEMONSTRATED EDGE" is a valid statistical outcome.',
        'Risk analytics (annualized volatility, drawdowns, historical/parametric VaR, Expected Shortfall, Euler risk attribution) use explicit sample sizes and never guarantee future loss bounds.',
        'Corporate actions (including the Tata Motors demerger isolating TATAMOTORS_LEGACY, TMPV, and TMCV) are strictly bounded so predecessor and successor histories are never silently merged.',
      ],
    },
    risk: {
      title: 'Risk Disclosure',
      subtitle: 'DRAFT — REQUIRES QUALIFIED LEGAL REVIEW',
      body: [
        'Investing in equities involves substantial risk of capital loss. Historical returns, volatility, drawdowns, VaR, and Expected Shortfall do not predict or guarantee future results.',
        'Development market quotes currently use Yahoo Finance via yfinance, which is not licensed for commercial redistribution and may be delayed, incomplete, or subject to retroactive adjustment.',
        'AI-generated synthesis, when enabled via server-side Gemini configuration, is strictly grounded in retrieved passages and may still contain limitations; users should always verify material figures directly against official exchange filings.',
      ],
    },
  }

  const c = content[doc]
  return (
    <article className="card" style={{ maxWidth: 820 }}>
      <p className="eyebrow">{c.subtitle}</p>
      <h1 style={{ margin: '0 0 12px', fontSize: 28 }}>{c.title}</h1>
      <div style={{ display: 'grid', gap: 12 }}>
        {c.body.map((p, i) => (
          <p key={i} className="small" style={{ margin: 0, lineHeight: 1.7 }}>
            {p}
          </p>
        ))}
      </div>
    </article>
  )
}
