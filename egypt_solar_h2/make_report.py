"""Assemble the report page (report/index.html) from results/summary.json and the sources in report_src/.

    python report_data.py && python make_report.py
"""
from __future__ import annotations

import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "report_src")
S = json.load(open(os.path.join(HERE, "results", "summary.json")))
C = S["cases"]
V = S["validation"]
BM = S["base"]["benchmarks"]

SLOT = {k: f"var(--s{i + 1})" for i, k in enumerate(
    ["PV", "Battery", "Electrolyser + compression", "H2 storage", "LM6000 turbines", "CSP field + receiver",
     "Thermal storage", "Steam power block"])}
MUTED = "var(--muted)"


def fin(name: str, mean: bool = True) -> dict:
    """Financials of a case: 19-year average operation where the design was re-dispatched, else the design year."""
    v = V.get(f"{name}|pvgis")
    if mean and v and v.get("n_years", 0) >= 19 and "fin_mean" in v:
        return v["fin_mean"]
    return C[name]["fin"]


def ops(name: str, mean: bool = True) -> dict:
    v = V.get(f"{name}|pvgis")
    if mean and v and v.get("n_years", 0) >= 19 and "mean_ops" in v:
        return v["mean_ops"]
    return C[name]["ops"]


def n0(x):
    return f"{x:,.0f}"


def kwh(x):
    """USD/MWh -> USD/kWh string with three decimals."""
    return f"{x / 1000.0:.3f}"


def pct(x, d=1):
    return "n/a" if x is None else f"{100.0 * x:.{d}f}%"


def esc(s):
    return html.escape(str(s))


# ------------------------------------------------------------------------------------------------------------
# chart data
# ------------------------------------------------------------------------------------------------------------
REF, FREE, PVB, LIT, CSP = ("F_recommended", "C_pv_battery_h2_free", "B_pv_battery", "A_pv_h2_no_battery", "D_csp_h2")


def first(*names):
    """First of the candidate case names that has been run."""
    for n in names:
        if n in C:
            return n
    return names[0]


LEAN = first("L_lean_cavern_robust", "S_store_cavern")
LEAN300 = first("L_lean_300_robust", "S_store_300")
PIPE = first("L_lean_500_robust", "S_store_500")
NOSALE = first("L_no_h2_sales_robust", "F_no_h2_sales")
LEAN_NOSALE = first("L_lean_cavern_no_sales_robust", "S_store_cavern_no_h2_sales")
DUAL = first("L_dual_fuel_robust", "S_store_liquid_fuel_proxy")
D: dict = {}

ladder = [
    dict(label="Original concept: PV + nightly hydrogen turbine, no battery", value=fin(LIT)["tariff"], kind="Plant option"),
    dict(label="CSP tower + hydrogen turbine", value=fin(CSP)["tariff"], kind="Plant option"),
    dict(label="PV + battery only", value=fin(PVB)["tariff"], kind="Plant option"),
    dict(label="Reference plant: PV + battery + electrolyser + one LM6000", value=fin(REF)["tariff"], kind="Plant option", strong=True),
    dict(label="Reference plant without the turbine", value=fin(FREE)["tariff"], kind="Plant option"),
    dict(label="Lean plant, hydrogen stored in buried pipe", value=fin(PIPE)["tariff"], kind="Plant option"),
    dict(label="Lean plant, hydrogen stored in a rock cavern", value=fin(LEAN)["tariff"], kind="Plant option"),
    dict(label="Lean plant, turbine on diesel in poor weeks", value=fin(DUAL)["tariff"], kind="Plant option"),
]
for r in ladder:
    r["color"] = "var(--s1)"
    r["note"] = "tariff for a 14% equity return"
for k, v in BM.items():
    ladder.append(dict(label=k, value=v, kind="Existing cost benchmark", color=MUTED, note="existing cost of firm power"))
ladder.sort(key=lambda r: r["value"])
D["ladder"] = ladder

capex_cases = [(REF, "Reference plant"), (FREE, "Reference without turbine"), (PIPE, "Lean plant, buried-pipe store"),
               (LEAN, "Lean plant, cavern store"),
               (PVB, "PV + battery only"), ("E_one_tower_forced", "One tower added to the mix"),
               (CSP, "CSP tower + hydrogen turbine"), (LIT, "Original concept, no battery")]
D["capex"] = dict(
    keys=[dict(key=k, name=k.replace("H2", "Hydrogen"), color=c) for k, c in SLOT.items()],
    rows=[dict(label=lab, strong=(n == REF), values={k: v / 1e6 for k, v in C[n]["fin"]["capex"].items()},
               total=C[n]["fin"]["capex_total"] / 1e6) for n, lab in capex_cases if n in C])


