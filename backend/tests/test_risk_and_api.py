"""Unit and integration tests for weather risk rules, load escalation, and route ranking."""

from datetime import datetime, timezone
import pytest
from rest_framework.test import APIClient

from weather_routing.services.geocoding import GeoPoint
from weather_routing.services.risk import classify_checkpoint_risk, rank_routes
from weather_routing.services.routing import RouteOption


def test_wind_rain_snow_thresholds_and_load_rules():
    # Low across all
    r = classify_checkpoint_risk(20.0, 0.05, 0.2, 45000.0)
    assert r.risk_label == 'Low' and r.risk_score == 0

    # 35-44 mph + <= 40,000 lb stays High; > 40,000 lb escalates to Severe
    r_light = classify_checkpoint_risk(40.0, 0.0, 0.0, 40000.0)
    r_heavy = classify_checkpoint_risk(40.0, 0.0, 0.0, 41000.0)
    assert r_light.risk_label == 'High'
    assert r_heavy.risk_label == 'Severe'

    # 45-54 mph + <= 30,000 lb stays Severe; > 30,000 lb escalates to No Travel
    r_med = classify_checkpoint_risk(48.0, 0.0, 0.0, 30000.0)
    r_over = classify_checkpoint_risk(48.0, 0.0, 0.0, 30001.0)
    assert r_med.risk_label == 'Severe'
    assert r_over.risk_label == 'No Travel'

    # >= 55 mph is No Travel for any load (even 0 lb)
    assert classify_checkpoint_risk(55.0, 0.0, 0.0, 0.0).risk_label == 'No Travel'

    # Rain & Snow thresholds
    assert classify_checkpoint_risk(5.0, 0.60, 0.0, 10000.0).risk_label == 'Severe'
    assert classify_checkpoint_risk(5.0, 1.05, 0.0, 10000.0).risk_label == 'No Travel'
    assert classify_checkpoint_risk(5.0, 0.0, 1.5, 10000.0).risk_label == 'High'
    assert classify_checkpoint_risk(5.0, 0.0, 3.2, 10000.0).risk_label == 'No Travel'


def test_recommendation_priority_order():
    routes = [
        {
            'route_id': 'route_1',
            'name': 'Fast but Severe',
            'duration_seconds': 10000,
            'duration_human': '2h 47m',
            'risk_summary': {
                'no_travel_miles': 0.0,
                'severe_miles': 25.0,
                'high_miles': 0.0,
                'average_risk_score': 0.3,
            },
        },
        {
            'route_id': 'route_2',
            'name': 'Safest Route',
            'duration_seconds': 12000,
            'duration_human': '3h 20m',
            'risk_summary': {
                'no_travel_miles': 0.0,
                'severe_miles': 0.0,
                'high_miles': 10.0,
                'average_risk_score': 0.6,
            },
        },
        {
            'route_id': 'route_3',
            'name': 'Too Many High Miles',
            'duration_seconds': 11000,
            'duration_human': '3h 03m',
            'risk_summary': {
                'no_travel_miles': 0.0,
                'severe_miles': 0.0,
                'high_miles': 40.0,
                'average_risk_score': 0.5,
            },
        },
    ]
    best_id, _ = rank_routes(routes)
    assert best_id == 'route_2'


def test_evaluate_endpoint_returns_3_routes_and_48h_heatmap(monkeypatch):
    monkeypatch.setattr(
        'weather_routing.views.geocode_location',
        lambda q: GeoPoint(q, q, 41.88, -87.63) if 'Chicago' in q else GeoPoint(q, q, 39.74, -104.99),
    )

    fake_routes = [
        RouteOption('route_1', 'Route A (Primary)', 100.0, 6000.0, [(41.88, -87.63), (39.74, -104.99)], [0.0, 100.0]),
        RouteOption('route_2', 'Route B (Alternate 1)', 110.0, 6500.0, [(41.88, -87.63), (40.5, -96.0), (39.74, -104.99)], [0.0, 55.0, 110.0]),
        RouteOption('route_3', 'Route C (Alternate 2)', 120.0, 7000.0, [(41.88, -87.63), (41.0, -96.0), (39.74, -104.99)], [0.0, 60.0, 120.0]),
    ]
    monkeypatch.setattr('weather_routing.views.fetch_three_routes', lambda o, d: fake_routes)

    def fake_om_batch(coords, min_dt, max_dt):
        hours = ['2026-12-15T{:02d}:00'.format(h % 24) for h in range(72)]
        # Make day-1..3 timestamps monotonically increasing
        from datetime import timedelta
        base = min_dt.replace(minute=0, second=0, microsecond=0, tzinfo=None)
        times = [(base + timedelta(hours=i)).strftime('%Y-%m-%dT%H:%M') for i in range(72)]
        return [
            {
                'hourly': {
                    'time': times,
                    'wind_speed_10m': [18.0] * 72,
                    'rain': [0.0] * 72,
                    'snowfall': [0.0] * 72,
                    'temperature_2m': [5.0] * 72,
                }
            }
            for _ in coords
        ]

    monkeypatch.setattr('weather_routing.services.weather.fetch_hourly_weather_batch', fake_om_batch)

    client = APIClient()
    res = client.post(
        '/api/v1/routes/evaluate/',
        {
            'origin': 'Chicago, IL',
            'destination': 'Denver, CO',
            'departure_time': datetime.now(timezone.utc).isoformat(),
            'load_weight_lbs': 42000,
            'sample_interval_miles': 25,
        },
        format='json',
    )
    assert res.status_code == 200
    assert len(res.data['routes']) == 3
    assert res.data['recommended_route_id'] == 'route_1'
    assert len(res.data['heatmap_corridor']['hours']) == 49
    assert len(res.data['heatmap_corridor']['points']) > 0
