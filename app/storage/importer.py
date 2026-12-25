"""CSV templates and row-level validation. Rejected rows are returned separately with field, reason and correction; nothing is normalised."""
from __future__ import annotations
import csv
import datetime as dt
import io
from zoneinfo import available_timezones

STATUS = {"measured", "estimated", "literature", "assumed", "unavailable"}
_c = ["source", "owner", "version", "status"]
TEMPLATES = {
    "materials": (["lot_id", "stockpile", "wet_t", "moisture_pct_wet", "Ni_pct_dry", "Fe_pct_dry", "Co_pct_dry", "SiO2_pct_dry", "MgO_pct_dry", "Al2O3_pct_dry", "CaO_pct_dry", "Cr2O3_pct_dry", "MnO_pct_dry", "P_pct_dry", "S_pct_dry", "LOI_pct_dry"] + _c, ["LOT-001", "SP-A", 8000, 32, 1.8, 17, 0.05, 38, 22, 2.2, 0.4, 1.0, 0.3, 0.005, 0.03, 9.0, "synthetic", "met", 1, "assumed"]),
    "stream_graph": (["stream_id", "from_unit", "to_unit", "medium", "delay_min", "capacity_tph"] + _c, ["S10", "KILN1", "BIN1", "calcine", 20, 90, "synthetic", "process", 1, "assumed"]),
    "geometry": (["equipment_id", "parameter", "value", "unit", "uncertainty"] + _c, ["KILN1", "length_m", 110, "m", 0.1, "synthetic", "mechanical", 1, "assumed"]),
    "tags": (["tag_id", "description", "unit", "cadence_s", "stale_limit_s", "valid_low", "valid_high", "timezone"] + _c, ["TI-CALC-01", "Calcine temperature", "degC", 60, 300, 300, 1200, "Asia/Makassar", "synthetic", "controls", 1, "assumed"]),
    "time_series": (["tag_id", "event_time", "receipt_time", "value", "unit", "quality"], ["TI-CALC-01", "2026-12-01T00:00:00Z", "2026-12-01T00:00:05Z", 884.2, "degC", "good"]),
    "lab_results": (["sample_id", "location", "interval_start", "interval_end", "sampled_at", "released_at", "analyte", "value", "unit", "basis", "version", "uncertainty"], ["L-1", "SLAG-TAP", "2026-12-01T07:00:00Z", "2026-12-01T08:00:00Z", "2026-12-01T08:00:00Z", "2026-12-01T10:00:00Z", "Ni", 0.15, "pct", "dry", 1, 0.01]),
    "events": (["event_id", "event_time", "event_type", "phase", "weight_t", "temperature_C", "ladle_id"], ["S0001", "2026-12-01T08:00:00Z", "tap", "slag", 140, 1565, "L7"]),
    "limits": (["parameter", "low", "high", "max_move", "move_interval_min", "unit", "approved_by", "valid_from", "valid_to"], ["kiln_mw", 38, 58, 1.0, 10, "MW", "", "2026-12-01", "2027-06-01"]),
    "calibration": (["instrument_id", "calibrated_at", "bias", "sd", "unit", "certificate"], ["WI-01", "2026-11-01", 0.0, 0.5, "t/h", ""]),
    "tariff": (["item", "price", "currency", "per_unit", "valid_from", "valid_to", "exchange_rate_to_usd"], ["electricity", "", "IDR", "kWh", "2026-12-01", "", ""]),
    "emissions": (["source_item", "factor", "unit", "gwp_edition", "boundary", "valid_from", "approved_by"], ["purchased electricity", "", "tCO2e/MWh", "", "location-based", "2026-12-01", ""]),
}
POS = {"wet_t", "capacity_tph", "delay_min", "cadence_s", "stale_limit_s", "weight_t", "sd", "uncertainty", "max_move", "move_interval_min"}
KEY = {"materials": ("lot_id",), "stream_graph": ("stream_id",), "tags": ("tag_id",), "time_series": ("tag_id", "event_time"), "lab_results": ("sample_id", "analyte", "version"), "events": ("event_id",), "geometry": ("equipment_id", "parameter")}
UNITS = {"degC", "K", "t/h", "t", "MW", "MWh", "m", "mm", "pct", "%", "kPa", "Pa", "rpm", "kA", "V", "kV", "Nm3/h", "kg/h", "min", "s", "ppm", "g/t", "-", "tCO2e/MWh", "tCO2e/t", "tCO2e/GJ"}


def template(name):
    h, r = TEMPLATES[name]; f = io.StringIO(); w = csv.writer(f, lineterminator="\n"); w.writerow(h); w.writerow(r); return f.getvalue()