def week(w: dict, label: str) -> dict:
    n = len(w["load"])
    load, pv, bc, bd, gt, ely, ue = (w[k] for k in ("load", "pv", "bess_charge", "bess_discharge", "gt", "ely", "unserved"))
    pv_grid = [min(p, l) for p, l in zip(pv, load)]
    bat_grid = [max(0.0, l - a - g - u) for l, a, g, u in zip(load, pv_grid, gt, ue)]
    pv_bat = [max(0.0, min(c, p - a)) for c, p, a in zip(bc, pv, pv_grid)]
    pv_ely = [max(0.0, p - a - b) for p, a, b in zip(pv, pv_grid, pv_bat)]
    curt = [max(0.0, a - p) for a, p in zip(w["pv_avail"], pv)]
    cap = S["dispatch"]["design"]["bess_mwh"] / S["base"].get("bess_eta_d", 1.0)   # cells hold nameplate / discharge efficiency
    return dict(label=label, start_hour=w["start_hour"], n=n,
                pv_grid=pv_grid, bat_grid=bat_grid, gt=gt, pv_bat=pv_bat, pv_ely=pv_ely, curt=curt,
                soc=[100.0 * s / cap for s in w["soc"]], ely=ely, h2_store=w["h2_store"])


if "dispatch" in S:
    D["dispatch"] = dict(stress=week(S["dispatch"]["stress"], "Dust spell, May 2009"),
                         summer=week(S["dispatch"]["summer"], "Clear week in June"))


def sens(name):
    return C[name]["fin"]["tariff"] if name in C else None


base_t = C[REF]["fin"]["tariff"]
tor = [
    ("Battery cost", "S_bess_low", "85 USD/kWh + 80 USD/kW", "S_bess_high", "140 USD/kWh + 230 USD/kW"),
    ("PV cost", "S_pv_low", "380 USD/kWdc", "S_pv_high", "560 USD/kWdc"),
    ("Equity return required", "S_equity_11", "11%", "S_equity_17", "17%"),
    ("Interest rate on debt", "S_debt_6", "6.0%", "S_debt_9", "9.0%"),
    ("Share of debt", "S_gearing_80", "80% debt", "S_gearing_60", "60% debt"),
    ("Diesel price setting the hydrogen price", "S_diesel_1.00", "1.00 USD/L", "S_diesel_0.60", "0.60 USD/L"),
    ("Electrolyser cost", "S_ely_low", "800 USD/kW", "S_ely_high", "2,000 USD/kW"),
    ("Hydrogen storage cost", PIPE, "500 USD/kg (buried pipe)", "S_store_high", "1,000 USD/kg"),
    ("Electrolyser consumption", None, "49 kWh/kg (base)", "S_ely_53p5", "53.5 kWh/kg"),
    ("Hydrogen the market will take", None, "no limit (base)", "S_h2cap_5000", "5,000 t a year"),
    ("Fuel held in reserve for the turbine", None, "8 h (base)", "S_reserve_24h", "24 h"),
    ("Turbine type", None, "simple cycle (base)", "S_gt_combined_cycle", "combined cycle"),
]
rows = []
for lab, lo, lol, hi, hil in tor:
    a = base_t if lo is None else sens(lo)
    b = sens(hi)
    if a is None or b is None:
        continue
    rows.append(dict(label=lab, low=a, high=b, lowLabel=lol, highLabel=hil))
rows.sort(key=lambda r: -abs(r["high"] - r["low"]))
D["tornado"] = dict(base=base_t, rows=rows)

dz = [(0.37, "S_diesel_0.37"), (0.60, "S_diesel_0.60"), (0.80, REF), (1.00, "S_diesel_1.00")]
dzf = [(0.37, "S_diesel_0.37_free"), (0.60, "S_diesel_0.60_free"), (0.80, FREE), (1.00, "S_diesel_1.00_free")]
dzc = [(0.80, REF), (1.00, "S_diesel_1.00_cap16kt"), (1.20, "S_diesel_1.20_cap16kt")]
D["diesel"] = dict(
    rec=[dict(x=x, y=C[n]["fin"]["tariff"], h2=C[n]["ops"]["h2_sold_t"]) for x, n in dz if n in C],
    free=[dict(x=x, y=C[n]["fin"]["tariff"], h2=C[n]["ops"]["h2_sold_t"]) for x, n in dzf if n in C],
    capped=[dict(x=x, y=C[n]["fin"]["tariff"], h2=C[n]["ops"]["h2_sold_t"]) for x, n in dzc if n in C],
    refs=[dict(value=BM["Thermal fleet at LNG parity"], label="Fleet at LNG parity"), dict(value=BM["CCGT on imported LNG"], label="CCGT on LNG")])

