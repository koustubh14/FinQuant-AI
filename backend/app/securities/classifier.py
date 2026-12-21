"""ISIN validation, symbol normalization, and strict ordinary-equity classification."""

import re

from app.securities.schemas import InstrumentType

ISIN_RE = re.compile(r"^IN[A-Z0-9]{10}$")

ETF_KEYWORDS = (
    "ETF",
    "BEES",
    "EXCHANGE TRADED",
    "NIFTY 50",
    "NIFTY50",
    "SENSEX",
    "GOLD ETF",
    "SILVER ETF",
    "LIQUIDBEES",
    "GILT",
)
MF_KEYWORDS = ("MUTUAL FUND", "MF -", "FUND PLAN", "GROWTH OPTION", "DIRECT PLAN", "IDCW")
REIT_KEYWORDS = ("REIT", "REAL ESTATE INVESTMENT TRUST")
INVIT_KEYWORDS = ("INVIT", "INFRASTRUCTURE INVESTMENT TRUST")
SGB_KEYWORDS = ("SOVEREIGN GOLD BOND", "SGB")
DEBT_KEYWORDS = (
    "DEBENTURE",
    "NCD",
    "NON CONVERTIBLE",
    "BOND",
    "GOVERNMENT STOCK",
    "G-SEC",
    "TREASURY BILL",
    "T-BILL",
    "SDL ",
    "COUPON",
)
PREF_KEYWORDS = ("PREFERENCE", "PREF.", "PREF SHARE", "RPS", "CCPS", "OCRPS", "NCRPS")
WARRANT_KEYWORDS = ("WARRANT", "DETACHABLE WARRANT")

NON_ORDINARY_SERIES = {
    "N1",
    "N2",
    "N3",
    "N4",
    "N5",
    "N6",
    "N7",
    "N8",
    "N9",
    "GB",
    "GS",
    "TB",
    "SG",
    "Y1",
    "P1",
    "P2",
    "P3",
    "W1",
    "W2",
    "MF",
    "IV",
    "RR",
    "IT",
    "E1",
}


