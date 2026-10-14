"""Turn the zip code / city the user typed into coordinates and a time zone."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .http import get_json

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


class GeocodeError(Exception):
    pass


@dataclass
class Location:
    latitude: float
    longitude: float
    name: str       # e.g. "60601, Riverside, ..., Illinois, United States" — shown for confirmation
    timezone: str   # IANA name, e.g. "America/Chicago"


def geocode(query: str, country: str = "", fetch: Callable = get_json) -> Location:
    """Look up a zip code or city. `country` (ISO code like "us") disambiguates zip codes,
    e.g. 60601 is both Chicago and Quepos, Costa Rica."""
    query = query.strip()
    if not query:
        raise GeocodeError("no location given")
    params = {"q": query, "format": "jsonv2", "limit": 1}
    if country:
        params["countrycodes"] = country.strip().lower()
    results = fetch(NOMINATIM_URL, params)
    if not results:
        raise GeocodeError(f"could not find {query!r}")
    top = results[0]
    lat, lon = round(float(top["lat"]), 4), round(float(top["lon"]), 4)
    return Location(lat, lon, top.get("display_name", query), timezone_for(lat, lon, fetch))


def timezone_for(lat: float, lon: float, fetch: Callable = get_json) -> str:
    data = fetch(OPEN_METEO_URL, {"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 1})
    tz = data.get("timezone")
    if not tz:
        raise GeocodeError("could not determine time zone")
    return tz


IPINFO_URL = "https://ipinfo.io/json"
IPAPI_URL = "https://ipapi.co/json/"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"


def ip_locate(fetch: Callable = get_json) -> Location:
    """Approximate (city-level) location of this network's internet connection.

    Used for "Use my current location": browsers only share precise location with HTTPS pages,
    and the lamp's pages are plain HTTP on the local network.
    """
    try:
        d = fetch(IPINFO_URL, None)
        lat, lon = (float(x) for x in d["loc"].split(","))
        name = ", ".join(x for x in (d.get("city"), d.get("region"), d.get("country")) if x)
        tz = d.get("timezone")
    except Exception:
        try:
            d = fetch(IPAPI_URL, None)
            lat, lon = float(d["latitude"]), float(d["longitude"])
            name = ", ".join(x for x in (d.get("city"), d.get("region"), d.get("country_name")) if x)
            tz = d.get("timezone")
        except Exception as e:
            raise GeocodeError(f"could not detect location: {e}") from None
    lat, lon = round(lat, 4), round(lon, 4)
    return Location(lat, lon, name or f"{lat}, {lon}", tz or timezone_for(lat, lon, fetch))


def reverse(lat: float, lon: float, fetch: Callable = get_json) -> Location:
    """Name and time zone for coordinates the browser provided."""
    try:
        d = fetch(NOMINATIM_REVERSE_URL, {"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 10})
        name = d.get("display_name") or f"{lat}, {lon}"
    except Exception:
        name = f"{lat}, {lon}"
    return Location(lat, lon, name, timezone_for(lat, lon, fetch))
