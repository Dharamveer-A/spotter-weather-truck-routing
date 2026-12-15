"""Geocoding service using fast Photon + Nominatim fallback with caching."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

import certifi
import requests
from django.conf import settings
from django.core.cache import cache

COORD_RE = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$')


class GeocodingError(ValueError):
    """Raised when an origin or destination cannot be resolved."""


@dataclass(frozen=True, slots=True)
class GeoPoint:
    query: str
    display_name: str
    latitude: float
    longitude: float


def geocode_location(query: str) -> GeoPoint:
    """Resolve 'City, ST', address, or 'lat, lon' into coordinates (cached)."""
    text = (query or '').strip()
    if not text:
        raise GeocodingError('Location query cannot be empty.')

    m = COORD_RE.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise GeocodingError(f'Coordinates out of range: {text}')
        return GeoPoint(
            query=text,
            display_name=f'{lat:.4f}, {lon:.4f}',
            latitude=lat,
            longitude=lon,
        )

    cache_key = 'fs_geo:' + hashlib.sha256(text.lower().encode('utf-8')).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    headers = {'User-Agent': 'SpotterWeatherRouting/1.0'}

    # Try Photon first (fast, no strict 1-rps limit)
    try:
        resp = requests.get(
            settings.PHOTON_URL,
            params={'q': text, 'limit': 1, 'lang': 'en'},
            headers=headers,
            timeout=10,
            verify=certifi.where(),
        )
        resp.raise_for_status()
        features = resp.json().get('features', [])
        if features:
            feat = features[0]
            lon, lat = feat['geometry']['coordinates']
            props = feat.get('properties', {})
            parts = [props.get('name'), props.get('city'), props.get('state'), props.get('country')]
            display = ', '.join(dict.fromkeys(str(p) for p in parts if p))
            point = GeoPoint(
                query=text,
                display_name=display or text,
                latitude=float(lat),
                longitude=float(lon),
            )
            cache.set(cache_key, point, 60 * 60 * 6)
            return point
    except requests.RequestException:
        pass

    # Fallback to Nominatim
    try:
        resp = requests.get(
            settings.NOMINATIM_URL,
            params={'q': text, 'format': 'jsonv2', 'limit': 1},
            headers=headers,
            timeout=10,
            verify=certifi.where(),
        )
        resp.raise_for_status()
        items = resp.json()
        if items:
            hit = items[0]
            point = GeoPoint(
                query=text,
                display_name=hit.get('display_name', text),
                latitude=float(hit['lat']),
                longitude=float(hit['lon']),
            )
            cache.set(cache_key, point, 60 * 60 * 6)
            return point
    except requests.RequestException as exc:
        raise GeocodingError(f"Failed to geocode '{text}': {exc}") from exc

    raise GeocodingError(f"No location match found for '{text}'.")
