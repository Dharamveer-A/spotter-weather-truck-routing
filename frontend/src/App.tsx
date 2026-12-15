import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertTriangle, CheckCircle2, Navigation, ShieldAlert, Truck } from 'lucide-react';
import { CheckpointTable } from './components/CheckpointTable';
import { ForecastSlider } from './components/ForecastSlider';
import { RouteMap } from './components/RouteMap';
import type { EvaluateRoutesResponse, HeatmapMetric } from './types';

function defaultDepartureLocal(): string {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export function App() {
  const [origin, setOrigin] = useState('Chicago, IL');
  const [destination, setDestination] = useState('Denver, CO');
  const [departureLocal, setDepartureLocal] = useState(defaultDepartureLocal);
  const [loadWeight, setLoadWeight] = useState('42000');
  const [intervalMiles, setIntervalMiles] = useState<10 | 25 | 50>(25);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<EvaluateRoutesResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>('');

  const [hourIndex, setHourIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [metric, setMetric] = useState<HeatmapMetric>('risk');
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [showTable, setShowTable] = useState(false);

  const evaluateRoutes = async () => {
    setLoading(true);
    setError(null);
    setIsPlaying(false);
    setHourIndex(0);

    try {
      const isoDeparture = new Date(departureLocal).toISOString();
      const resp = await fetch(`${API_BASE}/api/v1/routes/evaluate/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin,
          destination,
          departure_time: isoDeparture,
          load_weight_lbs: Number(loadWeight),
          sample_interval_miles: intervalMiles,
        }),
      });
      const json = await resp.json();
      if (!resp.ok) {
        throw new Error(json.error || json.detail || 'Failed to evaluate routes.');
      }
      const typed = json as EvaluateRoutesResponse;
      setData(typed);
      setSelectedRouteId(typed.recommended_route_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unexpected network error.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void evaluateRoutes();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!isPlaying || !data) return;
    const maxHour = data.heatmap_corridor.hours.length - 1;
    const id = window.setInterval(() => {
      setHourIndex((prev) => (prev >= maxHour ? 0 : prev + 1));
    }, 350);
    return () => window.clearInterval(id);
  }, [isPlaying, data]);

  const selectedRoute = useMemo(
    () => data?.routes.find((r) => r.route_id === selectedRouteId) ?? data?.routes[0] ?? null,
    [data, selectedRouteId]
  );

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void evaluateRoutes();
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <header className="brand-header">
          <div className="brand-title">
            <Truck size={20} />
            <h1>Spotter Weather Routing</h1>
          </div>
          <p className="brand-sub">ETA-aligned route risk &amp; 48h corridor forecast</p>
        </header>

        <form onSubmit={handleSubmit} className="route-form" aria-label="Trip route parameters">
          <div className="field">
            <label htmlFor="origin-input">Origin</label>
            <input
              id="origin-input"
              name="origin"
              type="text"
              required
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              placeholder="e.g., Chicago, IL"
            />
          </div>

          <div className="field">
            <label htmlFor="dest-input">Destination</label>
            <input
              id="dest-input"
              name="destination"
              type="text"
              required
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              placeholder="e.g., Denver, CO"
            />
          </div>

          <div className="field-row">
            <div className="field">
              <label htmlFor="departure-input">Departure</label>
              <input
                id="departure-input"
                name="departure_time"
                type="datetime-local"
                required
                value={departureLocal}
                onChange={(e) => setDepartureLocal(e.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="weight-input">Load Weight (lb)</label>
              <input
                id="weight-input"
                name="load_weight"
                type="number"
                min={0}
                max={120000}
                step={500}
                required
                value={loadWeight}
                onChange={(e) => setLoadWeight(e.target.value)}
              />
            </div>
          </div>

          <fieldset className="interval-fieldset">
            <legend>Weather Sampling Interval</legend>
            <div className="interval-options">
              {([10, 25, 50] as const).map((val) => (
                <label key={val} className={`interval-chip ${intervalMiles === val ? 'selected' : ''}`}>
                  <input
                    type="radio"
                    name="sample_interval"
                    value={val}
                    checked={intervalMiles === val}
                    onChange={() => setIntervalMiles(val)}
                  />
                  <span>{val} mi</span>
                </label>
              ))}
            </div>
          </fieldset>

          <button type="submit" className="submit-btn" disabled={loading}>
            <Navigation size={16} />
            <span>{loading ? 'Analyzing 3 Routes & Weather...' : 'Evaluate 3 Routes'}</span>
          </button>
        </form>

        <div role="status" aria-live="polite" className="status-region">
          {error && (
            <div className="alert-error">
              <AlertTriangle size={16} />
              <span>{error}</span>
            </div>
          )}

          {data && !error && (
            <div className="recommendation-box">
              <div className="rec-header">
                {data.routes.find((r) => r.is_recommended)?.risk_summary.no_travel_miles ? (
                  <ShieldAlert size={16} color="#dc2626" />
                ) : (
                  <CheckCircle2 size={16} color="#16a34a" />
                )}
                <strong>Recommended Route</strong>
              </div>
              <p>{data.recommendation_reason}</p>
            </div>
          )}
        </div>

        {data && (
          <section className="routes-list" aria-label="Evaluated route options">
            {data.routes.map((route) => {
              const rs = route.risk_summary;
              const isSelected = route.route_id === selectedRoute?.route_id;
              return (
                <button
                  key={route.route_id}
                  type="button"
                  onClick={() => setSelectedRouteId(route.route_id)}
                  className={`route-card ${isSelected ? 'active' : ''}`}
                  aria-pressed={isSelected}
                >
                  <div className="route-card-top">
                    <span className="route-name">{route.name}</span>
                    {route.is_recommended && <span className="rec-pill">Best</span>}
                  </div>
                  <div className="route-metrics">
                    <span>{route.distance_miles} mi</span>
                    <span>&middot;</span>
                    <span>{route.duration_human}</span>
                    <span>&middot;</span>
                    <span>Avg risk {rs.average_risk_score.toFixed(2)}</span>
                  </div>
                  <div className="exposure-pills">
                    {rs.no_travel_miles > 0 && <span className="pill p-notravel">No Travel: {rs.no_travel_miles} mi</span>}
                    <span className="pill p-severe">Severe: {rs.severe_miles} mi</span>
                    <span className="pill p-high">High: {rs.high_miles} mi</span>
                    <span className="pill p-mod">Mod: {rs.moderate_miles} mi</span>
                  </div>
                </button>
              );
            })}
          </section>
        )}
      </aside>

      <main className="main-workspace">
        <div className="map-area">
          <RouteMap
            origin={data?.origin ?? null}
            destination={data?.destination ?? null}
            routes={data?.routes ?? []}
            selectedRouteId={selectedRoute?.route_id ?? ''}
            onSelectRoute={setSelectedRouteId}
            heatmap={data?.heatmap_corridor ?? null}
            hourIndex={hourIndex}
            metric={metric}
            showHeatmap={showHeatmap}
          />
          {selectedRoute && (
            <button
              type="button"
              className="drawer-toggle-btn"
              onClick={() => setShowTable((v) => !v)}
              aria-expanded={showTable}
            >
              {showTable ? 'Hide Checkpoints Table' : `View ${selectedRoute.checkpoints.length} Checkpoints`}
            </button>
          )}
        </div>

        {data && (
          <ForecastSlider
            hours={data.heatmap_corridor.hours}
            hourIndex={hourIndex}
            onHourChange={(idx) => {
              setIsPlaying(false);
              setHourIndex(idx);
            }}
            isPlaying={isPlaying}
            onTogglePlay={() => setIsPlaying((p) => !p)}
            metric={metric}
            onMetricChange={setMetric}
            showHeatmap={showHeatmap}
            onToggleHeatmap={() => setShowHeatmap((s) => !s)}
          />
        )}

        {showTable && selectedRoute && (
          <section className="table-drawer">
            <CheckpointTable routeName={selectedRoute.name} checkpoints={selectedRoute.checkpoints} />
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
