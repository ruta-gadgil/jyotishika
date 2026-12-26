import pytest
from datetime import datetime

from conftest import TestProfile as ProfileStub  # alias: pytest would collect a Test* name
from app.astro.dasha import DASHA_YEARS, DAYS_PER_YEAR

PUNE = {"latitude": 18.5204, "longitude": 73.8567}


def make_profile(monkeypatch, datetime_str="1991-03-25T09:46:00", tz=None, utc_offset_minutes=None,
                 ayanamsha="LAHIRI", **place):
    """Create a test profile and make the endpoint's ownership lookup return it."""
    import app.db

    profile = ProfileStub(
        {
            "datetime": datetime_str,
            "tz": tz,
            "utc_offset_minutes": utc_offset_minutes,
            **(place or PUNE),
        },
        {"house_system": "WHOLE_SIGN", "ayanamsha": ayanamsha, "node_type": "MEAN"},
    )
    monkeypatch.setattr(app.db, "get_user_profile", lambda profile_id, user_id: (profile, None))
    return profile


def get_dasha(client, profile):
    return client.get(f"/dasha/{profile.id}")


def parse(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


def test_dasha_returns_mahadasha_timeline_covering_120_years(authed_client, monkeypatch):
    profile = make_profile(monkeypatch)
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200

    result = response.json
    assert result['metadata']['system'] == 'vimshottari'
    timeline = result['timeline']
    assert all(p['level'] == 1 for p in timeline)
    # Only Mahadashas are returned; deeper levels are derived by clients
    assert all('antardasha' not in p and 'active' not in p for p in timeline)

    # Contiguous, starts at birth, ends at birth + 120 years
    assert timeline[0]['start'] == result['metadata']['birthUTC']
    for prev, nxt in zip(timeline, timeline[1:]):
        assert prev['end'] == nxt['start']
    span_days = (parse(timeline[-1]['end']) - parse(timeline[0]['start'])).total_seconds() / 86400.0
    assert span_days == pytest.approx(120 * DAYS_PER_YEAR, abs=1e-3)
    assert timeline[-1]['end'] == result['metadata']['toDate']


def test_dasha_ignores_unsupported_query_params(authed_client, monkeypatch):
    """The route takes no params; legacy ones (depth, date windows) have no effect"""
    profile = make_profile(monkeypatch)
    baseline = get_dasha(authed_client, profile).json
    response = authed_client.get(f"/dasha/{profile.id}", query_string={"depth": 5, "fromDate": "2000-01-01T00:00:00Z"})
    assert response.status_code == 200
    assert response.json == baseline


def test_dasha_uses_profile_ayanamsha(authed_client, monkeypatch):
    """The profile's ayanamsha drives the Moon position and therefore the timeline"""
    from app.astro.engine import init_ephemeris, julian_day_utc, compute_planets
    from app.astro.utils import to_utc

    moons = {}
    results = {}
    for ayanamsha in ("LAHIRI", "RAMAN", "KRISHNAMURTI"):
        profile = make_profile(monkeypatch, ayanamsha=ayanamsha)
        response = get_dasha(authed_client, profile)
        assert response.status_code == 200
        results[ayanamsha] = response.json['timeline']

        dt_utc = to_utc(profile.datetime, None, None, **{"latitude": PUNE["latitude"], "longitude": PUNE["longitude"]})
        init_ephemeris('./ephe', ayanamsha)
        planets = compute_planets(julian_day_utc(dt_utc), "MEAN")
        moons[ayanamsha] = next(p["longitude"] for p in planets if p["planet"] == "Moon")

    assert abs(moons["LAHIRI"] - moons["RAMAN"]) > 0.1
    assert abs(moons["LAHIRI"] - moons["KRISHNAMURTI"]) > 0.01
    assert all(len(t) > 0 for t in results.values())


def test_dasha_all_ayanamsha_values(authed_client, monkeypatch):
    for ayanamsha in ["LAHIRI", "RAMAN", "KRISHNAMURTI", "VEDANJANAM"]:
        profile = make_profile(monkeypatch, ayanamsha=ayanamsha)
        response = get_dasha(authed_client, profile)
        assert response.status_code == 200, f"Failed for ayanamsha: {ayanamsha}"
        assert len(response.json['timeline']) > 0


def test_dasha_birth_is_converted_from_local_time_to_utc_via_coordinates(authed_client, monkeypatch):
    """Local birth time (Pune, IST +05:30) must be converted to UTC before building the timeline"""
    profile = make_profile(monkeypatch)
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200
    result = response.json

    assert result['metadata']['birthUTC'] == "1991-03-25T04:16:00Z"
    assert result['timeline'][0]['start'] == "1991-03-25T04:16:00Z"
    assert result['metadata']['timezone'] == "Asia/Kolkata"
    assert result['metadata']['utcOffsetMinutes'] == 330


def test_dasha_early_morning_birth_crossing_utc_midnight_not_clipped(authed_client, monkeypatch):
    """02:00 IST is the previous UTC day; the first Mahadasha must still start at birth"""
    profile = make_profile(monkeypatch, datetime_str="1991-03-25T02:00:00")
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200

    assert response.json['metadata']['birthUTC'] == "1991-03-24T20:30:00Z"
    assert response.json['timeline'][0]['start'] == "1991-03-24T20:30:00Z"


def test_dasha_profile_tz_and_offset(authed_client, monkeypatch):
    """The profile's tz / offset take priority over the coordinate-detected timezone"""
    profile = make_profile(monkeypatch, tz="America/Los_Angeles")
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200
    # March 25, 1991 is PST (UTC-8)
    assert response.json['metadata']['birthUTC'] == "1991-03-25T17:46:00Z"
    assert response.json['timeline'][0]['start'] == "1991-03-25T17:46:00Z"
    assert response.json['metadata']['timezone'] == "America/Los_Angeles"
    assert response.json['metadata']['utcOffsetMinutes'] == -480

    profile = make_profile(monkeypatch, utc_offset_minutes=-480)
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200
    assert response.json['metadata']['birthUTC'] == "1991-03-25T17:46:00Z"
    assert response.json['metadata']['timezone'] is None
    assert response.json['metadata']['utcOffsetMinutes'] == -480


def test_dasha_matches_chart_birth_instant(app, authed_client, monkeypatch):
    """Dasha and the chart must agree on the birth instant for the same profile"""
    from app.chart_calc import calculate_chart_for_profile

    profile = make_profile(monkeypatch, tz="Asia/Kolkata")
    with app.app_context():
        chart_utc = calculate_chart_for_profile(profile)["metadata"]["datetimeUTC"]
    response = get_dasha(authed_client, profile)
    assert response.json['metadata']['birthUTC'] == chart_utc


def test_dasha_level1_nodes_expose_canonical_full_bounds(authed_client, monkeypatch):
    """Level-1 nodes carry the unclipped Mahadasha span (first one starts before birth)"""
    profile = make_profile(monkeypatch)
    response = get_dasha(authed_client, profile)
    assert response.status_code == 200
    timeline = response.json['timeline']

    first = timeline[0]
    # Birth falls part-way through the first Mahadasha: full span starts before birth
    assert parse(first['fullStart']) < parse(first['start'])
    assert parse(first['fullEnd']) == parse(first['end'])
    full_days = (parse(first['fullEnd']) - parse(first['fullStart'])).total_seconds() / 86400.0
    assert full_days == pytest.approx(DASHA_YEARS[first['lord']] * DAYS_PER_YEAR, abs=1e-6)

    # Middle Mahadashas are unclipped, so full bounds equal visible bounds
    middle = timeline[1]
    assert middle['fullStart'] == middle['start']
    assert middle['fullEnd'] == middle['end']


def test_dasha_rejects_profile_owned_by_someone_else(authed_client, monkeypatch):
    """Ownership errors from the profile lookup are returned as-is (403)"""
    import app.db

    forbidden = ({"error": {"code": "FORBIDDEN", "message": "Access denied"}}, 403)
    monkeypatch.setattr(app.db, "get_user_profile", lambda profile_id, user_id: (None, forbidden))

    response = authed_client.get("/dasha/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 403
    assert response.json["error"]["code"] == "FORBIDDEN"


def test_dasha_unknown_profile_is_404(authed_client, monkeypatch):
    import app.db

    missing = ({"error": {"code": "NOT_FOUND", "message": "Profile not found"}}, 404)
    monkeypatch.setattr(app.db, "get_user_profile", lambda profile_id, user_id: (None, missing))

    response = authed_client.get("/dasha/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_dasha_old_post_endpoint_removed(authed_client):
    """Birth details are no longer accepted in the request body"""
    response = authed_client.post('/dasha', json={"datetime": "1991-03-25T09:46:00"})
    assert response.status_code in (404, 405)
