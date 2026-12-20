"""Canonical financial metric taxonomy, banking separation, and exact Decimal scale factors."""

from dataclasses import dataclass
from decimal import Decimal

from app.financial.schemas import InstantOrDuration, StatementType


@dataclass(frozen=True)
class MetricDefinition:
    normalized_metric: str
    display_name: str
    statement_type: StatementType
    instant_or_duration: InstantOrDuration
    aliases: tuple[str, ...]
    expected_unit_kind: str  # "monetary", "percent", "ratio", "per_share"
    banking_only: bool = False
    industrial_preferred: bool = True


METRIC_DEFINITIONS: dict[str, MetricDefinition] = {
    # --- Income Statement (11 core metrics) ---
    "revenue_from_operations": MetricDefinition(
        normalized_metric="revenue_from_operations",
        display_name="Revenue from Operations",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=(
            "revenue from operations",
            "total revenue from operations",
            "revenues",
            "revenue",
            "net revenue",
        ),
        expected_unit_kind="monetary",
    ),
    "other_income": MetricDefinition(
        normalized_metric="other_income",
        display_name="Other Income",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("other income", "non-interest revenue, net"),
        expected_unit_kind="monetary",
    ),
    "total_income": MetricDefinition(
        normalized_metric="total_income",
        display_name="Total Income",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("total income",),
        expected_unit_kind="monetary",
    ),
    "operating_expenses": MetricDefinition(
        normalized_metric="operating_expenses",
        display_name="Operating / Total Expenses",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=(
            "total expenses",
            "operating expenses",
            "total expenditure",
            "non-interest expense",
        ),
        expected_unit_kind="monetary",
    ),
    "ebitda": MetricDefinition(
        normalized_metric="ebitda",
        display_name="EBITDA",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("ebitda", "operating profit before depreciation"),
        expected_unit_kind="monetary",
    ),
    "depreciation_amortization": MetricDefinition(
        normalized_metric="depreciation_amortization",
        display_name="Depreciation & Amortization",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=(
            "depreciation / amortisation and depletion expense",
            "depreciation and amortisation expense",
            "depreciation and amortization",
            "depreciation",
        ),
        expected_unit_kind="monetary",
    ),
    "ebit": MetricDefinition(
        normalized_metric="ebit",
        display_name="Operating Profit / EBIT",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("operating profit", "ebit", "reported operating profit"),
        expected_unit_kind="monetary",
    ),
    "finance_costs": MetricDefinition(
        normalized_metric="finance_costs",
        display_name="Finance Costs",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("finance costs", "finance cost", "interest expense"),
        expected_unit_kind="monetary",
    ),
    "profit_before_tax": MetricDefinition(
        normalized_metric="profit_before_tax",
        display_name="Profit Before Tax",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=(
            "profit before tax",
            "total profit before tax",
            "profit before share of profit / (loss) of associates / joint ventures and tax",
            "income before income tax expense",
        ),
        expected_unit_kind="monetary",
    ),
    "profit_after_tax": MetricDefinition(
        normalized_metric="profit_after_tax",
        display_name="Profit After Tax / Net Profit",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=(
            "profit after tax",
            "profit for the year",
            "net profit",
            "net income",
            "net income attributable to hdfc bank limited",
            "net profit attributable to owners of the company",
        ),
        expected_unit_kind="monetary",
    ),
    "eps": MetricDefinition(
        normalized_metric="eps",
        display_name="Earnings Per Share (Basic)",
        statement_type="income_statement",
        instant_or_duration="duration",
        aliases=("earnings per equity share (basic)", "basic eps", "eps"),
        expected_unit_kind="per_share",
    ),
    # --- Balance Sheet (9 core metrics) ---
    "total_assets": MetricDefinition(
        normalized_metric="total_assets",
        display_name="Total Assets",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total assets",),
        expected_unit_kind="monetary",
    ),
    "total_equity": MetricDefinition(
        normalized_metric="total_equity",
        display_name="Total Equity",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total equity", "hdfc bank limited shareholders’ equity", "shareholders' equity"),
        expected_unit_kind="monetary",
    ),
    "total_borrowings": MetricDefinition(
        normalized_metric="total_borrowings",
        display_name="Total Borrowings / Debt",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total borrowings", "total debt"),
        expected_unit_kind="monetary",
    ),
    "short_term_borrowings": MetricDefinition(
        normalized_metric="short_term_borrowings",
        display_name="Short-Term Borrowings",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("current borrowings", "short term borrowings", "short-term borrowings"),
        expected_unit_kind="monetary",
    ),
    "long_term_borrowings": MetricDefinition(
        normalized_metric="long_term_borrowings",
        display_name="Long-Term Borrowings",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("non-current borrowings", "long term debt", "long-term borrowings"),
        expected_unit_kind="monetary",
    ),
    "cash_and_equivalents": MetricDefinition(
        normalized_metric="cash_and_equivalents",
        display_name="Cash & Cash Equivalents",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=(
            "cash and cash equivalents",
            "cash and due from banks, and restricted cash",
        ),
        expected_unit_kind="monetary",
    ),
    "current_assets": MetricDefinition(
        normalized_metric="current_assets",
        display_name="Total Current Assets",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total current assets", "current assets"),
        expected_unit_kind="monetary",
    ),
    "current_liabilities": MetricDefinition(
        normalized_metric="current_liabilities",
        display_name="Total Current Liabilities",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total current liabilities", "current liabilities"),
        expected_unit_kind="monetary",
    ),
    "total_liabilities": MetricDefinition(
        normalized_metric="total_liabilities",
        display_name="Total Liabilities",
        statement_type="balance_sheet",
        instant_or_duration="instant",
        aliases=("total liabilities",),
        expected_unit_kind="monetary",
    ),
    # --- Cash Flow (5 core metrics) ---
    "operating_cash_flow": MetricDefinition(
        normalized_metric="operating_cash_flow",
        display_name="Cash Flow from Operating Activities",
        statement_type="cash_flow",
        instant_or_duration="duration",
        aliases=(
            "net cash flow from operating activities",
            "cash from operating activity",
            "cash flows from operating activities",
        ),
        expected_unit_kind="monetary",
    ),
    "capital_expenditure": MetricDefinition(
        normalized_metric="capital_expenditure",
        display_name="Capital Expenditure (CapEx)",
        statement_type="cash_flow",
        instant_or_duration="duration",
        aliases=(
            "expenditure for property, plant and equipment, spectrum and other intangible assets",
            "capital expenditure",
            "purchase of property, plant and equipment",
        ),
        expected_unit_kind="monetary",
    ),
    "investing_cash_flow": MetricDefinition(
        normalized_metric="investing_cash_flow",
        display_name="Cash Flow from Investing Activities",
        statement_type="cash_flow",
        instant_or_duration="duration",
        aliases=("net cash used in investing activities", "cash from investing activity"),
        expected_unit_kind="monetary",
    ),
    "financing_cash_flow": MetricDefinition(
        normalized_metric="financing_cash_flow",
        display_name="Cash Flow from Financing Activities",
        statement_type="cash_flow",
        instant_or_duration="duration",
        aliases=(
            "net cash flow from / (used in) financing activities",
            "net cash used in financing activities",
            "cash from financing activity",
        ),
        expected_unit_kind="monetary",
    ),
    "free_cash_flow": MetricDefinition(
        normalized_metric="free_cash_flow",
        display_name="Free Cash Flow",
        statement_type="cash_flow",
        instant_or_duration="duration",
        aliases=("free cash flow", "fcf"),
        expected_unit_kind="monetary",
    ),
    # --- Banking Metric Family (separate — NOT applied indiscriminately to industrials) ---
    "interest_income": MetricDefinition(
        normalized_metric="interest_income",
        display_name="Interest & Dividend Revenue",
        statement_type="banking",
        instant_or_duration="duration",
        aliases=("interest and dividend revenue", "interest earned", "interest income"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
    "interest_expense": MetricDefinition(
        normalized_metric="interest_expense",
        display_name="Interest Expense",
        statement_type="banking",
        instant_or_duration="duration",
        aliases=("interest expense", "interest expended"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
    "net_interest_income": MetricDefinition(
        normalized_metric="net_interest_income",
        display_name="Net Interest Income / Revenue",
        statement_type="banking",
        instant_or_duration="duration",
        aliases=("net interest revenue", "net interest income", "nii"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
    "provisions_credit_losses": MetricDefinition(
        normalized_metric="provisions_credit_losses",
        display_name="Provisions for Credit Losses",
        statement_type="banking",
        instant_or_duration="duration",
        aliases=("provisions for credit losses", "provisions and contingencies"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
    "net_interest_margin": MetricDefinition(
        normalized_metric="net_interest_margin",
        display_name="Net Interest Margin (NIM)",
        statement_type="banking",
        instant_or_duration="duration",
        aliases=("net interest margin", "nim"),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "gross_npa": MetricDefinition(
        normalized_metric="gross_npa",
        display_name="Gross NPA (%)",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=(
            "gross non-performing customer assets as a percentage of gross customer assets",
            "gross npa",
            "gnpa",
        ),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "net_npa": MetricDefinition(
        normalized_metric="net_npa",
        display_name="Net NPA (%)",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("net non-performing assets", "net npa", "nnpa"),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "capital_adequacy_ratio": MetricDefinition(
        normalized_metric="capital_adequacy_ratio",
        display_name="Total Capital Adequacy Ratio (CAR)",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("total capital adequacy ratio", "capital adequacy ratio", "car", "crar"),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "tier1_capital_ratio": MetricDefinition(
        normalized_metric="tier1_capital_ratio",
        display_name="Tier I Capital Adequacy Ratio",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("tier i capital adequacy ratio", "tier 1 capital ratio"),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "casa_ratio": MetricDefinition(
        normalized_metric="casa_ratio",
        display_name="CASA Ratio (%)",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("casa ratio", "casa"),
        expected_unit_kind="percent",
        banking_only=True,
        industrial_preferred=False,
    ),
    "advances": MetricDefinition(
        normalized_metric="advances",
        display_name="Loans / Advances (Net of Allowance)",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("loans, net of allowance", "advances", "net advances"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
    "deposits": MetricDefinition(
        normalized_metric="deposits",
        display_name="Total Deposits",
        statement_type="banking",
        instant_or_duration="instant",
        aliases=("total deposits", "deposits"),
        expected_unit_kind="monetary",
        banking_only=True,
        industrial_preferred=False,
    ),
}

# Exact Decimal scale factors to base currency unit (rupees or dollars)
SCALE_FACTORS: dict[str, Decimal] = {
    "unit": Decimal("1"),
    "units": Decimal("1"),
    "rupee": Decimal("1"),
    "rupees": Decimal("1"),
    "dollar": Decimal("1"),
    "dollars": Decimal("1"),
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "million": Decimal("1000000"),
    "millions": Decimal("1000000"),
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "billion": Decimal("1000000000"),
    "billions": Decimal("1000000000"),
    "percent": Decimal("1"),
    "ratio": Decimal("1"),
    "per_share": Decimal("1"),
}

BANKING_TICKERS = frozenset({"HDFCBANK"})


def is_banking_company(ticker: str, sector: str | None = None) -> bool:
    if ticker.upper() in BANKING_TICKERS:
        return True
    if sector and any(w in sector.lower() for w in ("bank", "banking")):
        return True
    return False


def get_metric_definition(metric: str) -> MetricDefinition | None:
    key = metric.strip().lower().replace("-", "_").replace(" ", "_")
    if key in METRIC_DEFINITIONS:
        return METRIC_DEFINITIONS[key]
    low = metric.strip().lower()
    for defn in METRIC_DEFINITIONS.values():
        if low in defn.aliases or low == defn.display_name.lower():
            return defn
    return None
