export type RiskLabel = 'Low' | 'Moderate' | 'High' | 'Severe' | 'No Travel';

export type HeatmapMetric = 'risk' | 'wind' | 'rain' | 'snow';

export interface GeoLocation {
  query: string;
  display_name: string;
  latitude: number;
  longitude: number;
}

export interface CheckpointWeather {
  wind_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  temp_c: number;
}

export interface RouteCheckpoint {
  index: number;
  milepost: number;
  segment_miles: number;
  latitude: number;
  longitude: number;
  elapsed_hours: number;
  eta_iso: string;
  weather: CheckpointWeather;
  risk_score: number;
  risk_label: RiskLabel;
  risk_color: string;
  load_rule_applied: string | null;
}

export interface RiskSummary {
  no_travel_miles: number;
  severe_miles: number;
  high_miles: number;
  moderate_miles: number;
  low_miles: number;
  average_risk_score: number;
  max_risk_score: number;
  max_risk_label: RiskLabel;
}

export interface EvaluatedRoute {
  route_id: string;
  name: string;
  distance_miles: number;
  duration_seconds: number;
  duration_human: string;
  polyline: [number, number][];
  checkpoints: RouteCheckpoint[];
  risk_summary: RiskSummary;
  is_recommended: boolean;
}

export interface HeatmapPoint {
  lat: number;
  lon: number;
  wind: number[];
  rain: number[];
  snow: number[];
  risk: number[];
}

export interface HeatmapCorridor {
  hours: string[];
  points: HeatmapPoint[];
}

export interface EvaluateRoutesResponse {
  origin: GeoLocation;
  destination: GeoLocation;
  departure_time_utc: string;
  load_weight_lbs: number;
  sample_interval_miles: number;
  recommended_route_id: string;
  recommendation_reason: string;
  routes: EvaluatedRoute[];
  heatmap_corridor: HeatmapCorridor;
  meta: {
    processing_time_ms: number;
  };
}
