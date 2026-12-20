"""Single source of truth for subscription plans & limits (ALL INR prices are draft hypotheses)."""

from typing import Literal

from pydantic import BaseModel

PlanId = Literal["free", "pro", "team"]


class PlanDefinition(BaseModel):
    id: PlanId
    name: str
    tagline: str
    price_monthly_inr: int
    price_annual_inr: int
    currency: str = "INR"
    price_status: str = "Draft hypothesis"
    watchlist_limit: int
    monthly_research_queries: int
    monthly_report_exports: int
    max_portfolios: int
    team_seats: int
    export_enabled: bool
    features: list[str]


PLANS: dict[PlanId, PlanDefinition] = {
    "free": PlanDefinition(
        id="free",
        name="Free",
        tagline="Explore Indian equity markets, basic filings, and core methodology.",
        price_monthly_inr=0,
        price_annual_inr=0,
        watchlist_limit=10,
        monthly_research_queries=15,
        monthly_report_exports=2,
        max_portfolios=1,
        team_seats=1,
        export_enabled=False,
        features=[
            "Markets overview & tracked-universe heatmap",
            "Equity profiles & daily historical charts",
            "Up to 10 watchlisted securities (device-local)",
            "15 filing evidence searches / month",
            "Basic methodology & coverage indicators",
        ],
    ),
    "pro": PlanDefinition(
        id="pro",
        name="Pro",
        tagline="For serious fundamental investors and independent equity analysts.",
        price_monthly_inr=999,
        price_annual_inr=9990,
        watchlist_limit=100,
        monthly_research_queries=250,
        monthly_report_exports=30,
        max_portfolios=10,
        team_seats=1,
        export_enabled=True,
        features=[
            "Full Filings to Insight research workspace",
            "250 filing evidence queries / month",
            "Structured financial statements & Decimal claim verification",
            "Quant Lab walk-forward validation & VaR/ES backtesting",
            "30 reproducible dossier exports (MD/JSON/CSV/HTML) / month",
            "Up to 10 saved portfolios (requires cloud DB)",
        ],
    ),
    "team": PlanDefinition(
        id="team",
        name="Analyst / Team",
        tagline="For boutique research desks needing shared workspaces & review trails.",
        price_monthly_inr=3999,
        price_annual_inr=39990,
        watchlist_limit=500,
        monthly_research_queries=1500,
        monthly_report_exports=200,
        max_portfolios=50,
        team_seats=5,
        export_enabled=True,
        features=[
            "5 analyst seats & shared issuer workspaces (roadmap)",
            "1,500 filing evidence queries / month",
            "Immutable human-review audit overlays & role guards",
            "200 reproducible dossier exports / month",
            "Priority ingestion requests for additional NSE issuers",
            "Dedicated onboarding & support channel",
        ],
    ),
}


def get_plan(plan_id: str) -> PlanDefinition:
    return PLANS.get(plan_id.lower(), PLANS["free"])  # type: ignore[arg-type]
