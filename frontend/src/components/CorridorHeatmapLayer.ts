import L from 'leaflet';
import type { HeatmapMetric, HeatmapPoint } from '../types';

function colorStopForIntensity(intensity: number): [number, number, number, number] {
  // intensity in [0, 1]: green (low) -> yellow (mod) -> orange (high) -> red (severe) -> crimson (no travel)
  if (intensity <= 0.2) {
    return [22, 163, 74, 0.35];
  }
  if (intensity <= 0.45) {
    return [234, 179, 8, 0.52];
  }
  if (intensity <= 0.7) {
    return [249, 115, 22, 0.65];
  }
  if (intensity <= 0.88) {
    return [220, 38, 38, 0.75];
  }
  return [127, 29, 29, 0.85];
}

function normalizedValue(pt: HeatmapPoint, hourIdx: number, metric: HeatmapMetric): number {
  if (metric === 'wind') {
    return Math.min(1, (pt.wind[hourIdx] ?? 0) / 55);
  }
  if (metric === 'rain') {
    return Math.min(1, (pt.rain[hourIdx] ?? 0) / 1.0);
  }
  if (metric === 'snow') {
    return Math.min(1, (pt.snow[hourIdx] ?? 0) / 3.0);
  }
  // Composite risk: 0..4 mapped cleanly, keeping Low softly visible
  return Math.max(0.12, Math.min(1, (pt.risk[hourIdx] ?? 0) / 4));
}

export class CorridorHeatmapLayer extends L.Layer {
  private canvas: HTMLCanvasElement | null = null;
  private points: HeatmapPoint[] = [];
  private hourIndex = 0;
  private metric: HeatmapMetric = 'risk';
  private visible = true;

  setData(points: HeatmapPoint[], hourIndex: number, metric: HeatmapMetric, visible: boolean): void {
    this.points = points;
    this.hourIndex = hourIndex;
    this.metric = metric;
    this.visible = visible;
    this.redraw();
  }

  onAdd(map: L.Map): this {
    const canvas = L.DomUtil.create('canvas', 'corridor-heatmap-canvas') as HTMLCanvasElement;
    canvas.style.position = 'absolute';
    canvas.style.top = '0';
    canvas.style.left = '0';
    canvas.style.pointerEvents = 'none';
    canvas.style.zIndex = '350';
    this.canvas = canvas;

    map.getPanes().overlayPane.appendChild(canvas);
    map.on('moveend zoomend resize', this.redraw, this);
    this.redraw();
    return this;
  }

  onRemove(map: L.Map): this {
    map.off('moveend zoomend resize', this.redraw, this);
    if (this.canvas && this.canvas.parentNode) {
      this.canvas.parentNode.removeChild(this.canvas);
    }
    this.canvas = null;
    return this;
  }

  redraw = (): void => {
    const map = this._map;
    const canvas = this.canvas;
    if (!map || !canvas) return;

    const size = map.getSize();
    const topLeft = map.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(canvas, topLeft);

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== size.x * dpr || canvas.height !== size.y * dpr) {
      canvas.width = size.x * dpr;
      canvas.height = size.y * dpr;
      canvas.style.width = `${size.x}px`;
      canvas.style.height = `${size.y}px`;
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.x, size.y);

    if (!this.visible || this.points.length === 0) return;

    const zoom = map.getZoom();
    const radius = Math.max(22, Math.min(72, Math.round(14 + zoom * 3.5)));

    for (const pt of this.points) {
      const p = map.latLngToContainerPoint([pt.lat, pt.lon]);
      if (p.x < -radius || p.y < -radius || p.x > size.x + radius || p.y > size.y + radius) {
        continue;
      }
      const val = normalizedValue(pt, this.hourIndex, this.metric);
      const [r, g, b, alpha] = colorStopForIntensity(val);

      const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, radius);
      grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, ${alpha})`);
      grad.addColorStop(0.55, `rgba(${r}, ${g}, ${b}, ${alpha * 0.45})`);
      grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);

      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      ctx.fill();
    }
  };
}
