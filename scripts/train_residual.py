"""Reproducible training: simulate campaigns with a hidden heat shortfall, meter it with noise, fit persistence / ridge / boosted trees on ordered campaigns.
Usage: python scripts/train_residual.py [--fast]. Needs requirements-train.txt."""
import json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import CODE_REVISION, Scenario
from app.engine.run import run
from app.ml.features import FEATURES, row
from app.ml.generator import weather_with_truth
from app.ml.model import PATH, ResidualModel, digest

HOURS = 40; H = [1, 2, 3, 4, 6]; SEED = 20261
CAMP = 26; NTR, NCAL = 15, 5          # ordered: 15 train, 5 calibration, 6 untouched test campaigns


def campaign(c):
    rng = np.random.default_rng(SEED + c); season = 0.25 + 0.6 * (c / CAMP); day0 = 10 + 9.5 * c
    w, f, r = weather_with_truth(SEED + 31 * c, HOURS + 8, season, day0)
    sc = Scenario(); sc.sim.hours = HOURS; sc.sim.dt_s = 60; sc.sim.out_min = 30; sc.sim.seed = c
    sc.operation.kiln_mw = 49.0
    s = run(sc, weather=f)["series"]
    t = np.arange(len(s["burner_mw"])) * 0.5
    # metered heat balance: every stream carries its own error, so the label error is built from stream duties
    cal = np.array(s["calcine_tph"]) / 3.6 * 1.05 * (np.array(s["calcine_T"]) - 25) / 1000; og = 24 * 1.08 * (np.array(s["offgas_T"]) - 25) / 1000
    bias = 0.10 * rng.standard_normal()
    y = np.array([r(q) for q in t]) + bias + cal * 0.008 * rng.standard_normal(len(t)) + og * 0.03 * rng.standard_normal(len(t)) + np.array(s["shell_mw"]) * 0.03 * rng.standard_normal(len(t))
    bm = np.array(s["burner_mw"]) + 0.2 * rng.standard_normal(len(t)); mo = 32 + 0.5 * rng.standard_normal(len(t))
    rows = []
    for o in range(6, len(t), 2):                                    # hourly origins; last residual known is one hour old (release delay)
        for h in H:
            k = o + 2 * h
            if k < len(t):
                rows.append((c, t[o], h, *row(w, t[o], h, day0 + t[o] / 24, y[o - 2], bm[o], mo[o]), y[k], r(t[k])))
    return rows


