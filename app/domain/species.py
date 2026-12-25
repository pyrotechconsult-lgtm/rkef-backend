"""Species registry, element matrix and total-enthalpy functions.

Convention (one convention everywhere): enthalpy of a species = heat of formation at 298.15 K
from the elements + sensible + phase-change contribution. Reaction heat is therefore never added
separately. Units: kJ/kmol (= J/mol), K, kmol.

Cp(T) = A + B*1e-3*T + C*1e5/T**2   [J/mol/K]

Data status: rounded values of the kind tabulated in standard compilations (NIST-JANAF; Barin;
Kubaschewski, Alcock & Spencer). They were entered without a licensed database; provenance is
"literature, unverified" and must be re-checked against one before plant use. Slag oxide entries are
*effective partial enthalpy increments* fitted to a lumped ferronickel-slag heat content.
FeO entries are effective wustite values chosen to reproduce the accepted FeO/Fe and Fe3O4/FeO gas
equilibria (tests/test_thermo.py checks them against independent dG(T) correlations).
"""
from __future__ import annotations
import re
import numpy as np

R = 8.314462618  # kJ/kmol/K
T0 = 298.15
SIGMA = 5.670374419e-11  # kW/m2/K4

AW = {"H": 1.008, "C": 12.011, "N": 14.007, "O": 15.999, "Mg": 24.305, "Al": 26.9815, "Si": 28.0855,
      "P": 30.9738, "S": 32.06, "Ca": 40.078, "Ti": 47.867, "Cr": 51.9961, "Mn": 54.938, "Fe": 55.845,
      "Co": 58.9332, "Ni": 58.6934, "X": 100.0}  # X = unresolved assay remainder, pseudo-element
ELEMENTS = list(AW)