st = [(100, LEAN), (300, LEAN300), (500, PIPE), (750, REF), (1000, "S_store_high")]
D["storage"] = [dict(x=x, y=fin(n)["tariff"], pv=C[n]["design"]["pv_mwac"], bess=C[n]["design"]["bess_mwh"],
                     ely=C[n]["design"]["ely_mw"], store=C[n]["design"]["h2_store_t"], gt_h=ops(n)["gt_hours"],
                     h2=ops(n)["h2_sold_t"], capex=C[n]["fin"]["capex_total"] / 1e6) for x, n in st if n in C]

curves = S["irr_curves"]
D["irr"] = dict(
    series=[dict(name=lab, pts=[dict(x=p["tariff"], y=None if p["equity_irr"] is None else 100 * p["equity_irr"])
                                for p in curves[n] if 40 <= p["tariff"] <= 200])
            for n, lab in ((REF, "Reference plant"), (FREE, "Reference without turbine"), (PVB, "PV + battery only")) if n in curves],
    benchmarks=[dict(name=k, value=v) for k, v in BM.items() if v <= 200], hurdle=100 * S["base"]["equity_hurdle"])

fr = [(95, "0.050"), (97, "0.030"), (99, "0.010"), (99.5, "0.005"), (99.9, "0.001")]
D["firm"] = dict(
    labels=["95%", "97%", "99%", "99.5%", "99.9%", "100%"],
    pvb=[C[f"R_pv_battery_unserved_{s}"]["fin"]["tariff"] if f"R_pv_battery_unserved_{s}" in C else None for _, s in fr] + [C[PVB]["fin"]["tariff"]],
    h2=[C[f"R_h2_unserved_{s}"]["fin"]["tariff"] if f"R_h2_unserved_{s}" in C else None for _, s in fr] + [C[FREE]["fin"]["tariff"]])


def years(key):
    v = V.get(key)
    return v["years"] if v else []


D["years"] = dict(ref=years(f"{REF}|pvgis"), ref_nasa=years(f"{REF}|nasa"), lean=years(f"{LEAN}|pvgis"),
                  lean_nasa=years(f"{LEAN}|nasa"), free=years(f"{FREE}|pvgis"), pvb=years(f"{PVB}|pvgis"),
                  design_year=S["meta"]["design_year"])

# ------------------------------------------------------------------------------------------------------------
# tables (HTML strings)
# ------------------------------------------------------------------------------------------------------------
def design_row(name, label, mean=True):
    c, f, o = C[name], fin(name, mean), ops(name, mean)
    d = c["design"]
    bess = f"{d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f}" if d["bess_mwh"] > 1 else "none"
    csp = f"{d['pb_mwt'] * 0.412 * 0.91:,.0f}" if d["pb_mwt"] > 1 else ""
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{bess}</td>"
            f"<td class=\"num\">{d['ely_mw']:,.0f}</td><td class=\"num\">{d['h2_store_t']:,.0f}</td>"
            f"<td class=\"num\">{d['gt_mw_iso'] / 50:,.0f}</td><td class=\"num\">{o['gt_hours']:,.0f}</td>"
            f"<td class=\"num\">{o['h2_sold_t'] / 1000:,.1f}</td><td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td>"
            f"<td class=\"num\">{kwh(f['lcoe'])}</td><td class=\"num key\">{kwh(f['tariff'])}</td></tr>")


DESIGN_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">PV<br>MWac</th><th class=\"num\">Battery<br>MW / MWh</th>"
               "<th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">H2 store<br>t</th><th class=\"num\">LM6000<br>units</th>"
               "<th class=\"num\">Turbine<br>h/yr</th><th class=\"num\">H2 sold<br>kt/yr</th><th class=\"num\">Capex<br>USD m</th>"
               "<th class=\"num\">LCOE<br>USD/kWh</th><th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th></tr></thead>")


def design_table(pairs):
    return "<table class=\"wide\">" + DESIGN_HEAD + "<tbody>" + "".join(design_row(n, lab) for n, lab in pairs if n in C) + "</tbody></table>"


