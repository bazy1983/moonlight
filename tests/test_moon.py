import json
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from moonlight import moon, moon_calc
from moonlight.config import Settings
from moonlight.geocode import GeocodeError, geocode

FIXTURES = Path(__file__).parent / "fixtures"
USNO = json.loads((FIXTURES / "usno_oneday.json").read_text())
CHICAGO = ZoneInfo("America/Chicago")

NOMINATIM = [{"lat": "41.8350697", "lon": "-87.8191842",
              "display_name": "60601, Riverside, Cook County, Illinois, United States"}]
OPEN_METEO = {"timezone": "America/Chicago"}


# Values from the USNO API (coords 0,0, tz 0): (date, curphase, percent illuminated).
USNO_REFERENCE = [
    ("2026-01-03", "Full Moon", 100), ("2026-02-10", "Waning Crescent", 41),
    ("2026-03-25", "Waxing Crescent", 47), ("2026-05-31", "Full Moon", 100),
    ("2026-07-14", "New Moon", 0), ("2026-08-20", "Waxing Gibbous", 54),
    ("2026-10-15", "Waxing Crescent", 22), ("2026-12-24", "Full Moon", 100),
]


@pytest.mark.parametrize("day,name,percent", USNO_REFERENCE)
def test_local_calculation_matches_usno(day, name, percent):
    phase = moon.local_phase(date.fromisoformat(day), timezone.utc)
    assert phase.illumination * 100 == pytest.approx(percent, abs=1.0)
    if "Waxing" in name:
        assert phase.waxing
    if "Waning" in name:
        assert not phase.waxing


def test_fetch_usno_parses_and_sends_dst_aware_offset():
    calls = []

    def fetch(url, params):
        calls.append(params)
        return USNO

    phase = moon.fetch_usno(date(2026, 10, 9), 41.88, -87.63, CHICAGO, fetch)
    assert phase == moon.MoonPhase("2026-10-09", 0.01, False, "Waning Crescent", "usno")
    assert calls[0]["tz"] == "-5"          # CDT in October
    assert calls[0]["coords"] == "41.88,-87.63"
    moon.fetch_usno(date(2026, 1, 9), 41.88, -87.63, CHICAGO, fetch)
    assert calls[1]["tz"] == "-6"          # CST in January


@pytest.mark.parametrize("name,waxing", [("First Quarter", True), ("Last Quarter", False), ("Third Quarter", False)])
def test_quarter_names(name, waxing):
    data = json.loads(json.dumps(USNO))
    data["properties"]["data"]["curphase"] = name
    data["properties"]["data"]["fracillum"] = "50%"
    assert moon.fetch_usno(date(2026, 10, 9), 0, 0, timezone.utc, lambda u, p: data).waxing is waxing


def fake_web(usno_ok=True):
    calls = []

    def fetch(url, params):
        calls.append(url)
        if "nominatim" in url:
            return NOMINATIM
        if "open-meteo" in url:
            return OPEN_METEO
        if not usno_ok:
            raise OSError("USNO down")
        return USNO
    return fetch, calls


class Clock:
    def __init__(self, when):
        self.when = when
        self.mono = 0.0


def make_service(tmp_path, fetch, clock, settings=None, clock_ok=lambda: True):
    settings = settings or Settings(location_query="60601", country="us")
    updates, saves = [], []
    svc = moon.MoonService(
        get_settings=lambda: settings,
        save_settings=saves.append,
        on_update=updates.append,
        cache_path=tmp_path / "moon.json",
        fetch=fetch,
        clock_ok=clock_ok,
        now=lambda: clock.when,
        monotonic=lambda: clock.mono,
    )
    return svc, settings, updates, saves


def test_service_geocodes_fetches_and_caches_once_per_day(tmp_path):
    fetch, calls = fake_web()
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, settings, updates, saves = make_service(tmp_path, fetch, clock)

    svc.tick()
    assert settings.timezone == "America/Chicago"
    assert settings.location_name.startswith("60601, Riverside")
    assert len(saves) == 1
    assert updates[-1].source == "usno"
    assert len(calls) == 3  # nominatim, open-meteo, usno

    clock.when = datetime(2026, 10, 9, 23, 0, tzinfo=timezone.utc)  # still Oct 9 in Chicago
    svc.tick()
    assert len(calls) == 3

    clock.when = datetime(2026, 10, 10, 5, 30, tzinfo=timezone.utc)  # 00:30 Oct 10 in Chicago
    svc.tick()
    assert len(calls) == 4


