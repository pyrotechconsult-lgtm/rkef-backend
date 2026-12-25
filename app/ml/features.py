"""Causal feature construction. Every value is known at the forecast origin; future weather is a declared scenario assumption."""
from __future__ import annotations
import math

FEATURES = ["rain_filtered_target", "rain_target", "wind_target", "ambient_target", "campaign_day", "resid_last_known", "rain_filtered_origin", "horizon_h", "burner_mw", "moisture_pct"]
TAU_RAIN_H = 3.0


def rain_filter(weather, t_h, tau=TAU_RAIN_H, n=24):
    """Exponentially weighted past rain at time t_h; looks backwards only."""
    s = w = 0.0; dt = 0.5
    for i in range(n):
        a = math.exp(-i * dt / tau); s += a * weather(t_h - i * dt)["rain"]; w += a
    return s / w


def row(weather, origin_h, horizon_h, campaign_day, last, burner, moisture):
    t = origin_h + horizon_h; q = weather(t)
    return [rain_filter(weather, t), q["rain"], q["wind"], q["ambient"], campaign_day, last, rain_filter(weather, origin_h), horizon_h, burner, moisture]