T = {}
T["design_main"] = design_table([
    (REF, "Reference plant (hydrogen sold, steel-tube store)"),
    (FREE, "Reference without the turbine"),
    (PIPE, "Lean plant, buried-pipe hydrogen store at 500 USD/kg"),
    (LEAN, "Lean plant, rock-cavern hydrogen store at 100 USD/kg"),
    (PVB, "PV + battery only"),
    (DUAL, "Lean plant, turbine burning diesel in poor weeks"),
    (NOSALE, "PV + battery + turbine, no hydrogen buyer"),
    (LIT, "Original concept: PV + nightly hydrogen turbine, no battery"),
    (CSP, "CSP tower + hydrogen turbine"),
])
T["design_csp"] = design_table([
    (CSP, "CSP tower + hydrogen turbine, 100% firm"),
    ("D_csp_h2_95pct", "CSP tower + hydrogen turbine, 95% of energy served"),
    ("B_pv_battery_95pct", "PV + battery, 95% of energy served"),
    ("E_one_tower_forced", "One 110 MW tower forced into the reference mix"),
    ("E_csp_china_cost", "Tower offered at Chinese cost (58% of base)"),
    ("E_csp_china_cost_heater", "Same, with PV-fed salt heater allowed"),
    ("E_csp_cost_x0.45", "Tower offered at 45% of base cost"),
    ("E_csp_cost_x0.35", "Tower offered at 35% of base cost"),
])
T["design_peak"] = design_table([
    (REF, "Reference plant: one LM6000, 8 h of fuel in reserve"),
    ("F_peak_block", "Plus a contracted 40 MW block, 18:00 to 22:00 every day"),
    ("F_two_turbines", "Two LM6000 units (100 MW of reserve)"),
    ("S_reserve_24h", "One unit with 24 h of fuel in reserve"),
    ("S_gt_combined_cycle", "Combined-cycle turbine instead of simple cycle"),
])
T["design_h2"] = design_table([
    (REF, "Diesel 0.80 USD/L, no limit on hydrogen sales (reference)"),
    ("S_h2cap_10000", "Market takes 10,000 t a year"),
    ("S_h2cap_5000", "Market takes 5,000 t a year"),
    ("S_h2cap_2500", "Market takes 2,500 t a year"),
    (NOSALE, "No hydrogen buyer"),
    ("S_diesel_0.37", "Hydrogen at Egyptian pump-price parity (diesel 0.37 USD/L)"),
    ("S_diesel_0.60", "Diesel 0.60 USD/L"),
    ("S_diesel_1.00", "Diesel 1.00 USD/L"),
    ("S_diesel_1.00_cap16kt", "Diesel 1.00 USD/L, market takes 16,000 t a year"),
    ("S_diesel_1.20_cap16kt", "Diesel 1.20 USD/L, market takes 16,000 t a year"),
    (LEAN_NOSALE, "Lean cavern plant, no hydrogen buyer"),
])


def irr_rows():
    bm = {k: v for k, v in BM.items() if v <= 200}
    short = {"Grid cost of supply (subsidised gas)": "Subsidised grid", "CCGT on imported LNG": "CCGT on LNG",
             "Thermal fleet at LNG parity": "Fleet at LNG parity", "Diesel genset, Egyptian pump price": "Diesel genset"}
    out = []
    for name, lab in ((REF, "Reference plant"), (FREE, "Reference without turbine"), (PIPE, "Lean plant, buried-pipe store"),
                      (LEAN, "Lean plant, cavern store"), (PVB, "PV + battery only")):
        if name not in C:
            continue
        f = fin(name)
        cells = "".join(f"<td class=\"num key\">{pct(f['at_tariff'][k]['equity_irr'])}</td><td class=\"num\">{pct(f['at_tariff'][k]['project_irr'])}</td>" for k in bm)
        out.append(f"<tr><th scope=\"row\">{esc(lab)}</th>{cells}</tr>")
    head = ("<thead><tr><th rowspan=\"2\">Plant</th>" + "".join(f"<th class=\"num\" colspan=\"2\">{esc(short.get(k, k))}<br>USD {v / 1000:.3f}/kWh</th>" for k, v in bm.items())
            + "</tr><tr>" + "<th class=\"num\">Equity</th><th class=\"num\">Project</th>" * len(bm) + "</tr></thead>")
    return "<table class=\"wide irr\">" + head + "<tbody>" + "".join(out) + "</tbody></table>"


T["irr"] = irr_rows()

