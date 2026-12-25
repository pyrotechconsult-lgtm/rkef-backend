"""Fit slag nickel loss to ten published smelters: 1/P = FeO/(K Fe) + e, where P = %Ni alloy / %Ni slag.
K is the exchange constant and e the mass of metal carried per mass of slag. Plants are anonymised as letters.
Values were read through an automated extract of the open survey table: check the originals before quoting."""
import json, os
import numpy as np
from scipy.optimize import lsq_linear
D = os.path.join(os.path.dirname(__file__), "..", "data", "literature")
#        P    slag Fe %  alloy Ni %  C+Si+other % (assumed where not printed)
PLANTS = {"A": (257, 13.9, 38.9, .1), "B": (175, 14.7, 35, .1), "C": (205, 11.8, 22.5, .2), "D": (215, 14.9, 30, .1), "E": (264, 5, 20, 4), "F": (185, 5.7, 25, 3),
          "G": (213, 4.6, 19.15, 4), "H": (170, 35, 17, .3), "I": (100, 32.7, 15, .3), "J": (210, 8.5, 20, 3)}
if __name__ == "__main__":
    p, fe, ni, oth = np.array(list(PLANTS.values()), float).T; feo = fe * 71.844 / 55.845; Fe = 99.5 - ni - oth; X = np.c_[feo / Fe, np.ones(len(p))]
    def fit(i):
        r = lsq_linear(X[i] * p[i][:, None], np.ones(len(i)), bounds=(1e-9, np.inf)); return 1 / r.x[0], 100 * r.x[1]
    K, e = fit(np.arange(len(p))); rng = np.random.default_rng(1); B = np.array([fit(rng.integers(0, len(p), len(p))) for _ in range(4000)]); mol = 55.845 / 71.844
    out = dict(method=__doc__.split("\n")[0], K_wt=round(K, 0), K_mole=round(K * mol, 0), K_mole_p5=round(float(np.percentile(B[:, 0], 5) * mol), 0), K_mole_p50=round(float(np.median(B[:, 0]) * mol), 0), entrained_pct=round(e, 2),
               entrained_p5=round(float(np.percentile(B[:, 1], 5)), 2), entrained_p95=round(float(np.percentile(B[:, 1], 95)), 2), upper_note="The data do not bound K from above: resampling allows very large values, that is, losses that are almost all entrained metal.",
               plants=[dict(plant=k, partition=a, slag_FeO=round(f, 1), alloy_Ni=n, K_apparent_wt=round(a * f / F, 1), partition_fit=round(1 / (f / F / K + e / 100), 0)) for k, a, f, n, F in zip(PLANTS, p, feo, ni, Fe)])
    os.makedirs(D, exist_ok=True); json.dump(out, open(os.path.join(D, "partition_fit.json"), "w"), indent=1); print(json.dumps({k: v for k, v in out.items() if k != "plants"}, indent=1)); [print(q) for q in out["plants"]]