if __name__ == "__main__":
    t0 = time.time(); fast = "--fast" in sys.argv
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.linear_model import RidgeCV
    with ProcessPoolExecutor(2) as ex:
        D = np.array([q for c in ex.map(campaign, range(CAMP)) for q in c])
    np.savetxt(os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "residual_training.csv"), D[::3], delimiter=",", fmt="%.5g",
               header="campaign,origin_h,horizon_h," + ",".join(FEATURES) + ",label_metered_mw,truth_mw", comments="")
    X, y, C, hz = D[:, 3:-2], D[:, -2], D[:, 0], D[:, 2]
    tr, ca, te = C < NTR, (C >= NTR) & (C < NTR + NCAL), C >= NTR + NCAL
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9; Z = (X - mu) / sd
    # model = ridge trend + boosted trees on the ridge residual; depth and size by blocked CV on ordered campaigns
    GB = lambda n, d: GradientBoostingRegressor(n_estimators=n, max_depth=d, learning_rate=0.06, subsample=0.7, min_samples_leaf=40, random_state=1)
    def fit(mask, n, d):
        r_ = RidgeCV(alphas=np.logspace(-2, 3, 12)).fit(Z[mask], y[mask]); return r_, GB(n, d).fit(X[mask], y[mask] - r_.predict(Z[mask]))
    best = None
    for depth in (1, 2, 3):
        for nt in (40, 80, 160):
            e = []
            for a, b in ((6, 9), (9, 12), (12, 15)):
                r_, g_ = fit(C < a, nt, depth); q = (C >= a) & (C < b); e.append(np.abs(r_.predict(Z[q]) + g_.predict(X[q]) - y[q]).mean())
            if best is None or np.mean(e) < best[0]:
                best = (float(np.mean(e)), depth, nt)
    rg, g = fit(tr, best[2], best[1]); tree_only = GB(80, 3).fit(X[tr], y[tr])
    trees = [dict(f=t[0].tree_.feature.tolist(), t=np.round(t[0].tree_.threshold, 6).tolist(), l=t[0].tree_.children_left.tolist(), r=t[0].tree_.children_right.tolist(), v=np.round(t[0].tree_.value[:, 0, 0], 6).tolist()) for t in g.estimators_]
    pr = dict(physics=np.zeros(len(y)), persistence=X[:, FEATURES.index("resid_last_known")], ridge=rg.predict(Z), trees_only=tree_only.predict(X), hybrid=rg.predict(Z) + g.predict(X))
    q90 = {f"{h:g}": float(np.quantile(np.abs(y - pr["hybrid"])[ca & (hz == h)], 0.9)) for h in H}
    hw = np.array([q90[f"{h:g}"] for h in hz])
    def met(m, s):
        e = pr[m][s] - y[s]; return dict(mae=float(np.abs(e).mean()), rmse=float(np.sqrt((e**2).mean())), bias=float(e.mean()), n=int(s.sum()))
    M = {m: {"all": met(m, te), **{f"h{h}": met(m, te & (hz == h)) for h in H}, "wet": met(m, te & (X[:, 0] > 5)), "dry": met(m, te & (X[:, 0] <= 5)), **{f"campaign_{int(c)}": met(m, te & (C == c)) for c in np.unique(C[te])}} for m in pr}
    cov = {f"h{h}": dict(coverage=float((np.abs(y - pr["hybrid"])[te & (hz == h)] <= hw[te & (hz == h)]).mean()), half_width=q90[f"{h:g}"]) for h in H}
    P = np.linalg.inv(np.cov(Z[tr].T) + 0.05 * np.eye(Z.shape[1])); d2 = np.einsum("ij,jk,ik->i", Z, P, Z)
    imp = dict(zip(FEATURES, np.round(g.feature_importances_, 4).tolist()))
    # ablation: refit without each feature group
    abl = {}
    for nm, drop in (("no weather", [0, 1, 2, 3, 6]), ("no last residual", [5]), ("no campaign age", [4])):
        kp = [i for i in range(X.shape[1]) if i not in drop]; r_ = RidgeCV(alphas=np.logspace(-2, 3, 12)).fit(Z[tr][:, kp], y[tr]); q = GB(best[2], best[1]).fit(X[tr][:, kp], y[tr] - r_.predict(Z[tr][:, kp])); abl[nm] = float(np.abs(r_.predict(Z[te][:, kp]) + q.predict(X[te][:, kp]) - y[te]).mean())
    keep = te & (hz == 3); o = np.argsort(C[keep] * 1000 + D[keep, 1])[:140]
    d = dict(schema="rkef-residual-1", id="residual-heat-v1", features=FEATURES, init=float(g.init_.constant_[0][0]), lr=0.06, trees=trees, ridge=dict(mean=mu.tolist(), sd=sd.tolist(), w=rg.coef_.tolist(), b=float(rg.intercept_)),
             support=dict(precision=P.tolist(), d2_limit=float(np.quantile(d2[tr], 0.998) * 1.6), lo=(X[tr].min(0) - 0.15 * np.ptp(X[tr], 0)).tolist(), hi=(X[tr].max(0) + 0.15 * np.ptp(X[tr], 0) + [0, 0, 0, 0, 160, 0, 0, 0, 0, 0]).tolist()),
             conformal=dict(q90=q90, method="split conformal on 5 calibration campaigns between training and test"),
             card=dict(target="Kiln heat fired but not delivered, MW per kiln (positive = shortfall)", application="Forecast change of shortfall is subtracted once from burner heat in the predictor; conserved quantities are never overridden", label="Metered heat balance with stream-wise noise; release delay 60 min",
                       training="synthetic, 15 ordered campaigns of 40 h", calibration="5 campaigns", test="6 untouched later campaigns (older seals, wetter season)", seed=SEED, code_revision=CODE_REVISION, cv=dict(mae=best[0], depth=best[1], trees=best[2]), metrics=M, coverage=cov, importance=imp, ablation_mae=abl,
                       approval="synthetic demonstration only: not approved for a plant", negative_result="Trees without the linear trend are worse than ridge on later campaigns because they cannot extrapolate campaign age; that model was rejected", limits="Test campaigns drift away from calibration, so interval coverage falls below the nominal 90%; re-calibrate online; gates switch the correction off outside support or on drift", test_trace=dict(actual=np.round(y[keep][o], 3).tolist(), hybrid=np.round(pr["hybrid"][keep][o], 3).tolist(), ridge=np.round(pr["ridge"][keep][o], 3).tolist(), persistence=np.round(pr["persistence"][keep][o], 3).tolist(), half_width=q90["3"]), rows=int(len(y))))
    d["digest"] = digest(d); os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w") as f:
        json.dump(d, f)
    m = ResidualModel(d); assert np.allclose(m.predict(X[te][:50]), pr["hybrid"][te][:50], atol=1e-3)
    print("best", best, "s", round(time.time() - t0)); print({k: {a: round(b["mae"], 3) for a, b in v.items()} for k, v in M.items()}); print(cov); print(imp); print(abl, os.path.getsize(PATH))
