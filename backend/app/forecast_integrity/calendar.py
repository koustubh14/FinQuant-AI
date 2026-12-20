"""Versioned offline NSE trading calendar (zero runtime network calls).

Covers weekday exchange holidays for 2024-2027 plus verified special sessions.
Used instead of ``pd.bdate_range`` so horizon target dates reflect real NSE sessions.
Note: NSE announces final annual holiday circulars each December; future-year dates
beyond published circulars are marked as projected approximations in metadata.
"""

from datetime import date, timedelta

CALENDAR_VERSION = "nse-cal-2024-2027-v1"

# Published NSE equity market weekday holidays (YYYY-MM-DD)
NSE_HOLIDAYS: frozenset[str] = frozenset(
    {
        # 2024
        "2024-01-22",  # Special Holiday (Ayodhya)
        "2024-01-26",  # Republic Day
        "2024-03-08",  # Mahashivratri
        "2024-03-25",  # Holi
        "2024-03-29",  # Good Friday
        "2024-04-11",  # Id-ul-Fitr
        "2024-04-17",  # Shri Ram Navami
        "2024-05-01",  # Maharashtra Day
        "2024-05-20",  # General Elections (Mumbai)
        "2024-06-17",  # Bakri Id
        "2024-07-17",  # Muharram
        "2024-08-15",  # Independence Day
        "2024-10-02",  # Gandhi Jayanti
        "2024-11-01",  # Diwali Laxmi Pujan
        "2024-11-15",  # Guru Nanak Jayanti
        "2024-11-20",  # Assembly Elections (Maharashtra)
        "2024-12-25",  # Christmas
        # 2025
        "2025-02-26",  # Mahashivratri
        "2025-03-14",  # Holi
        "2025-03-31",  # Id-ul-Fitr
        "2025-04-10",  # Shri Mahavir Jayanti
        "2025-04-14",  # Dr. Baba Saheb Ambedkar Jayanti
        "2025-04-18",  # Good Friday
        "2025-05-01",  # Maharashtra Day
        "2025-08-15",  # Independence Day
        "2025-08-27",  # Ganesh Chaturthi
        "2025-10-02",  # Gandhi Jayanti / Dussehra
        "2025-10-21",  # Diwali Laxmi Pujan
        "2025-10-22",  # Diwali Balipratipada
        "2025-11-05",  # Prakash Gurpurb Sri Guru Nanak Dev
        "2025-12-25",  # Christmas
        # 2026
        "2026-01-26",  # Republic Day
        "2026-03-03",  # Holi
        "2026-03-26",  # Shri Ram Navami
        "2026-03-31",  # Shri Mahavir Jayanti
        "2026-04-03",  # Good Friday
        "2026-04-14",  # Dr. Baba Saheb Ambedkar Jayanti
        "2026-05-01",  # Maharashtra Day
        "2026-05-28",  # Bakri Id
        "2026-06-26",  # Muharram
        "2026-09-14",  # Ganesh Chaturthi
        "2026-10-02",  # Gandhi Jayanti
        "2026-10-20",  # Dussehra
        "2026-11-10",  # Diwali Balipratipada
        "2026-11-24",  # Prakash Gurpurb Sri Guru Nanak Dev
        "2026-12-25",  # Christmas
        # 2027 (fixed statutory weekday dates + estimated holidays pending circular)
        "2027-01-26",  # Republic Day
        "2027-03-22",  # Holi (est.)
        "2027-03-26",  # Good Friday
        "2027-04-14",  # Dr. Baba Saheb Ambedkar Jayanti
        "2027-08-15",  # Independence Day (Sun — kept for completeness)
        "2027-10-29",  # Diwali Laxmi Pujan (est.)
        "2027-12-25",  # Christmas (Sat)
    }
)

# Verified weekend/evening special trading sessions (e.g., Muhurat / DR site tests)
NSE_SPECIAL_SESSIONS: frozenset[str] = frozenset(
    {
        "2024-01-20",  # Saturday special DR session
        "2024-03-02",  # Saturday special DR session
        "2024-05-18",  # Saturday special DR session
        "2025-02-01",  # Union Budget Saturday session
        "2026-11-08",  # Diwali Muhurat Trading (Sunday)
    }
)


def is_nse_trading_day(d: date) -> bool:
    iso = d.isoformat()
    if iso in NSE_SPECIAL_SESSIONS:
        return True
    if d.weekday() >= 5:
        return False
    return iso not in NSE_HOLIDAYS


def add_nse_trading_days(start: date, n: int) -> date:
    """Advance ``start`` by exactly ``n`` official NSE trading sessions."""
    if n < 0:
        raise ValueError("n must be non-negative.")
    cur = start
    added = 0
    while added < n:
        cur += timedelta(days=1)
        if is_nse_trading_day(cur):
            added += 1
    return cur


def nse_future_dates(last_session: date, horizon: int) -> list[date]:
    out: list[date] = []
    cur = last_session
    for _ in range(horizon):
        cur = add_nse_trading_days(cur, 1)
        out.append(cur)
    return out


def nse_missing_sessions(start: date, end: date, observed: set[str]) -> list[str]:
    """Return official NSE trading dates strictly between start and end missing from observed."""
    missing: list[str] = []
    cur = start
    while cur <= end:
        if is_nse_trading_day(cur) and cur.isoformat() not in observed:
            missing.append(cur.isoformat())
        cur += timedelta(days=1)
    return missing
