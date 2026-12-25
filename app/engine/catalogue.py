"""Ready-made scenarios and fault cases (Section 19). Each is a list of versioned events on top of any preset."""
E = lambda t, kind, target="", value=None, dur=0, note="": dict(t_min=t, kind=kind, target=target, value=value, duration_min=dur, note=note)
SCENARIOS = {
    "base": ("Base case", "No disturbance", []),
    "wet_ramp": ("Wet-season moisture ramp", "Ore moisture 32 to 40 % in 2 h", [E(60, "ore", "moisture", 40, 120)]),
    "low_ni_high_fe": ("Low Ni with high Fe", "Ni 1.8 to 1.5 %, Fe 17 to 21 %", [E(60, "ore", "Ni", 1.5, 60), E(60, "ore", "Fe", 21, 60), E(60, "ore", "SiO2", 34, 60)]),
    "host_change": ("Mineral host change, same assay", "Ni moves into silicate (garnierite-rich)", [E(60, "host", "", "garnierite_rich")]),
    "coarse": ("Coarser feed", "+25 mm fraction 25 to 60 %", [E(60, "ore", "coarse", 0.6, 30)]),
    "low_fc": ("Lower fixed carbon, same coal rate", "Reductant fixed carbon 62 to 52 %", [E(60, "ore", "reductant_fc", 52, 30), E(60, "set", "carbon_tph", 2.18)]),
    "calcine_delay": ("Cold calcine delay", "Transfer delay 20 to 75 min", [E(60, "delay", "", 75)]),
    "power_cut": ("Power curtailment", "22 MW cap for 4 h", [E(120, "power_cap", "", 22, 240)]),
    "shell_loss": ("Higher shell loss", "Kiln shell loss x2.2", [E(60, "shell_loss", "", 2.2)]),
    "ring": ("Accretion ring", "0.35 m ring near the hot zone", [E(60, "ring", "", 0.35)]),
    "dust_stop": ("Dust return stops", "Agglomerator down: dust accumulates", [E(60, "dust_return", "", 0.05)]),
    "bin_full": ("Surge bin fills", "Feed 118 t/h with power held at 28 MW", [E(30, "set", "wet_tph", 118), E(30, "set", "ef_mw", 28)]),
    "late_tap": ("Late metal tap", "Metal tap held for 5 h", [E(10, "tap_delay", "metal", 300)]),
    "tc_missing": ("Calcine thermocouple missing", "Critical input lost from 2 h to 4 h", [E(120, "sensor", "calcine_T", "missing"), E(240, "sensor", "calcine_T", "ok")]),
    "co_drift": ("CO analyser drift", "Secondary signal drifts 0.4 %/h", [E(60, "sensor", "og_CO", "drift:0.4")]),
    "scale_fail": ("Failed bin weigher", "Critical input lost from 2 h", [E(120, "sensor", "bin_t", "failed")]),
    "stale": ("Stale messages", "Burner meter frozen from 2 h to 3 h", [E(120, "sensor", "burner_mw", "stale"), E(180, "sensor", "burner_mw", "ok")]),
    "infeasible": ("Thermal runaway request", "Fuel driven to 57 MW against the ceiling", [E(30, "ramp", "kiln_mw", 57, 30)]),
    "timeout": ("Solver timeout", "Solver misses its deadline for 60 min", [E(120, "solver_timeout", "", 1, 60)]),
    "false_air": ("Worn seals", "False air x3", [E(60, "leak", "", 3.0)]),
}


def listing():
    return [dict(id=k, name=v[0], note=v[1], events=v[2]) for k, v in SCENARIOS.items()]
