"""Capacity and product presets. Dimensions are generic, drawn from the span of published plants; none is a real site."""
import copy
import json
import os

_f = lambda **k: k
RAW = {
    "feni_42": _f(name="FeNi, 1 kiln, 42 MVA", note="Reference case: 100 wet t/h, one 5.2 x 110 m kiln, 15.5 m furnace", scenario={"name": "FeNi 42 MVA"}),
    "npi_42": _f(name="NPI, 1 kiln, 42 MVA", note="Higher carbon for a 10-13% Ni alloy", scenario={"name": "NPI 42 MVA", "plant": {"furnace": {"v_secondary": 1050}}, "operation": {"product": "NPI", "carbon_tph": 3.65, "kiln_mw": 47.8, "ef_mw": 35}}),
    "feni_33": _f(name="FeNi, 1 kiln, 33 MVA", note="Compact line", scenario={"name": "FeNi 33 MVA", "plant": {"dryer": {"length_m": 34, "diameter_m": 4.4, "hgg_max_mw": 13, "ua_kw_k": 58}, "kiln": {"length_m": 100, "shell_d_m": 4.7, "leak_hood_kg_s": 1.7, "leak_feed_kg_s": 3.9},
                  "transfer": {"bin_cap_t": 140, "bin_init_t": 55}, "furnace": {"hearth_d_m": 13.5, "trafo_mva": 33, "v_secondary": 800, "electrode_d_m": 1.25, "bank_t": 115, "leak_air_kg_s": 2.3, "slag_tap_t_h": 120, "metal_tap_t_h": 60}},
                  "operation": {"wet_tph": 77, "carbon_tph": 2.0, "flux_tph": 1.5, "kiln_mw": 37.7, "ef_mw": 24.5}}),
    "feni_75_2k": _f(name="FeNi, 2 kilns, 80 MVA", note="Two 5.2 x 110 m kilns feeding one 21.5 m furnace", scenario={"name": "FeNi 80 MVA, two kilns", "plant": {"n_kilns": 2, "transfer": {"bin_cap_t": 360, "bin_init_t": 140}, "furnace": {"hearth_d_m": 21.5, "height_m": 6.6, "trafo_mva": 80, "v_secondary": 1250, "reactance_mohm": 3.0, "electrode_d_m": 1.7, "bank_t": 300, "leak_air_kg_s": 5.5, "slag_tap_t_h": 260, "metal_tap_t_h": 140}},
                  "operation": {"wet_tph": 100, "kiln_mw": 49, "ef_mw": 63}}),
    "npi_rect_2f": _f(name="NPI, 1 kiln, 2 parallel furnaces", note="One 5.2 x 110 m kiln split 50/50 between two 24 MVA furnaces", scenario={"name": "NPI two furnaces", "plant": {"n_furnaces": 2, "allocation": [[0.5, 0.5]], "transfer": {"bin_cap_t": 95, "bin_init_t": 38}, "furnace": {"hearth_d_m": 11.6, "trafo_mva": 24, "v_secondary": 900, "electrode_d_m": 1.0, "bank_t": 80, "leak_air_kg_s": 1.6, "slag_tap_t_h": 90, "metal_tap_t_h": 50}},
                  "operation": {"product": "NPI", "carbon_tph": 3.65, "kiln_mw": 47.8, "ef_mw": 18.5}}),
}


def presets():
    d = copy.deepcopy(RAW); p = os.path.join(os.path.dirname(__file__), "..", "config", "preset_tuning.json")
    if os.path.exists(p):
        with open(p) as f:
            t = json.load(f)
        for k, v in t.items():
            if k in d:
                d[k]["scenario"].setdefault("operation", {}).update(v)
    d["feni_42"]["scenario"].setdefault("operation", {}).update({"kiln_mw": 49, "ef_mw": 32})     # fixed by the API reference case
    return d
