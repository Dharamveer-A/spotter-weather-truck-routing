"""Weather risk classification, load-weight escalation rules, and route recommendation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

RISK_LEVELS: tuple[str, ...] = ('Low', 'Moderate', 'High', 'Severe', 'No Travel')
RISK_COLORS: dict[int, str] = {
    0: '#16a34a',  # Low - green
    1: '#eab308',  # Moderate - yellow
    2: '#f97316',  # High - orange
    3: '#dc2626',  # Severe - red
    4: '#7f1d1d',  # No Travel - dark crimson
}


@dataclass(frozen=True, slots=True)
class CheckpointRisk:
    """Computed weather & load-adjusted risk at a single route checkpoint."""

    risk_score: int  # 0..4
    risk_label: str
    risk_color: str
    wind_risk: int
    rain_risk: int
    snow_risk: int
    load_rule_applied: str | None


def _classify_wind(wind_mph: float) -> int:
    if wind_mph >= 55.0:
        return 4
    if wind_mph >= 45.0:
        return 3
    if wind_mph >= 35.0:
        return 2
    if wind_mph >= 25.0:
        return 1
    return 0


def _classify_rain(rain_in_hr: float) -> int:
    if rain_in_hr > 1.00:
        return 4
    if rain_in_hr >= 0.50:
        return 3
    if rain_in_hr >= 0.25:
        return 2
    if rain_in_hr >= 0.10:
        return 1
    return 0


def _classify_snow(snow_in_hr: float) -> int:
    if snow_in_hr > 3.0:
        return 4
    if snow_in_hr >= 2.0:
        return 3
    if snow_in_hr >= 1.0:
        return 2
    if snow_in_hr >= 0.5:
        return 1
    return 0


def classify_checkpoint_risk(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_weight_lbs: float,
) -> CheckpointRisk:
    """
    Classify weather risk at a checkpoint using thresholds and load-weight escalation rules:
    - >= 55 mph wind -> No Travel for any load
    - 45-54 mph wind + > 30,000 lb -> No Travel
    - 35-44 mph wind + > 40,000 lb -> Severe
    """
    w_risk = _classify_wind(wind_mph)
    r_risk = _classify_rain(rain_in_hr)
    s_risk = _classify_snow(snow_in_hr)

    score = max(w_risk, r_risk, s_risk)
    load_rule: str | None = None

    if wind_mph >= 55.0:
        score = 4
        load_rule = 'Wind >= 55 mph -> No Travel (any load)'
    elif 45.0 <= wind_mph < 55.0 and load_weight_lbs > 30000.0:
        if score < 4:
            score = 4
        load_rule = 'Wind 45-54 mph + Load > 30,000 lb -> No Travel'
    elif 35.0 <= wind_mph < 45.0 and load_weight_lbs > 40000.0:
        if score < 3:
            score = 3
        load_rule = 'Wind 35-44 mph + Load > 40,000 lb -> Severe'

    return CheckpointRisk(
        risk_score=score,
        risk_label=RISK_LEVELS[score],
        risk_color=RISK_COLORS[score],
        wind_risk=w_risk,
        rain_risk=r_risk,
        snow_risk=s_risk,
        load_rule_applied=load_rule,
    )


def summarize_route_risk(checkpoints: Sequence[dict], total_distance_miles: float) -> dict:
    """Aggregate mile-weighted exposure by risk level and average risk score."""
    miles_by_level = {label: 0.0 for label in RISK_LEVELS}
    weighted_sum = 0.0
    max_risk_score = 0

    for cp in checkpoints:
        seg = float(cp['segment_miles'])
        score = int(cp['risk_score'])
        miles_by_level[RISK_LEVELS[score]] += seg
        weighted_sum += score * seg
        if score > max_risk_score:
            max_risk_score = score

    avg_risk = weighted_sum / total_distance_miles if total_distance_miles > 0 else 0.0
    return {
        'no_travel_miles': round(miles_by_level['No Travel'], 2),
        'severe_miles': round(miles_by_level['Severe'], 2),
        'high_miles': round(miles_by_level['High'], 2),
        'moderate_miles': round(miles_by_level['Moderate'], 2),
        'low_miles': round(miles_by_level['Low'], 2),
        'average_risk_score': round(avg_risk, 3),
        'max_risk_score': max_risk_score,
        'max_risk_label': RISK_LEVELS[max_risk_score],
    }


def rank_routes(routes: list[dict]) -> tuple[str, str]:
    """
    Recommend the safest route in strict priority order:
    1. Fewest No Travel miles (safety guard)
    2. Fewest Severe miles
    3. Fewest High miles
    4. Lowest average risk
    5. Shortest travel time
    """
    ordered = sorted(
        routes,
        key=lambda r: (
            r['risk_summary']['no_travel_miles'],
            r['risk_summary']['severe_miles'],
            r['risk_summary']['high_miles'],
            r['risk_summary']['average_risk_score'],
            r['duration_seconds'],
        ),
    )
    best = ordered[0]
    rs = best['risk_summary']
    if rs['no_travel_miles'] > 0:
        reason = (
            f"All routes encounter No Travel conditions; {best['name']} minimizes "
            f"No Travel exposure ({rs['no_travel_miles']} mi) and Severe miles ({rs['severe_miles']} mi)."
        )
    elif len(ordered) > 1:
        runner_up = ordered[1]['risk_summary']
        if rs['severe_miles'] < runner_up['severe_miles']:
            reason = (
                f"{best['name']} has the fewest Severe miles ({rs['severe_miles']} mi vs "
                f"{runner_up['severe_miles']} mi on {ordered[1]['name']})."
            )
        elif rs['high_miles'] < runner_up['high_miles']:
            reason = (
                f"{best['name']} ties on Severe miles ({rs['severe_miles']} mi) and has the "
                f"fewest High-risk miles ({rs['high_miles']} mi vs {runner_up['high_miles']} mi)."
            )
        elif rs['average_risk_score'] < runner_up['average_risk_score']:
            reason = (
                f"{best['name']} achieves the lowest average risk score "
                f"({rs['average_risk_score']:.3f} vs {runner_up['average_risk_score']:.3f})."
            )
        else:
            reason = (
                f"{best['name']} matches the lowest weather risk profile and delivers the "
                f"shortest travel time ({best['duration_human']})."
            )
    else:
        reason = f"{best['name']} is the optimal available route."

    return best['route_id'], reason
