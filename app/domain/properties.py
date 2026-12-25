"""Slag, alloy and refractory properties. Slag functions are PROVISIONAL shapes with a declared domain;
outside it they return validity=False so dependent recommendations can be blocked."""
from __future__ import annotations
import numpy as np

SLAG_DOMAIN = {"S_M": (1.1, 3.0), "FeO": (3.0, 30.0), "Al2O3": (0.0, 9.0), "CaO": (0.0, 9.0)}
LIQ_UNC = 40.0   # degC, stated uncertainty of the provisional surface; published slopes with FeO disagree, see config/literature.json


def liquidus_C(sm: float, feo: float, al: float = 2.0, cao: float = 0.5):
    """Primary-phase envelope: forsterite, pyroxene, silica fields (degC)."""
    ol = 1890 - 430 * (sm - 0.75) - 5.0 * feo
    px = 1590 - 45 * (sm - 1.5) - 4.3 * feo
    si = 1490 + 120 * (sm - 1.9) - 3.6 * feo
    return np.maximum(np.maximum(ol, px), si) - 3.0 * al - 4.0 * cao


def solid_fraction(T_C: float, Tliq: float, rng: float = 170.0) -> float:
    return float(np.clip((Tliq - T_C) / rng, 0, 1)) ** 0.8


def viscosity(T_C: float, sm: float, feo: float, fs: float = 0.0) -> float:
    """Apparent dynamic viscosity, Pa.s: Arrhenius melt x Einstein-Roscoe solids term. Melt term fitted to the relation
    ln(eta/poise) = 1.5 - 2.1 ln(sigma) of Lee et al., Metals 15 (2025) 1237, valid for fully molten slag at 1550-1600 degC."""
    T = T_C + 273.15
    eta = 0.426 * np.exp(0.94 * (sm - 1.6) - 0.098 * (feo - 12) + 15950 * (1 / T - 1 / 1873.15))
    return float(eta * (1 - min(1.35 * fs, 0.95)) ** -2.5)


def conductivity(T_C: float, sm: float, feo: float) -> float:
    """Electrical conductivity S/m. Regression of Lee et al., Metals 15 (2025) 1237: FeO 7-17 %, MgO/SiO2 0.48-0.70, 1450-1600 degC."""
    return float(100 * max(-3.35 + 1.21 / max(sm, 0.3) + 0.0414 * feo + 0.00196 * T_C, 0.08))


def slag_density(feo: float) -> float:
    return 2650 + 16.0 * feo          # kg/m3


def in_domain(sm: float, feo: float, al: float, cao: float) -> bool:
    d = SLAG_DOMAIN
    return bool(d["S_M"][0] <= sm <= d["S_M"][1] and d["FeO"][0] <= feo <= d["FeO"][1]
                and al <= d["Al2O3"][1] and cao <= d["CaO"][1])


def alloy_liquidus_C(ni: float, c: float, si: float) -> float:
    return 1538 - 4.0 * min(ni, 45) - 70 * min(c, 4.3) - 9 * min(si, 5)


# k [W/m/K] = a + b*(T_C/1000), rho kg/m3, cp kJ/kg/K, max hot-face degC, indicative
REFRACTORY = {
    "high_alumina_70": dict(a=2.3, b=-0.4, rho=2600, cp=1.05, tmax=1650, label="70% alumina brick"),
    "fireclay_42": dict(a=1.15, b=0.35, rho=2200, cp=1.00, tmax=1400, label="42% alumina fireclay"),
    "magnesia_chrome": dict(a=3.8, b=-0.9, rho=3050, cp=1.05, tmax=1750, label="Direct-bonded magnesia-chrome"),
    "magnesia_97": dict(a=9.0, b=-4.2, rho=2950, cp=1.12, tmax=1800, label="97% magnesia"),
    "magnesia_carbon": dict(a=14.0, b=-4.0, rho=2950, cp=1.15, tmax=1750, label="Magnesia-carbon"),
    "alumina_castable": dict(a=1.7, b=-0.1, rho=2350, cp=1.00, tmax=1550, label="Low-cement alumina castable"),
    "insulating_brick": dict(a=0.30, b=0.15, rho=900, cp=1.00, tmax=1250, label="Insulating firebrick"),
    "calcium_silicate": dict(a=0.10, b=0.08, rho=280, cp=0.95, tmax=1000, label="Calcium silicate board"),
}


def k_ref(name: str, T_C):
    p = REFRACTORY[name]
    return np.maximum(p["a"] + p["b"] * np.asarray(T_C) / 1000, 0.05) / 1000   # kW/m/K
