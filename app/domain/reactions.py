"""Atom-tested reaction library. A.S = 0 is enforced at import time by integer atom counts."""
from __future__ import annotations
import numpy as np
from .species import ATOMS, ELEMENTS, IX, NS, R, gibbs, h_i

# name: (stoichiometry, family, unit where used, reversible, kinetics source)
RX: dict[str, tuple[dict[str, int], str, str, bool, str]] = {
    "drying": ({"H2O_l": -1, "H2O": 1}, "Drying", "dryer, kiln", True, "heat-limited"),
    "goethite": ({"FeOOH": -2, "Fe2O3": 1, "H2O": 1}, "Dehydroxylation", "kiln", False, "Arrhenius, assumed"),
    "serpentine": ({"SERP": -1, "Mg2SiO4": 1, "MgSiO3": 1, "H2O": 2}, "Dehydroxylation", "kiln", False, "Arrhenius, assumed"),
    "calcite": ({"CaCO3": -1, "CaO": 1, "CO2": 1}, "Flux calcination", "kiln", True, "Arrhenius, assumed"),
    "magnesite": ({"MgCO3": -1, "MgO": 1, "CO2": 1}, "Flux calcination", "kiln", True, "Arrhenius, assumed"),
    "devol": ({"VM": -1, "CO": 2, "CH4": 1, "H2": 2, "C": 2}, "Volatile release", "kiln", False, "Arrhenius, assumed"),
    "hem_mag_CO": ({"Fe2O3": -3, "CO": -1, "Fe3O4": 2, "CO2": 1}, "Iron reduction", "kiln", True, "(1-Q/K) driver, calibrated synthetic"),
    "mag_wus_CO": ({"Fe3O4": -1, "CO": -1, "FeO": 3, "CO2": 1}, "Iron reduction", "kiln", True, "(1-Q/K) driver, calibrated synthetic"),
    "wus_fe_CO": ({"FeO": -1, "CO": -1, "Fe": 1, "CO2": 1}, "Iron reduction", "kiln", True, "(1-Q/K) driver, calibrated synthetic"),
    "nio_CO": ({"NiO": -1, "CO": -1, "Ni": 1, "CO2": 1}, "Ni/Co reduction", "kiln", True, "(1-Q/K) driver, silicate-host factor"),
    "coo_CO": ({"CoO": -1, "CO": -1, "Co": 1, "CO2": 1}, "Ni/Co reduction", "kiln", True, "(1-Q/K) driver, silicate-host factor"),
    "hem_mag_H2": ({"Fe2O3": -3, "H2": -1, "Fe3O4": 2, "H2O": 1}, "Hydrogen reduction", "kiln", True, "H2 utilisation factor"),
    "mag_wus_H2": ({"Fe3O4": -1, "H2": -1, "FeO": 3, "H2O": 1}, "Hydrogen reduction", "kiln", True, "H2 utilisation factor"),
    "nio_H2": ({"NiO": -1, "H2": -1, "Ni": 1, "H2O": 1}, "Hydrogen reduction", "kiln", True, "H2 utilisation factor"),
    "coo_H2": ({"CoO": -1, "H2": -1, "Co": 1, "H2O": 1}, "Hydrogen reduction", "library", True, "not enabled"),
    "wus_fe_H2": ({"FeO": -1, "H2": -1, "Fe": 1, "H2O": 1}, "Hydrogen reduction", "library", True, "not enabled"),
    "boudouard": ({"C": -1, "CO2": -1, "CO": 2}, "Carbon gasification", "kiln", True, "Arrhenius, assumed"),
    "water_gas": ({"C": -1, "H2O": -1, "CO": 1, "H2": 1}, "Carbon gasification", "library", True, "dependent; not enabled"),
    "wgs": ({"CO": -1, "H2O": -1, "CO2": 1, "H2": 1}, "Gas equilibrium", "library", True, "dependent; not enabled"),
    "c_burn": ({"C": -1, "O2": -1, "CO2": 1}, "Combustion", "kiln bed, furnace bank", False, "mass-transfer limited"),
    "c_co": ({"C": -2, "O2": -1, "CO": 2}, "Combustion", "kiln gas", False, "mixed-is-burnt"),
    "co_burn": ({"CO": -2, "O2": -1, "CO2": 2}, "Combustion", "kiln gas, freeboard", False, "mixed-is-burnt"),
    "h2_burn": ({"H2": -2, "O2": -1, "H2O": 2}, "Combustion", "kiln gas, freeboard", False, "mixed-is-burnt"),
    "ch4_burn": ({"CH4": -1, "O2": -2, "CO2": 1, "H2O": 2}, "Combustion", "kiln gas, freeboard", False, "mixed-is-burnt"),
    "s_burn": ({"S": -1, "O2": -1, "SO2": 1}, "Combustion", "kiln gas", False, "mixed-is-burnt"),
    "fe_reox": ({"Fe": -4, "O2": -3, "Fe2O3": 2}, "Reoxidation", "hot transfer", False, "oxygen-limited"),
    "ni_reox": ({"Ni": -2, "O2": -1, "NiO": 2}, "Reoxidation", "library", False, "not enabled"),
    "hem_C": ({"Fe2O3": -1, "C": -1, "FeO_l": 2, "CO": 1}, "Smelting reduction", "furnace", False, "melting-rate limited"),
    "mag_C": ({"Fe3O4": -1, "C": -1, "FeO_l": 3, "CO": 1}, "Smelting reduction", "furnace", False, "melting-rate limited"),
    "nio_C": ({"NiO_l": -1, "C": -1, "Ni_m": 1, "CO": 1}, "Smelting reduction", "furnace", False, "carbon/contact limited"),
    "coo_C": ({"CoO_l": -1, "C": -1, "Co_m": 1, "CO": 1}, "Smelting reduction", "furnace", False, "carbon/contact limited"),
    "feo_C": ({"FeO_l": -1, "C": -1, "Fe_m": 1, "CO": 1}, "Smelting reduction", "furnace", False, "first order in char and FeO activity"),
    "exch_Ni": ({"NiO_l": -1, "Fe_m": -1, "Ni_m": 1, "FeO_l": 1}, "Slag-metal exchange", "furnace", True, "mass transfer to apparent equilibrium"),
    "exch_Co": ({"CoO_l": -1, "Fe_m": -1, "Co_m": 1, "FeO_l": 1}, "Slag-metal exchange", "furnace", True, "mass transfer to apparent equilibrium"),
    "fe3_fe": ({"Fe2O3_l": -1, "Fe_m": -1, "FeO_l": 3}, "Slag-metal exchange", "furnace", False, "fast"),
    "sio2_C": ({"SiO2_l": -1, "C": -2, "Si_m": 1, "CO": 2}, "Minor-element reduction", "furnace", True, "empirical window from published plants"),
    "cr2o3_C": ({"Cr2O3_l": -1, "C": -3, "Cr_m": 2, "CO": 3}, "Minor-element reduction", "furnace", True, "empirical window from published plants"),
    "p2o5_C": ({"P2O5_l": -1, "C": -5, "P_m": 2, "CO": 5}, "Minor-element reduction", "furnace", False, "empirical"),
    "si_feo": ({"Si_m": -1, "FeO_l": -2, "SiO2_l": 1, "Fe_m": 2}, "Refining by slag FeO", "furnace", False, "relaxation to window"),
    "c_feo": ({"C_m": -1, "FeO_l": -1, "Fe_m": 1, "CO": 1}, "Refining by slag FeO", "furnace", False, "relaxation to window"),
    "cr_feo": ({"Cr_m": -2, "FeO_l": -3, "Cr2O3_l": 1, "Fe_m": 3}, "Refining by slag FeO", "furnace", False, "relaxation to window"),
}
RXN = list(RX)
STOICH = np.zeros((NS, len(RXN)), dtype=int)
for _j, _n in enumerate(RXN):
    for _k, _v in RX[_n][0].items():
        STOICH[IX[_k], _j] = _v
_closure = ATOMS.T @ STOICH
if np.any(_closure):
    _bad = [(RXN[j], ELEMENTS[e], int(_closure[e, j])) for e, j in np.argwhere(_closure)]
    raise RuntimeError(f"unbalanced reactions: {_bad}")


def S(name: str) -> np.ndarray:
    return STOICH[:, RXN.index(name)].astype(float)


def dG0(name: str, T: float) -> float:
    return sum(v * gibbs(k, T) for k, v in RX[name][0].items())


def dH(name: str, T: float) -> float:
    return sum(v * h_i(k, T) for k, v in RX[name][0].items())


def K(name: str, T: float) -> float:
    return float(np.exp(np.clip(-dG0(name, T) / (R * T), -300, 300)))


def y_eq_CO(name: str, T: float) -> float:
    """Equilibrium CO/(CO+CO2) for MO + CO = M + CO2 (pure condensed phases)."""
    return 1.0 / (1.0 + K(name, T))


def y_boudouard(T: float, p_atm: float = 1.0) -> float:
    k = K("boudouard", T) / p_atm
    return float((-k + np.sqrt(k * k + 4 * k)) / 2) if k < 1e6 else 1.0
