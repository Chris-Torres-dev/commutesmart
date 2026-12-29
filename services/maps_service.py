from __future__ import annotations

import logging
import time
from typing import Any

from config import Config
from services import make_cache_key, safe_get_json
from services.places import Place, UnknownPlaceError, resolve_place, straight_line_miles, unknown_place_message

logger = logging.getLogger(__name__)

_maps_cache: dict[str, tuple[dict[str, Any], float]] = {}

# Without Google Maps, distance is the straight line between two places times DETOUR_FACTOR.
# Streets and tracks are not straight, and a detour of about 30 percent is a common planning
# assumption. It is a rough guide, not a measured route.
DETOUR_FACTOR = 1.3
MIN_TRIP_MILES = 0.5
# Average moving speeds in miles per hour, plus door-to-door minutes for walking to the
# station, waiting or parking. These are planning assumptions too.
_SPEEDS = {"transit": 14, "driving": 18, "bicycling": 9, "walking": 3}
_ACCESS_MINUTES = {"transit": 10, "driving": 5}
# A drive to or from Staten Island has to use this bridge to reach the rest of the city.
_VERRAZZANO = (40.6066, -74.0447)


def infer_borough(address: str) -> str:
    place = resolve_place(address)
    return place.borough if place else "manhattan"


def _estimate_miles(start: Place, end: Place, mode: str) -> float:
    points = [(start.lat, start.lon), (end.lat, end.lon)]
    if mode == "driving" and (start.borough == "staten_island") != (end.borough == "staten_island"):
        points.insert(1, _VERRAZZANO)
    straight = sum(straight_line_miles(a, b) for a, b in zip(points, points[1:]))
    return max(straight * DETOUR_FACTOR, MIN_TRIP_MILES)


def _fallback_estimate(origin: str, destination: str, mode: str) -> dict[str, Any]:
    unknown = [address for address in (origin, destination) if resolve_place(address) is None]
    if unknown:
        raise UnknownPlaceError(unknown_place_message(*unknown))
    start, end = resolve_place(origin), resolve_place(destination)
    if start.precision == end.precision == "borough" and start.borough == end.borough:
        raise UnknownPlaceError(
            f"Both addresses only tell us {start.name}. Add a neighborhood or ZIP code to each one so we can estimate the distance."
        )
    miles = _estimate_miles(start, end, mode)
    hours = miles / _SPEEDS.get(mode, _SPEEDS["transit"]) + _ACCESS_MINUTES.get(mode, 0) / 60
    return {
        "duration_seconds": round(hours * 3600),
        "distance_meters": round(miles * 1609.34),
        "summary": f"Estimated {mode} route",
        "estimated": True,
        "source": "neighborhood_estimate",
        "matched": [start.label, end.label],
    }


def get_route(origin: str, destination: str, mode: str = "transit") -> dict[str, Any]:
    """Return a Google route, or an offline estimate. Raises UnknownPlaceError rather than guessing."""
    cache_key = make_cache_key(origin, destination, mode)
    cached = _maps_cache.get(cache_key)
    if cached and (time.time() - cached[1]) < Config.MAPS_CACHE_DURATION:
        return cached[0]

    if not origin or not destination or not Config.GOOGLE_MAPS_API_KEY:
        result = _fallback_estimate(origin, destination, mode)
        _maps_cache[cache_key] = (result, time.time())
        return result

    params = {
        "origin": origin,
        "destination": destination,
        "mode": mode,
        "key": Config.GOOGLE_MAPS_API_KEY,
    }
    try:
        payload = safe_get_json("https://maps.googleapis.com/maps/api/directions/json", params=params, timeout=10)
        routes = payload.get("routes", [])
        if payload.get("status") != "OK" or not routes:
            raise ValueError(payload.get("status", "Unknown Maps error"))
        leg = routes[0]["legs"][0]
        result = {
            "duration_seconds": leg["duration"]["value"],
            "distance_meters": leg["distance"]["value"],
            "summary": routes[0].get("summary") or leg.get("end_address", "Google Maps route"),
            "estimated": False,
            "source": "google_maps",
        }
    except Exception as exc:  # pragma: no cover - network-dependent
        logger.warning("Maps API fallback triggered: %s", exc)
        result = _fallback_estimate(origin, destination, mode)

    _maps_cache[cache_key] = (result, time.time())
    return result


if __name__ == "__main__":
    print("Testing maps_service...")
    result = get_route("Brooklyn, NY", "Hunter College, New York, NY", "transit")
    print(f"Result: {result}")
    print("✅ maps_service OK" if result is not None else "⚠ maps_service returned None (check API key)")