# ------------------------------------------------------------------------------------------------------------
# facts used in the text
# ------------------------------------------------------------------------------------------------------------
r, rf, ro = C[REF], fin(REF), ops(REF)
d = r["design"]
F = {}
F["rec_pv"] = n0(d["pv_mwac"])
F["rec_pv_dc"] = n0(d["pv_mwac"] * 1.25)
F["rec_bess_mw"] = n0(d["bess_mw"])
F["rec_bess_mwh"] = n0(d["bess_mwh"])
F["rec_bess_h"] = f"{d['bess_mwh'] / d['bess_mw']:.1f}"
F["rec_ely"] = n0(d["ely_mw"])
F["rec_store"] = f"{d['h2_store_t']:.0f}"
F["rec_capex_bn"] = f"{rf['capex_total'] / 1e9:.2f}"
F["rec_capex_per_kw"] = n0(rf["capex_total"] / 100e3)
F["rec_tariff"] = n0(rf["tariff"])
F["rec_tariff_kwh"] = kwh(rf["tariff"])
F["rec_lcoe"] = n0(rf["lcoe"])
F["rec_lcoe_kwh"] = kwh(rf["lcoe"])
F["rec_lcoe_noh2_kwh"] = kwh(rf["lcoe_no_h2"])
F["rec_tariff_design_year"] = n0(C[REF]["fin"]["tariff"])
F["rec_project_irr"] = pct(rf["project_irr_at_hurdle"])
F["rec_min_dscr"] = f"{rf['min_dscr']:.2f}"
F["rec_h2_t"] = n0(round(ro["h2_sold_t"], -2))
F["rec_h2_rev_m"] = n0(rf["h2_revenue_y1"] / 1e6)
F["rec_elec_rev_m"] = n0(rf["tariff"] * rf["energy_mwh"] / 1e6)
F["rec_h2_share"] = pct(rf["h2_revenue_y1"] / (rf["h2_revenue_y1"] + rf["tariff"] * rf["energy_mwh"]), 0)
F["rec_gt_hours_design"] = n0(C[REF]["ops"]["gt_hours"])
F["rec_ely_hours"] = n0(round(ro["ely_hours_fl"], -1))
F["rec_cycles"] = n0(ro["bess_cycles"])
F["rec_curtail_pct"] = pct(ro["pv_curtailed_mwh"] / ro["pv_avail_mwh"], 0)
F["rec_pv_gwh"] = n0(ro["pv_avail_mwh"] / 1e3)
F["rec_equity_m"] = n0(rf["equity"] / 1e6)
F["rec_debt_m"] = n0(rf["debt"] / 1e6)
for k, lab in (("CCGT on imported LNG", "lng"), ("Thermal fleet at LNG parity", "fleet"),
               ("Grid cost of supply (subsidised gas)", "grid"), ("Diesel genset, Egyptian pump price", "genset")):
    F[f"rec_eq_{lab}"] = pct(rf["at_tariff"][k]["equity_irr"])
    F[f"rec_pr_{lab}"] = pct(rf["at_tariff"][k]["project_irr"])
    F[f"free_eq_{lab}"] = pct(fin(FREE)["at_tariff"][k]["equity_irr"])
    F[f"lean_eq_{lab}"] = pct(fin(LEAN)["at_tariff"][k]["equity_irr"])
    F[f"bm_{lab}"] = n0(BM[k])
F["free_tariff"] = n0(fin(FREE)["tariff"])
F["free_tariff_kwh"] = kwh(fin(FREE)["tariff"])
F["free_lcoe_kwh"] = kwh(fin(FREE)["lcoe"])
F["turbine_premium"] = n0(fin(REF)["tariff"] - fin(FREE)["tariff"])
F["pvb_tariff"] = n0(fin(PVB)["tariff"])
F["pvb_pv"] = n0(C[PVB]["design"]["pv_mwac"])
F["pvb_bess_mwh"] = n0(C[PVB]["design"]["bess_mwh"])
F["pvb_curtail_pct"] = pct(C[PVB]["ops"]["pv_curtailed_mwh"] / C[PVB]["ops"]["pv_avail_mwh"], 0)
F["lit_tariff"] = n0(fin(LIT)["tariff"])
F["lit_tariff_kwh"] = kwh(fin(LIT)["tariff"])
F["lit_pv"] = n0(C[LIT]["design"]["pv_mwac"])
F["lit_ely"] = n0(C[LIT]["design"]["ely_mw"])
F["lit_capex_bn"] = f"{fin(LIT)['capex_total'] / 1e9:.2f}"
F["lit_gt_hours"] = n0(C[LIT]["ops"]["gt_hours"])
F["csp_tariff"] = n0(fin(CSP)["tariff"])
F["csp_capex_bn"] = f"{fin(CSP)['capex_total'] / 1e9:.2f}"
F["csp_tes_h"] = n0(C[CSP]["design"]["tes_mwht"] / C[CSP]["design"]["pb_mwt"])
F["csp_sm"] = f"{C[CSP]['design']['csp_field_mwt'] / C[CSP]['design']['pb_mwt']:.1f}"
F["lean_tariff"] = n0(fin(LEAN)["tariff"])
F["lean_tariff_kwh"] = kwh(fin(LEAN)["tariff"])
F["lean_lcoe_kwh"] = kwh(fin(LEAN)["lcoe"])
F["lean_capex_m"] = n0(fin(LEAN)["capex_total"] / 1e6)
F["lean_pv"] = n0(C[LEAN]["design"]["pv_mwac"])
F["lean_bess_mwh"] = n0(C[LEAN]["design"]["bess_mwh"])
F["lean_ely"] = n0(C[LEAN]["design"]["ely_mw"])
F["lean_store"] = n0(C[LEAN]["design"]["h2_store_t"])
F["lean_gt_hours_design"] = n0(C[LEAN]["ops"]["gt_hours"])
F["lean_gt_share"] = pct(C[LEAN]["ops"]["gt_mwh"] / C[LEAN]["ops"]["load_mwh"], 1)
for nme, key in ((PIPE, "pipe"), (LEAN300, "s300"), ("S_store_cavern", "lean1yr"), (NOSALE, "nosale"), ("S_diesel_0.37", "pump"),
                 ("S_diesel_0.60", "d060"), ("S_diesel_1.00", "d100"), ("F_peak_block", "peak"), ("F_two_turbines", "two"),
                 (LEAN_NOSALE, "lean_nosale"), (DUAL, "dual"), ("E_one_tower_forced", "tower"), ("S_h2cap_5000", "cap5"),
                 ("R_pv_battery_unserved_0.005", "pvb995"), ("R_pv_battery_unserved_0.010", "pvb99"),
                 ("R_pv_battery_unserved_0.050", "pvb95"), ("R_h2_unserved_0.005", "h2995"), ("D_csp_h2_95pct", "csp95"),
                 ("B_pv_battery_95pct", "pvb95b"), ("S_ely_53p5", "ely535"), ("S_diesel_1.10", "d110"),
                 ("F_pv_only_electrolysis", "pvonly"), ("F_flat_h2_offtake", "flat"),
                 ("S_bess_low", "bess_low"), ("S_bess_high", "bess_high")):
    if nme in C:
        F[f"{key}_tariff"] = n0(fin(nme)["tariff"])
        F[f"{key}_tariff_kwh"] = kwh(fin(nme)["tariff"])
        F[f"{key}_capex_m"] = n0(C[nme]["fin"]["capex_total"] / 1e6)
        F[f"{key}_gt_hours"] = n0(ops(nme)["gt_hours"])
        F[f"{key}_gt_share"] = pct(ops(nme)["gt_mwh"] / ops(nme)["load_mwh"], 1)
        F[f"{key}_h2_kt"] = f"{ops(nme)['h2_sold_t'] / 1000:.1f}"
        F[f"{key}_pv"] = n0(C[nme]["design"]["pv_mwac"])
        F[f"{key}_bess_mwh"] = n0(C[nme]["design"]["bess_mwh"])
        F[f"{key}_store"] = n0(C[nme]["design"]["h2_store_t"])
