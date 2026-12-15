# Spotter Full Stack Assessment — Weather-Aware Truck Routing

A **React + TypeScript + Leaflet** and **Django 6.1.4 + DRF** web application that evaluates 3 driving route options, samples hourly weather at each checkpoint's estimated arrival time (every `10` / `25` / `50` miles), enforces wind/rain/snow + load-weight safety rules, recommends the safest optimal route, and renders a **60 FPS 0–48h corridor weather heatmap**.

## Architecture

- **Backend (`backend/`):**
  - **3-Route Generation (`weather_routing/services/routing.py`):** Queries OSRM `alternatives=3`; if fewer than 3 distinct corridors exist, synthesizes perpendicular midpoint routes in parallel so 3 distinct route options are always evaluated.
  - **ETA-Aligned Weather Sampling (`weather_routing/services/weather.py`):** Batches & deduplicates coordinates against Open-Meteo's hourly forecast API (`wind_speed_10m` in mph, `rain` & `snowfall` in in/hr) and linearly interpolates conditions at each checkpoint's exact arrival timestamp.
  - **Risk & Load Rules (`weather_routing/services/risk.py`):** Implements exact Wind/Rain/Snow thresholds plus load-weight escalations (`>= 55 mph` → No Travel; `45–54 mph + > 30,000 lb` → No Travel; `35–44 mph + > 40,000 lb` → Severe) and ranks routes by: (1) Fewest No Travel / Severe miles, (2) Fewest High miles, (3) Lowest average risk, (4) Shortest travel time.
- **Frontend (`frontend/`):**
  - **Interactive Map (`RouteMap.tsx`):** Displays all 3 route polylines (click any route on map or sidebar), risk-colored checkpoint markers with ETA/weather popups, and a custom HTML5 Canvas **`CorridorHeatmapLayer`** (`0–48h` forecast slider + Play/Pause animation + `Risk / Wind / Rain / Snow` metric toggles).

## Local Setup

### 1. Backend (Django)
```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
pytest -v
python manage.py runserver 8001
```

### 2. Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.
