"""Section 18, A01-A12. Oracles are exact fractions worked by hand, not calls into the model."""
from fractions import Fraction as F
import pytest
from app.domain import accounting as ac
from app.domain.assay import blend, dry_rate, dryer_balance
TOL = 1e-8
near = lambda a, b: abs(a - float(b)) <= TOL


def test_A01_dry_feed():
    r = blend([dict(wet_tph=100, moisture_pct=32, assay=dict(Ni=1.8, Fe=17))])
    assert near(r["dry_tph"], 68) and near(r["water_tph"], 32) and near(r["contained_tph"]["Ni"], F(1224, 1000)) and near(r["contained_tph"]["Fe"], F(1156, 100))


def test_A02_dryer():
    r = dryer_balance(100, 0.32, 0.15)
    assert near(r["wet_discharge"], 80) and near(r["retained_water"], 12) and near(r["evaporated"], 20)
    with pytest.raises(ValueError): dryer_balance(100, 0.10, 0.15)


def test_A03_blend():
    r = blend([dict(wet_tph=60, moisture_pct=30, assay=dict(Ni=2.0)), dict(wet_tph=40, moisture_pct=40, assay=dict(Ni=1.5))])
    assert near(r["dry_tph"], 66) and near(r["contained_tph"]["Ni"], F(12, 10)) and near(r["assay"]["Ni"], F(120, 66))
    assert blend([dict(wet_tph=0, moisture_pct=30, assay=dict(Ni=2.0))])["reason"] == "ZERO_DRY_FEED"


def test_A04_A05_split_and_slag():
    r = ac.product_split(1.224, 0.92, 0.20)
    assert near(r["ni_product"], F(112608, 100000)) and near(r["alloy"], F(56304, 10000)) and near(r["ni_elsewhere"], F(9792, 100000))
    assert near(ac.slag_ni_pct(r["ni_elsewhere"], 50), F(19584, 100000))


def test_A06_energy():
    r = ac.energy_intensity(30, 2, 120, 2)
    assert near(r["mwh"], 60) and near(r["gj"], 216) and near(r["kwh_t_dry"], 500) and near(r["kwh_t_ni"], 30000)


def test_A07_stock_adjusted():
    r = ac.ni_period(10, 5, 4, 0.5, 10.5)
    assert near(r["residual"], 0) and near(r["fresh_pct"], 80) and near(r["adjusted_pct"], F(400) / F(45, 10))


def test_A08_nio_carbon():
    r = ac.carbon_limited_nio(1, 1)
    assert near(r["mass_in"], F(867034, 10000)) and near(r["mass_out"], r["mass_in"]) and r["extent"] == 1
    assert ac.carbon_limited_nio(1, 0.25)["extent"] == 0.25


def test_A09_grade_dilution():
    assert near(ac.alloy_grade(1, 4), 20) and near(ac.alloy_grade(1, 5), F(100, 6))


def test_A10_heat_loss():
    r = ac.temperature_change(1, 600, 0.15); assert near(r["heat_gj"], F(-6, 10)) and near(r["dT"], -4)


def test_A11_moisture():
    a, b = dry_rate(100, 0.32), dry_rate(100, 0.36); assert near(a - b, 4) and near((a - b) * 0.018, F(72, 1000))
    wet = a / (1 - 0.36); assert near(wet, F(68) / F(64, 100)) and near(dry_rate(wet, 0.36) * 0.018, F(1224, 1000))


def test_A12_tap():
    t = ac.TapLedger(50, 18); r = t.tap("M1", 20)
    assert near(r["ni_t"], F(36, 10)) and near(t.ni, F(54, 10)) and t.tap("M1", 20)["duplicate"] and near(t.t, 30)
    with pytest.raises(ValueError): t.tap("M2", 31)