if "F_peak_block" in C:
    pk, bs = C["F_peak_block"]["fin"], C[REF]["fin"]
    extra_e = pk["energy_mwh"] - bs["energy_mwh"]
    F["peak_block_cost"] = n0((pk["tariff"] * pk["energy_mwh"] - bs["tariff"] * bs["energy_mwh"]) / extra_e)
    F["peak_block_gwh"] = n0(extra_e / 1e3)
F["h2_price"] = f"{S['base']['h2_price_per_kg']:.2f}"
F["gt_kg_mwh"] = n0(S["base"]["gt_kg_h2_per_mwh"])
F["gt_fuel_cost"] = n0(S["base"]["gt_kg_h2_per_mwh"] * S["base"]["h2_price_per_kg"])
F["wacc"] = pct(S["base"]["wacc"])
F["reserve_hours_full"] = f"{d['h2_store_t'] * 1000 / S['base']['gt_kg_h2_per_mwh'] / 50:.0f}"


def vstat(key):
    ys = years(key)
    if not ys:
        return None
    return dict(n=len(ys), min_served=min(y["served_frac"] for y in ys), short_h=sum(y["hours_short"] for y in ys),
                unserved=sum(y["unserved_mwh"] for y in ys), gt_mean=sum(y["gt_mwh"] for y in ys) / len(ys),
                gt_h_mean=sum(y["gt_hours"] for y in ys) / len(ys), gt_h_max=max(y["gt_hours"] for y in ys),
                h2_mean=sum(y["h2_sold_t"] for y in ys) / len(ys), h2_min=min(y["h2_sold_t"] for y in ys),
                h2_max=max(y["h2_sold_t"] for y in ys), years_short=sum(1 for y in ys if y["hours_short"] > 0))


for key, lab in ((f"{REF}|pvgis", "v_ref"), (f"{REF}|nasa", "v_ref_nasa"), (f"{FREE}|pvgis", "v_free"),
                 (f"{PVB}|pvgis", "v_pvb"), (f"{LEAN}|pvgis", "v_lean"), (f"{LEAN}|nasa", "v_lean_nasa"),
                 (f"{PIPE}|pvgis", "v_pipe"), (f"{PIPE}|nasa", "v_pipe_nasa"), (f"{NOSALE}|pvgis", "v_nosale"),
                 ("F_no_h2_sales|pvgis", "v_nosale1yr"), ("S_store_cavern|pvgis", "v_lean1yr"), (f"{LEAN300}|pvgis", "v_s300"),
                 (f"{DUAL}|pvgis", "v_dual"), ("F_peak_block|pvgis", "v_peak")):
    st_ = vstat(key)
    if st_:
        F[f"{lab}_n"] = str(st_["n"])
        F[f"{lab}_short_h"] = n0(st_["short_h"])
        F[f"{lab}_years_short"] = str(st_["years_short"])
        F[f"{lab}_unserved"] = n0(st_["unserved"])
        F[f"{lab}_min_served"] = f"{100 * st_['min_served']:.2f}%"
        F[f"{lab}_gt_h_mean"] = n0(st_["gt_h_mean"])
        F[f"{lab}_gt_h_max"] = n0(st_["gt_h_max"])
        F[f"{lab}_h2_min"] = n0(round(st_["h2_min"], -2))
        F[f"{lab}_h2_max"] = n0(round(st_["h2_max"], -2))
        F[f"{lab}_h2_mean"] = n0(round(st_["h2_mean"], -2))

