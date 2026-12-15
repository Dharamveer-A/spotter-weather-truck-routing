import { useEffect, useRef } from 'react';
import { Pause, Play } from 'lucide-react';
import type { HeatmapMetric } from '../types';

interface Props {
  hours: string[];
  hourIndex: number;
  onHourChange: (idx: number) => void;
  isPlaying: boolean;
  onTogglePlay: () => void;
  metric: HeatmapMetric;
  onMetricChange: (m: HeatmapMetric) => void;
  showHeatmap: boolean;
  onToggleHeatmap: () => void;
}

export function ForecastSlider({
  hours,
  hourIndex,
  onHourChange,
  isPlaying,
  onTogglePlay,
  metric,
  onMetricChange,
  showHeatmap,
  onToggleHeatmap,
}: Props) {
  const sliderRef = useRef<HTMLInputElement>(null);
  const maxIdx = Math.max(0, hours.length - 1);

  useEffect(() => {
    const el = sliderRef.current;
    if (!el) return;
    el.style.setProperty('--attr-min', '0');
    el.style.setProperty('--attr-max', String(maxIdx || 48));
    el.style.setProperty('--control-value', String(hourIndex));
  }, [hourIndex, maxIdx]);

  const currentIso = hours[hourIndex];
  const formattedTime = currentIso
    ? new Date(currentIso).toLocaleString(undefined, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        timeZoneName: 'short',
      })
    : `+${hourIndex}h`;

  return (
    <section className="heatmap-bar" aria-label="48-hour corridor weather heatmap controls">
      <div className="heatmap-top-row">
        <div className="heatmap-title-group">
          <button
            type="button"
            className="play-btn"
            onClick={onTogglePlay}
            aria-label={isPlaying ? 'Pause 48-hour forecast animation' : 'Play 48-hour forecast animation'}
          >
            {isPlaying ? <Pause size={15} /> : <Play size={15} />}
            <span>{isPlaying ? 'Pause' : 'Play'}</span>
          </button>
          <div>
            <label htmlFor="forecast-hour-slider" className="slider-heading">
              Corridor Weather Forecast: <strong>+{hourIndex}h</strong> ({formattedTime})
            </label>
          </div>
        </div>

        <div className="heatmap-controls-right">
          <div className="metric-pills" role="group" aria-label="Heatmap layer metric">
            {(['risk', 'wind', 'rain', 'snow'] as HeatmapMetric[]).map((m) => (
              <button
                key={m}
                type="button"
                className={`pill-btn ${metric === m ? 'active' : ''}`}
                onClick={() => onMetricChange(m)}
                aria-pressed={metric === m}
              >
                {m === 'risk' ? 'Risk' : m === 'wind' ? 'Wind' : m === 'rain' ? 'Rain' : 'Snow'}
              </button>
            ))}
          </div>
          <label className="toggle-heatmap">
            <input type="checkbox" checked={showHeatmap} onChange={onToggleHeatmap} />
            <span>Heatmap</span>
          </label>
        </div>
      </div>

      <input
        ref={sliderRef}
        id="forecast-hour-slider"
        type="range"
        min={0}
        max={maxIdx || 48}
        step={1}
        value={hourIndex}
        aria-valuetext={`+${hourIndex} hours, ${formattedTime}`}
        onChange={(e) => onHourChange(Number(e.target.value))}
      />
      <div className="slider-ticks" aria-hidden="true">
        <span>0h (Departure)</span>
        <span>+12h</span>
        <span>+24h</span>
        <span>+36h</span>
        <span>+48h</span>
      </div>
    </section>
  );
}
