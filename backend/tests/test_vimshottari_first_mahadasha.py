import pytest
from datetime import datetime, timezone

from app.astro.dasha import calculate_vimshottari_timeline, DASHA_YEARS, DAYS_PER_YEAR


def _iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def test_first_mahadasha_is_the_balance_remaining_at_birth():
    """
    With the Moon part-way through its nakshatra, only the balance of the first
    Mahadasha is visible (birth .. end); its full span started before birth.
    """
    birth_utc = datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    # Moon 20% into Ashwini: Ketu Mahadasha, 20% already elapsed before birth
    nakshatra_span_deg = 360.0 / 27.0
    timeline, _ = calculate_vimshottari_timeline(
        birth_utc=birth_utc,
        moon_longitude_sidereal=0.2 * nakshatra_span_deg,
    )

    first = timeline[0]
    assert first["lord"] == "Ketu"
    assert _iso(first["start"]) == birth_utc

    full_days = DASHA_YEARS["Ketu"] * DAYS_PER_YEAR
    assert first["durationDays"] == pytest.approx(0.8 * full_days, rel=1e-9)

    full_start, full_end = _iso(first["fullStart"]), _iso(first["fullEnd"])
    assert (birth_utc - full_start).total_seconds() / 86400.0 == pytest.approx(0.2 * full_days, rel=1e-9)
    assert (full_end - full_start).total_seconds() / 86400.0 == pytest.approx(full_days, rel=1e-9)
    assert _iso(first["end"]) == full_end


def test_mahadasha_sequence_follows_vimshottari_order():
    birth_utc = datetime(2000, 1, 1, tzinfo=timezone.utc)
    # Moon at the start of Bharani (second nakshatra) -> Venus first
    timeline, _ = calculate_vimshottari_timeline(birth_utc, 360.0 / 27.0)

    assert [p["lord"] for p in timeline[:4]] == ["Venus", "Sun", "Moon", "Mars"]
    # Unclipped starting point: the whole Venus period lies ahead of birth
    assert timeline[0]["fullStart"] == timeline[0]["start"]


def test_last_mahadasha_is_clipped_at_120_years_but_keeps_full_span():
    birth_utc = datetime(2000, 1, 1, tzinfo=timezone.utc)
    timeline, metadata = calculate_vimshottari_timeline(birth_utc, 0.0)

    last = timeline[-1]
    assert last["end"] == metadata["toDate"]
    assert _iso(last["fullEnd"]) >= _iso(last["end"])