F["two_premium"] = n0(C["F_two_turbines"]["fin"]["tariff"] - C[REF]["fin"]["tariff"])
F["ely535_delta"] = n0(C["S_ely_53p5"]["fin"]["tariff"] - C[REF]["fin"]["tariff"])
F["lean_gt_share_mean"] = pct(ops(LEAN)["gt_mwh"] / ops(LEAN)["load_mwh"], 1)
F["pipe_tariff_mean"] = n0(fin(PIPE)["tariff"])
F["pipe_tariff_mean_kwh"] = kwh(fin(PIPE)["tariff"])
F["pipe_h2_mean_kt"] = f"{ops(PIPE)['h2_sold_t'] / 1000:.1f}"
F["pipe_ely"] = n0(C[PIPE]["design"]["ely_mw"])
F["pipe_eq_fleet"] = pct(fin(PIPE)["at_tariff"]["Thermal fleet at LNG parity"]["equity_irr"])
F["pipe_eq_lng"] = pct(fin(PIPE)["at_tariff"]["CCGT on imported LNG"]["equity_irr"])
F["pipe_reserve_h"] = n0(C[PIPE]["design"]["h2_store_t"] * 1000 / S["base"]["gt_kg_h2_per_mwh"] / 50)
F["lean_reserve_h"] = n0(C[LEAN]["design"]["h2_store_t"] * 1000 / S["base"]["gt_kg_h2_per_mwh"] / 50)

def yrs(name):
    ys = sorted(C[name].get("sizing_years") or [S["meta"]["design_year"]])
    return ", ".join(str(y) for y in ys[:-1]) + (" and " if len(ys) > 1 else "") + str(ys[-1])


def firm_note(key):
    """Short clause on the 19-year result of a validated case."""
    h = F.get(f"{key}_short_h")
    if h is None:
        return "not yet re-run on all 19 years"
    return "no hour short in 19 years" if h == "0" else f"{h} hours short across 19 years"