# key: (phase, formula, dHf298 kJ/mol, S298 J/mol/K, A, B, C, extra enthalpy kJ/mol above the solid)
_D = {
    # ---- solids
    "H2O_l": ("s", "H2O", -285.83, 69.95, 75.4, 0.0, 0.0, 0),
    "FeOOH": ("s", "FeOOH", -559.3, 60.4, 49.4, 83.7, 0.0, 0),
    "Fe2O3": ("s", "Fe2O3", -824.2, 87.4, 98.28, 77.82, -14.85, 0),
    "Fe3O4": ("s", "Fe3O4", -1118.4, 146.1, 150.0, 62.0, 0.0, 0),
    "FeO": ("s", "FeO", -266.3, 59.2, 50.80, 8.615, -3.31, 0),
    "Fe": ("s", "Fe", 0.0, 27.3, 25.0, 14.0, 0.0, 0),
    "NiO": ("s", "NiO", -239.7, 38.0, 46.78, 8.46, 0.0, 0),
    "Ni": ("s", "Ni", 0.0, 29.9, 25.2, 7.5, 0.0, 0),
    "CoO": ("s", "CoO", -237.9, 52.97, 48.28, 8.54, 0.0, 0),
    "Co": ("s", "Co", 0.0, 30.04, 19.8, 16.7, 0.0, 0),
    "SERP": ("s", "Mg3Si2O9H4", -4361.7, 221.3, 317.2, 132.2, -73.5, 0),
    "Mg2SiO4": ("s", "Mg2SiO4", -2174.0, 95.1, 149.8, 27.4, -35.6, 0),
    "MgSiO3": ("s", "MgSiO3", -1546.0, 67.8, 102.7, 19.8, -26.3, 0),
    "SiO2": ("s", "SiO2", -910.9, 41.5, 46.9, 34.3, -11.3, 0),
    "MgO": ("s", "MgO", -601.6, 26.95, 48.98, 3.14, -11.44, 0),
    "CaCO3": ("s", "CaCO3", -1206.9, 91.7, 104.5, 21.9, -25.9, 0),
    "MgCO3": ("s", "MgCO3", -1095.8, 65.7, 77.9, 57.7, -17.4, 0),
    "CaO": ("s", "CaO", -634.9, 38.1, 49.62, 4.52, -6.95, 0),
    "Al2O3": ("s", "Al2O3", -1675.7, 50.9, 106.6, 17.8, -28.5, 0),
    "Cr2O3": ("s", "Cr2O3", -1139.7, 81.2, 119.4, 9.2, -15.6, 0),
    "MnO": ("s", "MnO", -385.2, 59.7, 46.5, 8.12, -3.68, 0),
    "TiO2": ("s", "TiO2", -944.0, 50.6, 62.9, 11.4, -9.98, 0),
    "P2O5": ("s", "P2O5", -1505.0, 114.4, 80.0, 90.0, 0.0, 0),
    "S": ("s", "S", 0.0, 32.1, 22.6, 0.0, 0.0, 0),
    "C": ("s", "C", 0.0, 5.74, 17.16, 4.27, -8.79, 0),
    "VM": ("s", "C5H8O2", -320.0, 180.0, 130.0, 80.0, 0.0, 0),  # surrogate coal volatile matter
    "INERT": ("s", "X", 0.0, 0.0, 95.0, 0.0, 0.0, 0),
    # ---- liquid slag (effective partial increments)
    "FeO_l": ("l", "FeO", -266.3, 59.2, 50.80, 8.615, -3.31, 24.0),
    "Fe2O3_l": ("l", "Fe2O3", -824.2, 87.4, 98.28, 77.82, -14.85, 60.0),
    "NiO_l": ("l", "NiO", -239.7, 38.0, 46.78, 8.46, 0.0, 25.0),
    "CoO_l": ("l", "CoO", -237.9, 52.97, 48.28, 8.54, 0.0, 25.0),
    "SiO2_l": ("l", "SiO2", -910.9, 41.5, 46.9, 34.3, -11.3, 12.0),
    "MgO_l": ("l", "MgO", -601.6, 26.95, 48.98, 3.14, -11.44, 20.0),
    "CaO_l": ("l", "CaO", -634.9, 38.1, 49.62, 4.52, -6.95, 0.0),
    "Al2O3_l": ("l", "Al2O3", -1675.7, 50.9, 106.6, 17.8, -28.5, 70.0),
    "Cr2O3_l": ("l", "Cr2O3", -1139.7, 81.2, 119.4, 9.2, -15.6, 60.0),
    "MnO_l": ("l", "MnO", -385.2, 59.7, 46.5, 8.12, -3.68, 30.0),
    "TiO2_l": ("l", "TiO2", -944.0, 50.6, 62.9, 11.4, -9.98, 45.0),
    "P2O5_l": ("l", "P2O5", -1505.0, 114.4, 80.0, 90.0, 0.0, 0.0),
    "S_l": ("l", "S", 0.0, 32.1, 22.6, 0.0, 0.0, 0.0),
    "INERT_l": ("l", "X", 0.0, 0.0, 95.0, 0.0, 0.0, 40.0),
    # ---- liquid alloy
    "Fe_m": ("m", "Fe", 0.0, 27.3, 25.0, 14.0, 0.0, 13.8),
    "Ni_m": ("m", "Ni", 0.0, 29.9, 25.2, 7.5, 0.0, 17.5),
    "Co_m": ("m", "Co", 0.0, 30.04, 19.8, 16.7, 0.0, 16.2),
    "C_m": ("m", "C", 0.0, 5.74, 17.16, 4.27, -8.79, 22.6),
    "Si_m": ("m", "Si", 0.0, 18.8, 22.8, 3.9, -3.5, -81.0),
    "Cr_m": ("m", "Cr", 0.0, 23.6, 21.0, 11.0, 0.0, 19.0),
    "P_m": ("m", "P", 0.0, 22.8, 23.0, 3.0, 0.0, -100.0),
    "S_m": ("m", "S", 0.0, 32.1, 22.6, 0.0, 0.0, -80.0),
    # ---- gas
    "N2": ("g", "N2", 0.0, 191.6, 27.87, 4.27, 0.0, 0),
    "O2": ("g", "O2", 0.0, 205.15, 29.96, 4.18, -1.67, 0),
    "CO": ("g", "CO", -110.53, 197.66, 28.41, 4.10, -0.46, 0),
    "CO2": ("g", "CO2", -393.51, 213.79, 44.14, 9.04, -8.54, 0),
    "H2": ("g", "H2", 0.0, 130.68, 27.28, 3.26, 0.50, 0),
    "H2O": ("g", "H2O", -241.83, 188.84, 30.0, 10.71, 0.33, 0),
    "CH4": ("g", "CH4", -74.6, 186.3, 23.64, 47.86, -1.92, 0),
    "SO2": ("g", "SO2", -296.8, 248.2, 46.19, 7.87, -7.70, 0),
}
SPECIES = list(_D)
NS = len(SPECIES)
IX = {k: i for i, k in enumerate(SPECIES)}
PHASE = np.array([_D[k][0] for k in SPECIES])
SOLID = np.where(PHASE == "s")[0]
SLAG = np.where(PHASE == "l")[0]
METAL = np.where(PHASE == "m")[0]
GAS = np.where(PHASE == "g")[0]
GASK = [SPECIES[i] for i in GAS]