def _time(v):
    t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("no time zone")
    return t


def validate(name, text, known_ids=None, max_rows=20000):
    head, _ = TEMPLATES[name]; rd = csv.DictReader(io.StringIO(text.lstrip("\ufeff"))); miss = [h for h in head if h not in (rd.fieldnames or [])]; extra = [h for h in (rd.fieldnames or []) if h not in head]
    if miss or extra:
        return dict(accepted=[], rejected=[], accepted_count=0, rejected_count=0, header_error=dict(missing=miss, unknown=extra), ok=False)
    ok, bad, seen = [], [], set()
    for i, r in enumerate(rd, start=2):
        if i > max_rows + 1:
            bad.append(dict(row=i, field="", reason=f"file longer than {max_rows} rows", suggestion="Split the file.")); break
        e = []; q = lambda f, why, fix: e.append(dict(row=i, field=f, value=r.get(f), reason=why, suggestion=fix)); d = dict(r); num = {}
        if None in r:
            q("", "more cells than headers", "Check for decimal commas: use a point, or quote the cell.")
        for f, v in r.items():
            if f is None:
                continue
            v = (v or "").strip()
            isnum = f.endswith(("_pct_dry", "_pct_wet", "_t", "_tph", "_min", "_s", "_C")) or f in ("value", "uncertainty", "low", "high", "max_move", "bias", "sd", "price", "factor", "valid_low", "valid_high", "exchange_rate_to_usd")
            if isnum and v:
                try:
                    x = float(v); assert x == x and abs(x) != float("inf"); num[f] = x; d[f] = x
                except (ValueError, AssertionError):
                    q(f, "not a finite number", "Use a decimal point and no thousands separator, for example 1234.5"); continue
                if f.endswith(("_pct_dry", "_pct_wet")) and not 0 <= x <= 100: q(f, "percentage outside 0-100", "Enter wt% on the stated basis, not a fraction or ppm.")
                if f in POS and x < 0: q(f, "negative quantity", "Quantities must be zero or positive.")
            if f in ("event_time", "receipt_time", "interval_start", "interval_end", "sampled_at", "released_at"):
                try:
                    num[f] = _time(v)
                except ValueError:
                    q(f, "missing or ambiguous time zone", "Use ISO 8601 with offset, for example 2026-12-01T08:00:00+08:00")
            if f == "timezone" and v not in available_timezones(): q(f, "unknown IANA zone", "For example Asia/Makassar or Asia/Jayapura.")
            if f == "status" and v not in STATUS: q(f, "unknown status", "Use one of: " + ", ".join(sorted(STATUS)))
            if f == "unit" and v not in UNITS: q(f, "unit not in registry", "Registered: " + ", ".join(sorted(UNITS)))
            if f in ("lot_id", "tag_id", "event_id", "stream_id", "sample_id", "equipment_id") and not v: q(f, "identifier is empty", "Give every record an identifier.")
        k = tuple(r.get(a) for a in KEY.get(name, ()))
        if k and k in seen: q(KEY[name][0], "duplicate key", "Same key already in this file: remove it, or raise the version.")
        seen.add(k)
        if known_ids is not None and name in ("time_series",) and r.get("tag_id") not in known_ids: q("tag_id", "tag not in tag list", "Add it to tags.csv first.")
        for a, b, m in (("interval_start", "interval_end", "interval ends before it starts"), ("sampled_at", "released_at", "released before it was sampled"), ("event_time", "receipt_time", "received before the event")):
            if a in num and b in num and num[b] < num[a]: q(b, m, "Check clocks and time zones.")
        for a, b in (("valid_low", "valid_high"), ("low", "high")):
            if a in num and b in num and num[b] <= num[a]: q(b, "upper value is not above lower value", "Swap or correct the limits.")
        if name == "materials":
            s = sum(num.get(f"{x}_pct_dry", 0) * f for x, f in (("Ni", 1.273), ("Fe", 1.43), ("SiO2", 1), ("MgO", 1), ("Al2O3", 1), ("CaO", 1), ("Cr2O3", 1), ("MnO", 1), ("LOI", 1)))
            if s > 102: q("SiO2_pct_dry", f"oxides + LOI total {s:.1f}%", "Check whether some analytes are on an ignited or wet basis.")
        (bad.extend(e) if e else ok.append(d))
    rej = len({b["row"] for b in bad})
    return dict(ok=not bad, accepted_count=len(ok), rejected_count=rej, accepted=[{k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in o.items()} for o in ok[:200]], rejected=bad[:500], header_error=None)