def test_service_falls_back_to_local_and_retries(tmp_path):
    fetch, calls = fake_web(usno_ok=False)
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, _, updates, _ = make_service(tmp_path, fetch, clock)

    svc.tick()
    assert updates[-1].source == "local"
    assert updates[-1].illumination == pytest.approx(0.01, abs=0.01)
    usno_calls = calls.count(moon.USNO_URL)

    clock.mono += 60
    svc.tick()
    assert calls.count(moon.USNO_URL) == usno_calls       # too soon to retry

    clock.mono += moon.MoonService.RETRY_SECONDS
    svc.tick()
    assert calls.count(moon.USNO_URL) == usno_calls + 1


def test_service_uses_cache_after_restart(tmp_path):
    fetch, calls = fake_web()
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, settings, _, _ = make_service(tmp_path, fetch, clock)
    svc.tick()
    n = len(calls)

    svc2, _, updates2, _ = make_service(tmp_path, fetch, clock, settings=settings)
    assert svc2.current.source == "usno"
    svc2.tick()
    assert len(calls) == n


def test_service_waits_for_clock_sync(tmp_path):
    fetch, calls = fake_web()
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, _, updates, _ = make_service(tmp_path, fetch, clock, clock_ok=lambda: False)
    svc.tick()
    assert calls == [] and updates == []


def test_invalidate_forces_refetch(tmp_path):
    fetch, calls = fake_web()
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, _, _, _ = make_service(tmp_path, fetch, clock)
    svc.tick()
    n = len(calls)
    svc.invalidate()
    svc.tick()
    assert len(calls) == n + 1


def test_bad_geocode_still_shows_local_phase(tmp_path):
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    svc, _, updates, _ = make_service(tmp_path, lambda u, p: [], clock)
    svc.tick()
    assert updates[-1].source == "local"


def test_geocode_passes_country_and_rejects_empty():
    seen = {}

    def fetch(url, params):
        seen[url] = params
        return NOMINATIM if "nominatim" in url else OPEN_METEO

    loc = geocode(" 60601 ", "US", fetch)
    assert (loc.latitude, loc.longitude, loc.timezone) == (41.8351, -87.8192, "America/Chicago")
    assert seen["https://nominatim.openstreetmap.org/search"]["countrycodes"] == "us"
    with pytest.raises(GeocodeError):
        geocode("   ", fetch=fetch)
    with pytest.raises(GeocodeError):
        geocode("nowhere", fetch=lambda u, p: [])


IPINFO = {"city": "Chicago", "region": "Illinois", "country": "US", "loc": "41.8781,-87.6298",
          "timezone": "America/Chicago"}
IPAPI = {"city": "Chicago", "region": "Illinois", "country_name": "United States",
         "latitude": 41.88, "longitude": -87.63, "timezone": "America/Chicago"}


def test_ip_locate_primary_and_fallback():
    from moonlight.geocode import IPAPI_URL, IPINFO_URL, ip_locate
    loc = ip_locate(lambda u, p: IPINFO if u == IPINFO_URL else pytest.fail("no fallback expected"))
    assert (loc.latitude, loc.longitude, loc.name, loc.timezone) == (41.8781, -87.6298, "Chicago, Illinois, US",
                                                                       "America/Chicago")

    def ipinfo_down(url, params):
        if url == IPINFO_URL:
            raise OSError("rate limited")
        assert url == IPAPI_URL
        return IPAPI
    assert ip_locate(ipinfo_down).name == "Chicago, Illinois, United States"
    with pytest.raises(GeocodeError):
        ip_locate(lambda u, p: (_ for _ in ()).throw(OSError("offline")))


def test_service_resolves_auto_location(tmp_path):
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))

    def fetch(url, params):
        if "ipinfo" in url:
            return IPINFO
        return USNO
    svc, settings, updates, saves = make_service(tmp_path, fetch, clock,
                                                 settings=Settings(location_source="auto"))
    svc.tick()
    assert settings.location_name == "Chicago, Illinois, US" and settings.timezone == "America/Chicago"
    assert updates[-1].source == "usno"


def test_service_resolves_device_location(tmp_path):
    clock = Clock(datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
    seen = []

    def fetch(url, params):
        seen.append(url)
        if "reverse" in url:
            return {"display_name": "Chicago, Cook County, Illinois"}
        if "open-meteo" in url:
            return OPEN_METEO
        return USNO
    s = Settings(location_source="device", latitude=41.88, longitude=-87.63)
    svc, settings, _, _ = make_service(tmp_path, fetch, clock, settings=s)
    svc.tick()
    assert settings.location_name == "Chicago, Cook County, Illinois"
    assert settings.timezone == "America/Chicago" and settings.latitude == 41.88
    assert not any("nominatim.openstreetmap.org/search" in u for u in seen)
