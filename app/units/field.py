"""2-D axisymmetric steady conduction in the furnace vessel around the current bath state (finite volumes, sparse solve) and a kiln section."""
from __future__ import annotations
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
from ..domain.properties import REFRACTORY
from ..config import Furnace


def furnace_field(c: Furnace, f: dict, Tamb=30.0, nr=64, nz=56) -> dict:
    Ri = c.hearth_d_m / 2; tw = c.wall_m; tb = c.hearth_m + c.hearth_backup_m; Rout = Ri + tw; H = c.height_m
    re = np.r_[np.linspace(0, Ri, nr - 17), Ri + tw * np.linspace(0, 1, 19)[1:]]; ze = np.r_[-tb + tb * np.linspace(0, 1, 19)[:-1], np.linspace(0, H, nz - 17)]
    r = (re[1:] + re[:-1]) / 2; z = (ze[1:] + ze[:-1]) / 2; NR, NZ = len(r), len(z)
    zm, zs, zb = f["z"]; reg = np.zeros((NZ, NR), int); K = np.zeros((NZ, NR)); fix = np.full((NZ, NR), np.nan)
    kk = lambda n, T: max(REFRACTORY[n]["a"] + REFRACTORY[n]["b"] * T / 1000, 0.05)
    for j, zz in enumerate(z):
        for i, rr in enumerate(r):
            if zz < 0:
                back = zz < -c.hearth_m; reg[j, i] = 6 if back else 5; K[j, i] = kk(c.hearth_backup, 500) if back else kk(c.hearth, 1100)
            elif rr > Ri:
                reg[j, i] = 7; K[j, i] = kk(c.wall, 800) * (3.5 if c.cooling == "copper_cooler" and zm < zz < zm + zs and rr > Ri + 0.3 * tw else 1)
            elif zz < zm:
                reg[j, i] = 1; fix[j, i] = f["Tm"]
            elif zz < zm + zs:
                reg[j, i] = 2; fix[j, i] = f["Ts"] if rr < Ri - f["freeze"] else (f["Tliq"] + 700) / 2 + 200
                if rr >= Ri - max(f["freeze"], 0): reg[j, i] = 8
            elif zz < zm + zs + zb:
                q = (zz - zm - zs) / max(zb, 1e-6); reg[j, i] = 3; fix[j, i] = f["Tliq"] * (1 - q) ** 1.5 + (1 - (1 - q) ** 1.5) * min(f["Tb"] - 150, 950)
            else:
                reg[j, i] = 4; fix[j, i] = f["Tg"]
    hs = {"copper_cooler": 1200.0, "water_spray": 350.0, "air": 20.0}[c.cooling]
    N = NR * NZ; I, J, V = [], [], []; b = np.zeros(N); dr = np.diff(re); dz = np.diff(ze); ix = lambda j, i: j * NR + i
    for j in range(NZ):
        for i in range(NR):
            p = ix(j, i)
            if not np.isnan(fix[j, i]):
                I.append(p); J.append(p); V.append(1.0); b[p] = fix[j, i]; continue
            d = 0.0
            for dj, di in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                a, e = j + dj, i + di
                if di:
                    rf = re[i + 1] if di > 0 else re[i]; A = 2 * np.pi * rf * dz[j]
                    if e < 0: continue
                    if e >= NR:
                        G = A / (dr[i] / 2 / K[j, i] + 1 / hs); d += G; b[p] += G * (Tamb + 5); continue
                    k2 = K[a, e] if K[a, e] > 0 else 60.0; G = A / (dr[i] / 2 / K[j, i] + dr[e] / 2 / k2)
                else:
                    A = np.pi * (re[i + 1] ** 2 - re[i] ** 2)
                    if a < 0:
                        G = A / (dz[j] / 2 / K[j, i] + 1 / 18.0); d += G; b[p] += G * Tamb; continue
                    if a >= NZ: continue
                    k2 = K[a, e] if K[a, e] > 0 else 60.0; G = A / (dz[j] / 2 / K[j, i] + dz[a] / 2 / k2)
                d += G; I.append(p); J.append(ix(a, e)); V.append(-G)
            I.append(p); J.append(p); V.append(d)
    T = spsolve(coo_matrix((V, (I, J)), shape=(N, N)).tocsr(), b).reshape(NZ, NR)
    lin = np.isnan(fix); hot = T[np.argmax(z > zm + zs / 2)]
    return dict(r=np.round(r, 3).tolist(), z=np.round(z, 3).tolist(), re=np.round(re, 3).tolist(), ze=np.round(ze, 3).tolist(), T=np.round(T, 0).tolist(), region=reg.tolist(), regions={1: "Metal", 2: "Slag", 3: "Calcine bank", 4: "Freeboard", 5: "Hearth brick", 6: "Backup brick", 7: "Sidewall", 8: "Freeze lining"},
                max_lining_T=float(T[lin].max()), shell_side_max=float(T[:, -1].max()), hearth_bottom_max=float(T[0].max()), note="Bath zones are imposed from the dynamic model; only the vessel is solved. Steady state, single-material zones.")


def kiln_section(cfg, snap: dict, cell: int) -> dict:
    k = snap["kiln"]; w = [k["wall"][j][cell] for j in range(5)]; Di = k["Di"][cell]
    fr = [0.2, 0.3, 0.5]; t = [q * cfg.brick_m for q in fr] + [cfg.insul_m, cfg.shell_m]
    return dict(x=k["x"][cell], Di=Di, fill=k["fill"][cell], T_bed=k["Tb"][cell], T_gas=k["Tg"][cell], layers=[dict(name=n, t=a, T=b) for n, a, b in zip(("Brick hot face", "Brick middle", "Brick cold face", "Insulation", "Steel shell"), t, w)])