def parse_formula(f: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for el, n in re.findall(r"([A-Z][a-z]?)(\d*)", f):
        out[el] = out.get(el, 0) + int(n or 1)
    return out


ATOMS = np.zeros((NS, len(ELEMENTS)), dtype=int)   # atoms of element e in species i
for _k in SPECIES:
    for _e, _n in parse_formula(_D[_k][1]).items():
        ATOMS[IX[_k], ELEMENTS.index(_e)] = _n
AWV = np.array([AW[e] for e in ELEMENTS])
MW = ATOMS @ AWV
EMASS = ATOMS * AWV      # kg element per kmol species
EL = {e: i for i, e in enumerate(ELEMENTS)}

_a = np.array([_D[k][4] for k in SPECIES], float)
_b = np.array([_D[k][5] for k in SPECIES], float) * 1e-3
_c = np.array([_D[k][6] for k in SPECIES], float) * 1e5
HF = np.array([_D[k][2] for k in SPECIES], float) * 1e3
S298 = np.array([_D[k][3] for k in SPECIES], float)
_extra = np.array([_D[k][7] for k in SPECIES], float) * 1e3
_h0 = HF + _extra - _a * T0 - 0.5 * _b * T0**2 + _c / T0
HC = np.stack([_h0, _a, 0.5 * _b, _c], axis=1)      # h(T) = h0 + a T + b/2 T2 - c/T
H298 = HF + _extra


def h(T: float) -> np.ndarray:
    """Molar total enthalpy of every species at T, kJ/kmol."""
    return HC[:, 0] + T * (HC[:, 1] + T * HC[:, 2]) - HC[:, 3] / T


def h_i(key: str, T: float) -> float:
    c = HC[IX[key]]
    return float(c[0] + T * (c[1] + T * c[2]) - c[3] / T)


def solve_T(n: np.ndarray, H: float, T: float = 1000.0, it: int = 12) -> float:
    """Invert total enthalpy H (kJ) of inventory n (kmol) to temperature."""
    k0, k1, k2, k3 = (n @ HC).tolist()
    if k1 <= 0:
        return T
    for _ in range(it):
        f = k0 + T * (k1 + T * k2) - k3 / T - H
        d = k1 + 2 * k2 * T + k3 / (T * T)
        dT = f / d
        T = min(max(T - dT, 200.0), 4000.0)
        if abs(dT) < 1e-6:
            break
    return T


def gibbs(key: str, T: float) -> float:
    """G(T) kJ/kmol of the pure species from h and the Cp-integrated entropy (no fusion entropy)."""
    i = IX[key]
    s = S298[i] + _a[i] * np.log(T / T0) + _b[i] * (T - T0) - 0.5 * _c[i] * (1 / T**2 - 1 / T0**2)
    return h_i(key, T) - T * s


def vec(d: dict[str, float]) -> np.ndarray:
    v = np.zeros(NS)
    for k, x in d.items():
        v[IX[k]] += x
    return v


def mass(n: np.ndarray) -> float:
    return float(n @ MW)


def elements_kg(n: np.ndarray) -> np.ndarray:
    return n @ EMASS
