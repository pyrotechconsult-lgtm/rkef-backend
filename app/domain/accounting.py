"""Small, explicit accounting functions used by reports and by the numerical acceptance cases."""
from __future__ import annotations


def product_split(ni_in, recovery, alloy_ni):
    """Ni to product, alloy mass and Ni elsewhere, no inventory change."""
    p = ni_in * recovery
    return dict(ni_product=p, alloy=p / alloy_ni, ni_elsewhere=ni_in - p)


def slag_ni_pct(ni_loss, slag):
    return None if slag <= 0 else 100 * ni_loss / slag


def energy_intensity(mw, hours, dry_t, ni_t):
    mwh = mw * hours
    return dict(mwh=mwh, gj=mwh * 3.6, kwh_t_dry=None if dry_t <= 0 else 1000 * mwh / dry_t, kwh_t_ni=None if ni_t <= 0 else 1000 * mwh / ni_t)


def ni_period(opening, fed, product, loss, closing):
    av = fed + opening - closing
    return dict(residual=opening + fed - product - loss - closing, fresh_pct=None if fed <= 0 else 100 * product / fed, adjusted_pct=None if av <= 0 else 100 * product / av)


def alloy_grade(ni, fe, other=0.0):
    t = ni + fe + other
    return None if t <= 0 else 100 * ni / t


def temperature_change(extra_loss_mw, seconds, capacity_gj_k):
    q = extra_loss_mw * seconds / 1000
    return dict(heat_gj=-q, dT=-q / capacity_gj_k)


class TapLedger:
    """Well-mixed bath with idempotent tap events."""
    def __init__(self, tonnes, ni_pct):
        self.t, self.ni, self.seen = tonnes, tonnes * ni_pct / 100, {}

    def tap(self, event_id, tonnes):
        if event_id in self.seen:
            return self.seen[event_id] | {"duplicate": True}
        if tonnes < 0 or tonnes > self.t:
            raise ValueError("withdrawal exceeds inventory")
        q = self.ni * tonnes / self.t; self.t -= tonnes; self.ni -= q
        self.seen[event_id] = dict(tonnes=tonnes, ni_t=q, duplicate=False)
        return self.seen[event_id]


def carbon_limited_nio(nio_kmol, c_kmol):
    """NiO + C = Ni + CO: extent limited by the scarcer reactant."""
    from .species import IX, MW
    x = min(nio_kmol, c_kmol); m = lambda k: float(MW[IX[k]])
    return dict(extent=x, mass_in=nio_kmol * m("NiO") + c_kmol * m("C"), mass_out=(nio_kmol - x) * m("NiO") + (c_kmol - x) * m("C") + x * (m("Ni") + m("CO")))