F["lean_paragraph"] = (
    f"With buried pipe at USD 500 per kg the lean plant needs USD {F['pipe_tariff']} per MWh against {F['rec_tariff']} for the "
    f"reference plant, and costs USD {F['pipe_capex_m']} million instead of {n0(fin(REF)['capex_total'] / 1e6)} million. It sells "
    f"{F['pipe_h2_kt']} thousand tonnes of hydrogen a year instead of {ops(REF)['h2_sold_t'] / 1000:.1f}, so it depends far less on "
    f"finding a buyer. Its {F['pipe_store']} t store holds {F['pipe_reserve_h']} hours of full turbine output; the turbine runs "
    f"{F.get('v_pipe_gt_h_mean', F['pipe_gt_hours'])} hours in an average year and {F.get('v_pipe_gt_h_max', '??')} in the hardest. "
    f"With a lined rock cavern at USD 100 per kg the tariff falls to USD {F['lean_tariff']} per MWh, and it is "
    f"USD {F.get('lean_nosale_tariff', '??')} with no hydrogen buyer at all. Aswan granite is a plausible host rock, but no lined "
    f"cavern stores hydrogen commercially yet, so this is an option to test, not a base case."
)
F["dual_litres_m"] = f"{ops(DUAL)['gt_mwh'] * S['base']['gt_kg_h2_per_mwh'] * 3.343 / 1e6:.1f}"
F["dual_paragraph"] = (
    f"The LM6000 is a dual-fuel machine. If it may burn diesel from a tank in the poor weeks, the plant needs no bulk hydrogen "
    f"store and no proof of 100% hydrogen firing. Hydrogen is priced at diesel parity, so a MWh from bought diesel costs the same as "
    f"a MWh from hydrogen that could have been sold. That plant needs USD {F['dual_tariff']} per MWh and USD {F['dual_capex_m']} "
    f"million. The turbine supplies {F['dual_gt_share']} of the year's energy, burning about {F['dual_litres_m']} million litres of "
    f"diesel in an average year; the other {pct(1 - ops(DUAL)['gt_mwh'] / ops(DUAL)['load_mwh'], 1)} is solar. It is the cheapest firm design found, "
    f"at the price of not being fully renewable."
)
F["tower_paragraph"] = (
    f"Forcing one 110 MW tower with 10 hours of storage into the mix raises the tariff from USD {F['rec_tariff_design_year']} to "
    f"{F['tower_tariff']} per MWh. At Chinese domestic tower costs, 58% of the base, the optimiser is indifferent. "
    + (f"At 45% it builds a tower and the tariff falls to USD {n0(C['E_csp_cost_x0.45']['fin']['tariff'])} per MWh"
       + (f"; at 35%, USD {n0(C['E_csp_cost_x0.35']['fin']['tariff'])}. " if "E_csp_cost_x0.35" in C else ". ") if "E_csp_cost_x0.45" in C else "")
    + (f"The result is not an artefact of the 100% rule: when 5% of the energy may be missed, tower and turbine need "
       f"USD {n0(C['D_csp_h2_95pct']['fin']['tariff'])} per MWh against USD {F['pvb95_tariff']} for PV and battery." if "D_csp_h2_95pct" in C else "")
)
F["lean_sizing_years"] = yrs(LEAN)
F["pipe_sizing_years"] = yrs(PIPE)
F["validation_paragraph"] = (
    f"The reference plant met the full 100 MW in every hour of all {F['v_ref_n']} years"
    + (f", and in all {F['v_ref_nasa_n']} years of the more pessimistic NASA weather series" if F.get("v_ref_nasa_short_h") == "0" and F.get("v_ref_nasa_n") == "19" else "")
    + f". The same plant without the turbine fell short for {F['v_free_short_h']} hours in {F['v_free_years_short']} of the years, and PV with "
    f"battery alone for {F['v_pvb_short_h']} hours in {F['v_pvb_years_short']}. That is the turbine's value as insurance. "
    f"Plants that lean on stored hydrogen need more care. Sized on 2009 alone, the cavern design ran short in "
    f"{F.get('v_lean1yr_years_short', '??')} of the 19 years, because a long poor winter drains a hydrogen store more than one dust spell does. "
    f"The lean plants in this report were therefore sized on 2009 together with the years that defeated the first attempt "
    f"({F['lean_sizing_years']} for the cavern plant). Result: cavern plant, {firm_note('v_lean')}; buried-pipe plant, {firm_note('v_pipe')}."
)
# equipment-outage check (verify/outage/outage_check.py)
OUT = os.path.join(HERE, "verify", "outage", "outage_summary.json")
if os.path.exists(OUT):
    oj = json.load(open(OUT))
    for v, key in (("battery 10% unavailable", "out_b10"), ("battery 5% unavailable", "out_b5"), ("PV 5% unavailable", "out_pv5"),
                   ("PV 5% and battery 5% unavailable", "out_both"), ("turbine unavailable", "out_gt")):
        o = oj.get(f"{REF}|{v}")
        if o:
            F[f"{key}_short_h"] = n0(o["hours_short"])
            F[f"{key}_years_short"] = str(o["years_short"])
            F[f"{key}_unserved"] = n0(o["unserved_mwh"])
            F[f"{key}_gt_h"] = n0(o["gt_hours_mean"])
            F[f"{key}_gt_h_max"] = n0(o["gt_hours_max"])
            F[f"{key}_h2_kt"] = f"{o['h2_sold_t_mean'] / 1000:.1f}"
CHECKS = os.path.join(SRC, "checks.html")
F["checks_html"] = open(CHECKS).read() if os.path.exists(CHECKS) else "<p>Audit results pending.</p>"
F.update({f"table_{k}": v for k, v in T.items()})

# ------------------------------------------------------------------------------------------------------------
# assemble
# ------------------------------------------------------------------------------------------------------------
def fill(text: str) -> str:
    missing = []

    def sub(m):
        k = m.group(1)
        if k not in F:
            missing.append(k)
            return "??"
        return F[k]

    out = re.sub(r"\{\{(\w+)\}\}", sub, text)
    if missing:
        print("MISSING FACTS:", sorted(set(missing)))
    return out


def main():
    body = fill(open(os.path.join(SRC, "body.html")).read().replace("{{checks_html}}", F["checks_html"]))
    css = open(os.path.join(SRC, "style.css")).read()
    js = open(os.path.join(SRC, "charts.js")).read()
    page_js = open(os.path.join(SRC, "page.js")).read()
    data = json.dumps(D, separators=(",", ":")).replace("</", "<\\/")
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Benban Firm Solar and Hydrogen Plant</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Sans+Condensed:wght@500;600&display=swap" rel="stylesheet">
<style>
{css}
</style>
</head>
<body>
{body}
<script type="application/json" id="report-data">{data}</script>
<script>
{js}
</script>
<script>
{page_js}
</script>
</body>
</html>
"""
    os.makedirs(os.path.join(HERE, "report"), exist_ok=True)
    open(os.path.join(HERE, "report", "index.html"), "w").write(doc)
    print("report/index.html", len(doc) // 1024, "kB; data", len(data) // 1024, "kB")


if __name__ == "__main__":
    main()
