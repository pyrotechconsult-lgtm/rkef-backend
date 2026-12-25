"""Curves for the thermochemistry and kinetics view."""
from functools import lru_cache
import numpy as np
from ..domain import properties as P
from ..domain.reactions import K, RX, dG0, dH, y_boudouard, y_eq_CO
from ..domain.species import _D, SPECIES
from ..units.kiln import KIN


@lru_cache(maxsize=1)
def curves():
    T = np.arange(400, 1401, 25.0); r = lambda a: [round(float(x), 4) for x in a]
    bg = {lab: r([100 * y_eq_CO(n, t + 273.15) for t in T]) for lab, n in (("Fe3O4 to FeO", "mag_wus_CO"), ("FeO to Fe", "wus_fe_CO"), ("NiO to Ni", "nio_CO"), ("CoO to Co", "coo_CO"))}
    bg["Boudouard, 1 atm"] = r([100 * y_boudouard(t + 273.15) for t in T]); bg["Boudouard, 0.2 atm"] = r([100 * y_boudouard(t + 273.15, 0.2) for t in T])
    dg = {lab: r([dG0(n, t + 273.15) / 1000 for t in T]) for lab, n in (("NiO + CO", "nio_CO"), ("CoO + CO", "coo_CO"), ("Fe3O4 + CO", "mag_wus_CO"), ("FeO + CO", "wus_fe_CO"), ("NiO + H2", "nio_H2"), ("FeO + H2", "wus_fe_H2"), ("C + CO2", "boudouard"))}
    Ts = np.arange(1300, 1701, 20.0); sm = {lab: r([dG0(n, t + 273.15) / 1000 for t in Ts]) for lab, n in (("(NiO) + C", "nio_C"), ("(CoO) + C", "coo_C"), ("(FeO) + C", "feo_C"), ("(Cr2O3) + 3C", "cr2o3_C"), ("(SiO2) + 2C", "sio2_C"), ("(NiO) + [Fe]", "exch_Ni"))}
    Tk = np.arange(200, 1201, 20.0); kin = {n: r([np.log10(k0 * np.exp(-E / 8.314 / (t + 273.15))) for t in Tk]) for n, (k0, E) in KIN.items()}
    SM = np.round(np.arange(1.2, 2.95, 0.1), 2); FE = np.arange(5, 26, 1.0)
    liq = [[round(float(P.liquidus_C(s, f)), 1) for s in SM] for f in FE]; vis = [[round(P.viscosity(1580, s, f, P.solid_fraction(1580, float(P.liquidus_C(s, f)))), 4) for s in SM] for f in FE]
    Tv = np.arange(1450, 1681, 10.0); vt = {f"S/M {s}": r([P.viscosity(t, s, 14, P.solid_fraction(t, float(P.liquidus_C(s, 14)))) for t in Tv]) for s in (1.4, 1.8, 2.2)}
    Tr = np.arange(100, 1601, 50.0); ref = {v["label"]: r([max(v["a"] + v["b"] * t / 1000, 0.05) for t in Tr]) for v in P.REFRACTORY.values()}
    rx = [dict(name=n, equation=eq(s), family=f, unit=u, reversible=rv, kinetics=k, dH298=round(dH(n, 298.15) / 1000, 1), dG1173=round(dG0(n, 1173.15) / 1000, 1), k0=KIN.get(kn(n), (None, None))[0], Ea=(KIN.get(kn(n), (None, None))[1] or 0) / 1000 or None) for n, (s, f, u, rv, k) in RX.items()]
    sp = [dict(species=s, phase=_D[s][0], formula=_D[s][1], dHf=_D[s][2], S298=_D[s][3], A=_D[s][4], B=_D[s][5], C=_D[s][6], extra=_D[s][7]) for s in SPECIES]
    return dict(T=T.tolist(), baur=bg, dG=dg, Ts=Ts.tolist(), dG_smelt=sm, Tk=Tk.tolist(), log10k=kin, slag=dict(SM=SM.tolist(), FeO=FE.tolist(), liquidus=liq, viscosity_1580=vis, Tv=Tv.tolist(), viscosity_T=vt, domain=P.SLAG_DOMAIN, uncertainty=P.LIQ_UNC), Tr=Tr.tolist(), refractory_k=ref, reactions=rx, species=sp,
                status="Thermochemical values: rounded compilation values, unverified. Slag conductivity and viscosity: published correlation for ferronickel slags. Kinetics and liquidus: provisional, fitted to published targets.")


def kn(n):
    return "gasif" if n == "boudouard" else n


def eq(s):
    f = lambda k: k.replace("_l", "(l)").replace("_m", "[m]").replace("VM", "C5H8O2(VM)").replace("SERP", "Mg3Si2O5(OH)4")
    side = lambda sg: " + ".join((str(abs(v)) + " " if abs(v) != 1 else "") + f(k) for k, v in s.items() if v * sg > 0)
    return side(-1) + " = " + side(1)
