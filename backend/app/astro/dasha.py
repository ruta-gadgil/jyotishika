from datetime import datetime, timedelta, timezone
from typing import List, Dict, Tuple

from .constants import NAKSHATRA_SPAN_DEG
from .utils import norm360

# Core Vimshottari constants
DASHA_LORDS: List[str] = [
    "Ketu",
    "Venus",
    "Sun",
    "Moon",
    "Mars",
    "Rahu",
    "Jupiter",
    "Saturn",
    "Mercury",
]

DASHA_YEARS: Dict[str, int] = {
    "Ketu": 7,
    "Venus": 20,
    "Sun": 6,
    "Moon": 10,
    "Mars": 7,
    "Rahu": 18,
    "Jupiter": 16,
    "Saturn": 19,
    "Mercury": 17,
}

# Astronomical constants
DAYS_PER_YEAR: float = 365.25

# Full Vimshottari cycle length; the timeline covers birth .. birth + 120 years
CYCLE_YEARS: int = 120

def _iso_z(dt: datetime) -> str:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _node(lord: str, start: datetime, end: datetime, full_start: datetime, full_end: datetime) -> Dict[str, object]:
    return {
        "lord": lord,
        "level": 1,
        "start": _iso_z(start),
        "end": _iso_z(end),
        "durationDays": (end - start).total_seconds() / 86400.0,
        "yearsShare": DASHA_YEARS[lord],
        # Canonical unclipped span: the first Mahadasha began before birth and the last
        # one may run past the 120-year window. Clients derive deeper levels
        # (Antar, Pratyantar, Sookshma, Prana) from this span.
        "fullStart": _iso_z(full_start),
        "fullEnd": _iso_z(full_end),
    }


def calculate_vimshottari_timeline(
    birth_utc: datetime,
    moon_longitude_sidereal: float,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    """
    Compute the Vimshottari Mahadasha (level 1) timeline for 120 years from birth.

    - birth_utc: birth instant; naive values are treated as UTC.
    - moon_longitude_sidereal: degrees; its nakshatra picks the first lord and how much
      of that lord's period was already elapsed at birth.

    Deeper levels are not returned; they are a pure proportional split of each
    Mahadasha's full span (see fullStart / fullEnd) and are derived by the client.
    """
    if birth_utc.tzinfo is None:
        birth_utc = birth_utc.replace(tzinfo=timezone.utc)
    else:
        birth_utc = birth_utc.astimezone(timezone.utc)

    window_end = birth_utc + timedelta(days=CYCLE_YEARS * DAYS_PER_YEAR)

    lon = norm360(moon_longitude_sidereal)
    nak_idx0 = int(lon // NAKSHATRA_SPAN_DEG)  # 0..26
    fraction_elapsed = (lon - nak_idx0 * NAKSHATRA_SPAN_DEG) / NAKSHATRA_SPAN_DEG
    start_index = nak_idx0 % len(DASHA_LORDS)

    timeline: List[Dict[str, object]] = []

    # First Mahadasha: only the remaining balance is visible, but its full span
    # starts before birth.
    first_lord = DASHA_LORDS[start_index]
    first_years = float(DASHA_YEARS[first_lord])
    full_start = birth_utc - timedelta(days=fraction_elapsed * first_years * DAYS_PER_YEAR)
    full_end = full_start + timedelta(days=first_years * DAYS_PER_YEAR)
    timeline.append(_node(first_lord, birth_utc, min(full_end, window_end), full_start, full_end))

    # Subsequent Mahadashas follow the 9-lord cycle until the window ends
    k = 1
    cursor = full_end
    while cursor < window_end:
        lord = DASHA_LORDS[(start_index + k) % len(DASHA_LORDS)]
        end = cursor + timedelta(days=DASHA_YEARS[lord] * DAYS_PER_YEAR)
        timeline.append(_node(lord, cursor, min(end, window_end), cursor, end))
        cursor = end
        k += 1

    metadata = {
        "system": "vimshottari",
        "fromDate": _iso_z(birth_utc),
        "toDate": _iso_z(window_end),
    }
    return timeline, metadata
