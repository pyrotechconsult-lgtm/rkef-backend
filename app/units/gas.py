"""Scalar gas utilities used in the quasi-steady gas marches. Gas vector order = species.GASK."""
from __future__ import annotations
from ..domain.species import GAS, GASK, HC, IX, MW

NG = len(GASK)
N2, O2, CO, CO2, H2, H2O, CH4, SO2 = range(NG)
GC = [tuple(float(x) for x in HC[i]) for i in GAS]
GMW = [float(MW[i]) for i in GAS]
CC = tuple(float(x) for x in HC[IX["C"]])


def collapse(g, char=0.0):
    a0 = char * CC[0]; a1 = char * CC[1]; a2 = char * CC[2]; a3 = char * CC[3]
    for x, c in zip(g, GC):
        if x:
            a0 += x * c[0]; a1 += x * c[1]; a2 += x * c[2]; a3 += x * c[3]
    return a0, a1, a2, a3


def Hgas(g, T, char=0.0):
    a0, a1, a2, a3 = collapse(g, char)
    return a0 + T * (a1 + T * a2) - a3 / T


def burn(g, char: float, mix: float = 0.985):
    """Mixed-is-burnt combustion of gas list g (kmol/s) plus suspended char, limited by O2.
    Composition only: total enthalpy is untouched. Returns remaining char."""
    o2 = g[O2] * mix
    if o2 <= 0:
        return char
    x = min(char, 2 * o2)                 # C + 1/2 O2 -> CO first
    char -= x; g[O2] -= x / 2; o2 -= x / 2; g[CO] += x
    need = 0.5 * g[H2] + 2 * g[CH4] + 0.5 * g[CO]
    if need > 0 and o2 > 0:
        f = min(1.0, o2 / need)
        a, b, c = f * g[H2], f * g[CH4], f * g[CO]
        g[H2] -= a; g[H2O] += a + 2 * b
        g[CH4] -= b; g[CO2] += b + c
        g[CO] -= c
        g[O2] -= 0.5 * a + 2 * b + 0.5 * c
    return char


def fractions(g, dry=True):
    t = sum(g) - (g[H2O] if dry else 0)
    if t <= 0:
        return {k: None for k in GASK}
    return {k: 100 * g[i] / t for i, k in enumerate(GASK) if not (dry and k == "H2O")}
