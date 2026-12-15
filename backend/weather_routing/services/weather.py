"""Batch Open-Meteo forecast client, ETA interpolation, and 0-48h corridor heatmap builder."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Sequence

import certifi
import requests
from django.conf import settings
from django.core.cache import cache

from weather_routing.services.risk import classify_checkpoint_risk
from weather_routing.services.routing import RouteOption


class WeatherServiceError(RuntimeError):
    """Raised when Open-Meteo weather fetching fails or departure exceeds forecast horizon."""


def _fetch_open_meteo_chunk(
    coords: Sequence[tuple[float, float]],
    start_date: str,
    end_date: str,
) -> list[dict]:
    """Fetch hourly wind (mph), rain (in/hr), and snow (in/hr) for up to 50 points."""
    lats = ','.join(f'{lat:.4f}' for lat, _ in coords)
    lons = ','.join(f'{lon:.4f}' for _, lon in coords)
    cache_key = f'om:{lats}:{lons}:{start_date}:{end_date}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    resp = requests.get(
        settings.OPEN_METEO_URL,
        params={
            'latitude': lats,
            'longitude': lons,
            'hourly': 'wind_speed_10m,rain,snowfall,temperature_2m,weather_code',
            'wind_speed_unit': 'mph',
            'precipitation_unit': 'inch',
            'timezone': 'UTC',
            'start_date': start_date,
            'end_date': end_date,
        },
        headers={'User-Agent': 'SpotterWeatherRouting/1.0'},
        timeout=20,
        verify=certifi.where(),
    )
    resp.raise_for_status()
    data = resp.json()
    # Open-Meteo returns a dict for 1 coordinate, or a list of dicts for >= 2 coordinates
    items = data if isinstance(data, list) else [data]
    cache.set(cache_key, items, 60 * 15)  # 15-min forecast cache
    return items


def fetch_hourly_weather_batch(
    coords: Sequence[tuple[float, float]],
    min_dt: datetime,
    max_dt: datetime,
) -> list[dict]:
    """Fetch Open-Meteo hourly forecast series for arbitrary list of (lat, lon) points."""
    if not coords:
        return []

    now_utc = datetime.now(timezone.utc)
    if max_dt > now_utc + timedelta(days=15, hours=12):
        raise WeatherServiceError(
            'Forecast horizon exceeded: Open-Meteo provides hourly weather up to 15 days ahead. '
            'Please choose a departure time within the next 13 days.'
        )

    start_date = (min_dt.astimezone(timezone.utc) - timedelta(hours=2)).strftime('%Y-%m-%d')
    end_date = (max_dt.astimezone(timezone.utc) + timedelta(hours=2)).strftime('%Y-%m-%d')

    chunk_size = 45
    chunks = [coords[i : i + chunk_size] for i in range(0, len(coords), chunk_size)]
    results: list[dict] = []

    try:
        with ThreadPoolExecutor(max_workers=min(6, len(chunks))) as pool:
            for chunk_res in pool.map(
                lambda c: _fetch_open_meteo_chunk(c, start_date, end_date), chunks
            ):
                results.extend(chunk_res)
    except requests.RequestException as exc:
        raise WeatherServiceError(f'Weather API request failed: {exc}') from exc

    return results


def _interpolate_hourly_value(times_epoch: list[float], values: list[float | None], target_epoch: float) -> float:
    """Linearly interpolate an hourly weather series at `target_epoch`."""
    if not times_epoch or not values:
        return 0.0
    if target_epoch <= times_epoch[0]:
        return float(values[0] or 0.0)
    if target_epoch >= times_epoch[-1]:
        return float(values[-1] or 0.0)

    # Hourly grid is uniform 3600s -> O(1) index lookup!
    step = times_epoch[1] - times_epoch[0] if len(times_epoch) > 1 else 3600.0
    idx = int((target_epoch - times_epoch[0]) // step)
    idx = max(0, min(len(times_epoch) - 2, idx))
    t0, t1 = times_epoch[idx], times_epoch[idx + 1]
    v0 = float(values[idx] or 0.0)
    v1 = float(values[idx + 1] or 0.0)
    frac = (target_epoch - t0) / (t1 - t0) if t1 > t0 else 0.0
    return v0 + frac * (v1 - v0)


def _parse_series(om_item: dict) -> dict:
    hourly = om_item.get('hourly', {})
    times = [
        datetime.fromisoformat(t).replace(tzinfo=timezone.utc).timestamp()
        for t in hourly.get('time', [])
    ]
    return {
        'times': times,
        'wind': hourly.get('wind_speed_10m', []),
        'rain': hourly.get('rain', []),
        'snow': hourly.get('snowfall', []),
        'temp': hourly.get('temperature_2m', []),
    }


def enrich_checkpoints_with_weather(
    checkpoints_by_route: list[list[dict]],
    load_weight_lbs: float,
) -> None:
    """Fetch weather in deduplicated batches for all route checkpoints and score ETA weather risk."""
    unique_coords: list[tuple[float, float]] = []
    coord_index: dict[tuple[float, float], int] = {}
    all_etas: list[datetime] = []

    for cps in checkpoints_by_route:
        for cp in cps:
            key = (round(cp['latitude'], 2), round(cp['longitude'], 2))
            if key not in coord_index:
                coord_index[key] = len(unique_coords)
                unique_coords.append((cp['latitude'], cp['longitude']))
            all_etas.append(cp['_eta_dt'])

    if not unique_coords:
        return

    raw_series = fetch_hourly_weather_batch(unique_coords, min(all_etas), max(all_etas))
    parsed_cache = [_parse_series(item) for item in raw_series]

    for cps in checkpoints_by_route:
        for cp in cps:
            key = (round(cp['latitude'], 2), round(cp['longitude'], 2))
            parsed = parsed_cache[coord_index[key]]
            eta_dt = cp.pop('_eta_dt')
            eta_epoch = eta_dt.astimezone(timezone.utc).timestamp()

            wind = round(_interpolate_hourly_value(parsed['times'], parsed['wind'], eta_epoch), 2)
            rain = round(_interpolate_hourly_value(parsed['times'], parsed['rain'], eta_epoch), 3)
            snow = round(_interpolate_hourly_value(parsed['times'], parsed['snow'], eta_epoch), 3)
            temp = round(_interpolate_hourly_value(parsed['times'], parsed['temp'], eta_epoch), 1)

            risk = classify_checkpoint_risk(wind, rain, snow, load_weight_lbs)
            cp['weather'] = {
                'wind_mph': wind,
                'rain_in_hr': rain,
                'snow_in_hr': snow,
                'temp_c': temp,
            }
            cp['risk_score'] = risk.risk_score
            cp['risk_label'] = risk.risk_label
            cp['risk_color'] = risk.risk_color
            cp['load_rule_applied'] = risk.load_rule_applied


def build_corridor_heatmap(
    routes: Sequence[RouteOption],
    departure_dt: datetime,
    load_weight_lbs: float,
) -> dict:
    """
    Build a 0-48h hourly weather heatmap grid across all 3 route corridors
    so the frontend 0-48h forecast slider scrubs at 60 FPS with zero extra API calls.
    """
    seen: set[tuple[float, float]] = set()
    corridor_pts: list[tuple[float, float]] = []

    # Sample ~18 points per route + lateral offsets to form a smooth corridor band
    for route in routes:
        n = len(route.coords)
        sample_count = min(18, n)
        for i in range(sample_count):
            idx = int(round(i * (n - 1) / max(1, sample_count - 1)))
            lat, lon = route.coords[idx]
            key = (round(lat, 2), round(lon, 2))
            if key not in seen:
                seen.add(key)
                corridor_pts.append((round(lat, 4), round(lon, 4)))

    # Cap total heatmap grid points at 45 (single Open-Meteo batch call!)
    if len(corridor_pts) > 45:
        step = len(corridor_pts) / 45
        corridor_pts = [corridor_pts[int(i * step)] for i in range(45)]

    dep_utc = departure_dt.astimezone(timezone.utc)
    horizon_end = dep_utc + timedelta(hours=48)
    raw_series = fetch_hourly_weather_batch(corridor_pts, dep_utc, horizon_end)

    hours_iso = [(dep_utc + timedelta(hours=h)).isoformat() for h in range(49)]
    hours_epoch = [(dep_utc + timedelta(hours=h)).timestamp() for h in range(49)]

    points_out: list[dict] = []
    for (lat, lon), item in zip(corridor_pts, raw_series):
        parsed = _parse_series(item)
        winds, rains, snows, risks = [], [], [], []
        for ep in hours_epoch:
            w = round(_interpolate_hourly_value(parsed['times'], parsed['wind'], ep), 1)
            r = round(_interpolate_hourly_value(parsed['times'], parsed['rain'], ep), 2)
            s = round(_interpolate_hourly_value(parsed['times'], parsed['snow'], ep), 2)
            rk = classify_checkpoint_risk(w, r, s, load_weight_lbs).risk_score
            winds.append(w)
            rains.append(r)
            snows.append(s)
            risks.append(rk)
        points_out.append(
            {
                'lat': lat,
                'lon': lon,
                'wind': winds,
                'rain': rains,
                'snow': snows,
                'risk': risks,
            }
        )

    return {
        'hours': hours_iso,
        'points': points_out,
    }
