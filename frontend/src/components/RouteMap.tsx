import { useEffect, useRef } from 'react';
import L from 'leaflet';
import type { EvaluatedRoute, GeoLocation, HeatmapCorridor, HeatmapMetric } from '../types';
import { CorridorHeatmapLayer } from './CorridorHeatmapLayer';

interface Props {
  origin: GeoLocation | null;
  destination: GeoLocation | null;
  routes: EvaluatedRoute[];
  selectedRouteId: string;
  onSelectRoute: (routeId: string) => void;
  heatmap: HeatmapCorridor | null;
  hourIndex: number;
  metric: HeatmapMetric;
  showHeatmap: boolean;
}

const ROUTE_COLORS: Record<string, string> = {
  route_1: '#0284c7',
  route_2: '#7c3aed',
  route_3: '#0d9488',
};

export function RouteMap({
  origin,
  destination,
  routes,
  selectedRouteId,
  onSelectRoute,
  heatmap,
  hourIndex,
  metric,
  showHeatmap,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const vectorGroupRef = useRef<L.LayerGroup | null>(null);
  const heatLayerRef = useRef<CorridorHeatmapLayer | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [39.5, -98.35],
      zoom: 4,
      preferCanvas: true,
    });

    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 19,
      attribution: 'Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, USGS, NGA',
    }).addTo(map);

    const vectorGroup = L.layerGroup().addTo(map);
    const heatLayer = new CorridorHeatmapLayer().addTo(map);

    mapRef.current = map;
    vectorGroupRef.current = vectorGroup;
    heatLayerRef.current = heatLayer;

    return () => {
      map.remove();
      mapRef.current = null;
      vectorGroupRef.current = null;
      heatLayerRef.current = null;
    };
  }, []);

  // Re-render routes and checkpoints when routes or selected route changes
  useEffect(() => {
    const map = mapRef.current;
    const group = vectorGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    if (routes.length === 0) return;

    const bounds = L.latLngBounds([]);

    // Draw non-selected routes first so selected route sits on top
    const ordered = [...routes].sort((a, b) =>
      a.route_id === selectedRouteId ? 1 : b.route_id === selectedRouteId ? -1 : 0
    );

    for (const route of ordered) {
      const isSelected = route.route_id === selectedRouteId;
      const color = ROUTE_COLORS[route.route_id] ?? '#0284c7';
      const poly = L.polyline(route.polyline, {
        color,
        weight: isSelected ? 6 : 3.5,
        opacity: isSelected ? 0.92 : 0.45,
        dashArray: isSelected ? undefined : '8 6',
      });
      poly.on('click', () => onSelectRoute(route.route_id));
      poly.bindTooltip(
        `${route.name}${route.is_recommended ? ' ★ Recommended' : ''} — ${route.distance_miles} mi (${route.duration_human})`,
        { sticky: true }
      );
      poly.addTo(group);
      bounds.extend(poly.getBounds());

      if (isSelected) {
        for (const cp of route.checkpoints) {
          const marker = L.circleMarker([cp.latitude, cp.longitude], {
            radius: cp.risk_score >= 3 ? 7.5 : 5.5,
            fillColor: cp.risk_color,
            color: '#ffffff',
            weight: 1.8,
            fillOpacity: 0.95,
          });
          const etaFormatted = new Date(cp.eta_iso).toLocaleString(undefined, {
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
          });
          marker.bindPopup(
            `<div style="min-width:190px;font-size:12.5px;">
              <strong>Mile ${cp.milepost}</strong> &middot; <span style="color:${cp.risk_color};font-weight:700;">${cp.risk_label}</span><br/>
              ETA: ${etaFormatted}<br/>
              Wind: <b>${cp.weather.wind_mph} mph</b><br/>
              Rain: <b>${cp.weather.rain_in_hr} in/hr</b> &middot; Snow: <b>${cp.weather.snow_in_hr} in/hr</b>
              ${cp.load_rule_applied ? `<br/><em style="color:#b91c1c;">${cp.load_rule_applied}</em>` : ''}
            </div>`
          );
          marker.addTo(group);
        }
      }
    }

    if (origin) {
      L.circleMarker([origin.latitude, origin.longitude], {
        radius: 9,
        fillColor: '#16a34a',
        color: '#ffffff',
        weight: 2.5,
        fillOpacity: 1,
      })
        .bindPopup(`<strong>Origin</strong><br/>${origin.display_name}`)
        .addTo(group);
    }

    if (destination) {
      L.circleMarker([destination.latitude, destination.longitude], {
        radius: 9,
        fillColor: '#dc2626',
        color: '#ffffff',
        weight: 2.5,
        fillOpacity: 1,
      })
        .bindPopup(`<strong>Destination</strong><br/>${destination.display_name}`)
        .addTo(group);
    }

    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36] });
    }
  }, [routes, selectedRouteId, origin, destination, onSelectRoute]);

  // Fast 60 FPS canvas update on slider / metric / visibility change
  useEffect(() => {
    const heat = heatLayerRef.current;
    if (!heat) return;
    heat.setData(heatmap?.points ?? [], hourIndex, metric, showHeatmap);
  }, [heatmap, hourIndex, metric, showHeatmap]);

  return (
    <div className="map-wrapper">
      <div ref={containerRef} className="leaflet-container-host" aria-label="Interactive route and weather map" />
      <div className="map-legend" aria-label="Risk level legend">
        <span className="legend-item"><i style={{ background: '#16a34a' }} /> Low</span>
        <span className="legend-item"><i style={{ background: '#eab308' }} /> Moderate</span>
        <span className="legend-item"><i style={{ background: '#f97316' }} /> High</span>
        <span className="legend-item"><i style={{ background: '#dc2626' }} /> Severe</span>
        <span className="legend-item"><i style={{ background: '#7f1d1d' }} /> No Travel</span>
      </div>
    </div>
  );
}
