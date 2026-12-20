"""Canonical India-first company registry with explicit corporate-action lineage."""

import json
from pathlib import Path

from app.research.schemas import CompanyRecord, CorporateEvent

REGISTRY_PATH = Path(__file__).resolve().parent / "data" / "companies.json"

DEFAULT_COMPANIES: list[CompanyRecord] = [
    CompanyRecord(
        company_id="IND-RELIANCE-INE002A01018",
        legal_issuer="Reliance Industries Limited",
        nse_symbol="RELIANCE",
        bse_code="500325",
        isin="INE002A01018",
        cin="L17110MH1973PLC019786",
        exchange="NSE/BSE",
        sector="Energy & Conglomerate",
        industry="Oil to Chemicals, Retail & Digital Services",
        official_ir_url="https://www.ril.com/investors/investor-relations",
        official_exchange_urls={
            "nse": "https://www.nseindia.com/get-quotes/equity?symbol=RELIANCE",
            "bse": "https://www.bseindia.com/stock-share-price/reliance-industries-ltd/reliance/500325/",
        },
        aliases=["RIL", "Reliance", "Reliance Industries"],
        corporate_events=[
            CorporateEvent(
                event_type="demerger",
                effective_date="2023-07-20",
                summary="Demerger of financial services undertaking into Jio Financial Services Limited.",
                impact_note="Compare pre-FY2023-24 and post-demerger balance sheets with explicit adjustment notes.",
            )
        ],
    ),
    CompanyRecord(
        company_id="IND-TCS-INE467B01029",
        legal_issuer="Tata Consultancy Services Limited",
        nse_symbol="TCS",
        bse_code="532540",
        isin="INE467B01029",
        cin="L22210MH1995PLC084781",
        exchange="NSE/BSE",
        sector="Information Technology",
        industry="IT Services & Consulting",
        official_ir_url="https://www.tcs.com/investor-relations",
        official_exchange_urls={
            "nse": "https://www.nseindia.com/get-quotes/equity?symbol=TCS",
            "bse": "https://www.bseindia.com/stock-share-price/tata-consultancy-services-ltd/tcs/532540/",
        },
        aliases=["TCS", "Tata Consultancy Services"],
        corporate_events=[],
    ),
    CompanyRecord(
        company_id="IND-INFY-INE009A01021",
        legal_issuer="Infosys Limited",
        nse_symbol="INFY",
        bse_code="500209",
        isin="INE009A01021",
        cin=None,
        exchange="NSE/BSE",
        sector="Information Technology",
        industry="IT Services & Consulting",
        official_ir_url="https://www.infosys.com/investors.html",
        official_exchange_urls={
            "nse": "https://www.nseindia.com/get-quotes/equity?symbol=INFY",
            "bse": "https://www.bseindia.com/stock-share-price/infosys-ltd/infy/500209/",
        },
        aliases=["INFY", "Infosys"],
        corporate_events=[],
    ),
    CompanyRecord(
        company_id="IND-HDFCBANK-INE040A01034",
        legal_issuer="HDFC Bank Limited",
        nse_symbol="HDFCBANK",
        bse_code="500180",
        isin="INE040A01034",
        cin=None,
        exchange="NSE/BSE",
        sector="Financial Services",
        industry="Private Sector Banking",
        official_ir_url="https://www.hdfcbank.com/personal/about-us/investor-relations",
        official_exchange_urls={
            "nse": "https://www.nseindia.com/get-quotes/equity?symbol=HDFCBANK",
            "bse": "https://www.bseindia.com/stock-share-price/hdfc-bank-ltd/hdfcbank/500180/",
        },
        aliases=["HDFC Bank", "HDFCBANK"],
        corporate_events=[
            CorporateEvent(
                event_type="merger",
                effective_date="2023-07-01",
                summary="Composite scheme of amalgamation of Housing Development Finance Corporation Limited (HDFC Ltd) into HDFC Bank Limited.",
                impact_note="FY2023-24 onwards reflects merged entity; not directly comparable to standalone pre-merger periods.",
            )
        ],
    ),
    CompanyRecord(
        company_id="IND-TATAMOTORS-INE155A01022",
        legal_issuer="Tata Motors Limited (pre-demerger) / Tata Motors Passenger Vehicles Limited",
        nse_symbol="TATAMOTORS",
        bse_code="500570",
        isin="INE155A01022",
        cin=None,
        exchange="NSE/BSE",
        sector="Automobiles",
        industry="Passenger Vehicles, EVs, JLR & Commercial Vehicles (split effective 2025-10-01)",
        official_ir_url="https://cars.tatamotors.com/investors/financial-information/annual-reports.html",
        official_exchange_urls={
            "nse": "https://www.nseindia.com/get-quotes/equity?symbol=TATAMOTORS",
            "bse": "https://www.bseindia.com/stock-share-price/tata-motors-ltd/tatamotors/500570/",
        },
        aliases=[
            "Tata Motors",
            "TATAMOTORS",
            "Tata Motors Passenger Vehicles",
            "TMPVL",
            "TML Commercial Vehicles",
        ],
        corporate_events=[
            CorporateEvent(
                event_type="demerger",
                effective_date="2025-10-01",
                record_date="2025-10-14",
                summary=(
                    "Composite scheme of arrangement demerged Commercial Vehicles (CV) and Passenger "
                    "Vehicles/EV/JLR (TMPVL) into two separately listed entities on a 1:1 entitlement basis."
                ),
                impact_note=(
                    "CRITICAL IDENTITY WARNING: Do NOT mix pre-Oct-2025 consolidated Tata Motors figures "
                    "with post-demerger TMPVL or TML Commercial Vehicles filings without explicit adjustment."
                ),
            )
        ],
        identity_note=(
            "Demerger effective 2025-10-01. Always verify legal_issuer and reporting_period "
            "before comparing pre- and post-demerger disclosures."
        ),
    ),
]


def load_companies(path: Path = REGISTRY_PATH) -> list[CompanyRecord]:
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [CompanyRecord.model_validate(item) for item in raw]
    return list(DEFAULT_COMPANIES)


def save_default_companies(path: Path = REGISTRY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([c.model_dump() for c in DEFAULT_COMPANIES], indent=2),
        encoding="utf-8",
    )


def get_company(ticker_or_id: str, path: Path = REGISTRY_PATH) -> CompanyRecord | None:
    target = ticker_or_id.strip().upper()
    for company in load_companies(path):
        if company.nse_symbol.upper() == target or company.company_id.upper() == target:
            return company
    return None
