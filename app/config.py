"""Validated plant configuration. All defaults are SYNTHETIC (not plant data). SI-style names carry units."""
from __future__ import annotations
import os
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

CODE_REVISION = "1.1.0"
SCENARIO_VERSION = "2026-12"
Refr = Literal["high_alumina_70", "fireclay_42", "magnesia_chrome", "magnesia_97", "magnesia_carbon",
               "alumina_castable", "insulating_brick", "calcium_silicate"]


class M(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Assay(M):
    """Dry-basis wt%. Ni, Fe, Co, P, S elemental; the rest as oxides."""
    Ni: float = Field(1.8, ge=0.2, le=6)
    Fe: float = Field(17, ge=3, le=50)
    Co: float = Field(0.05, ge=0, le=1)
    SiO2: float = Field(38, ge=2, le=70)
    MgO: float = Field(22, ge=0.5, le=45)
    Al2O3: float = Field(2.2, ge=0, le=20)
    CaO: float = Field(0.4, ge=0, le=20)
    Cr2O3: float = Field(1.0, ge=0, le=5)
    MnO: float = Field(0.3, ge=0, le=3)
    TiO2: float = Field(0.05, ge=0, le=2)
    P: float = Field(0.005, ge=0, le=0.5)
    S: float = Field(0.03, ge=0, le=2)
    LOI: float = Field(9.0, ge=0, le=25)


class Coal(M):
    """As-received proximate analysis, wt%; sulphur is counted inside VM."""
    fc: float = Field(45, ge=0, le=100)
    vm: float = Field(38, ge=0, le=100)
    ash: float = Field(7, ge=0, le=60)
    moisture: float = Field(10, ge=0, le=60)
    s: float = Field(0.5, ge=0, le=10)

    @model_validator(mode="after")
    def _sum(self):
        if abs(self.fc + self.vm + self.ash + self.moisture - 100) > 0.5:
            raise ValueError("fc + vm + ash + moisture must equal 100 (as received)")
        return self


class Materials(M):
    ore: Assay = Assay()
    moisture_pct: float = Field(32, ge=0, lt=60)
    mineral_host: Literal["serpentine_goethite", "garnierite_rich", "goethite_rich", "olivine_bearing"] = "serpentine_goethite"
    coarse_fraction: float = Field(0.25, ge=0, le=0.9, description="+25 mm fraction, slows kinetics and entrainment")
    fuel_type: Literal["coal", "natural_gas", "hydrogen", "producer_gas"] = "coal"
    fuel: Coal = Coal()
    reductant: Coal = Coal(fc=62, vm=22, ash=9, moisture=7, s=0.5)
    flux_type: Literal["none", "burnt_lime", "limestone", "dolomite", "silica"] = "burnt_lime"


class Dryer(M):
    length_m: float = Field(40, ge=10, le=80)
    diameter_m: float = Field(5.0, ge=1.5, le=8)
    moisture_out_pct: float = Field(20, ge=5, le=35, description="set-point, wet basis")
    hgg_max_mw: float = Field(16, ge=0, le=80, description="hot-gas generator thermal limit, LHV")
    ua_kw_k: float = Field(75, ge=5, le=400)
    recycle_offgas: float = Field(0.30, ge=0, le=1, description="share of kiln off-gas sent to the dryer")


class Kiln(M):
    length_m: float = Field(110, ge=30, le=200)
    shell_d_m: float = Field(5.2, ge=2.5, le=7.5)
    slope_deg: float = Field(1.5, ge=0.5, le=4)
    rpm: float = Field(0.85, ge=0.1, le=2)
    repose_deg: float = Field(38, ge=25, le=50)
    brick: Refr = "high_alumina_70"
    brick_m: float = Field(0.20, ge=0.08, le=0.35)
    insul: Refr = "calcium_silicate"
    insul_m: float = Field(0.02, ge=0.0, le=0.12)
    shell_m: float = Field(0.032, ge=0.015, le=0.09)
    cells: int = Field(24, ge=8, le=48, description="axial cells; pre-reduction still rises on finer meshes, calcine temperature does not")
    peclet: float = Field(32, ge=4, le=200, description="axial Peclet number of the bed; take it from a tracer test. Keeps results independent of the cell count when cells >= peclet/2")
    flame_frac: float = Field(0.22, ge=0.08, le=0.5, description="flame length / kiln length")
    excess_air: float = Field(1.08, ge=0.8, le=2, description="burner air / stoichiometric for burner fuel")
    shell_air_share: float = Field(0.85, ge=0, le=1.5, description="shell-fan air / stoichiometric for bed volatiles")
    leak_hood_kg_s: float = Field(2.2, ge=0, le=20)
    leak_feed_kg_s: float = Field(5.0, ge=0, le=30)
    secondary_air_C: float = Field(60, ge=0, le=900)
    dust_pct: float = Field(18, ge=0, le=60, description="entrained % of dry feed at 5 m/s feed-end gas velocity; the reported dust rate follows from the actual velocity")
    conv_coef: float = Field(0.40, ge=0.05, le=2, description="coefficient a in gas-to-bed h = a G^0.62, W/m2K with G in kg/m2h. No laterite-specific validation found: calibrate")
    lifter_factor: float = Field(1.2, ge=1, le=4, description="heat-transfer multiplier in the drying zone")
    ring_x: float = Field(0.75, ge=0, le=1, description="axial position of an accretion ring, 0=feed end")
    ring_m: float = Field(0.0, ge=0, le=0.6, description="ring thickness")
    bed_density: float = Field(1150, ge=600, le=2000)
    carbon_reactivity: float = Field(1.0, ge=0.1, le=5)


class Transfer(M):
    delay_min: float = Field(20, ge=0, le=240)
    ua_kw_k: float = Field(1.6, ge=0, le=30)
    air_kg_s: float = Field(0.02, ge=0, le=2, description="air ingress to hot containers (reoxidation source)")
    bin_cap_t: float = Field(180, ge=10, le=2000)
    bin_init_t: float = Field(70, ge=0, le=2000)


class Furnace(M):
    hearth_d_m: float = Field(15.5, ge=6, le=30)
    shape: Literal["round_3", "rect_6"] = "round_3"
    rect_length_m: float = Field(24, ge=8, le=40)
    height_m: float = Field(5.6, ge=2.5, le=9)
    trafo_mva: float = Field(42, ge=3, le=200)
    v_secondary: float = Field(900, ge=100, le=2500, description="line-to-line, furnace side")
    reactance_mohm: float = Field(3.0, ge=0.2, le=10)
    electrode_d_m: float = Field(1.4, ge=0.3, le=2.2)
    loss_elec: float = Field(0.045, ge=0, le=0.2, description="busbar/transformer loss fraction downstream of meter")
    electrode_kg_t: float = Field(1.7, ge=0, le=10, description="kg electrode carbon per t calcine")
    k_ni_exchange: float = Field(190, ge=5, le=5000, description="(xNi xFeO)/(xFe xNiO) at 1600 degC, mole basis; fitted with entrainment to ten published smelters")
    exchange_min: float = Field(40, ge=2, le=600, description="slag-metal Ni exchange time at 0.30 Pa.s")
    settle_ref_min: float = Field(20, ge=1, le=240, description="metal droplet settling time at 0.30 Pa.s and 1.15 m slag; sets entrained metal")
    bath_contact: float = Field(0.47, ge=0.05, le=4, description="shape factor f in bath resistance 1/(kappa d f); take it from an electrode dip test")
    wall: Refr = "magnesia_97"
    wall_m: float = Field(0.60, ge=0.1, le=1.5)
    hearth: Refr = "magnesia_97"
    hearth_m: float = Field(0.90, ge=0.3, le=2.5)
    hearth_backup: Refr = "fireclay_42"
    hearth_backup_m: float = Field(0.45, ge=0.0, le=1.5)
    cooling: Literal["water_spray", "copper_cooler", "air"] = "copper_cooler"
    roof_h_kw_m2k: float = Field(0.0045, ge=0.001, le=0.1, description="roof overall loss coefficient")
    slag_depth_m: float = Field(1.15, ge=0.5, le=3)
    metal_depth_m: float = Field(0.32, ge=0.1, le=1.2)
    bank_t: float = Field(150, ge=20, le=1500)
    leak_air_kg_s: float = Field(3.0, ge=0, le=40)
    slag_tap_t_h: float = Field(150, ge=10, le=900)
    metal_tap_t_h: float = Field(80, ge=5, le=400)
    slag_tap_every_h: float = Field(3, ge=0.5, le=24)
    metal_tap_every_h: float = Field(6, ge=1, le=48)


class Operation(M):
    product: Literal["FeNi", "NPI"] = "FeNi"
    wet_tph: float = Field(100, gt=0, le=800, description="wet ore per kiln")
    carbon_tph: float = Field(2.6, ge=0, le=60, description="fixed carbon in reductant, per kiln")
    flux_tph: float = Field(2.0, ge=0, le=60, description="dry CaO equivalent (SiO2 for silica), per kiln")
    kiln_mw: float = Field(49, ge=0, le=300, description="burner fuel, LHV basis, per kiln")
    ef_mw: float = Field(32, ge=0, le=180, description="metered real power, per furnace")
    charge_tph: Optional[float] = Field(None, ge=0, le=900, description="furnace charge; null = local bank-level loop")
    ambient_C: float = Field(30, ge=-10, le=50)
    wind_m_s: float = Field(2.0, ge=0, le=25)
    rain_mm_h: float = Field(0.0, ge=0, le=100)


class Event(M):
    t_min: float = Field(ge=0)
    kind: Literal["set", "ramp", "ore", "power_cap", "tap_delay", "shell_loss", "sensor", "ring", "dust_return", "host",
                  "carbon_reactivity", "delay", "leak", "lab", "solver_timeout"]
    target: str = ""
    value: float | str | None = None
    duration_min: float = Field(0, ge=0)
    note: str = ""
    event_id: str = ""


class Plant(M):
    dryer: Dryer = Dryer()
    kiln: Kiln = Kiln()
    transfer: Transfer = Transfer()
    furnace: Furnace = Furnace()
    n_kilns: int = Field(1, ge=1, le=4)
    n_furnaces: int = Field(1, ge=1, le=3)
    allocation: Optional[list[list[float]]] = Field(None, description="kiln x furnace split; rows sum to 1")

    @model_validator(mode="after")
    def _alloc(self):
        if self.allocation is not None:
            if len(self.allocation) != self.n_kilns or any(len(r) != self.n_furnaces for r in self.allocation):
                raise ValueError("allocation must be n_kilns x n_furnaces")
            if any(min(r) < 0 or abs(sum(r) - 1) > 1e-6 for r in self.allocation):
                raise ValueError("each allocation row must be non-negative and sum to 1")
        if self.kiln.shell_d_m - 2 * (self.kiln.brick_m + self.kiln.insul_m + self.kiln.ring_m) < 1.2:
            raise ValueError("kiln inside diameter below 1.2 m: lining or ring too thick for this shell")
        return self

    def alloc(self):
        return self.allocation or [[1 / self.n_furnaces] * self.n_furnaces for _ in range(self.n_kilns)]


class SimSpec(M):
    hours: float = Field(8, gt=0, le=72)
    dt_s: float = Field(30, ge=5, le=120)
    out_min: float = Field(10, ge=1, le=60)
    seed: int = 7
    policy: Literal["fixed", "local_pid", "mpc_physics", "mpc_hybrid"] = "fixed"
    control_min: float = Field(10, ge=5, le=60)
    mpc_start_min: float = Field(30, ge=0)
    shadow: bool = Field(False, description="record counterfactual moves without applying them to the simulated plant")
    mvs: list[Literal["kiln_mw", "ef_mw", "carbon_tph", "wet_tph"]] = Field(default_factory=lambda: ["kiln_mw", "ef_mw"], min_length=1, max_length=4)
    weather: Literal["constant", "dry", "monsoon"] = "constant"
    campaign_day: float = Field(60, ge=0, le=900)
    hidden_mismatch: bool = Field(False, description="simulated plant loses heat the predictor does not know about")


class Scenario(M):
    name: str = Field("Base FeNi", max_length=120)
    plant: Plant = Plant()
    materials: Materials = Materials()
    operation: Operation = Operation()
    sim: SimSpec = SimSpec()
    events: list[Event] = Field(default_factory=list, max_length=100)
    targets: dict[str, list[float]] = Field(default_factory=dict, description="CV: [low, high] overrides")


def settings() -> dict:
    return {
        "mode": os.getenv("TWIN_MODE", "SIMULATION"),
        "origins": [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
        "db": os.getenv("DATABASE_URL", "sqlite:///./rkef_twin.db"),
        "workers": int(os.getenv("SIM_WORKERS", "1")),
        "queue": int(os.getenv("SIM_QUEUE_LIMIT", "12")),
        "api_keys": os.getenv("API_KEYS", ""),   # "viewer:key1,metallurgist:key2"; empty = open synthetic demo
        "rate": int(os.getenv("RATE_LIMIT_PER_MIN", "240")),
        "site_tz": os.getenv("SITE_TZ", "Asia/Makassar"),
        "site_label": os.getenv("SITE_LABEL", "Industry-X (synthetic)"),
    }
