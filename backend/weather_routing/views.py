"""REST API views for Weather-Aware Truck Routing."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from weather_routing.serializers import WeatherRouteRequestSerializer
from weather_routing.services.geocoding import GeocodingError, geocode_location
from weather_routing.services.risk import rank_routes, summarize_route_risk
from weather_routing.services.routing import (
    RoutingError,
    fetch_three_routes,
    sample_route_checkpoints,
)
from weather_routing.services.weather import (
    WeatherServiceError,
    build_corridor_heatmap,
    enrich_checkpoints_with_weather,
)


def _simplify_polyline(coords: list[tuple[float, float]], max_points: int = 700) -> list[list[float]]:
    n = len(coords)
    if n <= max_points:
        return [[round(lat, 5), round(lon, 5)] for lat, lon in coords]
    step = (n - 1) / (max_points - 1)
    pts = [coords[int(round(i * step))] for i in range(max_points - 1)]
    pts.append(coords[-1])
    return [[round(lat, 5), round(lon, 5)] for lat, lon in pts]


class HealthView(APIView):
    authentication_classes = []

    def get(self, request: Request) -> Response:
        return Response({'status': 'ok', 'service': 'weather-aware-truck-routing'})

    def post(self, request: Request) -> Response:
        return self.get(request)


class EvaluateWeatherRoutesView(APIView):
    """Evaluate 3 route options with ETA weather sampling, load rules, and 0-48h heatmap."""

    def post(self, request: Request) -> Response:
        t0 = time.perf_counter()
        serializer = WeatherRouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_orig = pool.submit(geocode_location, v['origin'])
                f_dest = pool.submit(geocode_location, v['destination'])
                origin = f_orig.result()
                destination = f_dest.result()

            route_options = fetch_three_routes(origin, destination)
            checkpoints_by_route = [
                sample_route_checkpoints(
                    r, v['departure_time'], int(v['sample_interval_miles'])
                )
                for r in route_options
            ]

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_enrich = pool.submit(
                    enrich_checkpoints_with_weather,
                    checkpoints_by_route,
                    float(v['load_weight_lbs']),
                )
                f_heat = pool.submit(
                    build_corridor_heatmap,
                    route_options,
                    v['departure_time'],
                    float(v['load_weight_lbs']),
                )
                f_enrich.result()
                heatmap = f_heat.result()

        except GeocodingError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (RoutingError, WeatherServiceError) as exc:
            return Response({'error': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        routes_payload: list[dict] = []
        for r, cps in zip(route_options, checkpoints_by_route):
            dur_min = r.duration_seconds / 60.0
            risk_summary = summarize_route_risk(cps, r.distance_miles)
            routes_payload.append(
                {
                    'route_id': r.route_id,
                    'name': r.name,
                    'distance_miles': round(r.distance_miles, 2),
                    'duration_seconds': round(r.duration_seconds, 1),
                    'duration_human': f'{int(dur_min // 60)}h {int(round(dur_min % 60))}m',
                    'polyline': _simplify_polyline(r.coords),
                    'checkpoints': cps,
                    'risk_summary': risk_summary,
                }
            )

        recommended_id, recommendation_reason = rank_routes(routes_payload)
        for item in routes_payload:
            item['is_recommended'] = item['route_id'] == recommended_id

        return Response(
            {
                'origin': asdict(origin),
                'destination': asdict(destination),
                'departure_time_utc': v['departure_time'].isoformat(),
                'load_weight_lbs': float(v['load_weight_lbs']),
                'sample_interval_miles': int(v['sample_interval_miles']),
                'recommended_route_id': recommended_id,
                'recommendation_reason': recommendation_reason,
                'routes': routes_payload,
                'heatmap_corridor': heatmap,
                'meta': {
                    'processing_time_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                },
            },
            status=status.HTTP_200_OK,
        )
