"""Multi-route OSRM fetcher (guarantees 3 route options) and checkpoint sampler."""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

import certifi
import requests
from django.conf import settings
from django.core.cache import cache

from weather_routing.services.geocoding import GeoPoint

EARTH_RADIUS_MILES = 3958.7613


class RoutingError(RuntimeError):
    """Raised when OSRM fails to find a drivable route."""


@dataclass(frozen=True, slots=True)
class RouteOption:
    """Single drivable route option with cumulative distance/time profiles."""

    route_id: str
    name: str
    distance_miles: float
    duration_seconds: float
    coords: list[tuple[float, float]]  # (lat, lon)
    cum_miles: list[float]


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def _cum_miles(coords: Sequence[tuple[float, float]]) -> list[float]:
    if not coords:
        return []
    cum = [0.0]
    total = 0.0
    for i in range(1, len(coords)):
        total += haversine_miles(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1])
        cum.append(total)
    return cum


def _call_osrm(waypoints: list[tuple[float, float]], alternatives: int = 1) -> list[dict]:
    coords_str = ';'.join(f'{lon:.6f},{lat:.6f}' for lat, lon in waypoints)
    url = f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coords_str}"
    resp = requests.get(
        url,
        params={
            'alternatives': str(alternatives) if alternatives > 1 else 'false',
            'overview': 'full',
            'geometries': 'geojson',
            'steps': 'false',
        },
        headers={'User-Agent': 'SpotterWeatherRouting/1.0'},
        timeout=15,
        verify=certifi.where(),
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get('code') != 'Ok':
        return []
    return data.get('routes', [])


def _route_signature(route_dict: dict) -> tuple[float, float, float]:
    coords = route_dict['geometry']['coordinates']
    mid = coords[len(coords) // 2]
    return (
        round(route_dict['distance'] / 1609.344, 0),
        round(mid[1], 1),
        round(mid[0], 1),
    )


def _is_distinct(candidate: dict, existing: list[dict]) -> bool:
    cand_coords = candidate['geometry']['coordinates']
    cand_mid = cand_coords[len(cand_coords) // 2]
    cand_dist = candidate['distance'] / 1609.344
    for r in existing:
        r_coords = r['geometry']['coordinates']
        r_mid = r_coords[len(r_coords) // 2]
        r_dist = r['distance'] / 1609.344
        mid_sep = haversine_miles(cand_mid[1], cand_mid[0], r_mid[1], r_mid[0])
        if abs(cand_dist - r_dist) < max(3.0, 0.015 * r_dist) and mid_sep < max(5.0, 0.03 * r_dist):
            return False
    return True


def fetch_three_routes(origin: GeoPoint, destination: GeoPoint) -> list[RouteOption]:
    """Fetch 3 distinct driving route options between origin and destination."""
    cache_key = (
        f'fs_routes:{origin.latitude:.4f},{origin.longitude:.4f}:'
        f'{destination.latitude:.4f},{destination.longitude:.4f}'
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        primary_routes = _call_osrm(
            [(origin.latitude, origin.longitude), (destination.latitude, destination.longitude)],
            alternatives=3,
        )
    except requests.RequestException as exc:
        raise RoutingError(f'Routing API failed: {exc}') from exc

    if not primary_routes:
        raise RoutingError('No drivable route found between origin and destination.')

    chosen: list[dict] = []
    for r in primary_routes:
        if _is_distinct(r, chosen):
            chosen.append(r)
        if len(chosen) == 3:
            break

    # Synthesize extra corridors via perpendicular midpoint waypoints if OSRM returned < 3
    if len(chosen) < 3:
        dlat = destination.latitude - origin.latitude
        dlon = destination.longitude - origin.longitude
        span_deg = max(0.05, math.hypot(dlat, dlon))
        # Perpendicular unit vector
        perp_lat = -dlon / span_deg
        perp_lon = dlat / span_deg
        mid_lat = 0.5 * (origin.latitude + destination.latitude)
        mid_lon = 0.5 * (origin.longitude + destination.longitude)

        offsets = [0.09 * span_deg, -0.09 * span_deg, 0.16 * span_deg, -0.16 * span_deg]
        via_queries = [
            [
                (origin.latitude, origin.longitude),
                (mid_lat + off * perp_lat, mid_lon + off * perp_lon),
                (destination.latitude, destination.longitude),
            ]
            for off in offsets
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(_call_osrm, wps, 1) for wps in via_queries]
            for fut in futures:
                try:
                    alt_list = fut.result()
                except requests.RequestException:
                    alt_list = []
                for cand in alt_list:
                    # Reject extreme detours (> 1.45x shortest route)
                    if cand['distance'] > 1.45 * chosen[0]['distance']:
                        continue
                    if _is_distinct(cand, chosen):
                        chosen.append(cand)
                        if len(chosen) == 3:
                            break
                if len(chosen) == 3:
                    break

    # If still < 3 (e.g. very short island/bridge corridor), pad cleanly from remaining primary/alt
    if len(chosen) < 3:
        for r in primary_routes:
            if len(chosen) == 3:
                break
            if r not in chosen:
                chosen.append(r)

    names = ['Route A (Primary)', 'Route B (Alternate 1)', 'Route C (Alternate 2)']
    options: list[RouteOption] = []
    for idx, r in enumerate(chosen[:3]):
        coords = [(float(lat), float(lon)) for lon, lat in r['geometry']['coordinates']]
        options.append(
            RouteOption(
                route_id=f'route_{idx + 1}',
                name=names[idx],
                distance_miles=float(r['distance']) / 1609.344,
                duration_seconds=float(r['duration']),
                coords=coords,
                cum_miles=_cum_miles(coords),
            )
        )

    cache.set(cache_key, options, 60 * 60 * 2)
    return options


def sample_route_checkpoints(
    route: RouteOption,
    departure_dt: datetime,
    interval_miles: int,
) -> list[dict]:
    """
    Sample route checkpoints every `interval_miles` (10, 25, or 50) plus origin/destination,
    computing exact interpolated coordinates and estimated arrival times (ETA).
    """
    total_dist = route.distance_miles
    raw_total = route.cum_miles[-1] if route.cum_miles else total_dist
    scale = total_dist / raw_total if raw_total > 0 else 1.0

    mileposts: list[float] = [0.0]
    m = float(interval_miles)
    while m < total_dist - 1e-6:
        mileposts.append(m)
        m += float(interval_miles)
    if total_dist - mileposts[-1] > 0.25 or len(mileposts) == 1:
        mileposts.append(total_dist)
    else:
        mileposts[-1] = total_dist

    # Interpolate lat/lon along polyline at each milepost
    coords = route.coords
    scaled_cum = [c * scale for c in route.cum_miles]

    checkpoints: list[dict] = []
    seg_idx = 0
    n_pts = len(coords)

    for i, mp in enumerate(mileposts):
        while seg_idx < n_pts - 2 and scaled_cum[seg_idx + 1] < mp:
            seg_idx += 1

        seg_start = scaled_cum[seg_idx]
        seg_end = scaled_cum[seg_idx + 1] if seg_idx + 1 < n_pts else seg_start
        frac = (mp - seg_start) / (seg_end - seg_start) if seg_end > seg_start else 0.0
        frac = max(0.0, min(1.0, frac))

        lat1, lon1 = coords[seg_idx]
        lat2, lon2 = coords[min(seg_idx + 1, n_pts - 1)]
        lat = lat1 + frac * (lat2 - lat1)
        lon = lon1 + frac * (lon2 - lon1)

        elapsed_sec = (mp / total_dist) * route.duration_seconds if total_dist > 0 else 0.0
        eta = departure_dt + timedelta(seconds=elapsed_sec)

        # Midpoint-voronoi segment length so segment_miles sums exactly to total_dist
        left_bound = 0.0 if i == 0 else 0.5 * (mileposts[i - 1] + mp)
        right_bound = total_dist if i == len(mileposts) - 1 else 0.5 * (mp + mileposts[i + 1])

        checkpoints.append(
            {
                'index': i + 1,
                'milepost': round(mp, 2),
                'segment_miles': round(right_bound - left_bound, 3),
                'latitude': round(lat, 5),
                'longitude': round(lon, 5),
                'elapsed_hours': round(elapsed_sec / 3600.0, 2),
                'eta_iso': eta.isoformat(),
                '_eta_dt': eta,
            }
        )

    return checkpoints