def validate_isin(isin: str | None) -> bool:
    """Validate Indian ISIN format (IN + 9 alphanumeric + 1 digit check)."""
    if not isin:
        return False
    cleaned = isin.strip().upper()
    if not ISIN_RE.match(cleaned):
        return False
    # ISO 6166 Luhn check digit verification
    if not cleaned[-1].isdigit():
        return False
    digits_str = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in cleaned[:-1])
    total = 0
    for idx, ch in enumerate(reversed(digits_str)):
        val = int(ch)
        if idx % 2 == 0:
            val *= 2
            if val > 9:
                val = (val // 10) + (val % 10)
        total += val
    check = (10 - (total % 10)) % 10
    return check == int(cleaned[-1])


def normalize_symbol(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw.strip().upper()
    if s.endswith((".NS", ".BO")):
        s = s[:-3]
    return re.sub(r"\s+", "", s)


def normalize_name(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", raw.strip())


def classify_instrument(
    *,
    symbol: str,
    name: str,
    series: str | None = None,
    isin: str | None = None,
    security_type_flag: str | None = None,
) -> tuple[InstrumentType, str]:
    """Classify an Indian exchange listing strictly, never silently mislabelling non-equity."""
    sym_u = normalize_symbol(symbol)
    name_u = normalize_name(name).upper()
    ser_u = (series or "").strip().upper()
    isin_u = (isin or "").strip().upper()
    flag_u = (security_type_flag or "").strip().upper()

    # Check BSE/exchange explicit security type flags first
    if flag_u in {"D", "DEBT", "BOND", "GSEC", "G-SEC", "NCD"}:
        return "debt", flag_u
    if flag_u in {"M", "MF", "MUTUAL FUND"}:
        return "mutual_fund", flag_u
    if flag_u in {"ETF"}:
        return "etf", flag_u
    if flag_u in {"REIT"}:
        return "reit", flag_u
    if flag_u in {"INVIT"}:
        return "invit", flag_u
    if flag_u in {"P", "PREF", "PREFERENCE"}:
        return "preference", flag_u
    if flag_u in {"W", "WARRANT"}:
        return "warrant", flag_u
    if flag_u in {"SGB"}:
        return "sgb", flag_u

    # Sovereign Gold Bonds / G-Secs check BEFORE rights-entitlement ISIN digits check
    # (IN0020... government securities have '20' at positions 8-9 for the year 20xx!)
    if ser_u in {"GB", "GS", "TB", "SG"}:
        return "sgb" if (
            ser_u == "SG" or any(k in name_u for k in SGB_KEYWORDS) or sym_u.startswith("SGB")
        ) else "debt", ser_u
    if any(k in name_u for k in SGB_KEYWORDS) or sym_u.startswith("SGB"):
        return "sgb", ser_u or "SGB"

    # Rights entitlements: symbol ends with -RE or corporate INE ISIN positions 8-9 == '20'
    if sym_u.endswith("-RE") or (
        len(isin_u) == 12 and isin_u.startswith("INE") and isin_u[7:9] == "20"
    ):
        return "rights_entitlement", ser_u or "RE"

    # Partly paid equity shares (IN9 prefix or E1 series)
    if isin_u.startswith("IN9") or ser_u == "E1":
        return "partly_paid_equity", ser_u or "E1"

    # Series-based non-ordinary exclusions
    if ser_u in {"GB", "GS", "TB", "SG"}:
        return "sgb" if ser_u == "SG" else "debt", ser_u
    if ser_u in {"MF"}:
        return "mutual_fund", ser_u
    if ser_u in {"IV", "IT"}:
        return "invit", ser_u
    if ser_u in {"RR"}:
        return "reit", ser_u
    if ser_u in {"W1", "W2"}:
        return "warrant", ser_u
    if ser_u in {"P1", "P2", "P3"}:
        return "preference", ser_u
    if ser_u.startswith("N") and len(ser_u) == 2 and ser_u[1].isdigit():
        return "debt", ser_u

    # Keyword checks on legal/scrip name & symbol
    if any(k in name_u for k in SGB_KEYWORDS) or sym_u.startswith("SGB"):
        return "sgb", ser_u or "SGB"
    if any(k in name_u for k in REIT_KEYWORDS):
        return "reit", ser_u or "REIT"
    if any(k in name_u for k in INVIT_KEYWORDS):
        return "invit", ser_u or "INVIT"
    if any(k in name_u for k in ETF_KEYWORDS) or sym_u.endswith("ETF") or sym_u.endswith("BEES"):
        return "etf", ser_u or "ETF"
    if any(k in name_u for k in MF_KEYWORDS):
        return "mutual_fund", ser_u or "MF"
    if any(k in name_u for k in PREF_KEYWORDS):
        return "preference", ser_u or "PREF"
    if any(k in name_u for k in WARRANT_KEYWORDS):
        return "warrant", ser_u or "WARRANT"
    if any(k in name_u for k in DEBT_KEYWORDS):
        return "debt", ser_u or "DEBT"

    # INF ISIN prefix is strictly mutual funds / ETFs in India
    if isin_u.startswith("INF"):
        return "etf", ser_u or "ETF"
    # IN00 / IN10-IN45 etc. are sovereign/state government securities
    if isin_u.startswith("IN00"):
        return "debt", ser_u or "GSEC"

    if ser_u in {
        "EQ",
        "BE",
        "BZ",
        "SM",
        "ST",
        "SZ",
        "A",
        "B",
        "T",
        "X",
        "XT",
        "Z",
        "ZP",
        "M",
        "MT",
    }:
        return "ordinary_equity", ser_u

    if flag_u in {"E", "EQ", "EQUITY"} or isin_u.startswith("INE") or not ser_u:
        return "ordinary_equity", ser_u or flag_u or "EQ"

    return "other", ser_u or flag_u or "OTHER"
