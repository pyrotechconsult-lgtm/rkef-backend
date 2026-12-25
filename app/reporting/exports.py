from __future__ import annotations
import csv
import io
import json
from ..engine.meta import S as META


def to_csv(res, rid, scenario) -> str:
    f = io.StringIO(); w = csv.writer(f, lineterminator="\n"); p = res["provenance"]
    for k, v in (("run_id", rid), ("version", res.get("version")), ("mode", "SIMULATION (synthetic)"), ("scenario", scenario["name"]), ("scenario_hash", p["scenario_hash"]), ("code_revision", p["code_revision"]), ("parameters", p["parameters"])):
        w.writerow([f"# {k}", v])
    ks = [k for k in res["series"] if k in META]
    w.writerow(["time_min"] + ks); w.writerow(["min"] + [META[k][2] for k in ks])
    for i, t in enumerate(res["times"]):
        w.writerow([t] + [("" if res["series"][k][i] is None else f"{res['series'][k][i]:.6g}") for k in ks])
    w.writerow([]); w.writerow(["# taps"]); w.writerow(["event_id", "phase", "furnace", "start_min", "end_min", "tonnes", "T_C", "composition_wt_pct"])
    for t in res["taps"]:
        w.writerow([t["event_id"], t["phase"], t["furnace"], t["start_min"], t["end_min"], t["tonnes"], t["T_C"], json.dumps(t["comp"])])
    w.writerow([]); w.writerow(["# element ledger (t)"]); w.writerow(["element", "opening", "in", "out", "closing", "residual"])
    for e in res["ledger"]["elements"]:
        w.writerow([e["element"]] + [f"{e[k]:.8g}" for k in ("opening_t", "in_t", "out_t", "closing_t", "residual_t")])
    return f.getvalue()


def to_pdf(res, rid, scenario, site) -> bytes:
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet(); b = io.BytesIO(); ink = colors.HexColor("#1d2b33")
    def foot(c, d):
        c.saveState(); c.setFont("Helvetica", 7.5); c.setFillColor(colors.HexColor("#5a6a73")); c.drawString(18 * mm, 10 * mm, f"RKEF-TWIN shift report. Synthetic simulation, not plant data. Run {rid} v{res.get('version')} rev {res['provenance']['code_revision']}"); c.drawRightString(192 * mm, 10 * mm, f"Page {d.page}"); c.restoreState()
    doc = SimpleDocTemplate(b, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title="RKEF-TWIN shift report", author="Extractmet Private Limited")
    ts = TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ecef")), ("TEXTCOLOR", (0, 0), (-1, -1), ink), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#c4cfd5")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (1, 0), (-1, -1), "RIGHT")])
    n = lambda v, d=2: "n/a" if v is None else f"{v:,.{d}f}"
    E = [Paragraph("Shift report", st["Title"]), Paragraph(f"{scenario['name']}. {site}. Duration {res['times'][-1] / 60:.1f} h, policy {scenario['sim']['policy']}.", st["Normal"]), Spacer(1, 8)]
    E.append(Table([["Indicator", "Value", "Unit", "Boundary"]] + [[Paragraph(k["label"], st["BodyText"]), n(k["value"]), k["unit"], Paragraph(k["boundary"] if k["value"] is not None else k["reason"], st["BodyText"])] for k in res["kpi"]], colWidths=[58 * mm, 24 * mm, 18 * mm, 74 * mm], style=ts))
    def plot(keys, title):
        d = Drawing(490, 130); lp = LinePlot(); lp.x, lp.y, lp.width, lp.height = 38, 18, 430, 88; col = ["#257de0", "#f47230", "#00a888"]
        lp.data = [[(t / 60, v) for t, v in zip(res["times"], res["series"][k]) if v is not None] for k in keys]
        for i in range(len(keys)):
            lp.lines[i].strokeColor = colors.HexColor(col[i]); lp.lines[i].strokeWidth = 1.4
        for a in (lp.xValueAxis, lp.yValueAxis):
            a.labels.fontSize = 7; a.strokeColor = colors.HexColor("#9fb0b9")
        lp.yValueAxis.forceZero = 0; d.add(lp); d.add(String(38, 116, title + " vs hours: " + ", ".join(f"{META[k][0]} ({['blue', 'orange', 'green'][i]})" for i, k in enumerate(keys)), fontSize=7.5, fillColor=ink)); return d
    E += [Spacer(1, 8), plot(["calcine_T"], "degC"), plot(["slag_T", "liq_T", "metal_T"], "degC"), plot(["make_grade", "m_Ni"], "wt% Ni")]
    E += [Paragraph("Taps", st["Heading2"]), Table([["Event", "Phase", "Start min", "Tonnes", "T degC", "Ni %"]] + [[t["event_id"], t["phase"], n(t["start_min"], 0), n(t["tonnes"], 1), n(t["T_C"], 0), n(t["comp"].get("Ni"), 3)] for t in res["taps"][:40]], style=ts)]
    E += [Paragraph("Element balance, t", st["Heading2"]), Table([["Element", "Opening", "In", "Out", "Closing", "Residual"]] + [[e["element"]] + [n(e[k], 3) for k in ("opening_t", "in_t", "out_t", "closing_t")] + [f"{e['residual_t']:.1e}"] for e in res["ledger"]["elements"]], style=ts)]
    if res["alarms"]:
        E += [Paragraph("Exceptions", st["Heading2"]), Table([["Time min", "Severity", "Message"]] + [[n(a["t_min"], 0), a["severity"], Paragraph(a["message"], st["BodyText"])] for a in res["alarms"][:30]], colWidths=[22 * mm, 22 * mm, 130 * mm], style=ts)]
    doc.build(E, onFirstPage=foot, onLaterPages=foot)
    return b.getvalue()
