"""Assemble the report page (report/index.html) from results/summary.json and the sources in report_src/.

    python report_data.py && python make_report.py
"""
from __future__ import annotations

import html
import math
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "report_src")
S = json.load(open(os.path.join(HERE, "results", "summary.json")))
C = S["cases"]
V = S["validation"]
BM = S["base"]["benchmarks"]                       # import parity: what the state pays for imported fuel
BMS = S["base"].get("benchmarks_subsidised", {})     # subsidised levels, for reference only
KG_MWH = S["base"]["gt_kg_h2_per_mwh"]
L_PER_KG = 3.343                      # litres of diesel with the energy of 1 kg of hydrogen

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
# cases
# ------------------------------------------------------------------------------------------------------------
REF, FREE, PVB, LIT, CSP = ("F_recommended", "C_pv_battery_h2_free", "B_pv_battery", "A_pv_h2_no_battery", "D_csp_h2")
REF09, FREE09, PVB09 = "F_recommended_2009", "C_pv_battery_h2_free_2009", "B_pv_battery_2009"
DUAL, DUAL_NS = "L_dual_fuel_robust", "L_dual_fuel_no_sales_robust"
HYB, HYB100 = "L_diesel_h2_free_robust", "L_diesel_h2_free_d100_robust"
CAV, L300, L500, CAV_NS = "L_lean_cavern_robust", "L_lean_300_robust", "L_lean_500_robust", "L_lean_cavern_no_sales_robust"
NOSALE, PUMP, PUMPF = "F_no_h2_sales", "S_diesel_0.37", "S_diesel_0.37_free"
HI, HIF, HI5, D100, D100F = "S_diesel_0.80", "S_diesel_0.80_free", "S_diesel_0.80_cap5kt", "S_diesel_1.00", "S_diesel_1.00_free"
EXPORT = "X_surplus_export_20"
DIESEL, DIESEL2, DIESELP = "L_diesel_turbine_robust", "L_diesel_two_turbines_robust", "L_diesel_turbine_pump_robust"
DPEAK = "L_diesel_peak_robust"
PB_EFF = S["base"].get("csp_pb_gross_eff", 0.412)      # design-point gross efficiency of the tower's steam cycle
D: dict = {}


def has_gt(name):
    return C[name]["design"]["gt_mw_iso"] > 1.0


def has_ely(name):
    return C[name]["design"]["ely_mw"] > 1.0


FREE_LABEL = "Optimiser free to choose: " + ("PV + battery + electrolyser + turbine" if FREE in C and has_gt(FREE) else
                                              "PV + battery + electrolyser, no turbine" if FREE in C and has_ely(FREE) else
                                              "PV + battery")
LABEL = {
    REF: "Hydrogen plant: PV + battery + electrolyser + one hydrogen LM6000",
    FREE: FREE_LABEL,
    PVB: "PV + battery only",
    DUAL: "A limit: hydrogen stored at the cost of a diesel tank, 5 USD/kg",
    DIESEL: "Diesel-backed plant: PV + battery + one LM6000 on diesel",
    DIESEL2: "Diesel-backed plant with two LM6000",
    CAV: "Hydrogen plant with a rock-cavern hydrogen store",
    L500: "Hydrogen plant with buried-pipe hydrogen storage",
    NOSALE: "Hydrogen plant with no hydrogen buyer",
    HI: "Hydrogen plant, hydrogen sold at 0.80 USD/L diesel parity",
    HIF: "Hydrogen at 0.80 USD/L parity, no turbine required",
    PUMP: "Hydrogen plant, hydrogen at the Egyptian pump price",
    EXPORT: "PV + battery, midday surplus sold to the grid at 20 USD/MWh",
    LIT: "Original concept: PV + nightly hydrogen turbine, no battery",
    CSP: "CSP tower alone (hydrogen and a turbine allowed, none chosen)",
}

# ------------------------------------------------------------------------------------------------------------
# chart data
# ------------------------------------------------------------------------------------------------------------
BM_SPOT_LABEL = {"CCGT on imported LNG": "CCGT on LNG at the late-2026 LNG price",
                 "Thermal fleet at LNG parity": "Thermal fleet at the late-2026 LNG price",
                 "Diesel genset, import-parity diesel": "Diesel genset at the late-2026 diesel price"}
ladder = []
for n in (LIT, CSP, PVB, REF, FREE, DIESEL, CAV, L500, EXPORT):
    if n in C:
        ladder.append(dict(label=LABEL[n], value=fin(n)["tariff"], kind="Plant option", strong=(n == DIESEL), color="var(--s1)",
                           note="tariff for a 14% equity return, 2026 prices"))
for k, v in BM.items():
    ladder.append(dict(label=k, value=v, kind="Cost at import-parity fuel", color=MUTED, note="cost of firm power at long-run import-parity fuel prices"))
for k, v in BMS.items():
    ladder.append(dict(label={"Grid cost of supply (subsidised gas)": "Regulated grid cost on subsidised gas (reference only)",
                              "Diesel genset, Egyptian pump price": "Diesel genset at the subsidised pump price (reference only)"}.get(k, k), value=v, kind="Subsidised, for reference", color="var(--axis)",
                       note="subsidised level the state tops up; no sale in the study is priced here"))
SPOT = S.get("spot", {})
for k, v in SPOT.get("benchmarks", {}).items():
    ladder.append(dict(label=BM_SPOT_LABEL.get(k, k), value=v, kind="Benchmark at late-2026 fuel prices", color="var(--s4)",
                       note="same benchmark at late-2026 spot fuel prices"))
ladder.sort(key=lambda r: r["value"])
D["ladder"] = ladder

capex_cases = [(DIESEL, "Diesel-backed plant"), (PVB, "PV + battery only"), (REF, "Hydrogen plant"), (CAV, "Hydrogen plant, rock-cavern store"),
               (HI, "Hydrogen at 0.80 USD/L parity"), ("E_one_tower_forced", "One tower added to the mix"),
               (CSP, "CSP tower alone"), (LIT, "Original concept, no battery")]
D["capex"] = dict(
    keys=[dict(key=k, name=("Hydrogen store or diesel tank" if k == "H2 storage" else k.replace("H2", "Hydrogen")), color=c)
          for k, c in SLOT.items()],
    rows=[dict(label=lab, strong=(n == DIESEL), values={k: v / 1e6 for k, v in C[n]["fin"]["capex"].items()},
               total=C[n]["fin"]["capex_total"] / 1e6) for n, lab in capex_cases if n in C])


def week(w: dict, label: str) -> dict:
    n = len(w["load"])
    load, pv, bc, bd, gt, ely, ue = (w[k] for k in ("load", "pv", "bess_charge", "bess_discharge", "gt", "ely", "unserved"))
    pv_grid = [min(p, l) for p, l in zip(pv, load)]
    # turbine output that reaches the grid; in a dust spell the rest charges the battery while PV covers the load
    gt_grid = [min(g, max(0.0, l - a - u)) for g, l, a, u in zip(gt, load, pv_grid, ue)]
    bat_grid = [max(0.0, l - a - g - u) for l, a, g, u in zip(load, pv_grid, gt_grid, ue)]
    pv_bat = [max(0.0, min(c, p - a)) for c, p, a in zip(bc, pv, pv_grid)]
    pv_ely = [max(0.0, p - a - b) for p, a, b in zip(pv, pv_grid, pv_bat)]
    curt = [max(0.0, a - p) for a, p in zip(w["pv_avail"], pv)]
    cap = S["dispatch"]["design"]["bess_mwh"] / S["base"].get("bess_eta_d", 1.0)   # cells hold nameplate / discharge efficiency
    return dict(label=label, start_hour=w["start_hour"], n=n,
                pv_grid=pv_grid, bat_grid=bat_grid, gt=gt_grid, pv_bat=pv_bat, pv_ely=pv_ely, curt=curt,
                # turbine output that goes into the battery: what is left after the load, capped at the battery's charge
                # (the rest of any excess is the plant's own 1 MW consumption)
                gt_to_bat_mwh=sum(min(g - a, c) for g, a, c in zip(gt, gt_grid, bc)),
                gt_to_bat_h=sum(1 for g, a, c in zip(gt, gt_grid, bc) if min(g - a, c) > 0.5),
                soc=[min(100.0, 100.0 * s / cap) for s in w["soc"]], ely=ely, h2_store=w["h2_store"])


if "dispatch" in S:
    D["dispatch"] = dict(stress=week(S["dispatch"]["stress"], "Dust spell, May 2009"),
                         winter=week(S["dispatch"]["winter"], "Busiest winter week"),
                         summer=week(S["dispatch"]["summer"], "Clear week in June"),
                         pv_max=10 * int(S["dispatch"]["design"]["pv_mwac"] / 10) + 20,
                         has_ely=S["dispatch"]["design"]["ely_mw"] > 1.0)
if "turbine_months" in S:
    D["months"] = S["turbine_months"]


def sens(name):
    return C[name]["fin"]["tariff"] if name in C else None


BASE09 = REF09 if REF09 in C else REF
base_t = C[BASE09]["fin"]["tariff"]
tor = [
    ("Battery cost", "S_bess_low", "85 USD/kWh + 80 USD/kW, 6% owner's cost", "S_bess_high", "140 USD/kWh + 230 USD/kW, 15% owner's cost"),
    ("PV cost", "S_pv_low", "380 USD/kWdc", "S_pv_high", "560 USD/kWdc"),
    ("PV yield", "S_pv_yield_m4", "4% lower", "S_pv_yield_m8", "8% lower"),
    ("Equity return required", "S_equity_11", "11%", "S_equity_17", "17%"),
    ("Interest rate on debt", "S_debt_6", "6.0%", "S_debt_9", "9.0%"),
    ("Share of debt", "S_gearing_80", "80% debt", "S_gearing_50", "50% debt"),
    ("Electrolyser cost", "S_ely_low", "1,000 USD/kW", "S_ely_high", "2,000 USD/kW"),
    ("Hydrogen storage cost", None, "830 USD/kg (base)", "S_store_high", "1,200 USD/kg"),
    ("Electrolyser consumption", None, "49 kWh/kg (base)", "S_ely_53p5", "53.5 kWh/kg"),
    ("Hydrogen price over time", None, "rises with inflation (base)", "S_h2_price_flat", "fixed in nominal dollars"),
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
rows.sort(key=lambda r: -max(abs(r["high"] - base_t), abs(r["low"] - base_t)))
D["tornado"] = dict(base=base_t, rows=rows)


def dpoint(x, n):
    return dict(x=x, y=fin(n)["tariff"], h2=ops(n)["h2_sold_t"], ely=C[n]["design"]["ely_mw"], gt=C[n]["design"]["gt_mw_iso"])


dz = [(0.37, PUMP), (0.65, REF), (0.80, HI), (1.00, D100)]
dzf = [(0.37, PUMPF), (0.65, FREE), (0.80, HIF), (1.00, D100F)]
D["diesel"] = dict(
    rec=[dpoint(x, n) for x, n in dz if n in C], free=[dpoint(x, n) for x, n in dzf if n in C],
    refs=[dict(value=BM["Thermal fleet at LNG parity"], label="Fleet, long-run LNG"), dict(value=BM["CCGT on imported LNG"], label="CCGT, long-run LNG")],
    pvb=fin(PVB)["tariff"] if PVB in C else None)
_ys = [p["y"] for p in D["diesel"]["rec"] + D["diesel"]["free"]] + [r["value"] for r in D["diesel"]["refs"]]
D["diesel"]["ymin"], D["diesel"]["ymax"] = 10 * int(min(_ys) / 10) - 10, 10 * int(max(_ys) / 10) + 20

st = [(100, CAV), (300, L300), (500, L500), (830, REF)]
D["storage"] = [dict(x=x, y=fin(n)["tariff"], pv=C[n]["design"]["pv_mwac"], bess=C[n]["design"]["bess_mwh"],
                     ely=C[n]["design"]["ely_mw"], store=C[n]["design"]["h2_store_t"], gt_h=ops(n)["gt_hours"],
                     h2=ops(n)["h2_sold_t"], capex=C[n]["fin"]["capex_total"] / 1e6) for x, n in st if n in C]
_ys = [p["y"] for p in D["storage"]] or [100, 130]
D["storage_range"] = [10 * int(min(_ys) / 10) - 10, 10 * int(max(_ys) / 10) + 20]

curves = S["irr_curves"]
IRR_BM = {k: v for k, v in BM.items() if v <= 150}
IRR_SHORT = {"Grid cost of supply (subsidised gas)": "Grid", "CCGT on imported LNG": "LNG CCGT",
             "Thermal fleet at LNG parity": "LNG fleet", "Diesel genset, Egyptian pump price": "Diesel genset"}
D["irr"] = dict(
    series=[dict(name=lab, pts=[dict(x=p["tariff"], y=None if p["equity_irr"] is None else 100 * p["equity_irr"])
                                for p in curves[n] if 40 <= p["tariff"] <= 200])
            for n, lab in ((DIESEL, "Diesel-backed plant"), (REF, "Hydrogen plant"), (PVB, "PV + battery only"),
                           (CAV, "Hydrogen plant, rock-cavern store")) if n in curves],
    benchmarks=[dict(name=k, value=v, short=IRR_SHORT.get(k, k)) for k, v in IRR_BM.items()], hurdle=100 * S["base"]["equity_hurdle"])

fr = [(95, "0.050"), (97, "0.030"), (99, "0.010"), (99.5, "0.005"), (99.9, "0.001")]
P09, F09 = (PVB09 if PVB09 in C else PVB), (FREE09 if FREE09 in C else FREE)
D["firm"] = dict(
    labels=["95%", "97%", "99%", "99.5%", "99.9%", "100%"],
    pvb=[C[f"R_pv_battery_unserved_{s}"]["fin"]["tariff"] if f"R_pv_battery_unserved_{s}" in C else None for _, s in fr] + [C[P09]["fin"]["tariff"]],
    h2=[C[f"R_h2_unserved_{s}"]["fin"]["tariff"] if f"R_h2_unserved_{s}" in C else None for _, s in fr] + [C[F09]["fin"]["tariff"]])
_ys = [y for y in D["firm"]["pvb"] + D["firm"]["h2"] if y is not None]
D["firm"]["ymin"], D["firm"]["ymax"] = 10 * int(min(_ys) / 10) - 10, 10 * int(max(_ys) / 10) + 20


def years(key):
    v = V.get(key)
    return v["years"] if v else []


D["years"] = dict(ref=years(f"{REF}|pvgis"), ref_nasa=years(f"{REF}|nasa"), dual=years(f"{DIESEL}|pvgis"),
                  dual_nasa=years(f"{DIESEL}|nasa"), pvb=years(f"{PVB}|pvgis"), pvb_nasa=years(f"{PVB}|nasa"),
                  design_year=S["meta"]["design_year"], litres_per_mwh=KG_MWH * L_PER_KG)

# ------------------------------------------------------------------------------------------------------------
# tables (HTML strings)
# ------------------------------------------------------------------------------------------------------------
def buys_diesel(name):
    return C[name]["over"].get("gt_fuel_buy_diesel_per_l") is not None


def store_cell(name):
    """Fuel store: tonnes of hydrogen, or cubic metres of diesel for a plant that buys its fuel."""
    t = C[name]["design"]["h2_store_t"]
    if buys_diesel(name):
        return f"{round(t * L_PER_KG, -1):,.0f} m3"
    return f"{t:,.0f} t" if t >= 0.5 else "0"


NOT_FIRM = sorted(n for n, c in C.items() if c.get("robust_ok") is False)
if NOT_FIRM:
    print("WARNING, robustly sized cases that are still short in some weather year:", NOT_FIRM)


def design_row(name, label, mean=True):
    if name in NOT_FIRM:
        label += " (short in some years)"
    c, f, o = C[name], fin(name, mean), ops(name, mean)
    d = c["design"]
    bess = f"{d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f}" if d["bess_mwh"] > 1 else "none"
    ely = f"{d['ely_mw']:,.1f}" if 0.5 <= d["ely_mw"] < 9.5 else f"{d['ely_mw']:,.0f}"      # small units to one decimal
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{bess}</td>"
            f"<td class=\"num\">{ely}</td><td class=\"num\">{store_cell(name)}</td>"
            f"<td class=\"num\">{d['gt_mw_iso'] / 50:,.0f}</td><td class=\"num\">{o['gt_hours']:,.0f}</td>"
            f"<td class=\"num\">{(o['h2_sold_t'] / 1000 if d['ely_mw'] >= 0.5 else 0.0):,.1f}</td><td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td>"
            f"<td class=\"num\">{kwh(f['lcoe'])}</td><td class=\"num key\">{kwh(f['tariff'])}</td>"
            f"<td class=\"num\">{kwh(f['tariff_flat'])}</td></tr>")


DESIGN_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">PV<br>MWac</th><th class=\"num\">Battery<br>MW / MWh</th>"
               "<th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">Fuel<br>store</th><th class=\"num\">LM6000<br>units</th>"
               "<th class=\"num\">Turbine<br>h/yr</th><th class=\"num\">H2 sold<br>kt/yr</th><th class=\"num\">Capex<br>USD m</th>"
               "<th class=\"num\">LCOE<br>USD/kWh</th><th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th>"
               "<th class=\"num\">Same, fixed<br>for 25 years</th></tr></thead>")


def design_table(pairs, year_only=()):
    """year_only: cases shown on their design-year operation even where a 19-year re-run exists."""
    return ("<table class=\"wide\">" + DESIGN_HEAD + "<tbody>"
            + "".join(design_row(n, lab, mean=(n not in year_only)) for n, lab in pairs if n in C) + "</tbody></table>")


T = {}
main_rows = [(DIESEL, LABEL[DIESEL]), (REF, LABEL[REF] + ", steel-tube store"), (CAV, LABEL[CAV]),
             (PVB, LABEL[PVB])]
if FREE in C and (has_gt(FREE) or has_ely(FREE)):
    main_rows.append((FREE, FREE_LABEL))
main_rows += [(NOSALE, LABEL[NOSALE]), (LIT, LABEL[LIT]), (CSP, LABEL[CSP])]
T["design_main"] = design_table(main_rows)
def csp_row(name, label):
    c, f = C[name], fin(name, False)
    d = c["design"]
    bess = f"{d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f}" if d["bess_mwh"] > 1 else "none"
    g = lambda k, dec=0: (f"{d.get(k, 0.0):,.{dec}f}" if d.get(k, 0.0) >= 0.5 else "0")
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{bess}</td>"
            f"<td class=\"num\">{g('csp_field_mwt')}</td><td class=\"num\">{d.get('tes_mwht', 0.0) / 1e3:,.1f}</td>"
            f"<td class=\"num\">{d.get('pb_mwt', 0.0) * PB_EFF:,.0f}</td><td class=\"num\">{g('ely_mw')}</td>"
            f"<td class=\"num\">{d['gt_mw_iso'] / 50:,.0f}</td><td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td>"
            f"<td class=\"num key\">{kwh(f['tariff'])}</td><td class=\"num\">{kwh(f['tariff_flat'])}</td></tr>")


CSP_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">PV<br>MWac</th><th class=\"num\">Battery<br>MW / MWh</th>"
            "<th class=\"num\">Heliostat<br>field, MW heat</th><th class=\"num\">Salt store<br>GWh heat</th>"
            "<th class=\"num\">Steam<br>turbine, MW</th><th class=\"num\">Electro-<br>lyser, MW</th>"
            "<th class=\"num\">LM6000<br>units</th><th class=\"num\">Capex<br>USD m</th>"
            "<th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th><th class=\"num\">Same, fixed<br>for 25 years</th></tr></thead>")
T["design_csp"] = "<table class=\"wide\">" + CSP_HEAD + "<tbody>" + "".join(csp_row(n, lab) for n, lab in [
    (CSP, "CSP tower alone, 100% firm"),
    ("D_csp_h2_95pct", "CSP tower alone, 95% of energy served"),
    ("B_pv_battery_95pct", "PV + battery, 95% of energy served"),
    (REF09, "Hydrogen plant, no tower offered"),
    ("E_one_tower_forced", "One 110 MW tower forced into the hydrogen plant"),
    ("E_csp_china_cost", "Tower hardware offered at Chinese cost (58% of base)"),
    ("E_csp_china_cost_heater", "Same, with a PV-fed salt heater allowed"),
    ("E_csp_cost_x0.45", "Tower hardware offered at 45% of base cost"),
    ("E_csp_cost_x0.35", "Tower hardware offered at 35% of base cost"),
    (PVB09, "PV + battery only"),
    ("X_tower_reserve_sam", "PV + battery + salt store and steam turbine as reserve, no hydrogen"),
    ("X_tower_reserve_china", "Same, tower hardware at Chinese cost"),
] if n in C) + "</tbody></table>"
T["design_peak"] = design_table([
    (DIESEL, "Diesel-backed plant: one LM6000, 8 h of fuel in reserve"),
    (DPEAK, "Diesel-backed plant plus a contracted 40 MW block, 18:00 to 22:00 every day"),
    (DIESEL2, "Diesel-backed plant with two LM6000 units, re-optimised around both"),
    (REF, "Hydrogen plant: one LM6000, 8 h of fuel in reserve"),
    ("F_peak_block", "Hydrogen plant plus a contracted 40 MW block, 18:00 to 22:00 every day"),
    ("F_two_turbines", "Hydrogen plant with two LM6000 units (100 MW of reserve)"),
    (REF09, "Hydrogen plant, sized on 2009 only"),
    ("S_reserve_24h", "24 h of fuel in reserve (sized on 2009 only)"),
    ("S_gt_combined_cycle", "Combined-cycle turbine (sized on 2009 only)"),
], year_only=(REF09,))
T["design_h2"] = design_table([
    (PUMP, "Egyptian pump price, 0.37 USD/L (hydrogen 1.24 USD/kg)"),
    (NOSALE, "No hydrogen buyer at all"),
    (REF, "Central case, 0.65 USD/L (2.17 USD/kg at the gate)"),
    (FREE, "0.65 USD/L, no turbine required"),
    (HI5, "0.80 USD/L (2.67 USD/kg), buyer takes at most 5,000 t a year"),
    (HI, "0.80 USD/L (2.67 USD/kg), no limit on volume"),
    (HIF, "0.80 USD/L, no turbine required"),
    (D100, "1.00 USD/L (3.34 USD/kg)"),
    (D100F, "1.00 USD/L, no turbine required"),
])
T["design_store"] = design_table([
    (REF, "Steel tubes, 830 USD per usable kg (base)"),
    (L500, "Buried pipe, 500 USD/kg"),
    (L300, "300 USD/kg"),
    (CAV, "Lined rock cavern, 100 USD/kg"),
    (CAV_NS, "Lined rock cavern, no hydrogen buyer"),
    (DIESEL, "No hydrogen: one LM6000 on diesel bought at 0.65 USD/L"),
    (DIESEL2, "No hydrogen: two LM6000 on diesel bought at 0.65 USD/L"),
    (DIESELP, "No hydrogen: one LM6000 on diesel at the pump price, 0.37 USD/L"),
    (HYB, "One LM6000 on diesel, optimiser free to add an electrolyser"),
    (DUAL, "A limit: hydrogen stored at the cost of a diesel tank, 5 USD/kg"),
])

NS500, DUAL_NS_ = "L_lean_500_no_sales_robust", "L_dual_fuel_no_sales_robust"
T["design_concept"] = design_table([
    (NOSALE, "Hydrogen kept in steel tubes, 830 USD/kg"),
    (NS500, "Buried pipe, 500 USD/kg"),
    (CAV_NS, "Lined rock cavern, 100 USD/kg"),
    (DUAL_NS_, "Storage at almost no cost, 5 USD/kg (a limit, not a real store)"),
    (CAV, "For comparison: rock cavern with a hydrogen buyer"),
    (DIESEL, "For comparison: the same turbine on diesel"),
])

BM_SHORT = {"Grid cost of supply (subsidised gas)": "Subsidised grid", "CCGT on imported LNG": "CCGT on LNG",
            "Thermal fleet at LNG parity": "Fleet at LNG parity", "Diesel genset, Egyptian pump price": "Diesel genset, pump price",
            "Diesel genset, import-parity diesel": "Diesel genset, import parity"}


def irr_rows():
    out = []
    for name in (DIESEL, REF, CAV, PVB, FREE, HIF, EXPORT):
        if name not in C:
            continue
        f = fin(name)
        cells = "".join(f"<td class=\"num key\">{pct(f['at_tariff'][k]['equity_irr'])}</td><td class=\"num\">{pct(f['at_tariff'][k]['project_irr'])}</td>" for k in IRR_BM)
        out.append(f"<tr><th scope=\"row\">{esc(LABEL[name])}</th><td class=\"num\">{kwh(f['tariff'])}</td>{cells}</tr>")
    head = ("<thead><tr><th rowspan=\"2\">Plant</th><th class=\"num\" rowspan=\"2\">Tariff for 14%<br>USD/kWh</th>"
            + "".join(f"<th class=\"num\" colspan=\"2\">{esc(BM_SHORT.get(k, k))}<br>USD {v / 1000:.3f}/kWh</th>" for k, v in IRR_BM.items())
            + "</tr><tr>" + "<th class=\"num\">Equity</th><th class=\"num\">Project</th>" * len(IRR_BM) + "</tr></thead>")
    return "<table class=\"wide irr\">" + head + "<tbody>" + "".join(out) + "</tbody></table>"


T["irr"] = irr_rows()


def bank_rows():
    out = []
    for name in (PVB, DIESEL, CAV, REF, FREE, HI5, HI, HIF, D100):
        if name not in C:
            continue
        f = fin(name)
        out.append(f"<tr><th scope=\"row\">{esc(LABEL.get(name, name))}</th><td class=\"num\">{pct(f['h2_share_y1'], 0)}</td>"
                   f"<td class=\"num\">{kwh(f['tariff'])}</td><td class=\"num\">{f['avg_dscr']:.2f}</td>"
                   f"<td class=\"num\">{f['avg_dscr_elec_only']:.2f}</td><td class=\"num\">{pct(f['bank_gearing'], 0)}</td>"
                   f"<td class=\"num key\">{kwh(f['bank_tariff'])}</td></tr>")
    head = ("<thead><tr><th>Plant</th><th class=\"num\">Hydrogen share<br>of revenue</th><th class=\"num\">Tariff with 70%<br>debt, USD/kWh</th>"
            "<th class=\"num\">Debt cover,<br>all revenue</th><th class=\"num\">Debt cover,<br>electricity only</th>"
            "<th class=\"num\">Debt lenders<br>would allow</th><th class=\"num\">Tariff with that<br>debt, USD/kWh</th></tr></thead>")
    return "<table class=\"wide irr\">" + head + "<tbody>" + "".join(out) + "</tbody></table>"


LABEL[HI5] = "Hydrogen at 0.80 USD/L parity, 5,000 t a year"
LABEL[D100] = "Hydrogen at 1.00 USD/L parity"
T["bank"] = bank_rows()

# ------------------------------------------------------------------------------------------------------------
# facts used in the text
# ------------------------------------------------------------------------------------------------------------
F = {}
KEYS = {REF: "rec", FREE: "free", PVB: "pvb", LIT: "lit", CSP: "csp", HYB: "hyb", HYB100: "hyb100", DUAL: "dual", DUAL_NS: "dual_ns", CAV: "cav", L300: "s300",
        L500: "pipe", CAV_NS: "cav_ns", NOSALE: "nosale", PUMP: "pump", PUMPF: "pumpf", HI: "hi", HIF: "hif", HI5: "hi5",
        D100: "d100", D100F: "d100f", EXPORT: "export", "L_lean_500_no_sales_robust": "pipe_ns", DIESEL: "dsl", DIESEL2: "dsl2", DIESELP: "dslp", DPEAK: "dpeak", REF09: "rec09", FREE09: "free09", PVB09: "pvb09",
        "F_peak_block": "peak", "F_two_turbines": "two", "E_one_tower_forced": "tower", "E_csp_china_cost": "china",
        "E_csp_china_cost_heater": "chinah", "E_csp_cost_x0.45": "csp45", "E_csp_cost_x0.35": "csp35",
        "X_tower_reserve_china": "xtower", "X_tower_reserve_sam": "xtower_sam",
        "R_pv_battery_unserved_0.005": "pvb995", "R_pv_battery_unserved_0.010": "pvb99", "R_pv_battery_unserved_0.050": "pvb95",
        "R_h2_unserved_0.005": "h2995", "D_csp_h2_95pct": "csp95", "B_pv_battery_95pct": "pvb95b",
        "S_ely_53p5": "ely535", "F_pv_only_electrolysis": "pvonly", "F_flat_h2_offtake": "flat", "S_bess_low": "bess_low",
        "S_bess_high": "bess_high", "S_gearing_50": "g50", "S_h2_price_flat": "h2flat", "S_pv_yield_m4": "pvm4",
        "S_pv_yield_m8": "pvm8", "S_reserve_24h": "res24", "S_gt_combined_cycle": "ccgt", "S_store_high": "store_high",
        "S_ely_low": "ely_low", "S_ely_high": "ely_high", "S_equity_11": "eq11", "S_equity_17": "eq17"}
# wind cases: rg = Ras Ghareb (salt cavern at 30 USD/kg unless named), bb = Benban (rock cavern at 100 USD/kg unless named)
KEYS.update({"W_rg_salt_robust": "rgs", "W_rg_salt_no_sales_robust": "rgs_ns", "W_rg_salt_no_wind_robust": "rgs_nw",
             "W_rg_salt_wind_only_robust": "rgs_wo", "W_rg_salt_d100_robust": "rgs100", "W_rg_diesel_robust": "rgd",
             "W_rg_pv_battery_robust": "rgpb", "W_rg_free_robust": "rgf", "W_rg_salt_w115_robust": "rgs115",
             "W_rg_salt_60_robust": "rgs60", "W_rg_salt_100_robust": "rgs_c100", "W_rg_salt_big_robust": "rgbig",
             "W_bb_cavern_robust": "bbw", "W_bb_cavern_no_sales_robust": "bbw_ns", "W_bb_diesel_robust": "bbwd",
             "W_bb_steel_robust": "bbws", "W_bb_pv_battery_robust": "bbwpb", "W_bb_cavern_w078_robust": "bbw078",
             "W_bb_cavern_w100_robust": "bbw100", "W_bb_cavern_w070_robust": "bbw070",
             # hydrogen sold under a daily contract
             "W_rg_salt_daily_robust": "rgdc", "W_rg_salt_daily5_robust": "rgdc5",
             "W_rg_salt_daily_d100_robust": "rgdc100", "W_bb_cavern_daily_robust": "bbwdc",
             "W_bb_cavern_daily10_robust": "bbwdc10", "L_lean_cavern_daily_robust": "cavdc"})
for nme, key in KEYS.items():
    if nme not in C:
        continue
    f, o, d = fin(nme), ops(nme), C[nme]["design"]
    F[f"{key}_tariff"] = n0(f["tariff"])
    F[f"{key}_tariff_kwh"] = kwh(f["tariff"])
    F[f"{key}_flat"] = n0(f["tariff_flat"])
    F[f"{key}_flat_kwh"] = kwh(f["tariff_flat"])
    F[f"{key}_lcoe"] = n0(f["lcoe"])
    F[f"{key}_lcoe_kwh"] = kwh(f["lcoe"])
    F[f"{key}_lcoe_flat_kwh"] = kwh(f["lcoe_flat"])
    F[f"{key}_lcoe_noh2_kwh"] = kwh(f["lcoe_no_h2"])
    F[f"{key}_bank"] = n0(f["bank_tariff"])
    F[f"{key}_bank_gearing"] = pct(f["bank_gearing"], 0)
    F[f"{key}_capex_m"] = n0(f["capex_total"] / 1e6)
    F[f"{key}_capex_bn"] = f"{f['capex_total'] / 1e9:.2f}"
    F[f"{key}_capex_per_kw"] = n0(f["capex_total"] / 100e3)
    F[f"{key}_project_irr"] = pct(f["project_irr_at_hurdle"])
    F[f"{key}_min_dscr"] = f"{f['min_dscr']:.2f}"
    F[f"{key}_equity_m"] = n0(f["equity"] / 1e6)
    F[f"{key}_debt_m"] = n0(f["debt"] / 1e6)
    F[f"{key}_h2_share"] = pct(f["h2_share_y1"], 0)
    F[f"{key}_h2_rev_m"] = n0(f["h2_revenue_y1"] / 1e6)
    F[f"{key}_gt_hours"] = n0(o["gt_hours"])
    F[f"{key}_gt_gwh"] = f"{o['gt_mwh'] / 1e3:.1f}"
    F[f"{key}_gt_share"] = pct(o["gt_mwh"] / o["load_mwh"], 1)
    F[f"{key}_h2_kt"] = f"{o['h2_sold_t'] / 1000:.1f}"
    F[f"{key}_h2_t"] = n0(round(o["h2_sold_t"], -2))
    F[f"{key}_pv"] = n0(d["pv_mwac"])
    F[f"{key}_pv_dc"] = n0(d["pv_mwac"] * 1.25)
    F[f"{key}_bess_mw"] = n0(d["bess_mw"])
    F[f"{key}_bess_mwh"] = n0(d["bess_mwh"])
    F[f"{key}_bess_h"] = f"{d['bess_mwh'] / d['bess_mw']:.1f}" if d["bess_mw"] > 1 else "0"
    F[f"{key}_ely"] = n0(d["ely_mw"])
    F[f"{key}_store"] = n0(d["h2_store_t"])
    F[f"{key}_store_h"] = n0(d["h2_store_t"] * 1000 / KG_MWH / 50) if d["gt_mw_iso"] > 1 else "0"
    F[f"{key}_units"] = n0(d["gt_mw_iso"] / 50)
    F[f"{key}_curtail_pct"] = pct(o["pv_curtailed_mwh"] / max(o["pv_avail_mwh"], 1.0), 0)
    F[f"{key}_pv_gwh"] = n0(o["pv_avail_mwh"] / 1e3)
    F[f"{key}_cycles"] = n0(o["bess_cycles"])
    F[f"{key}_ely_hours"] = n0(round(o["ely_hours_fl"], -1))
    F[f"{key}_h2_prod_t"] = n0(round(o.get("h2_prod_t", 0.0), -1))
    F[f"{key}_ely_x"] = f"{d['ely_mw']:.0f}" if d["ely_mw"] >= 9.5 else f"{d['ely_mw']:.1f}"
    F[f"{key}_litres_m"] = f"{o['gt_mwh'] * KG_MWH * L_PER_KG / 1e6:.1f}"
    F[f"{key}_gt_starts"] = n0(o.get("gt_starts", 0))
    F[f"{key}_solar_share"] = pct(1 - o["gt_mwh"] / o["load_mwh"], 1)
    F[f"{key}_wind"] = n0(d.get("wind_mw", 0.0))
    F[f"{key}_tpd"] = f"{d.get('h2_sale_tpd', 0.0):.1f}"
    F[f"{key}_burn_kt"] = f"{o.get('h2_to_gt_t', 0.0) / 1000:.1f}"
    F[f"{key}_h2_made_kt"] = f"{o.get('h2_prod_t', 0.0) / 1000:.1f}"
    if d.get("wind_mw", 0.0) > 0.5:
        F[f"{key}_wind_gwh"] = n0(o.get("wind_used_mwh", 0.0) / 1e3)
        F[f"{key}_wind_curtail_pct"] = pct(o.get("wind_curtailed_mwh", 0.0) / max(o.get("wind_avail_mwh", 0.0), 1.0), 0)
    for k, lab in (("CCGT on imported LNG", "lng"), ("Thermal fleet at LNG parity", "fleet"),
                   ("Diesel genset, import-parity diesel", "genset_ip")):
        F[f"{key}_eq_{lab}"] = pct(f["at_tariff"][k]["equity_irr"])
        F[f"{key}_pr_{lab}"] = pct(f["at_tariff"][k]["project_irr"])
for k, lab in (("CCGT on imported LNG", "lng"), ("Thermal fleet at LNG parity", "fleet"),
               ("Grid cost of supply (subsidised gas)", "grid"), ("Diesel genset, Egyptian pump price", "genset"),
               ("Diesel genset, import-parity diesel", "genset_ip")):
    F[f"bm_{lab}"] = n0(BM[k] if k in BM else BMS[k])


def delta(a, b, mean=True):
    return fin(a, mean)["tariff"] - fin(b, mean)["tariff"]


def signed(x):
    return ("+" if x >= 0 else "−") + n0(abs(x))


F["turbine_premium"] = n0(delta(REF, PVB))
F["turbine_premium_signed"] = signed(delta(REF, PVB))
F["dual_saving"] = n0(-delta(DUAL, PVB)) if DUAL in C else "??"
F["dual_saving_pct"] = pct(-delta(DUAL, PVB) / fin(PVB)["tariff"], 0) if DUAL in C else "??"
F["two_premium"] = n0(delta("F_two_turbines", REF)) if "F_two_turbines" in C else "??"
for nme, key in (("S_ely_53p5", "ely535"), ("S_reserve_24h", "res24"), ("S_gt_combined_cycle", "ccgt"), ("S_h2_price_flat", "h2flat"),
                 ("S_pv_yield_m4", "pvm4"), ("S_pv_yield_m8", "pvm8"), ("S_gearing_50", "g50"), ("E_one_tower_forced", "tower"),
                 ("F_pv_only_electrolysis", "pvonly"), ("F_flat_h2_offtake", "flat"), ("S_store_high", "store_high")):
    if nme in C:
        F[f"{key}_delta"] = signed(C[nme]["fin"]["tariff"] - base_t)
        F[f"{key}_delta_abs"] = f"{abs(C[nme]['fin']['tariff'] - base_t):.1f}"
        F[f"{key}_delta_n0"] = n0(abs(C[nme]['fin']['tariff'] - base_t))
if "F_peak_block" in C:
    pk, bs = fin("F_peak_block"), fin(REF)
    extra_e = pk["energy_mwh"] - bs["energy_mwh"]
    F["peak_block_cost"] = n0((pk["tariff"] * pk["energy_mwh"] - bs["tariff"] * bs["energy_mwh"]) / extra_e)
    F["peak_block_gwh"] = n0(extra_e / 1e3)
    F["peak_block_capex_m"] = n0((pk["capex_total"] - bs["capex_total"]) / 1e6)
if DPEAK in C and DIESEL in C:           # the same block on the diesel-backed plant
    pk, bs = fin(DPEAK), fin(DIESEL)
    extra_e = pk["energy_mwh"] - bs["energy_mwh"]
    F["dpeak_block_cost"] = n0((pk["tariff"] * pk["energy_mwh"] - bs["tariff"] * bs["energy_mwh"]) / extra_e)
    F["dpeak_block_capex_m"] = n0((pk["capex_total"] - bs["capex_total"]) / 1e6)
if "dispatch" in D:
    F["stress_gt_to_bat_h"] = n0(D["dispatch"]["stress"]["gt_to_bat_h"])
    F["stress_gt_to_bat_mwh"] = n0(round(D["dispatch"]["stress"]["gt_to_bat_mwh"], -1))
if DIESEL in C:
    F["dsl_bess_high_fixed"] = n0(S.get("diesel_fixed", {}).get(DIESEL, {}).get("S_bess_high", float("nan")))
    F["dsl_bess_kwh_allin"] = n0(C[DIESEL]["fin"]["capex"]["Battery"] / (C[DIESEL]["design"]["bess_mwh"] * 1000.0))
F["h2_price"] = f"{S['base']['h2_price_per_kg']:.2f}"
F["diesel"] = f"{S['base']['diesel']:.2f}"
F["gt_kg_mwh"] = n0(KG_MWH)
F["gt_fuel_cost"] = n0(KG_MWH * S["base"]["h2_price_per_kg"])
F["wacc"] = pct(S["base"]["wacc"])
F["flat_factor"] = f"{S['base']['flat_factor']:.2f}"
F["rev_share"] = pct(S["base"]["revenue_share_elec"], 1)
F["rec09_tariff_design"] = n0(base_t)


def vstat(key):
    ys = years(key)
    if not ys:
        return None
    return dict(n=len(ys), min_served=min(y["served_frac"] for y in ys), short_h=sum(y["hours_short"] for y in ys),
                unserved=sum(y["unserved_mwh"] for y in ys), gt_mean=sum(y["gt_mwh"] for y in ys) / len(ys),
                gt_h_mean=sum(y["gt_hours"] for y in ys) / len(ys), gt_h_max=max(y["gt_hours"] for y in ys),
                gt_h_min=min(y["gt_hours"] for y in ys), gt_years=sum(1 for y in ys if y["gt_hours"] >= 1),
                h2_mean=sum(y["h2_sold_t"] for y in ys) / len(ys), h2_min=min(y["h2_sold_t"] for y in ys),
                h2_max=max(y["h2_sold_t"] for y in ys), years_short=sum(1 for y in ys if y["hours_short"] > 0))


for nme, key in KEYS.items():
    for src in ("pvgis", "nasa"):
        st_ = vstat(f"{nme}|{src}")
        if not st_:
            continue
        lab = f"v_{key}" + ("_nasa" if src == "nasa" else "")
        F[f"{lab}_n"] = str(st_["n"])
        F[f"{lab}_short_h"] = n0(st_["short_h"])
        F[f"{lab}_years_short"] = str(st_["years_short"])
        F[f"{lab}_unserved"] = n0(st_["unserved"])
        F[f"{lab}_min_served"] = f"{100 * st_['min_served']:.2f}%"
        F[f"{lab}_unserved_pct"] = pct(st_["unserved"] / (876000.0 * st_["n"]), 2)
        F[f"{lab}_gt_h_mean"] = n0(st_["gt_h_mean"])
        F[f"{lab}_gt_h_max"] = n0(st_["gt_h_max"])
        F[f"{lab}_gt_h_min"] = n0(st_["gt_h_min"])
        F[f"{lab}_gt_years"] = str(st_["gt_years"])
        F[f"{lab}_h2_min"] = n0(round(st_["h2_min"], -2))
        F[f"{lab}_h2_max"] = n0(round(st_["h2_max"], -2))
        F[f"{lab}_h2_mean"] = n0(round(st_["h2_mean"], -2))


def yrs(name):
    ys = sorted(C[name].get("sizing_years") or [S["meta"]["design_year"]])
    return ", ".join(str(y) for y in ys[:-1]) + (" and " if len(ys) > 1 else "") + str(ys[-1])


for nme, key in KEYS.items():
    if nme in C:
        F[f"{key}_sizing_years"] = yrs(nme)

# equipment-outage check (verify/outage/outage_check.py)
OUT = os.path.join(HERE, "verify", "outage", "outage_summary.json")
if os.path.exists(OUT):
    oj = json.load(open(OUT))
    for case, ck in ((REF, "out"), (PVB, "outpvb"), (DIESEL, "outdsl"), (CAV, "outcav")):
        for v, key in (("as designed", "base"), ("battery 10% unavailable", "b10"), ("battery 5% unavailable", "b5"),
                       ("PV 5% unavailable", "pv5"), ("PV 5% and battery 5% unavailable", "both"), ("turbine unavailable", "gt")):
            o = oj.get(f"{case}|{v}")
            if o:
                F[f"{ck}_{key}_short_h"] = n0(o["hours_short"])
                F[f"{ck}_{key}_years_short"] = str(o["years_short"])
                F[f"{ck}_{key}_unserved"] = n0(o["unserved_mwh"])
                F[f"{ck}_{key}_gt_h"] = n0(o["gt_hours_mean"])
                F[f"{ck}_{key}_gt_h_max"] = n0(o["gt_hours_max"])
                F[f"{ck}_{key}_h2_kt"] = f"{o['h2_sold_t_mean'] / 1000:.1f}"
                F[f"{ck}_{key}_unserved_pct"] = pct(o["unserved_mwh"] / (876000.0 * 19), 1 if o["unserved_mwh"] > 8e4 else 2)
# further re-dispatch checks (verify/outage/extra_checks.py): two-unit plant with one unit out; 48 MW site rating
XC = os.path.join(HERE, "verify", "outage", "extra_checks.json")
XC = json.load(open(XC)) if os.path.exists(XC) else {}
for _k, _lab in (("two_units_one_out", "x2out"), ("one_unit_48mw_reserve_held", "x48"), ("one_unit_48mw_reserve_usable", "x48u")):
    _o = XC.get(_k)
    if _o:
        F[f"{_lab}_short_h"] = n0(_o["hours_short"])
        F[f"{_lab}_years_short"] = str(_o["years_short"])
        F[f"{_lab}_mwh"] = n0(_o["unserved_mwh"])
        F[f"{_lab}_worst_year"] = str(_o["worst_year"])
        F[f"{_lab}_worst_mwh"] = n0(_o["worst_year_unserved_mwh"])
# the 19 weather years run as one continuous sequence, stores carried over each year boundary (verify/chain)
CH = {}
for _n, _lab in ((CAV, "cav"), (CAV_NS, "cav_ns"), (REF, "rec"), (NOSALE, "nosale"), (L500, "pipe"),
                 ("L_lean_500_no_sales_robust", "pipe_ns"), (DIESEL, "dsl")):
    _p = os.path.join(HERE, "verify", "chain", f"chained_{_n}.json")
    if os.path.exists(_p):
        _o = json.load(open(_p))
        if "years" in _o and len(_o["years"]) == len(S["meta"]["years"]):
            CH[_lab] = _o
            F[f"ch_{_lab}_short_h"] = n0(_o["hours_short"])
            F[f"ch_{_lab}_years_short"] = str(_o["years_short"])
            F[f"ch_{_lab}_mwh"] = n0(_o["unserved_mwh"])
            F[f"ch_{_lab}_min_served"] = f"{100 * _o['min_served']:.2f}%"
# the same designs on 18 July-to-June years, so that each winter is run as one season (verify/chain/winter_years.py)
WY = {}
for _n, _lab in ((CAV, "cav"), (CAV_NS, "cav_ns"), (REF, "rec")):
    _p = os.path.join(HERE, "verify", "chain", f"winter_{_n}.json")
    if os.path.exists(_p):
        _o = json.load(open(_p))
        if _o.get("windows") == len(S["meta"]["years"]) - 1:
            WY[_lab] = _o
            F[f"wy_{_lab}_short_h"] = n0(_o["hours_short"])
            F[f"wy_{_lab}_windows_short"] = str(_o["windows_short"])
            F[f"wy_{_lab}_mwh"] = n0(_o["unserved_mwh"])
# operation on a solar forecast instead of perfect foresight (verify/lean_rules/forecast_rule.py)
def frule(case, H, skill, margin, buf):
    p_ = os.path.join(HERE, "verify", "lean_rules", f"forecast_{case}_h{H}_s{skill}_m{margin}_b{buf:.0f}.json")
    return json.load(open(p_)) if os.path.exists(p_) else None


FR = {"perfect": frule(DIESEL, 72, 1.0, 0.15, 0), "s09": frule(DIESEL, 48, 0.9, 0.15, 100), "s08": frule(DIESEL, 48, 0.8, 0.15, 300),
      "s06": frule(DIESEL, 48, 0.6, 0.15, 500), "clock": frule(DIESEL, 48, 0.0, 0.15, 500),
      "two_clock": frule(DIESEL2, 48, 0.0, 0.15, 100), "two_s08": frule(DIESEL2, 48, 0.8, 0.15, 100)}
for k, r in FR.items():
    if r:
        base_case = DIESEL2 if k.startswith("two") else DIESEL
        lp_mwh = ops(base_case)["gt_mwh"]
        F[f"fr_{k}_short_h"] = n0(r["total_hours_short"])
        F[f"fr_{k}_years_short"] = str(r["years_short"])
        F[f"fr_{k}_min_served"] = f"{100 * r['min_served']:.2f}%"
        F[f"fr_{k}_gt_h"] = n0(r["mean_gt_hours"])
        F[f"fr_{k}_fuel_pct"] = f"{100 * (r['mean_gt_mwh'] / lp_mwh - 1):.0f}%"
        F[f"fr_{k}_fuel_cost"] = f"{(r['mean_gt_mwh'] - lp_mwh) * KG_MWH * L_PER_KG * S['base']['diesel'] / ops(base_case)['load_mwh']:.1f}"
# ------------------------------------------------------------------------------------------------------------
# paragraphs whose wording depends on which way the numbers fell
# ------------------------------------------------------------------------------------------------------------
_UNFILLED = set()


class _Safe(dict):
    def __missing__(self, k):
        _UNFILLED.add(k)
        return "??"


def tar(n, mean=True):
    return fin(n, mean)["tariff"] if n in C else float("nan")


def P(key, text):
    """Fill {name} fields in a paragraph from the fact table."""
    F[key] = text.format_map(_Safe(F))


M_ = S.get("turbine_months", {})
flat = S["base"]["flat_factor"]
F["flat_pct"] = f"{100 * (flat - 1):.0f}%"
F["bm_lng_kwh"], F["bm_fleet_kwh"] = kwh(BM["CCGT on imported LNG"]), kwh(BM["Thermal fleet at LNG parity"])
F["h2_gain"] = n0(tar(PVB) - tar(FREE))                    # an electrolyser on the surplus, no turbine
F["h2_turbine_cost"] = n0(tar(REF) - tar(FREE))            # forcing the hydrogen turbine and its store on top
F["dsl_saving"] = n0(tar(PVB) - tar(DIESEL))
F["dsl_saving_pct"] = pct((tar(PVB) - tar(DIESEL)) / tar(PVB), 0) if DIESEL in C else "??"
F["dsl_days"] = n0(M_.get("days", float("nan"))) if M_ else "??"
F["dsl_longest"] = str(M_.get("longest_run_h", "??"))
F["dsl_winter_share"] = pct(sum(M_["hours"][m] for m in (10, 11, 0, 1)) / sum(M_["hours"]), 0) if M_ else "??"
F["dsl_dawn_share"] = pct(sum(M_["by_hour"][3:8]) / sum(M_["by_hour"]), 0) if M_ else "??"
F["lit_ratio"] = f"{tar(LIT) / tar(PVB09 if PVB09 in C else PVB, False):.1f}"
F["csp_ratio"] = f"{tar(CSP) / tar(PVB09 if PVB09 in C else PVB, False):.1f}"
F["dsl_fuel_m"] = n0(ops(DIESEL)["gt_mwh"] * KG_MWH * L_PER_KG * S["base"]["diesel"] / 1e6) if DIESEL in C else "??"
if CSP in C:
    dcsp = C[CSP]["design"]
    pb = max(dcsp["pb_mwt"], 1e-9)
    F["csp_sm"], F["csp_tes_h"] = f"{dcsp['csp_field_mwt'] / pb:.1f}", n0(dcsp["tes_mwht"] / pb)
    F["csp_mwe"] = n0(dcsp["pb_mwt"] * PB_EFF)

F["spot_ccgt_kwh"] = kwh(S["spot"]["benchmarks"]["CCGT on imported LNG"]) if S.get("spot") else "??"
P("lede_1", "A solar plant at Benban can hold a flat 100 MW around the clock. The lowest-cost design is "
  "{dsl_pv} MW of PV, a {dsl_bess_mwh} MWh battery and one LM6000 turbine that burns diesel before dawn on winter and "
  "dust-spell nights, for {dsl_gt_share} of the energy. It needs USD {dsl_tariff_kwh} per kWh in 2026 prices for a 14% "
  "equity return. Power from imported LNG costs Egypt USD {bm_lng_kwh} at long-run gas prices and about USD "
  "{spot_ccgt_kwh} at late-2026 prices.")
_hyb_gain = tar(DIESEL) - tar(HYB) if HYB in C else float("nan")
_hyb100_gain = (tar("L_diesel_turbine_d100_robust") - tar(HYB100)
                if HYB100 in C and "L_diesel_turbine_d100_robust" in C else float("nan"))
F["hyb100_gain"] = n0(_hyb100_gain) if _hyb100_gain == _hyb100_gain else "??"
P("lede_2", "The plant can also run with no diesel, the same turbine burning hydrogen made from the plant's surplus. With "
  "the hydrogen kept in steel tubes the price rises to USD {rec_tariff_kwh} per kWh: the store is too costly to hold "
  "much, so the PV and battery grow to {rec_pv} MW and {rec_bess_mwh} MWh and the turbine runs only {v_rec_gt_h_mean} "
  "hours a year. With a rock-cavern store, which is not yet proven at this scale, it is USD {cav_tariff_kwh}, the "
  "long-run cost of LNG power. Hydrogen is sold at the energy price of imported diesel, what the state pays before it "
  "subsidises the pump price: USD {h2_price} per kg at a long-run import price of USD {diesel} a litre. Sold to a signed buyer it takes USD {h2_gain} per MWh off a "
  "PV-and-battery plant with no turbine. "
  + ("On the diesel-backed plant an electrolyser only pays for itself at that price"
     if _hyb_gain < 0.5 else f"On the diesel-backed plant an electrolyser saves USD {_hyb_gain:.1f} per MWh at that price")
  + (" and saves about USD {hyb100_gain} per MWh at late-2026 prices. " if _hyb100_gain > 0.5 else ". ") +
  "A solar tower costs {csp_ratio} times as much as PV with batteries at this site.")
F["dsl2_premium"] = n0(tar(DIESEL2) - tar(DIESEL)) if DIESEL2 in C and DIESEL in C else "??"
if DIESEL2 in C:     # output above one unit's 50 MW needs the second: a lower bound on hours with both units running
    _o2 = ops(DIESEL2)
    F["dsl2_both_h"] = n0(math.floor(max(0.0, (_o2["gt_mwh"] - 50.0 * _o2["gt_hours"]) / 50.0) / 10.0) * 10)
_sp = S.get("diesel_fixed", {}).get(DIESEL, {}).get("spare_unit")
if _sp:        # a second LM6000 held purely as a spare on the one-turbine plant
    F["dsl_spare_tariff"] = f"{_sp['tariff']:.1f}"
    F["dsl_spare_tariff_kwh"] = kwh(_sp["tariff"])
    F["dsl_spare_capex_m"] = n0(_sp["capex_total"] / 1e6)
    F["dsl_spare_premium"] = n0(_sp["tariff"] - tar(DIESEL))
def _per_point(lo, hi, span):
    """Tariff change per percentage point of a financing input, as a share of the base tariff."""
    if lo in C and hi in C:
        return pct((C[hi]["fin"]["tariff"] - C[lo]["fin"]["tariff"]) / span / base_t, 0)
    return "??"


F["debt_pt_pct"] = _per_point("S_debt_6", "S_debt_9", 3.0)
F["eq_pt_pct"] = _per_point("S_equity_11", "S_equity_17", 6.0)
for _k, _n in (("dsl", DIESEL), ("rec", REF)):          # PV and battery per firm kW, to set against published projects
    if _n in C:
        _d = C[_n]["design"]
        F[_k + "_kwdc_per_kw"] = f"{_d['pv_mwac'] * 1.25 / 100.0:.1f}"
        F[_k + "_kwh_per_kw"] = n0(_d["bess_mwh"] / 100.0)
P("plant_paragraph", "Build PV, a battery and one dual-fuel LM6000. The battery carries ordinary nights. The turbine runs "
  "on about {dsl_days} days a year, {v_dsl_gt_h_mean} hours in all, when the battery would otherwise empty before sunrise. "
  "On diesel it burns {dsl_litres_m} million litres a year, and {dsl_solar_share} of the energy is still solar. A second "
  "LM6000 held as a spare covers a failure of the first and brings the turbine capacity to 100 MW for peaks; it adds "
  "about USD {dsl_spare_premium} per MWh"
  + (", which takes the tariff to USD {dsl_spare_tariff_kwh} per kWh, just above the long-run cost of LNG power. "
     if _sp and 0.5 <= _sp["tariff"] - BM["CCGT on imported LNG"] < 3.0 else ". ") +
  "The electrolyser and hydrogen store can follow once a hydrogen buyer has signed and bulk storage is "
  "available; the turbine then moves from diesel to hydrogen.")
P("result_2", "<strong>A turbine for the worst nights nearly halves the solar plant.</strong> Without one, PV and battery "
  "must cover the worst week in 19 years and need {pvb_pv} MW and {pvb_bess_mwh} MWh. With one LM6000 on diesel they need "
  "{dsl_pv} MW and {dsl_bess_mwh} MWh, and the tariff falls from USD {pvb_tariff_kwh} to {dsl_tariff_kwh} per kWh.")
P("result_3", "<strong>Hydrogen is worth selling but costly to keep.</strong> An electrolyser on the surplus, selling at USD "
  "{h2_price}/kg, takes USD {h2_gain} per MWh off the PV-and-battery tariff. Keeping hydrogen for the turbine in steel "
  "tubes costs more than the PV and battery it would save, so the hydrogen-fuelled turbine runs only {v_rec_gt_h_mean} "
  "hours a year and adds USD {h2_turbine_cost} per MWh.")
_spot_ccgt = S["spot"]["benchmarks"]["CCGT on imported LNG"] if S.get("spot") else float("nan")
_with_bess = [n for n, _ in main_rows if n in C and C[n]["design"]["bess_mwh"] > 1]
_bess_all_below_spot = bool(_with_bess) and max(tar(n) for n in _with_bess) < _spot_ccgt and min(tar(CSP), tar(LIT)) > _spot_ccgt
F["ladder_title"] = ("With diesel backup, firm solar undercuts the full cost of LNG power at long-run gas prices; at late-2026 prices every PV-and-battery plant does"
                     if tar(DIESEL) < BM["CCGT on imported LNG"] and _bess_all_below_spot
                     else "Where each plant option sits against the cost of existing firm power")
_bp = []
if DIESEL in C:
    _bp.append("The diesel-backed plant, at USD {dsl_tariff} per MWh, costs " + (
        "less than the full cost of power from an efficient combined cycle on imported LNG" if tar(DIESEL) < BM["CCGT on imported LNG"]
        else "less than the thermal fleet at LNG parity but more than an efficient combined cycle on LNG") +
        ". Paid the LNG combined-cycle cost it returns {dsl_eq_lng} on equity; paid the fleet cost, {dsl_eq_fleet}.")
    # the benchmarks carry a non-fuel adder (13 USD/MWh for the combined cycle, 15 for the fleet, see params.py); where
    # spare capacity exists the saving is fuel alone
    _fo_cc, _fo_fl = BM["CCGT on imported LNG"] - 13.0, BM["Thermal fleet at LNG parity"] - 15.0
    _eq80 = next((p["equity_irr"] for p in S["irr_curves"].get(DIESEL, []) if abs(p["tariff"] - _fo_cc) < 0.01), None)
    F["bm_lng_fuel"], F["bm_fleet_fuel"] = n0(_fo_cc), n0(_fo_fl)
    _bp.append("These benchmarks include USD 13 to 15 per MWh of non-fuel cost. Egypt has spare generating capacity, so "
               "new firm solar may save fuel only. Against the LNG fuel alone, USD {bm_lng_fuel} per MWh for the combined "
               f"cycle and {{bm_fleet_fuel}} for the fleet, the diesel-backed plant is USD {abs(tar(DIESEL) - _fo_cc):.0f} "
               + ("dearer" if tar(DIESEL) > _fo_cc else "cheaper") + f" than the first and USD {_fo_fl - tar(DIESEL):.0f} cheaper than the second"
               + (f", and returns {pct(_eq80)} on equity if paid USD {{bm_lng_fuel}}." if _eq80 is not None else "."))
if CAV in C:
    _bp.append("The hydrogen plant with a rock-cavern store needs USD {cav_tariff}, "
               + ("the same as" if abs(tar(CAV) - BM["CCGT on imported LNG"]) < 1.5 else
                  "below" if tar(CAV) < BM["CCGT on imported LNG"] else "above") + " the LNG combined cycle.")
_bp.append("PV and battery with no turbine, with or without an electrolyser selling hydrogen, and the hydrogen plant "
           "with a steel-tube store need USD {free_tariff} to {rec_tariff} per MWh. That is "
           + ("about the cost of the thermal fleet at long-run LNG prices" if abs(tar(REF) - 120) < 12 else "above the thermal fleet at long-run LNG prices")
           + ", below diesel generation at import-parity diesel, and above an efficient LNG combined cycle.")
_bp.append("The regulated USD {bm_grid} is not the comparison: it rests on gas sold to power stations at USD 4 per MMBtu, "
           "a third of its import cost, and the state pays the difference.")
P("benchmark_paragraph", " ".join(_bp))

# the same comparison at late-2026 spot fuel prices
DSL100, CAV100, DUAL100 = "L_diesel_turbine_d100_robust", "L_lean_cavern_d100_robust", "L_dual_fuel_d100_robust"
SPOT_PAIRS = [(DIESEL, DSL100, "Diesel-backed plant: PV + battery + one LM6000 on diesel"),
              (CAV, CAV100, "Hydrogen plant with a rock-cavern store"),
              (REF, D100, "Hydrogen plant with a steel-tube store"),
              (FREE, D100F, "PV + battery + electrolyser, no turbine"),
              (HYB, HYB100, "Diesel-backed plant, optimiser free to add an electrolyser"),
              (PVB, PVB, "PV + battery only")]
if SPOT:
    sb = SPOT["benchmarks"]
    F["spot_ccgt"], F["spot_fleet"], F["spot_genset"] = n0(sb["CCGT on imported LNG"]), n0(sb["Thermal fleet at LNG parity"]), n0(sb["Diesel genset, import-parity diesel"])
    F["spot_ccgt_kwh"] = kwh(sb["CCGT on imported LNG"])
    F["spot_h2"] = f"{SPOT['diesel'] * L_PER_KG:.2f}"
    rows_ = []
    for a_, b_, lab in SPOT_PAIRS:
        if a_ not in C:
            continue
        hb_ = b_ in C and b_ in SPOT["irr"]
        e_lr = fin(a_)["at_tariff"]["CCGT on imported LNG"]["equity_irr"]
        e_sp = SPOT["irr"][b_]["CCGT on imported LNG"]["equity_irr"] if hb_ else None
        dd = C[b_]["design"] if hb_ else None
        rows_.append(f"<tr><th scope=\"row\">{esc(lab)}</th><td class=\"num\">{kwh(tar(a_))}</td><td class=\"num key\">{pct(e_lr)}</td>"
                     + (f"<td class=\"num\">{dd['pv_mwac']:,.0f} / {dd['bess_mwh']:,.0f} / {dd['ely_mw']:,.0f}</td>"
                        f"<td class=\"num\">{ops(b_)['h2_sold_t'] / 1000:,.1f}</td><td class=\"num\">{kwh(tar(b_))}</td>"
                        f"<td class=\"num key\">{pct(e_sp)}</td>" if hb_ else "<td class=\"num\">not run</td>" * 4) + "</tr>")
    T["spot"] = ("<table class=\"wide\"><thead><tr><th rowspan=\"2\">Plant</th><th class=\"num\" colspan=\"2\">Long-run fuel prices<br>diesel 0.65 USD/L, LNG 12.5</th>"
                 "<th class=\"num\" colspan=\"4\">Late-2026 fuel prices<br>diesel 1.00 USD/L, LNG 29</th></tr>"
                 "<tr><th class=\"num\">Tariff for 14%<br>USD/kWh</th><th class=\"num\">Equity IRR if paid<br>LNG power cost, " + kwh(BM["CCGT on imported LNG"]) + "</th>"
                 "<th class=\"num\">PV MW / battery MWh<br>/ electrolyser MW</th><th class=\"num\">H2 sold<br>kt/yr</th>"
                 "<th class=\"num\">Tariff for 14%<br>USD/kWh</th><th class=\"num\">Equity IRR if paid<br>LNG power cost, " + kwh(sb["CCGT on imported LNG"]) + "</th></tr></thead><tbody>"
                 + "".join(rows_) + "</tbody></table>")
    for key, n_ in (("dsl100", DSL100), ("cav100", CAV100), ("dual100", DUAL100), ("hyb100", HYB100)):
        if n_ in C:
            F[f"{key}_tariff"], F[f"{key}_tariff_kwh"] = n0(tar(n_)), kwh(tar(n_))
            F[f"{key}_ely"], F[f"{key}_h2_kt"] = n0(C[n_]["design"]["ely_mw"]), f"{ops(n_)['h2_sold_t'] / 1000:.1f}"
            if n_ in SPOT["irr"]:
                F[f"{key}_eq_spot"] = pct(SPOT["irr"][n_]["CCGT on imported LNG"]["equity_irr"])
    if DIESEL in SPOT["irr"]:
        F["dsl_eq_spot"] = pct(SPOT["irr"][DIESEL]["CCGT on imported LNG"]["equity_irr"])
P("spot_paragraph", "Fuel prices rose sharply during 2026. On 1 December Brent crude was USD 98 a barrel and diesel on the US "
  "Gulf Coast USD 0.99 a litre. LNG in Asia averaged USD 29 per MMBtu in October, against 17 in June. The benchmarks "
  "above use long-run levels: LNG at USD 12.5 and import-parity diesel at USD 0.65 a litre. At the late-2026 prices a "
  "combined cycle on LNG costs about USD {spot_ccgt} per MWh, the thermal fleet USD {spot_fleet} and a diesel genset USD "
  "{spot_genset}. The diesel-backed plant moves only to USD {dsl100_tariff}, because fuel is {dsl_gt_share} of its "
  "energy. Hydrogen at diesel parity is then worth USD {spot_h2} per kg, and every plant that sells it gets cheaper."
  + (" At these prices every plant with a battery in the first table costs less than power from LNG; the tower alone "
     "and the original concept without a battery do not." if _bess_all_below_spot else ""))
P("why_battery_2", "A battery returns 86% of what it stores. With {pvb_bess_mwh} MWh of battery the same 100 MW is served "
  "with no turbine at all for USD {pvb_tariff} per MWh, less than half the cost of the original concept. The turbine "
  "earns its place only on the nights the battery cannot reach. Adding one LM6000 on diesel for those nights lets the "
  "battery shrink to {dsl_bess_mwh} MWh and the PV field to {dsl_pv} MW, and capital cost falls from USD {pvb_capex_bn} "
  "billion to {dsl_capex_bn} billion.")
P("operation_paragraph", "The charts show the diesel-backed plant hour by hour. Its {dsl_pv} MW of PV can produce "
  "{dsl_pv_gwh} GWh a year, of which {dsl_curtail_pct} is not used. The {dsl_bess_mw} MW / {dsl_bess_mwh} MWh battery "
  "makes {dsl_cycles} full cycles a year. The turbine starts when the battery would not "
  "last until sunrise: {dsl_winter_share} of its hours fall in November to February and {dsl_dawn_share} between "
  "03:00 and 08:00. Its longest continuous run in 19 years is {dsl_longest} hours, in the May 2009 dust spell.")
F["month_title"] = "The turbine is a winter machine"
F["years_title_h2"] = "On hydrogen from steel tubes the turbine hardly runs"
F["years_title_dsl"] = "On diesel the turbine works every year"

# hydrogen price
if all(n in C for n in (PUMPF, FREE, HIF)):
    _h = ["At the central price, with no turbine required, the optimiser adds a {free_ely} MW electrolyser to the PV-and-battery plant, sells "
          "{free_h2_t} t of hydrogen a year and cuts the tariff from USD {pvb_tariff} to {free_tariff} per MWh."]
    _pf_d = C[PUMPF]["design"]
    _h.append("At the Egyptian pump price " + (
        "no electrolyser is built." if _pf_d["ely_mw"] < 0.05 else
        "hydrogen is not worth making for sale: the optimiser builds only a {pumpf_ely_x} MW electrolyser, with one LM6000 "
        "and a {pumpf_store} t store that it fills, but no 8-hour fuel reserve, and the tariff is USD {pumpf_tariff} per "
        "MWh, about the same as PV with a battery alone. With the reserve, as in the table below, the store is "
        "{pump_store} t and the tariff USD {pump_tariff}." if _pf_d["gt_mw_iso"] > 1 and _pf_d["ely_mw"] < 5 else
        "the electrolyser shrinks to {pumpf_ely} MW and the tariff is USD {pumpf_tariff}."))
    _h.append("At USD 0.80 per litre the electrolyser grows to {hif_ely} MW, hydrogen sales to {hif_h2_t} t a year "
              "and the tariff falls to USD {hif_tariff} per MWh.")
    if D100F in C:
        _h.append("At USD 1.00 per litre, about the late-2026 spot price, the electrolyser is {d100f_ely} MW and the "
                  "tariff is USD {d100f_tariff}.")
    P("h2_price_paragraph", " ".join(_h))
    # slope of both plotted lines, every step above 0.65 USD/L
    _seg = [(a["y"] - b["y"]) / (b["x"] - a["x"]) / 10.0 for pts in (D["diesel"]["rec"], D["diesel"]["free"])
            for a, b in zip(pts, pts[1:]) if a["x"] >= 0.649]
    F["diesel_title"] = (f"Above USD 0.65 per litre, each USD 0.10 on the diesel price takes USD {min(_seg):.0f} to "
                         f"{max(_seg):.0f} per MWh off the tariff")
else:
    F["h2_price_paragraph"], F["diesel_title"] = "??", "Tariff against the diesel price that sets the hydrogen price"
P("bank_paragraph", "Hydrogen brings {rec_h2_share} of the hydrogen plant's first-year revenue at the central price and "
  "{hi_h2_share} at USD 0.80 per litre. Lenders size debt on contracted revenue. If only the electricity counts, the debt "
  "they would allow on the high-price plant falls from 70% to {hi_bank_gearing} of cost and the tariff rises from USD "
  "{hi_tariff} to {hi_bank} per MWh. A take-or-pay hydrogen contract with a creditworthy buyer restores the 70%. The "
  "diesel-backed plant has no hydrogen revenue and carries 70% debt on its electricity contract alone.")
if M_ and "h2_possible_t" in M_:
    hp, hn, sm = M_["h2_possible_t"], M_["h2_needed_t"], M_["surplus_mwh"]
    F["sur_gwh"] = n0(sum(sm) / 1e3)
    F["sur_h2_t"] = n0(round(sum(hp), -2))
    F["sur_need_t"] = n0(round(sum(hn), -1))
    F["sur_ratio"] = f"{sum(hp) / sum(hn):.1f}"
    F["sur_dec_possible"], F["sur_dec_need"] = n0(hp[11]), n0(hn[11])
    F["sur_jan_possible"], F["sur_jan_need"] = n0(hp[0]), n0(hn[0])
    F["sur_winter_possible"] = n0(sum(hp[m] for m in (10, 11, 0, 1)))
    F["sur_winter_need"] = n0(sum(hn[m] for m in (10, 11, 0, 1)))
    F["sur_jun_possible"] = n0(hp[5])
    # smallest store that carries the summer surplus to the winter need (monthly balance, electrolyser large enough)
    bal, lo_, s_ = 0.0, 0.0, []
    for m in list(range(2, 12)) + [0, 1]:
        bal += min(hp[m], 1e9) - hn[m]
        s_.append(bal)
    carry = sum(max(0.0, hn[m] - hp[m]) for m in range(12))
    F["sur_carry_t"] = n0(round(carry, -1))
    F["sur_carry_steel_m"] = n0(carry * 830 / 1e3)
    F["sur_carry_cavern_m"] = n0(carry * 100 / 1e3)
    D["season"] = dict(possible=hp, needed=hn, surplus_gwh=[x / 1e3 for x in sm])
F["spot_h2"] = f"{S['spot']['diesel'] * L_PER_KG:.2f}" if S.get("spot") else "??"
F["diesel_fuel_mwh_spot"] = n0(round(KG_MWH * L_PER_KG * S["spot"]["diesel"], 0)) if S.get("spot") else "??"
CAPT = M_.get("capture")
if CAPT:
    cr = {r["mw"]: r for r in CAPT["rows"]}
    F["capt_basis"] = CAPT["basis"]
    for X in (10, 50, 100):
        F[f"capt{X}_share"] = pct(cr[X]["share"], 0)
        F[f"capt{X}_flh"] = n0(round(cr[X]["flh"], -2))
        F[f"capt{X}_usd"] = f"{cr[X]['usd_per_kg']:.1f}"
    F["capt_fuel_low"] = n0(round(cr[10]["usd_per_kg"] * S["base"]["gt_kg_h2_per_mwh"], -1))
    F["capt_fuel_high"] = n0(round(cr[100]["usd_per_kg"] * S["base"]["gt_kg_h2_per_mwh"], -1))
    F["diesel_fuel_mwh"] = n0(round(KG_MWH * L_PER_KG * S["base"]["diesel"], 0))
    T["capture"] = ("<table><thead><tr><th>Electrolyser, MW</th><th>Share of the surplus it takes</th><th>Full-load hours a year</th>"
                    "<th>Hydrogen, t/yr</th><th>Electrolyser cost per kg, USD</th></tr></thead><tbody>" +
                    "".join(f"<tr><td>{n0(r['mw'])}</td><td>{pct(r['share'], 0)}</td><td>{n0(round(r['flh'], -1))}</td>"
                            f"<td>{n0(round(r['h2_t'], -1))}</td><td>{r['usd_per_kg']:.2f}</td></tr>" for r in CAPT["rows"]) +
                    "</tbody></table>")
F["ely_annual_k"] = n0(S["base"]["lp_annual_cost"]["ely_mw"] / 1e3)
# Bases: the electrolyser's input (its capacity, its capital and its stack-and-water cost are all per MWh of input) makes
# 1000 / _kwh_el kg; the compressor draws _comp kWh per kg on top, from the same surplus.
_kwh_el = S["base"]["ely_kwh_per_kg"] / (1.0 - S["base"].get("h2_loss_frac", 0.005))
_comp = S["base"].get("h2_comp_kwh_per_kg", 1.4)
_kwhkg = _kwh_el + _comp                                   # all electricity per kg, compression included
_vom_mwh = S["base"].get("ely_vom_per_mwh", 3.408)
# full-load hours at which a MW of electrolyser earns back its yearly capital, net of stack wear and water
F["ely_breakeven_h"] = n0(round(S["base"]["lp_annual_cost"]["ely_mw"]
                                / (S["base"]["h2_price_per_kg"] * 1000.0 / _kwh_el - _vom_mwh), -2))
F["store_annual_cavern"] = n0(S["base"]["lp_annual_cost"]["h2_store_t"] / 1000.0 * 100.0 / S["base"]["h2_store_per_kg"])
# stack replacement and water, which the model charges per MWh of electrolyser input, per kg of hydrogen
_vom_kg = _vom_mwh * _kwh_el / 1000.0
F["ely_vom_kg"] = f"{_vom_kg:.2f}"
if HYB in C and ops(HYB).get("ely_hours_fl", 0) > 0:
    _hc = S['base']['lp_annual_cost']['ely_mw'] / (ops(HYB)['ely_hours_fl'] * 1000.0 / _kwh_el)
    F["hyb_h2_cost"] = f"{_hc:.1f}"
    F["hyb_h2_cost_full"] = f"{_hc + _vom_kg:.1f}"
F["sur_hours"] = n0(round(M_["surplus_hours"], -2)) if M_.get("surplus_hours") else "3,300"
P("surplus_paragraph_1", "The optimiser sizes the battery, the electrolyser and the hydrogen store together and counts "
  "unused solar output as free, so it already sends surplus to hydrogen wherever that lowers the tariff. The "
  "diesel-backed plant leaves {dsl_curtail_pct} of its PV output unused, {sur_gwh} GWh a year. As hydrogen that would "
  "be {sur_h2_t} t, {sur_ratio} times what its turbine burns. Two costs stop that hydrogen from fuelling the turbine.")
P("surplus_paragraph_2", "The first is the electrolyser. The surplus is free but it exists in only about {sur_hours} hours a "
  "year, the daylight hours after the battery is full. A 10 MW electrolyser run on it takes {capt10_share} of the "
  "surplus and its hydrogen costs USD {capt10_usd} per kg for the equipment alone. A 100 MW unit takes {capt100_share} "
  "and its hydrogen costs USD {capt100_usd}. Diesel with the same energy costs USD {h2_price} at long-run prices and "
  "USD {spot_h2} at late-2026 prices. Burned in the LM6000, hydrogen made this way is USD {capt_fuel_low} to "
  "{capt_fuel_high} of fuel per MWh, against USD {diesel_fuel_mwh} for diesel at long-run prices and USD "
  "{diesel_fuel_mwh_spot} at late-2026 prices. At the higher diesel price the first slice of surplus hydrogen costs "
  "about the same as diesel, before storage."
  + (" A small electrolyser can do better by running through the night on battery output that the next day's surplus "
     "refills: it then reaches about {hyb_ely_hours} hours a year and its hydrogen costs about USD {hyb_h2_cost} per kg "
     "for the equipment, about USD {hyb_h2_cost_full} with stack replacement and water."
     if HYB in C and C[HYB]["design"]["ely_mw"] >= 1.0 else ""))
P("surplus_paragraph_3", "The second is timing. The surplus comes in summer and the turbine is needed in winter. In "
  "December the surplus could make {sur_dec_possible} t of hydrogen and the turbine needs {sur_dec_need} t. Carrying "
  "summer hydrogen into winter takes a store of about {sur_carry_t} t: USD {sur_carry_steel_m} million in steel tubes, "
  "more than the rest of the plant, or USD {sur_carry_cavern_m} million in a rock cavern.")
_cav_ns_gap = tar(CAV_NS) - BM["CCGT on imported LNG"]
_cav_sold = ops(CAV)["h2_sold_t"] / max(ops(CAV).get("h2_prod_t", 0.0), 1.0) if CAV in C else float("nan")
F["cav_sold_share"] = pct(_cav_sold, 0)
P("surplus_paragraph_4", "The table below shows what the optimiser builds when all hydrogen must go to the turbine and "
  "none is sold. With steel tubes it builds a {nosale_ely_x} MW electrolyser, runs the turbine "
  "{v_nosale_gt_h_mean} hours a year and needs USD {nosale_tariff} per MWh against USD {pvb_tariff} for PV with a "
  "battery alone; the 8 hours of reserve fuel it must hold in steel tubes account for the difference. With a rock cavern "
  "the route " + ("works" if _cav_ns_gap < 0.5 else "nearly works") + ": a {cav_ns_ely_x} MW electrolyser fills a "
  "{cav_ns_store} t cavern, the turbine runs {v_cav_ns_gt_h_mean} hours a year and the plant needs USD {cav_ns_tariff} "
  "per MWh" + (f", USD {_cav_ns_gap:.0f} above power from imported LNG," if _cav_ns_gap >= 0.5 else ", level with power from imported LNG,")
  + " with no fossil fuel. With a buyer for hydrogen at USD {h2_price} per kg the optimiser builds a {cav_ely} MW "
  "electrolyser instead, runs it {cav_ely_hours} hours a year on surplus and spare battery output and sells "
  "{cav_h2_t} t a year, {cav_sold_share} of what it makes. The tariff falls to USD {cav_tariff}, "
  + ("level with" if abs(tar(CAV) - BM["CCGT on imported LNG"]) < 1.5 else "against USD {bm_lng} for")
  + " power from imported LNG.")
_s5 = []
if HYB in C:
    _e = C[HYB]["design"]["ely_mw"]
    if _e < 1.0:
        _s5.append("Left free to add an electrolyser to the diesel-backed plant at long-run prices, the optimiser builds "
                   "none: hydrogen from the surplus costs more than the diesel it would replace.")
    else:
        _gain = tar(DIESEL) - tar(HYB)
        _s5.append("Left free to add an electrolyser to the diesel-backed plant, the optimiser builds {hyb_ely_x} MW at "
                   "long-run prices. It runs {hyb_ely_hours} full-load hours a year, by day on surplus and at night on "
                   "battery output that the surplus refills, and makes {hyb_h2_prod_t} t of hydrogen a year. The tariff "
                   + (f"falls by USD {_gain:.1f} per MWh, to USD {{hyb_tariff}}." if _gain > 0.3 else
                      f"falls by only USD {_gain:.1f} per MWh: at USD {{h2_price}} per kg the electrolyser just pays for itself." if _gain > 0.05 else
                      "is unchanged at USD {hyb_tariff} per MWh." if _gain > -0.05 else
                      f"is USD {{hyb_tariff}} per MWh, USD {-_gain:.1f} more than without it because the plant is sized on different weather years."))
    if HYB100 in C:
        _e1 = C[HYB100]["design"]["ely_mw"]
        _s5.append("At late-2026 prices " + (
            "it still builds none." if _e1 < 1.0 else
            "it builds {hyb100_ely_x} MW, makes {hyb100_h2_prod_t} t a year and the tariff is USD {hyb100_tariff} per MWh"
            + (", against USD {dsl100_tariff} without the electrolyser." if DSL100 in C else ".")))
    if _e >= 1.0 or (HYB100 in C and C[HYB100]["design"]["ely_mw"] >= 1.0):
        _s5.append("No hydrogen store is costed in this case. A plant built this way would sell all of its hydrogen at "
                   "the gate as it is made"
                   + (", {hyb_h2_prod_t} t a year at long-run prices and {hyb100_h2_prod_t} t at late-2026 prices," if HYB100 in C else ",")
                   + " and run the turbine on bought diesel. The model lets the hydrogen share the diesel tank and burns "
                   "part of it later in place of diesel, so the tables show less hydrogen sold than is made; at diesel "
                   "parity the two are worth the same.")
if DUAL_NS in C and DIESEL in C:
    _dd = tar(DUAL_NS) - tar(DIESEL)
    _s5.append("As a limit, if hydrogen could be kept for the cost of a diesel tank, a {dual_ns_ely_x} MW electrolyser would "
               "make all of the turbine's fuel and the plant would need USD {dual_ns_tariff} per MWh with nothing sold, "
               + (f"USD {_dd:.1f} more than on diesel" if _dd > 0.05 else f"USD {-_dd:.1f} less than on diesel" if _dd < -0.05
                  else "the same as on diesel")
               + (", or USD {dual_tariff} with the spare {dual_h2_t} t a year sold." if DUAL in C else ".")
               + " The gap to the cavern and steel-tube plants is the cost of storage.")
P("surplus_paragraph_5", " ".join(_s5))
F["season_title"] = "The surplus comes in summer; the turbine is needed in winter"
P("store_paragraph", "The hydrogen plant keeps {rec_store} t in steel tubes at USD 830 per usable kg, {rec_store_h} hours "
  "of turbine fuel. More would cost more than the PV and battery it saves, so its turbine runs {v_rec_gt_h_mean} hours a "
  "year. At USD 100 per kg, the cost expected for a lined rock cavern, the optimiser stores {cav_store} t, runs the "
  "turbine {v_cav_gt_h_mean} hours a year and cuts the battery from {rec_bess_mwh} to {cav_bess_mwh} MWh. The tariff falls "
  "from USD {rec_tariff} to {cav_tariff} per MWh. Buried pipe at USD 500 per kg gives USD {pipe_tariff}.")
DF = S.get("diesel_fixed", {}).get(DIESEL)
if DIESEL in C:
    _t = C[DIESEL]["design"]["h2_store_t"]
    F["dsl_tank_m3"] = n0(round(_t * L_PER_KG, -1))
    F["dsl_tank_h"] = n0(_t * 1000.0 / (KG_MWH * 50.0))
    F["dsl_tank_tankers"] = n0(C[DIESEL]["over"].get("gt_fuel_delivery_m3_per_day", 0.0) / 33.0)
if DF:
    F["dsl_d80_delta"] = f"{DF['diesel_0.80'] - DF['base']:.1f}"
    F["dsl_haul_delta"] = f"{(DF['diesel_0.80'] - DF['base']) / 3.0:.2f}"       # per 0.05 USD/L on the diesel price
    F["dsl_d100_delta"] = f"{DF['diesel_1.00'] - DF['base']:.1f}"
    F["dsl_site_delta"] = f"{DF['site_rating'] - DF['base']:.1f}"
    F["dsl_fuel5_delta"] = f"{DF['fuel_plus5'] - DF['base']:.1f}"
P("dual_paragraph", "Diesel is the cheapest fuel to hold: a tank costs about USD 1.50 per litre of capacity. With diesel "
  "bought at USD {diesel} per litre and no hydrogen equipment, the plant costs USD {dsl_capex_bn} billion and needs USD "
  "{dsl_tariff} per MWh. Fuel is about USD {dsl_fuel_m} million a year. The tank holds {dsl_tank_m3} m3, {dsl_tank_h} hours "
  "at full turbine output; the optimiser sized it so that {dsl_tank_tankers} road tankers a day keep it supplied through "
  "the longest dust spell. Diesel delivered at USD 0.80 per litre would add USD {dsl_d80_delta} per MWh and at USD 1.00, "
  "USD {dsl_d100_delta}. A second LM6000 held as a spare on the same PV and battery raises the tariff to USD "
  "{dsl_spare_tariff} per MWh and the capital to USD {dsl_spare_capex_m} million. Re-optimised around two units, as in "
  "the table below, the plant needs USD {dsl2_tariff}: it has {dsl2_pv} MW of PV and a {dsl2_bess_mwh} MWh battery, runs "
  "both units together in at least {dsl2_both_h} of its {dsl2_gt_hours} turbine hours a year and burns {dsl2_litres_m} "
  "million litres a year.")
F["storage_title"] = "Cheap bulk storage is what makes a hydrogen turbine pay"
if M_ and "surplus_mwh" in M_:
    # estimate with the design held fixed: revenue at 17 USD/MWh (indexed) after levies, less a 130 MW connection at 60 USD/kW
    F["dsl_export_gain"] = n0((sum(M_["surplus_mwh"]) * 17.0 * 0.9675 - 130.0 * 60e3 * 0.146) / 876000.0)
if EXPORT in C:
    F["export_gwh"] = n0(round(ops(EXPORT)["ely_mwh"] / 1e3, -1))
    F["export_pv"] = n0(C[EXPORT]["design"]["pv_mwac"])
    P("export_paragraph", "If the grid would take the midday surplus at USD 20 per MWh, fixed for 25 years (about USD 17 "
      "in today's indexed terms), the PV-and-battery plant's tariff falls from USD {pvb_tariff} to {export_tariff} per MWh. "
      "That is " + ("more" if tar(EXPORT) < tar(FREE) else "less") + " than the gain from an electrolyser at the central "
      "hydrogen price, with a 60 USD/kW grid connection in place of a USD 1,500 per kW electrolyser. The optimiser then "
      "builds {export_pv} MW of PV and a {export_ely} MW export connection and sells {export_gwh} GWh a year at midday, "
      "which the grid around Benban would have to be able to take. The diesel-backed plant's {sur_gwh} GWh of surplus, "
      "sold the same way, would take about USD {dsl_export_gain} per MWh off its tariff.")
else:
    F["export_paragraph"] = "This case was not run."
def _d(n, k):
    return C[n]["design"].get(k, 0.0) if n in C else float("nan")


if "E_csp_china_cost" in C and REF09 in C:
    F["china_pb_mwe"] = n0(round(_d("E_csp_china_cost", "pb_mwt") * PB_EFF, -1))
    F["china_tes_gwh"] = f"{_d('E_csp_china_cost', 'tes_mwht') / 1e3:.1f}"
    F["china_field_mwt"] = n0(_d("E_csp_china_cost", "csp_field_mwt"))
    F["china_saving"] = n0(tar(REF09, False) - tar("E_csp_china_cost", False))
    F["chinah_saving"] = n0(tar(REF09, False) - tar("E_csp_china_cost_heater", False))
    F["csp35_field_mwt"] = n0(_d("E_csp_cost_x0.35", "csp_field_mwt"))
    F["csp35_saving"] = n0(tar(REF09, False) - tar("E_csp_cost_x0.35", False))
P("tower_paragraph", "Forcing one 110 MW tower into the hydrogen plant raises the tariff by USD {tower_delta_n0} per MWh. "
  "At Chinese tower costs, 58% of the base, the optimiser still builds no real tower. It builds a salt store "
  "holding {china_tes_gwh} GWh of heat and a steam turbine of about {china_pb_mwe} MW, with a token {china_field_mwt} MW heliostat field, and "
  "keeps the hot salt as a reserve for dull weeks. That takes USD {china_saving} per MWh off the hydrogen plant sized "
  "on 2009, and USD {chinah_saving} when PV charges the salt through an electric heater. No plant has been built that "
  "way. A full heliostat field enters only when the tower costs about 35% of the base. Allowed to miss 5% of the "
  "energy, a tower plant needs USD {csp95_tariff} per MWh against USD {pvb95b_tariff} for PV with a battery under the "
  "same rule.")
P("peak_paragraph_1", "The plant can deliver more than 100 MW when asked. The battery inverters are rated {dsl_bess_mw} MW "
  "in the diesel-backed plant and {rec_bess_mw} MW in the hydrogen plant, and the turbine adds 50 MW. A contracted block "
  "of 40 MW from 18:00 to 22:00 every day, {peak_block_gwh} GWh a year, "
  + ("adds USD {dpeak_block_capex_m} million of capital to the diesel-backed plant and costs USD {dpeak_block_cost} per "
     "MWh of peak energy; the tariff over all energy delivered becomes USD {dpeak_tariff} per MWh. On the hydrogen plant "
     "the same block adds USD {peak_block_capex_m} million and costs USD {peak_block_cost} per MWh of peak energy."
     if DPEAK in C else
     "adds USD {peak_block_capex_m} million of capital to the hydrogen plant and costs USD {peak_block_cost} per MWh of "
     "peak energy. No such block was costed for the diesel-backed plant."))
P("peak_paragraph_2", "Occasional peak energy from the turbine costs USD {gt_fuel_cost} per MWh in fuel at long-run "
  "prices and USD {diesel_fuel_mwh_spot} at late-2026 prices, on diesel or on hydrogen that could have been sold. A "
  "second LM6000 gives 100 MW of dispatchable turbine capacity at its ISO rating and, held as a spare, cover for the "
  "loss of one unit; it adds USD {two_premium} per MWh to the hydrogen plant and about USD {dsl_spare_premium} to the "
  "diesel-backed plant.")
P("firm_paragraph", "Holding 100 MW in every hour is the expensive part of the brief. Sized on 2009 weather, PV with a "
  "battery needs USD {pvb09_tariff} per MWh to serve every hour, USD {pvb995_tariff} if 0.5% of the year's energy may be "
  "left to the grid and USD {pvb95_tariff} if 5% may. The diesel-backed plant buys that last stretch with fuel: its "
  "turbine supplies {dsl_gt_share} of the energy.")
def _short(n):
    v = S["validation"].get(f"{n}|pvgis")
    return None if not v or v["n_years"] < len(S["meta"]["years"]) else sum(y["hours_short"] for y in v["years"])


_head = [(DIESEL, "the diesel-backed plant"), (DIESEL2, "the two-turbine plant"), (REF, "the hydrogen plant"),
         (CAV, "the rock-cavern plant"), (PVB, "PV with a battery alone")]
_bad = [(lab, _short(n)) for n, lab in _head if n in C and _short(n) != 0]
F["firm_all_ok"] = "yes" if not _bad and not NOT_FIRM else "no"
_vs = ("None is short in any hour." if not _bad else
       "Short in some hours or not fully re-run: " + "; ".join(f"{lab} ({'not all years solved' if h is None else str(int(h)) + ' hours'})" for lab, h in _bad) + ".")
# the same designs with each winter run as one season, and with the 19 years as one continuous sequence
_ch_names = [("cav", "the rock-cavern plant"), ("cav_ns", "the cavern plant with no hydrogen buyer"), ("rec", "the steel-tube hydrogen plant")]
def _join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _seq_text(R, pre, unit_key, what):
    """One sentence on a sequence test: which plants stay firm and which fall short."""
    ok = [lab for k, lab in _ch_names if k in R and R[k]["unserved_mwh"] <= 1.0]
    bad = [(k, lab) for k, lab in _ch_names if k in R and R[k]["unserved_mwh"] > 1.0]
    if not ok and not bad:
        return ""
    t = []
    if ok:
        t.append(_join(ok) + (" are" if len(ok) > 1 else " is") + " still not short in any hour")
    t += [f"{lab} is short in {{{pre}_{k}_short_h}} hours in {{{pre}_{k}_{unit_key}}} of the {what} ({{{pre}_{k}_mwh}} MWh)" for k, lab in bad]
    return "; ".join(t) + "."


_wyt = _seq_text(WY, "wy", "windows_short", "18 years")
_chs = _seq_text(CH, "ch", "years_short", "19 years")
_cht = ""
if _wyt or _chs:
    _cht = (" That test closes each calendar year on itself: a store ends 31 December where it began on 1 January, in "
            "the middle of the hard season.")
    if _wyt:
        _cht += " Re-run on 18 years that begin on 1 July, so that each winter is one season, " + _wyt
    if _chs:
        _cht += " Run as one continuous 19-year sequence, with hydrogen carried over every year boundary, " + _chs
_nasa_cav = ""
if vstat(f"{CAV}|nasa"):
    _nasa_cav = (" The rock-cavern plant does much worse: it is short in {v_cav_nasa_short_h} hours, in "
                 "{v_cav_nasa_years_short} of the 19 years, and serves {v_cav_nasa_min_served} of the energy in its worst "
                 "year. Its turbine is needed {v_cav_nasa_gt_h_mean} hours a year instead of {v_cav_gt_h_mean} and it has no "
                 "fuel but its own hydrogen.")
P("validation_paragraph", "Each headline plant was sized on its hardest weather years together ({dsl_sizing_years} for the "
  "diesel-backed plant) and then run on each of the 19 years, one year at a time, with its fuel reserve held back. " + _vs + _cht + " "
  "The NASA weather series is a harder test, with lower yield and deeper dust days. On it the diesel-backed plant is short "
  "in {v_dsl_nasa_short_h} hours over 19 years, the hydrogen plant in {v_rec_nasa_short_h} and PV with a battery alone in "
  "{v_pvb_nasa_short_h}." + _nasa_cav + " In the NASA test and in the forecast and outage tests below the turbine may "
  "burn its 8-hour fuel reserve; the shortfalls quoted are what remains after that.")
_tk = os.path.join(HERE, "verify", "lean_rules", f"forecast_{DIESEL}_h72_s1.0_m0.15_b0_tank1.25.json")
_tk = json.load(open(_tk)) if os.path.exists(_tk) else None
_pf = FR.get("perfect")
if _pf and _pf["total_hours_short"] == 0:
    _pft = "With a perfect 72-hour forecast the plant is never short"
elif _pf:
    _pft = (f"With a perfect 72-hour forecast the plant is short in {_pf['total_hours_short']} "
            f"hour{'s' if _pf['total_hours_short'] != 1 else ''} in 19 years"
            + (", when the diesel tank ran dry in the May 2009 dust spell" if _pf.get("fuel_limited_h", 0) > 0 else "")
            + ("; a tank a quarter larger, about USD 0.5 million more, removes that. It" if _tk and _tk["total_hours_short"] == 0 else ". It"))
    _pft = _pft.replace(". It", ". The plant") if _pft.endswith(". It") else _pft
else:
    _pft = "??"
_two = FR.get("two_clock")
P("forecast_paragraph", "The optimiser sees each year's weather in advance; an operator does not. A separate hour-by-hour "
  "simulation ran the diesel-backed plant on a solar forecast, starting the turbine at the last moment that still protects "
  "the battery. " + _pft + (" and" if _pft.endswith("never short") else "") + " burns {fr_perfect_fuel_pct} more diesel than the "
  "optimiser's schedule, about USD {fr_perfect_fuel_cost} per MWh. With a 48-hour forecast that sees only 80% of each departure "
  "from clear sky it is short in {fr_s08_short_h} hours over 19 years and still delivers {fr_s08_min_served} of the energy in "
  "its worst year. The misses fall on unforecast dust days, when one 50 MW turbine cannot carry the load alone. "
  + (f"With two LM6000 units run together the plant is never short even with no forecast at all, but it then burns "
     f"{_two['mean_gt_mwh'] * KG_MWH * L_PER_KG / 1e6:.1f} million litres of diesel a year." if _two and _two["total_hours_short"] == 0
     else "With two LM6000 units and no forecast at all the plant is short in {fr_two_clock_short_h} hours over 19 years."))
# random turbine start failures in the forecast-driven simulation (verify/lean_rules/forecast_rule.py, last three arguments)
def ffail(case, fail_p, repair_h):
    rs = []
    for seed in range(8):
        p_ = os.path.join(HERE, "verify", "lean_rules", f"forecast_{case}_h48_s0.8_m0.15_b300_f{fail_p}_r{repair_h}_seed{seed}.json")
        if os.path.exists(p_):
            rs.append(json.load(open(p_)))
    if not rs:
        return None
    ny = len(rs[0]["years"])
    return dict(n=len(rs), hours=sum(r["total_hours_short"] for r in rs) / len(rs) / ny,
                mwh=sum(r["total_unserved_mwh"] for r in rs) / len(rs) / ny,
                fails=sum(r["failed_starts"] for r in rs) / len(rs) / ny)


FF = {"one": ffail(DIESEL, 0.02, 24), "one_hi": ffail(DIESEL, 0.05, 48), "two": ffail(DIESEL2, 0.02, 24), "two_hi": ffail(DIESEL2, 0.05, 48)}
for k, r in FF.items():
    if r:
        F[f"ff_{k}_h"] = n0(r["hours"]) if r["hours"] >= 0.95 else f"{r['hours']:.1f}"
        F[f"ff_{k}_pct"] = f"{100 * r['mwh'] / 876000.0:.2f}%"
        F[f"ff_{k}_fails"] = f"{r['fails']:.1f}"
F["dsl_starts"] = n0(ops(DIESEL).get("gt_starts", 0)) if DIESEL in C else "??"
F["dsl_starts_fc"] = (f"{round(FR['perfect']['mean_starts'], -1):.0f} to {round(FR['s08']['mean_starts'], -1):.0f}"
                      if FR.get("perfect") and FR.get("s08") else "??")
P("turbine_paragraph", "The single turbine is the weak point. The sizing assumes it starts every time it is called, "
  "usually with the battery nearly empty: about {dsl_starts} times a year in the optimiser's schedule and about "
  "{dsl_starts_fc} when the plant is run on a forecast. If 2% of starts fail and a failed unit is out for "
  "24 hours, the one-turbine plant is short in about {ff_one_h} hours a year, {ff_one_pct} of the energy. With 5% of "
  "starts failing and 48-hour repairs it is short in {ff_one_hi_h} hours. In the two-LM6000 plant, which routinely runs "
  "both units together, the same failure rates cost {ff_two_h} and {ff_two_hi_h} hours a year. A buyer who "
  "needs every hour should specify the second unit.")
P("turbine_text", "With 2% of starts failing the one-turbine plant is short in about {ff_one_h} hours a year; with two "
  "units, {ff_two_h}.")
P("outage_paragraph", "Average availability of the PV, battery and electrolyser is in the sizing; the turbine is taken "
  "to start whenever it is called. As a harder test, each plant was re-run with 5% of "
  "the PV and 5% of the battery out of service for whole years. The diesel-backed plant is then short in "
  "{outdsl_both_short_h} hours over 19 years with its turbine running {outdsl_both_gt_h} hours a year, the hydrogen plant "
  "in {out_both_short_h} hours and PV with a battery alone in {outpvb_both_short_h}. The rock-cavern plant is the most "
  "exposed, short in {outcav_both_short_h} hours ({outcav_both_unserved_pct} of the energy): with less surplus it makes "
  "less hydrogen and has no other fuel. With the single turbine out for a whole year the diesel-backed plant misses "
  "{outdsl_gt_unserved_pct} of the energy and the cavern plant {outcav_gt_unserved_pct}; a second unit held as a spare "
  "covers that."
  + (" The two-LM6000 diesel plant in the tables is sized to use both units; with one of them out for a whole year it is "
     "short in {x2out_short_h} hours over 19 years, {x2out_mwh} MWh in all." if XC.get("two_units_one_out") else ""))
_dsx = ""
if DF and all(k in DF for k in ("S_bess_low", "S_bess_high", "S_pv_low", "S_pv_high", "S_equity_11", "S_equity_17", "S_debt_6", "S_debt_9")):
    _cx = lambda n, k: C[n]["fin"]["capex"][k] / C[n]["fin"]["capex_total"]
    F["dsl_debt_pt_pct"] = pct((DF["S_debt_9"] - DF["S_debt_6"]) / 3.0 / DF["base"], 0)
    F["dsl_eq_pt_pct"] = pct((DF["S_equity_17"] - DF["S_equity_11"]) / 6.0 / DF["base"], 0)
    F["dsl_pt_usd"] = f"{((DF['S_debt_9'] - DF['S_debt_6']) / 3.0 + (DF['S_equity_17'] - DF['S_equity_11']) / 6.0) / 2.0:.0f}"
    _dsx = (f" In the diesel-backed plant PV and the battery are each {pct(_cx(DIESEL, 'PV'), 0)} of the capital, against "
            f"{pct(_cx(REF, 'PV'), 0)} and {pct(_cx(REF, 'Battery'), 0)} in the hydrogen plant. The diesel-backed plant was not "
            f"re-optimised for each input. With its design held fixed, the same ranges move its USD {{dsl_tariff}} per MWh to "
            f"USD {DF['S_bess_low']:.0f} or {DF['S_bess_high']:.0f} for battery cost, {DF['S_pv_low']:.0f} or {DF['S_pv_high']:.0f} "
            f"for PV cost, {DF['S_equity_11']:.0f} or {DF['S_equity_17']:.0f} for an equity return of 11% or 17%, and "
            f"{DF['S_debt_6']:.0f} or {DF['S_debt_9']:.0f} for a debt rate of 6% or 9%.")
    if abs(_cx(DIESEL, "PV") - _cx(DIESEL, "Battery")) > 0.015:
        _dsx = _dsx.replace(f"are each {pct(_cx(DIESEL, 'PV'), 0)} of the capital",
                            f"are {pct(_cx(DIESEL, 'PV'), 0)} and {pct(_cx(DIESEL, 'Battery'), 0)} of the capital")
P("sensitivity_paragraph", "Battery cost, PV cost and the cost of capital move the tariff most. The bars are for the "
  "hydrogen plant, re-optimised for each input." + _dsx + " Electrolyser cost and efficiency matter less because the "
  "electrolyser is a small part of the capital.")
F.setdefault("rules_text", "")
P("forecast_text", "A separate hour-by-hour simulation ran the diesel-backed plant on a solar forecast. With a perfect "
  "72-hour forecast it is short in {fr_perfect_short_h} of the 166,440 hours and burns {fr_perfect_fuel_pct} more diesel. "
  "With a 48-hour forecast that sees 80% of each departure from clear sky it is short in {fr_s08_short_h} hours over 19 "
  "years. " + ("With two turbines run together it is never short." if _two and _two["total_hours_short"] == 0 else ""))
P("outage_text", "With 5% of the PV and 5% of the battery out for whole years the diesel-backed plant is short in "
  "{outdsl_both_short_h} hours over 19 years, the hydrogen plant in {out_both_short_h} and the rock-cavern plant in "
  "{outcav_both_short_h}.")
P("nasa_text", "On the NASA series, with the fuel reserve usable, the diesel-backed plant is short in "
  "{v_dsl_nasa_short_h} hours over 19 years and serves at least {v_dsl_nasa_min_served} of each year's energy; the "
  "hydrogen plant is short in {v_rec_nasa_short_h} hours"
  + (" and the rock-cavern plant in {v_cav_nasa_short_h}, serving {v_cav_nasa_min_served} in its worst year."
     if vstat(f"{CAV}|nasa") else "."))
P("site48_text", ("Re-run at 48 MW with its fuel reserve held back, the diesel-backed plant is short in {x48_short_h} hours "
                  "over 19 years, {x48_mwh} MWh in all, of which {x48_worst_mwh} MWh fall in {x48_worst_year}."
                  if XC.get("one_unit_48mw_reserve_held") else
                  "At 48 MW the diesel-backed plant would run short in its hardest hours."))
P("chain_text", ((("Re-run on 18 years that begin on 1 July, so that each winter is one season, " + _wyt) if _wyt else "")
                 + ((" " if _wyt else "") + "Run as one continuous 19-year sequence, with hydrogen carried over every year boundary, " + _chs if _chs else "")
                 + ("" if _chs else " A single continuous run through all 19 years was not completed." if _wyt else
                    "A run with the years in sequence has not been done.")))
F["turbine_starts_text"] = (f"{n0(ops(DIESEL).get('gt_starts', 0))}" if DIESEL in C else "??")
F["firm_gap"] = n0(tar(PVB09, False) - tar("R_pv_battery_unserved_0.005", False)) if "R_pv_battery_unserved_0.005" in C and PVB09 in C else "??"
P("next_firm_text", "Whether the buyer needs every hour or will accept 99.5%, and whether a second turbine is required "
  "for the loss of one unit. The first is worth about USD {firm_gap} per MWh to a plant without a turbine; the second "
  "costs about USD {dsl_spare_premium} per MWh.")
def spec_fixed(case):
    """Capacities a case fixes (its point on a sweep is then not an optimum)."""
    try:
        import run_study as _RS
        return tuple((_RS.cases().get(case, {}).get("fixed") or {}).keys())
    except Exception:
        return ()


# ------------------------------------------------------------------------------------------------------------
# wind, and a salt cavern for the hydrogen
# ------------------------------------------------------------------------------------------------------------
WS = S.get("wind", {})
RGS, RGS_NS, RGBIG, RGS100 = "W_rg_salt_robust", "W_rg_salt_no_sales_robust", "W_rg_salt_big_robust", "W_rg_salt_100_robust"
BBW, BBWD, BBWPB = "W_bb_cavern_robust", "W_bb_diesel_robust", "W_bb_pv_battery_robust"
SITE_NAME = {"benban": "Benban", "ras_ghareb": "Ras Ghareb"}
MON_NAME = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
            "December"]


def wind_row(name, label, mean=True):
    if name in NOT_FIRM:
        label += " (short in some years)"
    f, o, d = fin(name, mean), ops(name, mean), C[name]["design"]
    bess = f"{d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f}" if d["bess_mwh"] > 1 else "none"
    ely = f"{d['ely_mw']:,.1f}" if 0.5 <= d["ely_mw"] < 9.5 else f"{d['ely_mw']:,.0f}"
    made = o.get("h2_prod_t", 0.0) / 1000 if d["ely_mw"] >= 0.5 else 0.0
    sold = o["h2_sold_t"] / 1000 if d["ely_mw"] >= 0.5 else 0.0
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d.get('wind_mw', 0.0):,.0f}</td>"
            f"<td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{bess}</td><td class=\"num\">{ely}</td>"
            f"<td class=\"num\">{store_cell(name)}</td><td class=\"num\">{d['gt_mw_iso'] / 50:,.0f}</td>"
            f"<td class=\"num\">{o['gt_hours']:,.0f}</td><td class=\"num\">{made:,.1f}</td><td class=\"num\">{sold:,.1f}</td>"
            f"<td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td><td class=\"num\">{kwh(f['lcoe'])}</td>"
            f"<td class=\"num key\">{kwh(f['tariff'])}</td><td class=\"num\">{kwh(f['tariff_flat'])}</td></tr>")


WIND_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">Wind<br>MW</th><th class=\"num\">PV<br>MWac</th>"
             "<th class=\"num\">Battery<br>MW / MWh</th><th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">Fuel<br>store</th>"
             "<th class=\"num\">LM6000<br>units</th><th class=\"num\">Turbine<br>h/yr</th><th class=\"num\">H2 made<br>kt/yr</th>"
             "<th class=\"num\">H2 sold<br>kt/yr</th><th class=\"num\">Capex<br>USD m</th><th class=\"num\">LCOE<br>USD/kWh</th>"
             "<th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th><th class=\"num\">Same, fixed<br>for 25 years</th></tr></thead>")


def wind_table(groups):
    """groups: [(group heading, [(case, label), ...]), ...]"""
    body = ""
    for head, rows in groups:
        rows = [(n, lab) for n, lab in rows if n in C]
        if not rows:
            continue
        body += f"<tr class=\"group\"><th colspan=\"14\" scope=\"rowgroup\">{esc(head)}</th></tr>"
        body += "".join(wind_row(n, lab) for n, lab in rows)
    if not body:
        return "<p>These cases had not finished when this page was built.</p>"
    return "<table class=\"wide\">" + WIND_HEAD + "<tbody>" + body + "</tbody></table>"


WIND_ROWS = [
    ("W_bb_diesel_robust", "Benban: wind + PV + battery + one LM6000 on diesel"),
    ("W_bb_cavern_robust", "Benban: hydrogen plant with wind, rock cavern"),
    ("W_bb_cavern_no_sales_robust", "Benban: same, no hydrogen sold"),
    ("W_bb_steel_robust", "Benban: hydrogen plant with wind, steel tubes"),
    ("W_bb_pv_battery_robust", "Benban: wind + PV + battery only"),
    ("W_bb_cavern_w078_robust", "Benban: hydrogen plant with wind, wind at 0.78 of MERRA-2 (ERA5 level)"),
    ("W_bb_cavern_w070_robust", "Benban: hydrogen plant with wind, wind at 0.70 of MERRA-2 (Global Wind Atlas held to Ras Ghareb)"),
    ("W_bb_cavern_w100_robust", "Benban: hydrogen plant with wind, wind at the MERRA-2 level"),
    ("W_rg_diesel_robust", "Ras Ghareb: wind + PV + battery + one LM6000 on diesel"),
    ("W_rg_salt_robust", "Ras Ghareb: hydrogen plant with wind, salt cavern"),
    ("W_rg_salt_no_sales_robust", "Ras Ghareb: same, no hydrogen sold"),
    ("W_rg_salt_100_robust", "Ras Ghareb: same, one small cavern at 100 USD/kg"),
    ("W_rg_salt_60_robust", "Ras Ghareb: same, cavern at 60 USD/kg"),
    ("W_rg_salt_big_robust", "Ras Ghareb: same, cavern held at 2,500 t or more"),
    ("W_rg_salt_wind_only_robust", "Ras Ghareb: same, wind only, no PV"),
    ("W_rg_salt_no_wind_robust", "Ras Ghareb: same, PV only, no wind"),
    ("W_rg_salt_w115_robust", "Ras Ghareb: same, wind 15% stronger"),
    ("W_rg_salt_d100_robust", "Ras Ghareb: same, hydrogen at 3.34 USD/kg (diesel 1.00 USD/L)"),
    ("W_rg_pv_battery_robust", "Ras Ghareb: wind + PV + battery only"),
    ("W_rg_free_robust", "Ras Ghareb: optimiser free to drop turbine, store and sales"),
]
if WS:
    sites = WS["sites"]
    D["wind"] = dict(shape=dict(
        hour=dict(bb=[100 * x for x in sites["benban"]["wind_cf_by_hour"]], rg=[100 * x for x in sites["ras_ghareb"]["wind_cf_by_hour"]],
                  pv=[100 * x for x in sites["benban"]["pv_cf_by_hour"]]),
        month=dict(bb=[100 * x for x in sites["benban"]["wind_cf_by_month"]], rg=[100 * x for x in sites["ras_ghareb"]["wind_cf_by_month"]],
                   pv=[100 * x for x in sites["benban"]["pv_cf_by_month"]])))
    for site, k in (("benban", "bb"), ("ras_ghareb", "rg")):
        z = sites[site]
        F[f"{k}_wind_cf"] = pct(z["wind_cf"], 0)
        F[f"{k}_wind_cf1"] = pct(z["wind_cf_scale_1"], 0)
        F[f"{k}_wind_winter_cf"] = pct(z["winter_wind_cf"], 0)
        F[f"{k}_wind_night_cf"] = pct(z["night_wind_cf"], 0)
        F[f"{k}_hub_speed"] = f"{z['hub_speed']:.1f}"
        F[f"{k}_hub_m"] = n0(z["hub_m"])
        F[f"{k}_sp"] = n0(z["specific_power"])
        F[f"{k}_speed_scale"] = f"{z['speed_scale']:.2f}"
        F[f"{k}_pv_kwh_kwp"] = n0(round(z["pv_kwh_per_kwp"], -1))
        mo = z["wind_cf_by_month"]
        F[f"{k}_wind_best_month"] = MON_NAME[mo.index(max(mo))]
        F[f"{k}_wind_worst_month"] = MON_NAME[mo.index(min(mo))]
        F[f"{k}_wind_best_cf"], F[f"{k}_wind_worst_cf"] = pct(max(mo), 0), pct(min(mo), 0)
        yr = z["wind_cf_by_year"]
        F[f"{k}_wind_year_lo"], F[f"{k}_wind_year_hi"] = pct(min(yr), 0), pct(max(yr), 0)

    # what a MWh costs from each source, and what hydrogen can pay for one
    _lpc = S["base"]["lp_annual_cost"]
    _pv_mwh_per_mwac = sites["benban"]["pv_kwh_per_kwp"] * 1.25          # kWh/kWp x DC/AC = MWh per MWac a year
    F["pv_mwh_cost"] = n0(_lpc["pv_mwac"] / _pv_mwh_per_mwac)
    F["wind_k_per_mw"] = n0(_lpc["wind_mw"] / 1e3)
    for site, k in (("benban", "bb"), ("ras_ghareb", "rg")):
        F[f"{k}_wind_mwh_cost"] = n0(_lpc["wind_mw"] / (sites[site]["wind_cf"] * 8760.0))
    # all per MWh of electricity drawn, compression included: one MWh feeds 1/(1 + _comp/_kwh_el) MWh to the electrolyser
    _kg_per_mwh = 1000.0 / _kwhkg
    _el_share = _kwh_el / _kwhkg
    _ely_fl = 8000.0
    for price, k in ((S["base"]["h2_price_per_kg"], "lr"), (S["base"].get("h2_per_l_diesel", 3.343), "spot")):
        _gross = price * _kg_per_mwh - _vom_mwh * _el_share
        F[f"h2_pays_{k}"] = n0(_gross - _lpc["ely_mw"] / _ely_fl * _el_share)    # at 8,000 full-load hours
        F[f"h2_gross_{k}"] = n0(_gross)
    F["ely_cap_mwh"] = n0(_lpc["ely_mw"] / _ely_fl * _el_share)
    F["h2_kg_per_mwh"] = f"{_kg_per_mwh:.1f}"

    # sweeps: tariff and hydrogen made against a fixed battery size or wind size, each point re-optimised
    SW_SERIES = {"bess_mwh": [(BBW, "Benban, wind + PV, rock cavern", 1), (RGS, "Ras Ghareb, wind + PV, salt cavern", 2),
                              (CAV, "Benban, PV only, rock cavern", 3)],
                 "wind_mw": [(BBW, "Benban PV + Benban wind", 1), (RGS, "Ras Ghareb PV + wind, salt cavern", 2),
                             ("W_split_cavern_robust", "Benban PV + Gulf of Suez wind over the grid", 3)],
                 "ely_mw": [(BBW, "Benban, rock cavern", 1), (RGS, "Ras Ghareb, salt cavern", 2)],
                 "h2_store_t": [(RGS, "Ras Ghareb, salt cavern at 30 USD/kg", 2)],
                 "h2_sale_tpd": [("W_bb_cavern_daily10_robust", "Benban, wind + PV, rock cavern", 1),
                                 ("W_rg_salt_daily5_robust", "Ras Ghareb, salt cavern, hydrogen at USD 2.17/kg", 2),
                                 ("W_rg_salt_daily_d100_robust", "Ras Ghareb, salt cavern, hydrogen at USD 3.34/kg", 4)]}
    for var, key in (("bess_mwh", "bess"), ("wind_mw", "wsweep"), ("ely_mw", "ely"), ("h2_store_t", "store"),
                     ("h2_sale_tpd", "contract")):
        series = []
        for case, name, slot in SW_SERIES[var]:
            sw = WS["sweeps"].get(f"{case}__{var}")
            if not sw or case not in C:
                continue
            pts = [dict(x=p["value"], tariff=p["tariff"], lcoe=p["lcoe"], h2=p["ops"].get("h2_prod_t", 0.0), opt=False)
                   for p in sw["points"] if "tariff" in p]
            opt_x = C[case]["design"][var]           # the case's own optimum, on its design-year operation
            pts.append(dict(x=round(opt_x), tariff=C[case]["fin"]["tariff"], lcoe=C[case]["fin"]["lcoe"],
                            h2=C[case]["ops"].get("h2_prod_t", 0.0), opt=True))
            pts.sort(key=lambda p: p["x"])
            series.append(dict(name=name, slot=slot, case=case, pts=pts,
                               mark="optimum" if var not in (spec_fixed(case)) else "the plant in the table"))
        D["wind"][key] = series
        ys = [p["tariff"] for s_ in series for p in s_["pts"]]
        D["wind"][key + "_range"] = [5 * math.floor(min(ys) / 5) - 5, 5 * math.ceil(max(ys) / 5) + 5] if ys else [60, 140]
        ls = [p["lcoe"] for s_ in series for p in s_["pts"]]
        D["wind"][key + "_lrange"] = [5 * math.floor(min(ls) / 5) - 5, 5 * math.ceil(max(ls) / 5) + 5] if ls else [60, 140]

    # the cavern through the year: monthly hydrogen made, burned and sold, and the level at month end
    def _contract_view(free, forced, site):
        """The daily-contract plant to chart: the optimiser's own choice if it signed one, else the fixed-size case."""
        for n in (free, forced):
            t = C[n]["design"].get("h2_sale_tpd", 0.0) if n in C else 0.0
            if t >= 0.5:
                return n, f"{site}, {t:,.0f} t a day contract"
        return free, f"{site}, daily contract"

    CAV_VIEWS = [("rg_daily",) + _contract_view("W_rg_salt_daily_robust", "W_rg_salt_daily5_robust", "Ras Ghareb"),
                 ("rg_free", RGS, "Ras Ghareb, sold as made"),
                 ("bb_daily",) + _contract_view("W_bb_cavern_daily_robust", "W_bb_cavern_daily10_robust", "Benban with wind"),
                 ("bb_free", BBW, "Benban with wind, sold as made"),
                 ("rg_ns", RGS_NS, "Ras Ghareb, no sales: all burned in the LM6000"),
                 ("rg_big", RGBIG, "Ras Ghareb, full-size cavern")]
    views = {}
    for key, cav_case, lab in CAV_VIEWS:
        sea = WS["season"].get(cav_case)
        if sea and cav_case in C:
            views[key] = dict(case=cav_case, label=lab, year=sea["year"], made=sea["h2_made_t"], burned=sea["h2_burned_t"],
                              sold=sea["h2_sold_t"], level=sea["store_end_t"], cap=sea["store_cap_t"])
    if views:
        D["wind"]["cavern"] = dict(views=views, order=[k for k, _, _ in CAV_VIEWS if k in views], first=next(iter(views)))
        F["cavern_buttons"] = "".join(
            f'<button class="seg" type="button" data-cavern="{k}" aria-pressed="{str(i == 0).lower()}">{esc(views[k]["label"])}</button>'
            for i, k in enumerate(D["wind"]["cavern"]["order"]))
    else:
        F["cavern_buttons"] = ""

    # ---- comparisons the text makes ----
    def _have(*ns):
        return all(n in C for n in ns)

    if _have(BBW, CAV):
        F["bbw_gain"] = f"{tar(CAV) - tar(BBW):.1f}"
        F["bbw_bess_cut"] = pct(1 - C[BBW]["design"]["bess_mwh"] / C[CAV]["design"]["bess_mwh"], 0)
        F["bbw_h2_ratio"] = f"{ops(BBW)['h2_prod_t'] / max(ops(CAV)['h2_prod_t'], 1.0):.1f}"
        F["cav_h2_made_kt"] = f"{ops(CAV)['h2_prod_t'] / 1000:.1f}"
    if _have(BBWD, DIESEL):
        F["bbwd_gain"] = f"{tar(DIESEL) - tar(BBWD):.1f}"
    if _have(BBWPB, PVB):
        F["bbwpb_gain"] = n0(tar(PVB) - tar(BBWPB))
    if _have(RGS, CAV):
        _dd = tar(RGS) - tar(CAV)
        F["rgs_vs_cav_text"] = (f"USD {abs(_dd):.1f} per MWh {'more than' if _dd > 0 else 'less than'}" if abs(_dd) >= 0.5
                                else "about the same as")
    if _have(RGS, "W_rg_salt_no_wind_robust"):
        F["rgs_wind_gain"] = f"{tar('W_rg_salt_no_wind_robust') - tar(RGS):.1f}"
    if _have(RGS, RGS100):
        F["rgs_100_cost"] = f"{tar(RGS100) - tar(RGS):.1f}"
    if _have(RGS, RGBIG):
        F["rgbig_cost"] = f"{tar(RGBIG) - tar(RGS):.1f}"
    for n, k in ((BBW, "bbw"), (RGS, "rgs"), (CAV, "cav"), (RGBIG, "rgbig")):
        if n in C:
            o = ops(n)
            F[f"{k}_pv_curt_pct"] = pct(o["pv_curtailed_mwh"] / max(o["pv_avail_mwh"], 1.0), 0)
            # PV and wind both cost nothing to run, so which of the two the optimiser spills is arbitrary: quote the total
            F[f"{k}_re_curt_pct"] = pct((o["pv_curtailed_mwh"] + o.get("wind_curtailed_mwh", 0.0))
                                        / max(o["pv_avail_mwh"] + o.get("wind_avail_mwh", 0.0), 1.0), 0)
            F[f"{k}_store_days"] = f"{C[n]['design']['h2_store_t'] * 1000 / KG_MWH / 50 / 24:.1f}"
            F[f"{k}_h2_burn_t"] = n0(round(o.get("h2_to_gt_t", 0.0), -1))
            F[f"{k}_cav_km3"] = n0(round(C[n]["design"]["h2_store_t"] * 1000 / 6.0 / 1000, -1))     # 6 kg usable per m3
            F[f"{k}_brine_mm3"] = f"{C[n]['design']['h2_store_t'] * 1000 / 6.0 * 7.0 / 1e6:.1f}"

    T["design_wind"] = wind_table([
        ("Benban, as above, no wind", [(DIESEL, "PV + battery + one LM6000 on diesel"), (CAV, "Hydrogen plant, rock cavern (100 USD/kg)"),
                                       (PVB, "PV + battery only")]),
        ("Benban with wind allowed", [(BBWD, "Wind + PV + battery + one LM6000 on diesel"),
                                      (BBW, "Hydrogen plant, rock cavern (100 USD/kg)"),
                                      ("W_bb_cavern_no_sales_robust", "Same, no hydrogen sold"),
                                      ("W_bb_steel_robust", "Hydrogen plant, steel tubes (830 USD/kg)"),
                                      (BBWPB, "Wind + PV + battery only")]),
        ("Ras Ghareb, Gulf of Suez, wind allowed", [("W_rg_diesel_robust", "Wind + PV + battery + one LM6000 on diesel"),
                                                    (RGS, "Hydrogen plant, salt cavern (30 USD/kg)"),
                                                    (RGS_NS, "Same, no hydrogen sold"),
                                                    (RGS100, "Same, one small cavern (100 USD/kg)"),
                                                    (RGBIG, "Same, full-size cavern of at least 2,500 t"),
                                                    ("W_rg_salt_wind_only_robust", "Same, wind only, no PV"),
                                                    ("W_rg_salt_no_wind_robust", "Same, PV only, no wind"),
                                                    ("W_rg_pv_battery_robust", "Wind + PV + battery only"),
                                                    ("W_rg_free_robust", "Optimiser free to drop turbine, store and sales")]),
    ])
    # ---- hydrogen sold under a daily contract ----
    CONTRACT = [("W_rg_salt_daily_robust", RGS, "Ras Ghareb, wind + PV, salt cavern (30 USD/kg): contract chosen by the optimiser"),
                ("W_rg_salt_daily5_robust", RGS, "Same, contract fixed at 5 t a day"),
                ("W_rg_salt_daily_d100_robust", "W_rg_salt_d100_robust", "Same, contract chosen, hydrogen at USD 3.34/kg"),
                ("W_bb_cavern_daily_robust", BBW, "Benban, wind + PV, rock cavern (100 USD/kg): contract chosen"),
                ("W_bb_cavern_daily10_robust", BBW, "Same, contract fixed at 10 t a day"),
                ("L_lean_cavern_daily_robust", CAV, "Benban, PV only, rock cavern (100 USD/kg): contract chosen")]
    _rows = ""
    for n, ref, lab in CONTRACT:
        if n not in C:
            continue
        f, o, d = fin(n), ops(n), C[n]["design"]
        lab2 = lab + (" (short in some years)" if n in NOT_FIRM else "")
        dd = f"{tar(n) - tar(ref):+.1f}" if ref in C else ""
        _rows += (f"<tr><th scope=\"row\">{esc(lab2)}</th><td class=\"num\">{d.get('wind_mw', 0.0):,.0f}</td>"
                  f"<td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{d['bess_mwh']:,.0f}</td>"
                  f"<td class=\"num\">{d['ely_mw']:,.0f}</td><td class=\"num\">{d['h2_store_t']:,.0f}</td>"
                  f"<td class=\"num key\">{d.get('h2_sale_tpd', 0.0):,.1f}</td>"
                  f"<td class=\"num\">{o.get('h2_prod_t', 0.0) / 1000:,.1f}</td><td class=\"num\">{o['h2_sold_t'] / 1000:,.1f}</td>"
                  f"<td class=\"num\">{o.get('h2_to_gt_t', 0.0) / 1000:,.2f}</td><td class=\"num\">{o['gt_hours']:,.0f}</td>"
                  f"<td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td><td class=\"num key\">{kwh(f['tariff'])}</td>"
                  f"<td class=\"num\">{dd}</td></tr>")
    T["design_contract"] = (
        "<table class=\"wide\"><thead><tr><th>Plant</th><th class=\"num\">Wind<br>MW</th><th class=\"num\">PV<br>MWac</th>"
        "<th class=\"num\">Battery<br>MWh</th><th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">Hydrogen<br>store, t</th>"
        "<th class=\"num\">Contract<br>t/day</th><th class=\"num\">H2 made<br>kt/yr</th><th class=\"num\">H2 sold<br>kt/yr</th>"
        "<th class=\"num\">H2 burned<br>kt/yr</th><th class=\"num\">Turbine<br>h/yr</th><th class=\"num\">Capex<br>USD m</th>"
        "<th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th><th class=\"num\">Against selling<br>as made, USD/MWh</th></tr></thead>"
        "<tbody>" + _rows + "</tbody></table>") if _rows else "<p>The daily-contract cases had not been run when this page was built.</p>"

    T["design_wind_sens"] = wind_table([
        ("Wind resource", [("W_bb_cavern_w078_robust", "Benban, wind at 0.78 of MERRA-2, near ERA5 (central case 0.89)"),
                           ("W_bb_cavern_w070_robust", "Benban, wind at 0.70 of MERRA-2: the Global Wind Atlas held to Ras Ghareb"),
                           ("W_bb_cavern_w100_robust", "Benban, wind as MERRA-2 gives it"),
                           ("W_rg_salt_w115_robust", "Ras Ghareb, wind 15% above the reanalysis")]),
        ("Prices", [("W_rg_salt_60_robust", "Ras Ghareb, salt cavern at 60 USD/kg"),
                    ("W_rg_salt_d100_robust", "Ras Ghareb, hydrogen at the late-2026 diesel price (USD 3.34/kg)")]),
    ])

# ---- text from the sweeps (each point re-sizes the plant with one capacity fixed) ----
def _sw(key, case):
    for s_ in D.get("wind", {}).get(key, []):
        if s_["case"] == case:
            return s_["pts"]
    return None


def _near(pts, tol=1.0):
    """Lowest tariff on the curve, and the span of x within tol USD/MWh of it."""
    best = min(p["tariff"] for p in pts)
    xs = [p["x"] for p in pts if p["tariff"] <= best + tol]
    return best, min(xs), max(xs)


def _at(pts, x):
    for p in pts:
        if abs(p["x"] - x) < 0.5 and not p["opt"]:
            return p
    return None


def _opt(pts):
    return next(p for p in pts if p["opt"])


_bt = []
for case, lab in ((BBW, "the Benban plant with wind"), (RGS, "the Ras Ghareb plant"), (CAV, "the Benban plant without wind")):
    pts = _sw("bess", case)
    if not pts:
        continue
    o, z = _opt(pts), _at(pts, 0)
    best, lo, hi = _near(pts)
    t = f"for {lab} any battery from {lo:,.0f} to {hi:,.0f} MWh is within USD 1 per MWh of the best, {o['x']:,.0f} MWh"
    if z:
        t += (f", and with no battery the tariff is USD {z['tariff'] - o['tariff']:.0f} per MWh higher while the plant makes "
              f"{z['h2'] / 1000:.1f} kt of hydrogen a year instead of {o['h2'] / 1000:.1f}")
    _bt.append(t)
if _bt:
    F["bess_flat_text"] = "; ".join(_bt) + "."
    _b1, _b3 = _sw("bess", BBW), _sw("bess", CAV)
    F["bess_title"] = ("With wind the best battery is smaller, and no battery at all costs the most"
                       if _b1 and _b3 and _opt(_b1)["x"] < _opt(_b3)["x"] else "The battery's best size, with and without wind")
    F["bess_h2_title"] = "A smaller battery leaves more surplus for hydrogen"
for key in ("bess_title", "bess_h2_title"):
    F.setdefault(key, "Battery size")
F.setdefault("bess_flat_text", "the battery-size sweep had not been run when this page was built.")

_wt = []
for case, lab in ((BBW, "At Benban"), (RGS, "At Ras Ghareb")):
    pts = _sw("wsweep", case)
    if not pts:
        continue
    o, z = _opt(pts), _at(pts, 0)
    best, lo, hi = _near(pts)
    big = max(pts, key=lambda p: p["x"])
    t = f"{lab} the best wind farm is {o['x']:,.0f} MW"
    if z:
        t += f"; without wind the tariff is USD {z['tariff'] - o['tariff']:.1f} per MWh higher"
    t += (f", and with {big['x']:,.0f} MW it is USD {big['tariff'] - o['tariff']:.1f} higher while the plant makes "
          f"{big['h2'] / 1000:.1f} kt of hydrogen a year")
    _wt.append(t)
F["wsweep_text"] = (". ".join(_wt) + ".") if _wt else ""
_w1, _w2 = _sw("wsweep", BBW), _sw("wsweep", RGS)
F["wsweep_title"] = "Tariff against the size of the wind farm"
if _w1 and _w2:
    # the heading states the comparison only when the curves bear it out
    _g1 = (_at(_w1, 0) or {"tariff": float("nan")})["tariff"] - _opt(_w1)["tariff"]
    _g2 = (_at(_w2, 0) or {"tariff": float("nan")})["tariff"] - _opt(_w2)["tariff"]
    _interior = _opt(_w1)["x"] < max(p["x"] for p in _w1)
    if _g1 >= 2.0 and _g2 < 1.5 and _interior:
        F["wsweep_title"] = "More wind pays at Benban up to a point; at Ras Ghareb it barely moves the tariff"
    elif _g1 == _g1 and _g2 == _g2:
        F["wsweep_title"] = (f"Without wind the tariff is USD {_g1:.1f} per MWh higher at Benban and {_g2:.1f} higher at "
                             f"Ras Ghareb")

_et = []
for case, lab in ((BBW, "Benban with wind"), (RGS, "Ras Ghareb")):
    pts = _sw("ely", case)
    if not pts:
        continue
    o = _opt(pts)
    big = max(pts, key=lambda p: p["x"])
    _et.append(f"{lab}: best at {o['x']:,.0f} MW making {o['h2'] / 1000:.1f} kt a year; at {big['x']:,.0f} MW the plant makes "
               f"{big['h2'] / 1000:.1f} kt and needs USD {big['tariff'] - o['tariff']:.1f} per MWh more")
F["ely_text"] = ("The electrolyser's size has an optimum like the battery's. " + "; ".join(_et) + "."
                 + " A larger electrolyser makes more hydrogen from the same surplus, but each added MW runs fewer hours, "
                   "and below about {ely_breakeven_h} full-load hours a year it does not earn back its cost at USD {h2_price}/kg.") \
    if _et else ""
F["ely_text"] = F["ely_text"].format_map(_Safe(F))
F["ely_title"] = "A bigger electrolyser makes more hydrogen and costs more" if _et else "Tariff against the electrolyser's size"

_st = _sw("store", RGS)
if _st:
    o = _opt(_st)
    big = max(_st, key=lambda p: p["x"])
    best, lo, hi = _near(_st)
    _dbig = big["tariff"] - o["tariff"]
    F["store_title"] = ("A bigger cavern costs little at Ras Ghareb, but the plant has little use for it" if _dbig < 1.5
                        else "At Ras Ghareb a bigger cavern than the optimiser chose raises the tariff")
    F["store_sweep_text"] = (f"With the cavern's size fixed and everything else re-sized, the tariff stays within USD 1 per MWh "
                             f"of the best from {lo:,.0f} to {hi:,.0f} t; at {big['x']:,.0f} t it is USD "
                             f"{_dbig:.1f} higher. A bigger cavern lets the turbine carry more of the winter, but the "
                             f"battery and PV it saves are worth {'little more than' if _dbig < 1.5 else 'less than'} "
                             f"the cavern costs.")
else:
    F["store_title"] = "Tariff against the size of the salt cavern"
    F["store_sweep_text"] = ""

_cv = D.get("wind", {}).get("cavern")
if _cv:
    F["cavern_flow_title"] = "Hydrogen made, burned and sold through the year"
    F["cavern_flow_sub"] = ("Tonnes of hydrogen a month in the weather year each plant was sized on: made by the electrolyser, "
                            "burned in the LM6000, and sold at the gate. Use the buttons to change plant.")
    F["cavern_level_title"] = "What the store holds through the year"
for k in ("cavern_flow_title", "cavern_flow_sub", "cavern_level_title"):
    F.setdefault(k, "")
if RGBIG in C and RGS in C:
    _db, _ds = C[RGBIG]["design"], C[RGS]["design"]
    _ob, _os = ops(RGBIG), ops(RGS)
    _dd = tar(RGBIG) - tar(RGS)
    _keeps_bess = _db["bess_mwh"] >= 0.75 * _ds["bess_mwh"]
    F["bigcav_text"] = (
        (f"A full-size cavern changes less than one might expect. " if abs(_dd) < 2.0 else "") +
        f"Held at {_db['h2_store_t']:,.0f} t or more, the size of the "
        f"Clemens Dome cavern in Texas, at USD 30 per kg, the plant needs USD {kwh(tar(RGBIG))} per kWh, "
        f"{tar(RGBIG) - tar(RGS):+.1f} per MWh against the plant that chose {_ds['h2_store_t']:,.0f} t. With the store paid "
        f"for, the optimiser uses it: the battery goes from {_ds['bess_mwh']:,.0f} to {_db['bess_mwh']:,.0f} MWh, the "
        f"electrolyser from {_ds['ely_mw']:,.0f} to {_db['ely_mw']:,.0f} MW and the turbine from {_os['gt_hours']:,.0f} to "
        f"{_ob['gt_hours']:,.0f} hours a year, and the plant makes {_ob['h2_prod_t'] / 1000:.1f} kt of hydrogen against "
        f"{_os['h2_prod_t'] / 1000:.1f}. Hydrogen from summer surplus burned in winter returns about a quarter of the energy"
        + (", so the battery stays the cheaper way to carry the nights." if _keeps_bess else
           ", but with the store already paid for it displaces part of the battery."))
else:
    F["bigcav_text"] = ""

# ---- hydrogen sold under a daily contract ----
RGDC, RGDC5, RGDC100 = "W_rg_salt_daily_robust", "W_rg_salt_daily5_robust", "W_rg_salt_daily_d100_robust"
BBWDC, BBWDC10, CAVDC = "W_bb_cavern_daily_robust", "W_bb_cavern_daily10_robust", "L_lean_cavern_daily_robust"


def _tpd(n):
    return C[n]["design"].get("h2_sale_tpd", 0.0) if n in C else float("nan")


def _chosen(n, lab):
    t = _tpd(n)
    return f"no contract at all {lab}" if t < 0.05 else f"{t:.1f} t a day {lab}"


if any(n in C for n in (RGDC, BBWDC, CAVDC)):
    _ch = [_chosen(n, lab) for n, lab in ((RGDC, "at Ras Ghareb"), (BBWDC, "at Benban with wind"), (CAVDC, "at Benban without wind"))
           if n in C]
    _sea = WS.get("season", {}).get(RGS) if WS else None
    _lo_hi = ""
    if _sea:
        mm = _sea["h2_made_t"]
        _lo_hi = (f" The Ras Ghareb plant that sells as it makes produces {max(mm):,.0f} t of hydrogen in its best month and "
                  f"{min(mm):,.0f} t in its worst, and burns most of its winter output in the LM6000.")
    F["contract_paragraph_1"] = (
        "A buyer such as a fertiliser or refining plant wants the same amount of hydrogen every day. In the cases below the "
        "optimiser chooses a daily contract with the rest of the plant: every day of every weather year it must deliver that "
        "tonnage, and it can buffer with the store, make less, or burn hydrogen in the LM6000 in place of battery output. "
        "Left to choose, it signs " + _join(_ch) + "." + _lo_hi + " Winter is the problem: from November to February the PV and "
        "battery have little to spare and the turbine is running, so every tonne promised for a winter day has to be made in "
        "summer and held for months. Held for one cycle a year, even a salt cavern at USD 30 per kg costs more to own than "
        f"the USD {F['h2_price']} a kg of hydrogen it holds is worth.")
    _p2 = []
    for n, ref, site in ((RGDC5, RGS, "Ras Ghareb"), (BBWDC10, BBW, "Benban with wind")):
        if n in C and ref in C:
            d, dr, o, orf = C[n]["design"], C[ref]["design"], ops(n), ops(ref)
            _p2.append(
                f"Held at {_tpd(n):.0f} t a day at {site}, the contract costs USD {tar(n) - tar(ref):.1f} per MWh more than "
                f"selling as made (USD {kwh(tar(n))} per kWh): the store grows from {dr['h2_store_t']:,.0f} to "
                f"{d['h2_store_t']:,.0f} t, the electrolyser from {dr['ely_mw']:,.0f} to {d['ely_mw']:,.0f} MW and the "
                f"battery from {dr['bess_mwh']:,.0f} to {d['bess_mwh']:,.0f} MWh, and the plant sells "
                f"{o['h2_sold_t'] / 1000:.1f} kt a year where it sold {orf['h2_sold_t'] / 1000:.1f} kt as made, burning "
                f"{o.get('h2_to_gt_t', 0.0) / 1000:.1f} kt in the turbine")
    F["contract_paragraph_2"] = (". ".join(_p2) + ".") if _p2 else ""
    # what one more tonne a day of contract costs, from the sweep: USD/MWh per t/day x 876 GWh / 365 t = USD per kg
    _p3 = []
    for case, lab in (("W_rg_salt_daily5_robust", "Ras Ghareb"), ("W_bb_cavern_daily10_robust", "Benban with wind")):
        pts = _sw("contract", case)
        if not pts:
            continue
        p0 = _at(pts, 0) or min(pts, key=lambda p: p["x"])
        pc = _opt(pts)
        if pc["x"] - p0["x"] > 0.5:
            slope = (pc["tariff"] - p0["tariff"]) / (pc["x"] - p0["x"])
            per_kg = slope * (ops(case)["load_mwh"] / 365.0) / 1000.0
            _p3.append(f"at {lab} each tonne a day of contract, up to {pc['x']:.0f}, adds about USD {slope:.2f} per MWh, "
                       f"about USD {per_kg:.2f} per kg of hydrogen delivered on top of the USD {F['h2_price']} it earns, so a "
                       f"buyer would have to pay about USD {float(F['h2_price']) + per_kg:.2f} per kg for a level supply")
    F["contract_paragraph_3"] = ("Measured against no contract, " + "; ".join(_p3) + ". ") if _p3 else ""
    F["contract_paragraph_3"] += (
        "What the plant does with hydrogen it cannot sell on the day is the point the contract turns on. It keeps what the "
        "store can hold, makes less of it, or burns it in the LM6000 in place of battery output; burning it returns only a "
        "quarter of the energy that made it, so the optimiser sizes the store and electrolyser so that little is burned for "
        "that reason. Without a buyer for surplus at the gate, all three plants above sit between their no-sales and "
        "sold-as-made designs.")
    F["contract_title"] = "A level daily contract costs more the larger it is"
for k in ("contract_paragraph_1", "contract_paragraph_2", "contract_paragraph_3", "contract_title"):
    F.setdefault(k, "")

# the Benban wind cross-check, needed by the wind paragraphs (the table is built further down)
_xcb = S.get("wind_xcheck", {}).get("benban_scales", {})
if _xcb:
    F["xc_era_ratio_cf"] = pct(_xcb["ERA5, ratio to Ras Ghareb"]["net_cf"], 0)
    F["xc_gwa_ratio_cf"] = pct(_xcb["Global Wind Atlas, ratio to Ras Ghareb"]["net_cf"], 0)

# ---- the wind section's text ----
if WS and BBW in C and RGS in C:
    F["wind_hour_title"] = "Benban's wind blows at night; the Gulf of Suez wind barely changes over the day"
    F["wind_month_title"] = "The Gulf of Suez wind is a summer wind, weakest in the months PV is weakest"
    P("wind_paragraph_1",
      "A wind farm could serve the load at night and in winter, when the PV cannot, and send its surplus to the "
      "electrolyser. Two sites were tested, with the optimiser choosing the wind farm's size together with everything "
      "else and the plant held to 100 MW in every hour of 19 years: Benban itself, and the Gulf of Suez coast west of Ras "
      "Ghareb, where Egypt's wind farms are being built and where the rock salt of the Gulf of Suez rift could hold a "
      "hydrogen cavern. At Benban, wind lowers the hydrogen plant's tariff by USD {bbw_gain} per MWh, to USD "
      "{bbw_tariff_kwh} per kWh: {bbw_wind} MW of wind lets the battery shrink by {bbw_bess_cut} and the plant makes "
      "{bbw_h2_ratio} times as much hydrogen, {bbw_h2_made_kt} kt a year. That rests on a night-time wind that has not "
      "been measured at Benban. At Ras Ghareb, where the wind is proven, the optimiser builds only {rgs_wind} MW and the "
      "plant needs USD {rgs_tariff_kwh} per kWh, {rgs_vs_cav_text} the Benban plant without wind, even with a "
      "salt cavern at under a third of the rock cavern's cost per kg.")
    P("wind_paragraph_2",
      "At Ras Ghareb a turbine with a 182 m rotor on a 110 m tower, the kind being built there, runs at a net capacity "
      "factor of {rg_wind_cf}, inside the 45 to 52% that developers expect for the farms beside the site. Its wind is "
      "strongest in {rg_wind_best_month} ({rg_wind_best_cf}) and weakest in {rg_wind_worst_month} "
      "({rg_wind_worst_cf}), and changes little over the day. At Benban the reanalysis shows the opposite shape: a "
      "midday lull and a strong wind from evening to dawn, {bb_wind_night_cf} of capacity between 19:00 and 06:00 "
      "against {bb_wind_cf} over the year. That is the hour the battery and the turbine cover now. Benban's wind is "
      "uncertain: no wind farm or public measurement exists there. The central case matches the Global Wind Atlas; "
      "checked against the Gulf of Suez farms, ERA5 and the atlas both put it lower, a capacity factor of "
      "{xc_gwa_ratio_cf} to {xc_era_ratio_cf} (see Benban's wind against two other sources, below).")
    P("wind_paragraph_3",
      "Wind is not cheap energy for an electrolyser. A MW of wind costs USD {wind_k_per_mw},000 a year in capital and "
      "running cost at the 14% equity return, so its output costs about USD {rg_wind_mwh_cost} per MWh at Ras Ghareb "
      "and {bb_wind_mwh_cost} at Benban, twice the USD {pv_mwh_cost} of PV. One MWh into the electrolyser and its "
      "compressor makes "
      "{h2_kg_per_mwh} kg of hydrogen, worth USD {h2_gross_lr} at USD {h2_price}/kg after stack wear and water; the "
      "electrolyser's own capital takes USD {ely_cap_mwh} of that even at 8,000 full-load hours a year, which leaves "
      "about USD {h2_pays_lr} for the electricity. At the late-2026 diesel price it is USD {h2_pays_spot}. So no wind "
      "farm pays for itself by making hydrogen to sell. Wind is built only where it serves the load at times the PV "
      "cannot, and then its surplus is free, and goes to hydrogen, as the solar surplus does.")
    P("wind_paragraph_4",
      "That is the point about surplus: power that would otherwise be thrown away is worth turning into hydrogen even at "
      "25% round trip, because the alternative is nothing. The optimiser does this, but it still pays for each MW of "
      "electrolyser, so it sizes the electrolyser to run most of the year on the surplus there is: {cav_ely_hours} "
      "full-load hours at Benban without wind. Wind adds surplus at night, so the electrolyser grows from {cav_ely_x} to "
      "{bbw_ely_x} MW and the hydrogen made from {cav_h2_made_kt} to {bbw_h2_made_kt} kt a year, running much the same "
      "hours, {bbw_ely_hours} a year; {bbw_re_curt_pct} of the PV and wind output is still unused, against {cav_pv_curt_pct} of "
      "the PV output without wind. At Ras Ghareb the wind's surplus comes in summer, on top of the solar surplus: the "
      "electrolyser is {rgs_ely_x} MW, the plant makes {rgs_h2_made_kt} kt a year and {rgs_re_curt_pct} of the PV and "
      "wind output is unused.")
    if D.get("wind", {}).get("bess"):
        P("bess_paragraph",
          "The battery's best size falls when wind is added, but not to zero. Each curve below re-sizes the whole plant "
          "with the battery fixed. Without a battery the plant has to carry every night on hydrogen at 25% round trip, and "
          "the tariff rises steeply; past the optimum, extra battery costs more than the hydrogen it saves. The bottom is "
          "flat: {bess_flat_text}")
    else:   # the sweep did not finish: say only what the plants in the tables show
        P("bess_paragraph",
          "The battery's best size falls when wind is added, but not to zero: the optimiser chooses {bbw_bess_mwh} MWh for "
          "the Benban hydrogen plant with wind against {cav_bess_mwh} MWh without it. A battery returns 86% of what it "
          "stores against 25% for hydrogen burned in the turbine, so it still carries most nights.")
    P("ely_paragraph", "{ely_text}")
    P("salt_paragraph_1",
      "The Gulf of Suez rift holds thick Upper Miocene rock salt, the South Gharib and Zeit Formations, laid down as "
      "the rift closed. Salt caverns have held hydrogen at Teesside in England for decades and in Texas since the 1980s, "
      "and a large one costs about USD 20 to 60 per kg of usable hydrogen, a fraction of steel tubes. The hydrogen "
      "plant at Ras Ghareb wants only {rgs_store} t of usable storage, {rgs_store_days} days of the turbine at full "
      "load, because the battery carries the nights and the turbine runs only {rgs_gt_hours} hours a year. That is "
      "one small cavern, and a small cavern does not get the large one's price: its wells, leaching plant and brine "
      "line cost much the same whatever its size, which puts it at USD 80 to 200 per kg." +
      (" Priced at USD 100, like the rock cavern at Benban, the plant needs USD {rgs_c100_tariff_kwh} per kWh, "
       "{rgs_100_cost} per MWh more." if RGS100 in C else ""))
    P("salt_paragraph_2", "{bigcav_text}")
    P("salt_paragraph_3", "{store_sweep_text}")
    P("lede_3",
      "Wind helps only where it blows when the sun does not. At Benban the reanalysis shows a night-time wind, and "
      "{bbw_wind} MW of it would cut the hydrogen plant's price to USD {bbw_tariff_kwh} per kWh and double its "
      "hydrogen output, but that wind has never been measured, and two other models put it weaker. On the Gulf of Suez, where the wind is proven and a "
      "salt cavern could hold the hydrogen, the wind is a summer wind, the optimiser builds little of it, and the plant "
      "needs USD {rgs_tariff_kwh}.")
    P("wind_summary",
      "<strong>Wind and a salt cavern.</strong> Allowed to add wind, the optimiser builds {bbw_wind} MW at Benban, "
      "where the reanalysis shows a night-time wind: the battery shrinks by {bbw_bess_cut}, the plant makes "
      "{bbw_h2_made_kt} kt of hydrogen a year instead of {cav_h2_made_kt}, and the rock-cavern plant's tariff falls "
      "from USD {cav_tariff_kwh} to {bbw_tariff_kwh} per kWh." +
      (" The diesel-backed plant with wind needs USD {bbwd_tariff_kwh}." if BBWD in C else "") +
      " These need the Benban wind measured first: two other models put it weaker than the central case. On the Gulf "
      "of Suez near Ras Ghareb it builds "
      "only {rgs_wind} MW, and the plant with a salt cavern needs USD {rgs_tariff_kwh}.")
    P("wind_measure_paragraph",
      "Wind at Benban needs a year of measurement before it can be counted on: a met mast or a ground lidar measuring "
      "up to hub height, correlated with the long-term reanalysis, to confirm the night-time wind and its shear. "
      "A Gulf of Suez cavern needs an appraisal well to find clean salt at a workable depth, clear of the old wells of the "
      "Ras Gharib oil field, where 116 were drilled in the Second World War alone; public sources do not give the salt's "
      "depth or thickness at any plot there. Leaching then takes 1.5 to 3 years. A cavern for {rgs_store} t of usable "
      "hydrogen is about {rgs_cav_km3},000 m3 at 6 kg per m3, and leaching it returns about 7 m3 of brine for every m3 "
      "of cavern, some {rgs_brine_mm3} million m3 to the Gulf, which needs an outfall and an environmental permit. "
      "Egypt has no hydrogen cavern yet. Until both are proven, the Benban plants without wind remain the base case.")

CHECKS = os.path.join(SRC, "checks.html")
F["checks_html"] = open(CHECKS).read() if os.path.exists(CHECKS) else "<p>Audit results pending.</p>"
F.update({f"table_{k}": v for k, v in T.items()})

# ------------------------------------------------------------------------------------------------------------
# the lowest LCOE: peak sales, operating life, and every scheme ranked
# ------------------------------------------------------------------------------------------------------------
L30, XF, XS = S.get("life30", {}), S.get("export_firm", {}), S.get("export_src", {})
PD, PC, PCNS = "P_diesel_own_robust", "P_cavern_own_robust", "P_cavern_ns_own_robust"
PBD, PBC, PRG = "P_bbw_diesel_own_robust", "P_bbw_cavern_own_robust", "P_rg_salt_own_robust"
PD100, PC100 = "P_diesel_own_x100_robust", "P_cavern_own_x100_robust"
BBWD_ = "W_bb_diesel_robust"


def xgwh(n):
    return ops(n).get("export_mwh", 0.0) / 1e3 if n in C and C[n]["design"].get("grid_x_mw", 0.0) > 0.5 else 0.0


def lc_firm(n):
    """LCOE of the firm 100 MW with peak sales credited at what they earn (own tariff or fixed price)."""
    return XF[n]["lcoe_firm"] if n in XF else fin(n)["lcoe"]


def lc_all(n):
    """LCOE over every MWh sold, firm and peak, at one price."""
    f = fin(n)
    return f.get("lcoe_all_mwh", f["lcoe"])


EXPORT_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">PV<br>MWac</th><th class=\"num\">Battery<br>MW / MWh</th>"
               "<th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">Peak sales<br>GWh/yr</th>"
               "<th class=\"num\">Turbine<br>h/yr</th><th class=\"num\">H2 sold<br>kt/yr</th><th class=\"num\">Capex<br>USD m</th>"
               "<th class=\"num\">LCOE, every<br>kWh sold</th><th class=\"num\">LCOE of the<br>firm 100 MW</th>"
               "<th class=\"num\">Tariff for 14%<br>equity IRR</th></tr></thead>")


def export_row(n, label):
    f, o, d = fin(n), ops(n), C[n]["design"]
    bess = f"{d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f}" if d["bess_mwh"] > 1 else "none"
    ely = f"{d['ely_mw']:,.1f}" if 0.5 <= d["ely_mw"] < 9.5 else f"{d['ely_mw']:,.0f}"
    sold = o["h2_sold_t"] / 1000 if d["ely_mw"] >= 0.5 else 0.0
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{bess}</td>"
            f"<td class=\"num\">{ely}</td><td class=\"num\">{xgwh(n):,.0f}</td><td class=\"num\">{o['gt_hours']:,.0f}</td>"
            f"<td class=\"num\">{sold:,.1f}</td><td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td>"
            f"<td class=\"num\">{kwh(lc_all(n))}</td><td class=\"num key\">{kwh(lc_firm(n))}</td>"
            f"<td class=\"num\">{kwh(f['tariff'])}</td></tr>")


def grouped(head, groups, row, ncol):
    body = ""
    for g, rows in groups:
        rows = [(n, lab) for n, lab in rows if n in C]
        if rows:
            body += f"<tr class=\"group\"><th colspan=\"{ncol}\" scope=\"rowgroup\">{esc(g)}</th></tr>" + "".join(row(n, lab) for n, lab in rows)
    return "<table class=\"wide\">" + head + "<tbody>" + body + "</tbody></table>" if body else ""


T["design_export"] = grouped(EXPORT_HEAD, [
    ("Benban, PV + battery + one LM6000 on diesel", [
        (DIESEL, "No peak sales"), (PD, "Up to 50 MW more at the peak, paid the plant's own tariff"),
        (PD100, "Up to 100 MW more, own tariff"), ("P_diesel_p120_robust", "Up to 50 MW more, paid USD 120 per MWh"),
        ("P_diesel_p200_robust", "Up to 50 MW more, paid USD 200 per MWh"), ("P_diesel_p260_robust", "Up to 50 MW more, paid USD 260 per MWh")]),
    ("Benban, hydrogen plant with a rock cavern", [
        (CAV, "No peak sales, hydrogen sold"), (PC, "Up to 50 MW more at the peak, own tariff"),
        (PC100, "Up to 100 MW more, own tariff"), ("P_cavern_p120_robust", "Up to 50 MW more, paid USD 120 per MWh"),
        ("P_cavern_p200_robust", "Up to 50 MW more, paid USD 200 per MWh"), ("P_cavern_p260_robust", "Up to 50 MW more, paid USD 260 per MWh"),
        (CAV_NS, "No peak sales, no hydrogen sold"), (PCNS, "No hydrogen sold, up to 50 MW more at the peak, own tariff")]),
    ("With wind (Benban wind not measured)", [
        (BBWD_, "Benban wind + PV + battery + LM6000 on diesel"), (PBD, "Same, up to 50 MW more at the peak, own tariff"),
        ("W_bb_cavern_robust", "Benban hydrogen plant with wind"), (PBC, "Same, up to 50 MW more at the peak, own tariff"),
        ("W_rg_salt_robust", "Ras Ghareb, salt cavern"), (PRG, "Same, up to 50 MW more at the peak, own tariff")]),
], export_row, 11)

# the cost of the firm 100 MW against the price paid for peak power
_xs = []
for key, (base, own, pat, slot, name) in dict(
        diesel=(DIESEL, PD, "P_diesel_p{}_robust", 1, "Diesel-backed plant"),
        cavern=(CAV, PC, "P_cavern_p{}_robust", 3, "Hydrogen plant, rock cavern")).items():
    if base not in C:
        continue
    pts = [dict(x=0, y=lc_firm(base), gwh=0.0, lab="no peak sales")]
    if own in C:
        pts.append(dict(x=round(fin(own)["tariff"], 1), y=lc_firm(own), gwh=xgwh(own), lab="paid its own tariff"))
    for p in (120, 200, 260):
        n = pat.format(p)
        if n in C:
            pts.append(dict(x=p, y=lc_firm(n), gwh=xgwh(n), lab=f"paid USD {p}"))
    _xs.append(dict(name=name, slot=slot, pts=sorted(pts, key=lambda q: q["x"])))
if _xs:
    D["export"] = dict(series=_xs, range=[5 * math.floor(min(p["y"] for s_ in _xs for p in s_["pts"]) / 5) - 5,
                                          5 * math.ceil(max(p["y"] for s_ in _xs for p in s_["pts"]) / 5) + 5])


def _gain(base, new):
    return f"{lc_firm(base) - lc_firm(new):.1f}" if base in C and new in C else "??"


F["export_title"] = "Selling more at the evening peak"
for k, (b, n) in dict(xd=(DIESEL, PD), xc=(CAV, PC), xcns=(CAV_NS, PCNS), xbd=(BBWD_, PBD), xbc=("W_bb_cavern_robust", PBC),
                      xrg=("W_rg_salt_robust", PRG), xd100=(DIESEL, PD100), xc100=(CAV, PC100)).items():
    if b in C and n in C:
        F[f"{k}_gain"] = _gain(b, n)
        F[f"{k}_lcoe_kwh"] = kwh(lc_all(n))
        F[f"{k}_tariff_kwh"] = kwh(fin(n)["tariff"])
        F[f"{k}_gwh"] = n0(xgwh(n))
        F[f"{k}_bess_add"] = n0(C[n]["design"]["bess_mwh"] - C[b]["design"]["bess_mwh"])
        F[f"{k}_pv_add"] = n0(C[n]["design"]["pv_mwac"] - C[b]["design"]["pv_mwac"])
        F[f"{k}_gt_add_mwh"] = n0(ops(n)["gt_mwh"] - ops(b)["gt_mwh"])
        F[f"{k}_h2_sold_kt"] = f"{ops(n)['h2_sold_t'] / 1000:.1f}" if C[n]["design"]["ely_mw"] >= 0.5 else "0.0"
        F[f"{k}_ely"] = n0(C[n]["design"]["ely_mw"])
        F[f"{k}_base_lcoe_kwh"] = kwh(lc_all(b))
        F[f"{k}_base_tariff_kwh"] = kwh(fin(b)["tariff"])
if PD in C and DIESEL in C:
    _gx = ops(PD).get("export_mwh", 0.0)
    _gt = max(0.0, ops(PD)["gt_mwh"] - ops(DIESEL)["gt_mwh"])
    F["xd_gt_share"] = pct(min(1.0, _gt / max(_gx, 1.0)), 0)
    _dpv = C[PD]["design"]["pv_mwac"] - C[DIESEL]["design"]["pv_mwac"]
    _dbe = C[PD]["design"]["bess_mwh"] - C[DIESEL]["design"]["bess_mwh"]
    _dgt = ops(PD)["gt_mwh"] - ops(DIESEL)["gt_mwh"]
    F["xd_how"] = (
        (f"the optimiser adds {_dpv:,.0f} MW of PV and {_dbe:,.0f} MWh of battery" if _dpv > 10 or _dbe > 100 else
         f"the optimiser hardly changes the plant ({_dpv:+,.0f} MW of PV, {_dbe:+,.0f} MWh of battery): the peak sales "
         f"use PV output that was spilled and battery capacity that sat partly idle on most evenings")
        + (f", and the turbine runs less, not more: {abs(_dgt):,.0f} MWh a year less" if _dgt < -100 else
           f", and the turbine's yearly output rises by only {_dgt:,.0f} MWh against {_gx / 1e3:,.0f} GWh of peak sales"))
    P("export_paragraph_1",
      "The plant does not have to stop at 100 MW. In the cases below it may sell up to 50 MW more, the LM6000's rating, "
      "in the evening peak, 18:00 to 22:00 every day, when Egypt's demand is highest. The optimiser decides how much to "
      "sell, from which source, and how big to build the extra grid connection, at USD 60 per kW. The firm 100 MW still "
      "comes first in every hour of every weather year. Paid the plant's own tariff for the extra energy, the "
      "diesel-backed plant sells {xd_gwh} GWh a year at the peak, and its LCOE over every kWh sold falls from USD "
      "{xd_base_lcoe_kwh} to {xd_lcoe_kwh}; its tariff falls from USD {xd_base_tariff_kwh} to {xd_tariff_kwh}.")
    P("export_paragraph_2",
      "The extra energy does not come from the LM6000. Burning diesel at USD 0.65 per litre, or hydrogen that could "
      "be sold at the same price per unit of energy, costs about USD {gt_fuel_cost} per MWh in fuel before the "
      "turbine's own running cost. A MWh of midday PV moved to the evening by battery costs much less, so "
      "{xd_how}. The turbine stays what it was: the reserve for the night and for bad weather."
      + (" The hydrogen plant goes further. With peak sales at its own tariff the optimiser shrinks the electrolyser "
         "to {xc_ely} MW and sells {xc_h2_sold_kt} kt of hydrogen a year: the surplus PV earns more sold into the "
         "evening peak through the battery than as hydrogen at the diesel-parity price. Its LCOE over every kWh "
         "sold falls from USD {xc_base_lcoe_kwh} to {xc_lcoe_kwh}." if PC in C else ""))
_fp = []
for pat, lab, base in (("P_diesel_p{}_robust", "diesel-backed plant", DIESEL), ("P_cavern_p{}_robust", "hydrogen plant", CAV)):
    pts = [(p, pat.format(p)) for p in (120, 200, 260) if pat.format(p) in C]
    if pts and base in C:
        _fp.append(f"for the {lab} the firm 100 MW then cost " + ", ".join(
            f"USD {kwh(lc_firm(n))} per kWh at USD {p}" for p, n in pts) + f", against {kwh(lc_firm(base))} with no peak sales")
F["export_paragraph_3"] = ((
    "If the grid pays a fixed price for peak energy instead, every kWh sold at the peak lowers the cost of the firm "
    "power further. USD 120 per MWh is what Egypt's thermal fleet costs on imported LNG at long-run prices, the "
    "benchmark used above; USD 260 is the same fleet at late-2026 spot LNG. Selling up to 50 MW, " + "; ".join(_fp) +
    ". The turbine joins in only above its fuel cost, about USD {gt_fuel_cost} per MWh, and only once the battery "
    "has done what it can.").format_map(_Safe(F))) if _fp else ""
if PD100 in C and PD in C:
    F["export_paragraph_3"] += (f" With up to 100 MW of peak sales the diesel-backed plant's LCOE over every kWh sold is "
                                f"USD {kwh(lc_all(PD100))}, against {kwh(lc_all(PD))} with 50 MW.")

# ---- every scheme by LCOE ----
SPLIT, PSPLIT, SPLIT850 = "W_split_cavern_robust", "P_split_cavern_own_robust", "W_split_cavern_wc850_robust"
BB850, RG850 = "W_bb_cavern_wc850_robust", "W_rg_salt_wc850_robust"
RANK = [  # (case, label, note); life30 rows are marked with a trailing "+30"
    (DIESEL, "PV + battery + one LM6000 on diesel", "firm, 19 years"),
    (PD, "Same, selling up to 50 MW more at the evening peak", "firm, 19 years"),
    (PD100, "Same, selling up to 100 MW more at the peak", "firm, 19 years"),
    (DIESEL + "+40", "PV + battery + one LM6000 on diesel, 40-year life", "firm, 19 years; 40-year life"),
    (PD + "+40", "Same with peak sales, 40-year life", "firm, 19 years; 40-year life"),
    (DIESEL + "+50", "PV + battery + one LM6000 on diesel, 50-year life", "firm, 19 years; 50-year life"),
    (CAV, "Hydrogen plant, rock cavern, hydrogen sold", "firm, 19 years"),
    (PC, "Same, selling up to 50 MW more at the peak", "firm, 19 years"),
    (CAV + "+40", "Hydrogen plant, rock cavern, 40-year life", "firm, 19 years; 40-year life"),
    (PC + "+40", "Same with peak sales, 40-year life", "firm, 19 years; 40-year life"),
    (CAV + "+50", "Hydrogen plant, rock cavern, 50-year life", "firm, 19 years; 50-year life"),
    (CAV_NS, "Hydrogen plant, rock cavern, nothing sold but power", "firm, 19 years"),
    (PCNS, "Same, selling up to 50 MW more at the peak", "firm, 19 years"),
    (REF, "Hydrogen plant, steel-tube store", "firm, 19 years"),
    (PVB, "PV + battery, no turbine", "firm, 19 years"),
    (BBWD_, "Benban wind + PV + battery + LM6000 on diesel", "firm, 19 years; Benban wind not measured"),
    (PBD, "Same, selling up to 50 MW more at the peak", "firm, 19 years; Benban wind not measured"),
    ("W_bb_cavern_robust", "Benban hydrogen plant with wind", "firm, 19 years; Benban wind not measured"),
    (PBC, "Same, selling up to 50 MW more at the peak", "firm, 19 years; Benban wind not measured"),
    ("W_rg_salt_robust", "Ras Ghareb hydrogen plant, wind + salt cavern", "firm, 19 years"),
    (PRG, "Same, selling up to 50 MW more at the peak", "firm, 19 years"),
    (SPLIT, "Benban PV + Gulf of Suez wind over the grid, rock cavern", "firm, 19 years; grid charge assumed"),
    (PSPLIT, "Same, selling up to 50 MW more at the peak", "firm, 19 years; grid charge assumed"),
    (BB850, "Benban hydrogen plant with wind at USD 850 per kW", "firm, 19 years; Benban wind not measured; sensitivity"),
    (SPLIT850, "Benban PV + Gulf of Suez wind at USD 850 per kW, rock cavern", "firm, 19 years; sensitivity"),
    (RG850, "Ras Ghareb hydrogen plant, wind at USD 850 per kW", "firm, 19 years; sensitivity"),
    ("R_pv_battery_unserved_0.010", "PV + battery, grid covers 1% of the year's energy", "not firm; 2009 weather only"),
    ("R_h2_unserved_0.010", "Hydrogen plant, grid covers 1% of the year's energy", "not firm; 2009 weather only"),
]


def _rank_vals(key):
    if "+" in key:          # a longer life: same design re-priced, tariff with refurbishment 70% debt-financed
        n, life = key.split("+")
        r = next((x for x in S.get("life", {}).get("cases", {}).get(n, {}).get("rows", []) if x["life"] == int(life)), None)
        if r is None or n not in C:
            return None
        return dict(n=n, lcoe=r["lcoe"], tariff=r["S2"]["tariff"])
    if key not in C:
        return None
    mean = not key.startswith("R_")
    return dict(n=key, lcoe=lc_all(key) if mean else fin(key, False)["lcoe"], tariff=fin(key, mean)["tariff"])


_rk = [(v, lab, note) for key, lab, note in RANK if (v := _rank_vals(key))]


TXT_LABEL = {   # how a plant is named in running text
    DIESEL: "a plant of PV, a battery and one LM6000 on diesel",
    PD: "a plant of PV, a battery and one LM6000 on diesel that also sells up to 50 MW more at the evening peak",
    PD100: "a plant of PV, a battery and one LM6000 on diesel that also sells up to 100 MW more at the evening peak",
    CAV: "the hydrogen plant with a rock-cavern store, selling its spare hydrogen",
    PC: "the rock-cavern hydrogen plant, also selling up to 50 MW more at the evening peak",
    CAV_NS: "the rock-cavern hydrogen plant selling nothing but power",
    PCNS: "the rock-cavern hydrogen plant selling no hydrogen but up to 50 MW more at the evening peak",
    REF: "the hydrogen plant with a steel-tube store",
    "W_rg_salt_robust": "the Ras Ghareb hydrogen plant with wind and a salt cavern",
    PRG: "the Ras Ghareb hydrogen plant with wind and a salt cavern, also selling up to 50 MW more at the peak",
    "W_split_cavern_robust": "the rock-cavern hydrogen plant at Benban with wind from the Gulf of Suez carried over the grid",
    "P_split_cavern_own_robust": ("the rock-cavern hydrogen plant at Benban with Gulf of Suez wind carried over the grid, "
                                  "also selling up to 50 MW more at the peak"),
}


def _full_label(n, lab):
    """A "Same, ..." row's label written out in full from the row it follows in RANK."""
    if n in TXT_LABEL:
        return TXT_LABEL[n]
    if not lab.startswith("Same"):
        return lab
    keys = [k for k, _, _ in RANK]
    i = keys.index(n) if n in keys else -1
    while i > 0 and RANK[i][1].startswith("Same"):
        i -= 1
    return RANK[i][1] + lab[4:] if i >= 0 else lab
_firm = sorted([r for r in _rk if not r[2].startswith("not firm")], key=lambda r: r[0]["lcoe"])
_nf = sorted([r for r in _rk if r[2].startswith("not firm")], key=lambda r: r[0]["lcoe"])


def rank_row(r):
    v, lab, note = r
    n = v["n"]
    o = ops(n, not n.startswith("R_"))
    gwh = (o["load_mwh"] - o["unserved_mwh"]) / 1e3 + xgwh(n)
    h2 = o["h2_sold_t"] / 1000 if C[n]["design"]["ely_mw"] >= 0.5 else 0.0
    return (f"<tr><th scope=\"row\">{esc(lab)}</th><td class=\"num key\">{kwh(v['lcoe'])}</td><td class=\"num\">{kwh(v['tariff'])}</td>"
            f"<td class=\"num\">{gwh:,.0f}</td><td class=\"num\">{h2:,.1f}</td><td>{esc(note)}</td></tr>")


RANK_HEAD = ("<thead><tr><th>Plant and operating scheme</th><th class=\"num\">LCOE<br>USD/kWh</th>"
             "<th class=\"num\">Tariff for 14%<br>equity IRR, USD/kWh</th><th class=\"num\">Electricity sold<br>GWh/yr</th>"
             "<th class=\"num\">H2 sold<br>kt/yr</th><th>Basis</th></tr></thead>")
T["lcoe_rank"] = ("<table class=\"wide\">" + RANK_HEAD + "<tbody>"
                  + "<tr class=\"group\"><th colspan=\"6\" scope=\"rowgroup\">Firm: 100 MW in every hour of 2005 to 2023</th></tr>"
                  + "".join(rank_row(r) for r in _firm)
                  + ("<tr class=\"group\"><th colspan=\"6\" scope=\"rowgroup\">Not firm, for comparison</th></tr>"
                     + "".join(rank_row(r) for r in _nf) if _nf else "")
                  + "</tbody></table>") if _firm else ""

# the best firm scheme on measured resources and the standard 25-year life
_ok = [r for r in _firm if "not measured" not in r[2] and "-year life" not in r[2] and "sensitivity" not in r[2]]
if _ok:
    b = _ok[0]
    F["best_label"] = _full_label(b[0]["n"], b[1])
    F["best_lcoe_kwh"], F["best_tariff_kwh"] = kwh(b[0]["lcoe"]), kwh(b[0]["tariff"])
    _bn = b[0]["n"]
    F["best_capex_m"] = n0(fin(_bn)["capex_total"] / 1e6)
    _h2best = [r for r in _ok if C[r[0]["n"]]["design"]["ely_mw"] >= 0.5 or r[0]["n"] in (CAV, PC, PCNS, REF)]
    F["best_h2_label"] = _h2best[0][1] if _h2best else ""
    if _h2best:
        hb = _h2best[0]
        lab = _full_label(hb[0]["n"], hb[1])
        lab = lab[0].lower() + lab[1:] if lab.split()[0] not in ("PV", "LM6000", "Benban", "Ras") else lab
        F["best_h2_tile"] = (TXT_LABEL.get(hb[0]["n"], lab)).replace("the ", "", 1)
        F["best_h2_label"], F["best_h2_lcoe_kwh"], F["best_h2_tariff_kwh"] = lab, kwh(hb[0]["lcoe"]), kwh(hb[0]["tariff"])
if DIESEL in L30 and DIESEL in C:
    F["life30_gain"] = f"{lc_all(DIESEL) - L30[DIESEL]['lcoe']:.1f}"
    F["life30_gain_t"] = f"{fin(DIESEL)['tariff'] - L30[DIESEL]['tariff']:.1f}"
if CAV in L30 and CAV in C:
    F["life30_gain_cav"] = f"{lc_all(CAV) - L30[CAV]['lcoe']:.1f}"
if "R_pv_battery_unserved_0.010" in C:
    F["nf1_lcoe_kwh"] = kwh(fin("R_pv_battery_unserved_0.010", False)["lcoe"])
P("lcoe_paragraph_1",
  "Ranked by LCOE, the cheapest firm plant on measured resources is {best_label}: USD {best_lcoe_kwh} per kWh, "
  "or USD {best_tariff_kwh} as a tariff that gives the 14% equity return. The cheapest without diesel is "
  "{best_h2_label}, at USD {best_h2_lcoe_kwh} per kWh (tariff {best_h2_tariff_kwh}). Four things lower the "
  "LCOE further: selling extra power into the evening peak, wind at Benban if its night wind is confirmed, a "
  "longer life with refurbishment, and letting the grid cover a small share of the energy, which gives up firm power.")
P("lcoe_paragraph_2",
  "How the cost is spread. Every plant is costed over 25 years of operation after two years of construction, and "
  "every piece of equipment is paid off within those 25 years. Parts that wear out sooner are replaced inside the "
  "period and those costs are in the LCOE: PV inverters in year 14 and modules added each year to make up for "
  "0.5% a year of lost output; battery cells topped up each year and replaced in year 20, battery inverters in year "
  "15; electrolyser stacks every 80,000 hours, charged per MWh they process; the LM6000's overhauls from its running "
  "cost of USD 9 per MWh. Parts that last longer than 25 years, the PV modules, the caverns, the turbine's casing and "
  "the grid connection, are given no value at the end, and 2% of the capital cost is spent on decommissioning in "
  "year 25. The LCOE discounts at the {wacc} after-tax cost of capital. The tariff for a 14% equity return is higher "
  "because the 70% debt is repaid in 18 years, so equity carries the last seven years alone. Egyptian power purchase "
  "agreements usually run 25 years; running longer needs a second contract, below.")

# ---- the mix of wind and solar for the hydrogen plant ----
def wshare(n):
    """Wind's share of the renewable energy the plant could generate (before any is spilled), 19-year mean."""
    o = ops(n)
    w = o.get("wind_avail_mwh", 0.0) if C[n]["design"].get("wind_mw", 0.0) > 0.5 else 0.0
    return w / max(w + o.get("pv_avail_mwh", 0.0), 1.0)


MIX_HEAD = ("<thead><tr><th>Plant</th><th class=\"num\">Wind<br>MW</th><th class=\"num\">PV<br>MWac</th>"
            "<th class=\"num\">Wind share of<br>generation</th><th class=\"num\">Battery<br>MWh</th>"
            "<th class=\"num\">Electro-<br>lyser, MW</th><th class=\"num\">H2 sold<br>kt/yr</th>"
            "<th class=\"num\">Peak sales<br>GWh/yr</th><th class=\"num\">Capex<br>USD m</th>"
            "<th class=\"num\">LCOE<br>USD/kWh</th><th class=\"num\">Tariff for 14%<br>equity IRR</th></tr></thead>")


def mix_row(n, label):
    if n in NOT_FIRM:
        label += " (short in some years)"
    f, o, d = fin(n), ops(n), C[n]["design"]
    ely = f"{d['ely_mw']:,.1f}" if 0.5 <= d["ely_mw"] < 9.5 else f"{d['ely_mw']:,.0f}"
    sold = o["h2_sold_t"] / 1000 if d["ely_mw"] >= 0.5 else 0.0
    return (f"<tr><th scope=\"row\">{esc(label)}</th><td class=\"num\">{d.get('wind_mw', 0.0):,.0f}</td>"
            f"<td class=\"num\">{d['pv_mwac']:,.0f}</td><td class=\"num\">{pct(wshare(n), 0)}</td>"
            f"<td class=\"num\">{d['bess_mwh']:,.0f}</td><td class=\"num\">{ely}</td><td class=\"num\">{sold:,.1f}</td>"
            f"<td class=\"num\">{xgwh(n):,.0f}</td><td class=\"num\">{f['capex_total'] / 1e6:,.0f}</td>"
            f"<td class=\"num key\">{kwh(lc_all(n))}</td><td class=\"num\">{kwh(f['tariff'])}</td></tr>")


RGNW, RGWO = "W_rg_salt_no_wind_robust", "W_rg_salt_wind_only_robust"
T["design_mix"] = grouped(MIX_HEAD, [
    ("Benban: PV, battery, rock cavern and one LM6000, with wind from three places", [
        (CAV, "No wind"), (BBW, "Wind next to the PV at Benban (not measured)"),
        (SPLIT, "Wind on the Gulf of Suez, carried over the grid"),
        (BB850, "Benban wind at USD 850 per kW"), (SPLIT850, "Gulf of Suez wind at USD 850 per kW"),
        (PBC, "Benban wind, selling up to 50 MW more at the peak"),
        (PSPLIT, "Gulf of Suez wind, selling up to 50 MW more at the peak")]),
    ("Ras Ghareb: everything on the Gulf of Suez, salt cavern", [
        (RGNW, "No wind"), (RGS, "Wind and PV, mix chosen by the optimiser"), (RG850, "Wind at USD 850 per kW"),
        (RGWO, "Wind only, no PV"), (PRG, "Wind and PV, selling up to 50 MW more at the peak")]),
    ("For comparison: the lowest-LCOE plants, which burn diesel", [
        (DIESEL, "Benban PV + battery + one LM6000 on diesel"), (BBWD_, "Same with Benban wind (not measured)"),
        (PBD, "Same with wind, selling up to 50 MW more at the peak")]),
], mix_row, 11)


def _lc(n):
    return lc_all(n) if n in C else float("nan")


if CAV in C and BBW in C:
    F["mx_cav_lcoe"], F["mx_bbw_lcoe"] = kwh(_lc(CAV)), kwh(_lc(BBW))
    F["mx_bbw_gain"] = f"{_lc(CAV) - _lc(BBW):.1f}"
    _dc, _db = C[CAV]["design"], C[BBW]["design"]
    F["mx_bbw_wind"], F["mx_bbw_pv"], F["mx_cav_pv"] = n0(_db["wind_mw"]), n0(_db["pv_mwac"]), n0(_dc["pv_mwac"])
    F["mx_bbw_bess"], F["mx_cav_bess"] = n0(_db["bess_mwh"]), n0(_dc["bess_mwh"])
    F["mx_bbw_share"] = pct(wshare(BBW), 0)
    F["mx_bbw_h2"], F["mx_cav_h2"] = f"{ops(BBW)['h2_sold_t'] / 1000:.1f}", f"{ops(CAV)['h2_sold_t'] / 1000:.1f}"

    def _chg(pairs):
        """'cuts the PV from 422 to 315 MW and the battery from 1,532 to 1,039 MWh', verbs shared when they agree."""
        out, last = [], None
        for what, x0, x1, unit in pairs:
            verb = "keeps" if abs(x0 - x1) < 1 else ("cuts" if x1 < x0 else "raises")
            body = f"the {what} at {x0:,.0f} {unit}" if verb == "keeps" else f"the {what} from {x0:,.0f} to {x1:,.0f} {unit}"
            out.append(body if verb == last else f"{verb} {body}")
            last = verb
        return " and ".join(out)
    F["mx_bbw_how"] = _chg([("PV", _dc["pv_mwac"], _db["pv_mwac"], "MW"), ("battery", _dc["bess_mwh"], _db["bess_mwh"], "MWh")])
if RGS in C and RGNW in C:
    F["mx_rgs_wind"], F["mx_rgs_lcoe"], F["mx_rgnw_lcoe"] = n0(C[RGS]["design"]["wind_mw"]), kwh(_lc(RGS)), kwh(_lc(RGNW))
    F["mx_rgs_gain"] = f"{_lc(RGNW) - _lc(RGS):.1f}"
    F["mx_rgs_share"] = pct(wshare(RGS), 0)
if RGWO in C:
    F["mx_rgwo_lcoe"] = kwh(_lc(RGWO))
_mx = []
if SPLIT in C and CAV in C:
    _ds = C[SPLIT]["design"]
    F["mx_split_wind"], F["mx_split_pv"], F["mx_split_lcoe"] = n0(_ds["wind_mw"]), n0(_ds["pv_mwac"]), kwh(_lc(SPLIT))
    F["mx_split_gain"] = f"{_lc(CAV) - _lc(SPLIT):.1f}"
    F["mx_split_share"] = pct(wshare(SPLIT), 0)
    _o = ops(SPLIT)
    F["mx_split_spill"] = pct(_o.get("wind_curtailed_mwh", 0.0) / max(_o.get("wind_avail_mwh", 0.0), 1.0), 0)
    _g = _lc(CAV) - _lc(SPLIT)
    F["mx_split_vs"] = (f"USD {_g:.1f} per MWh below" if _g >= 0.05 else
                        "the same as" if _g > -0.05 else f"USD {-_g:.1f} per MWh above")
    # the reason, stated only when the numbers show it: less Gulf wind taken than Benban wind
    F["mx_split_why"] = ("The Gulf's wind is plentiful, but most of it comes in summer and in the afternoon and evening, "
                         "when Benban's PV and battery already have a surplus, and little in winter, when the plant needs it."
                         if BBW in C and _ds["wind_mw"] < C[BBW]["design"]["wind_mw"] else "")
for n, k in ((BB850, "bb850"), (SPLIT850, "split850"), (RG850, "rg850")):
    if n in C:
        F[f"mx_{k}_wind"], F[f"mx_{k}_lcoe"] = n0(C[n]["design"]["wind_mw"]), kwh(_lc(n))
        F[f"mx_{k}_share"] = pct(wshare(n), 0)
for n, k in ((PBC, "pbc"), (PSPLIT, "psplit"), (PRG, "prg")):
    if n in C:
        F[f"mx_{k}_lcoe"] = kwh(_lc(n))

# the wind-size curves, now in LCOE
_wt = []
for case, lab in ((BBW, "with Benban wind"), (SPLIT, "with Gulf of Suez wind carried to Benban"), (RGS, "at Ras Ghareb")):
    pts = _sw("wsweep", case)
    if not pts:
        continue
    o, z = _opt(pts), _at(pts, 0)
    bl = min(p["lcoe"] for p in pts)
    near = [p["x"] for p in pts if p["lcoe"] <= bl + 1.0]
    big = max(pts, key=lambda p: p["x"])
    t = f"{lab[0].upper() + lab[1:]}, any wind farm from {min(near):,.0f} to {max(near):,.0f} MW keeps the LCOE within USD 1 per MWh of the best"
    if z:
        t += f"; with none it is USD {z['lcoe'] - o['lcoe']:.1f} per MWh higher"
    if big["x"] > o["x"]:
        t += (f", and with {big['x']:,.0f} MW it is USD {big['lcoe'] - o['lcoe']:.1f} higher while the plant makes "
              f"{big['h2'] / 1000:.1f} kt of hydrogen a year against {o['h2'] / 1000:.1f}")
    _wt.append(t)
F["mx_sweep_text"] = ("On the design years, " + "; ".join(_wt[:1]) + ". " + ". ".join(_wt[1:]) + ".") if _wt else ""
F["wsweep_title"] = "LCOE against the size of the wind farm"
_w1, _w2 = _sw("wsweep", BBW), _sw("wsweep", RGS)
if _w1 and _w2:
    _g1 = (_at(_w1, 0) or {"lcoe": float("nan")})["lcoe"] - _opt(_w1)["lcoe"]
    _g2 = (_at(_w2, 0) or {"lcoe": float("nan")})["lcoe"] - _opt(_w2)["lcoe"]
    if _g1 == _g1 and _g2 == _g2:
        F["wsweep_title"] = (f"Without wind the LCOE is USD {_g1:.1f} per MWh higher with Benban's night wind and "
                             f"{_g2:.1f} higher at Ras Ghareb")

if "mx_bbw_lcoe" in F and "mx_rgs_lcoe" in F:
    P("mix_paragraph_1",
      "Every wind case on this page lets the optimiser choose the wind farm, the PV, the battery, the electrolyser and "
      "the store together, for the lowest cost of the firm 100 MW with hydrogen sold at diesel parity, so the mix in the "
      "table is already the best one for each place. What decides it is when the wind blows, more than how much. "
      "Benban's wind, as the reanalysis gives it, blows hardest at night ({bb_wind_night_cf} of capacity), when the PV is "
      "off and the battery would otherwise carry the load. The optimiser takes {mx_bbw_wind} MW of it, {mx_bbw_how}, and "
      "the LCOE goes from USD {mx_cav_lcoe} to {mx_bbw_lcoe} per kWh while hydrogen sold goes from {mx_cav_h2} to "
      "{mx_bbw_h2} kt a year. Wind then gives {mx_bbw_share} of the energy generated. Ras Ghareb's wind is stronger over "
      "the year, {rg_wind_cf} of capacity, but weak in winter ({rg_wind_worst_cf} in {rg_wind_worst_month}), when the "
      "sun is also low, so it does little for the winter weeks that size the plant: the optimiser takes {mx_rgs_wind} "
      "MW, {mx_rgs_share} of the energy, and the LCOE is USD {mx_rgs_lcoe} per kWh against {mx_rgnw_lcoe} with no wind.")
if "mx_split_lcoe" in F:
    P("mix_paragraph_2",
      "Wind from the Gulf of Suez can also reach Benban over the national grid: the farm sits near Ras Ghareb, the PV, "
      "battery, electrolyser and cavern stay at Benban, and the plant pays an assumed USD 5 per MWh to use the grid and "
      "loses 3% of the wind on the way. The optimiser takes {mx_split_wind} MW, {mx_split_share} of the energy, and "
      "spills {mx_split_spill} of what it makes; the LCOE is USD {mx_split_lcoe} per kWh, {mx_split_vs} the plant with no "
      "wind. {mx_split_why}")
_c850 = [f"{lab} {F[f'mx_{k}_wind']} MW (LCOE USD {F[f'mx_{k}_lcoe']} per kWh)"
         for k, lab in (("bb850", "Benban wind"), ("split850", "Gulf of Suez wind carried to Benban"), ("rg850", "Ras Ghareb"))
         if f"mx_{k}_lcoe" in F]
F["mx_850_text"] = (("If wind costs USD 850 per kW, as the 900 MW Shadwan farm proposes, rather than 1,100, the optimiser "
                     "takes " + "; ".join(_c850) + ".") if _c850 else "")
_pk = [f"{lab} USD {F[f'mx_{k}_lcoe']}" for k, lab in (("pbc", "with Benban wind"), ("psplit", "with Gulf of Suez wind"),
                                                        ("prg", "at Ras Ghareb")) if f"mx_{k}_lcoe" in F]
F["mx_peak_text"] = (("Selling up to 50 MW more into the evening peak at the plant's own tariff lowers each mix further, "
                      "to " + "; ".join(_pk) + " per kWh over every kWh sold.") if _pk else "")
F["mix_paragraph_3"] = " ".join(t for t in (F["mx_850_text"], F["mx_sweep_text"], F["mx_peak_text"]) if t)
_best_mix = min((n for n in (BBW, SPLIT, RGS, CAV, RGNW, PBC, PSPLIT, PRG) if n in C), key=_lc, default=None)
_best_meas = min((n for n in (SPLIT, RGS, CAV, RGNW, PSPLIT, PRG, PC) if n in C), key=_lc, default=None)
MIX_LAB = {BBW: "Benban PV with Benban wind", SPLIT: "Benban PV with Gulf of Suez wind over the grid",
           RGS: "Ras Ghareb PV and wind", CAV: "Benban PV with no wind", RGNW: "Ras Ghareb PV with no wind",
           PBC: "Benban PV with Benban wind, selling extra power at the peak",
           PSPLIT: "Benban PV with Gulf of Suez wind over the grid, selling extra power at the peak",
           PRG: "Ras Ghareb PV and wind, selling extra power at the peak",
           PC: "Benban PV with no wind, selling extra power at the peak"}
if _best_mix and _best_meas:
    F["mx_best"], F["mx_best_lcoe"] = MIX_LAB[_best_mix], kwh(_lc(_best_mix))
    F["mx_best_meas"], F["mx_best_meas_lcoe"] = MIX_LAB[_best_meas], kwh(_lc(_best_meas))
    if _best_mix in (BBW, PBC):
        P("mix_paragraph_4",
          "So the best mix for the hydrogen plant is {mx_best}, at USD {mx_best_lcoe} per kWh, but it rests on night "
          "wind at Benban that nobody has measured. On resources that have been measured the best is {mx_best_meas}, at "
          "USD {mx_best_meas_lcoe}. A year of mast or lidar measurement at Benban would settle which; until then wind "
          "there is an option to test, not a basis for the tariff.")
    else:
        P("mix_paragraph_4", "So the best mix for the hydrogen plant is {mx_best}, at USD {mx_best_lcoe} per kWh.")
F["mix_title"] = ("Night wind cuts the battery and the LCOE; Gulf of Suez wind adds little to a firm plant"
                  if "mx_split_gain" in F and "mx_bbw_gain" in F and float(F["mx_bbw_gain"]) > 2 * max(float(F["mx_split_gain"]), 0.0)
                  else "The best mix of wind and solar for the hydrogen plant")


# ---- 25 to 50 years: refurbishment, refinancing and what the extension costs ----
LIFE_BASIS = ("Set with a review panel of three specialists (PV and wind; storage, hydrogen and turbine; finance and tax), "
              "each proposal challenged by a second reviewer, from recalled sources; web search was not available and only "
              "PwC's Egypt tax summary was read online. Module wear-out rates, wind life-extension costs and the price of a "
              "second contract are the least certain")
LF = S.get("life", {})
LFC = LF.get("cases", {})
LIFE_LAB = {DIESEL: "PV + battery + LM6000 on diesel", PD: "Same, selling up to 50 MW more at the peak",
            CAV: "Hydrogen plant, rock cavern", PC: "Same, selling up to 50 MW more at the peak",
            REF: "Hydrogen plant, steel tubes", BBWD_: "Benban wind + PV + LM6000 on diesel (wind not measured)",
            "W_bb_cavern_robust": "Benban hydrogen plant with wind (not measured)",
            "W_rg_salt_robust": "Ras Ghareb hydrogen plant, wind + salt cavern",
            "W_split_cavern_robust": "Benban hydrogen plant with Gulf of Suez wind over the grid"}
from params import BASE as _PB
_FB = _PB.fin
_EXT_P = 0.8          # report_data.EXT_P


def _lrow(n, life):
    return next((r for r in LFC[n]["rows"] if r["life"] == life), None) if n in LFC else None


def life_row(n, label):
    rs = {r["life"]: r for r in LFC[n]["rows"]}
    r25, r50 = rs[25], rs[max(rs)]
    cells = "".join(f"<td class=\"num{' key' if L in (40, 50) else ''}\">{kwh(rs[L]['lcoe'])}</td>" for L in LF["lives"])
    return (f"<tr><th scope=\"row\">{esc(label)}</th>{cells}<td class=\"num\">{kwh(r50['lcoe_exp'])}</td>"
            f"<td class=\"num\">{kwh(r25['S2']['tariff'])}</td><td class=\"num\">{kwh(r50['S3']['tariff'])}</td>"
            f"<td class=\"num\">{kwh(r50['ext_price'])}</td></tr>")


if LFC:
    _lh = "".join(f"<th class=\"num\">{L}<br>years</th>" for L in LF["lives"])
    LIFE_HEAD = ("<thead><tr><th rowspan=\"2\">Plant</th><th class=\"num\" colspan=\"6\">LCOE, USD/kWh, over a life of</th>"
                 f"<th class=\"num\" rowspan=\"2\">50 years, {_EXT_P:.0%}<br>chance of a<br>second contract</th>"
                 "<th class=\"num\" colspan=\"2\">Tariff for 14% equity IRR, USD/kWh</th><th class=\"num\" rowspan=\"2\">Price years 26<br>"
                 "to 50 need, USD/kWh</th></tr><tr>" + _lh + "<th class=\"num\">25 years</th><th class=\"num\">50 years,<br>"
                 "re-levered</th></tr></thead>")
    _rows = "".join(life_row(n, lab) for n, lab in LIFE_LAB.items() if n in LFC)
    T["life"] = "<table class=\"wide\">" + LIFE_HEAD + "<tbody>" + _rows + "</tbody></table>"

    # how the long-life LCOE depends on the discount rate, the chance of an extension, indexation and the PV path
    def var_rows(n):
        out = ""
        for r in LFC[n]["rows"]:
            rp = r.get("lcoe_pv_repower")
            out += (f"<tr><th scope=\"row\">{r['life']}</th><td class=\"num key\">{kwh(r['lcoe'])}</td>"
                    f"<td class=\"num\">{kwh(r['lcoe_one_rate'])}</td>"
                    f"<td class=\"num\">{kwh(r['lcoe_exp']) if r.get('lcoe_exp') is not None else '&ndash;'}</td>"
                    f"<td class=\"num\">{kwh(r['lcoe_flat'])}</td>"
                    f"<td class=\"num\">{kwh(rp) if rp is not None else '&ndash;'}</td></tr>")
        return out
    VAR_HEAD = ("<thead><tr><th>Life,<br>years</th><th class=\"num\">LCOE: years 26-50<br>at "
                f"{pct(_FB.wacc_late, 2)}</th><th class=\"num\">All years at<br>the {pct(_FB.wacc, 2)} WACC</th>"
                f"<th class=\"num\">{_EXT_P:.0%} chance<br>of an extension</th><th class=\"num\">Tariff flat in<br>nominal USD</th>"
                "<th class=\"num\">PV modules<br>repowered in year 30</th></tr></thead>")
    _vb = ""
    for n, g in ((CAV, "Hydrogen plant, rock cavern"), (DIESEL, "PV + battery + one LM6000 on diesel")):
        if n in LFC:
            _vb += f"<tr class=\"group\"><th colspan=\"6\" scope=\"rowgroup\">{esc(g)}</th></tr>" + var_rows(n)
    T["life_var"] = "<table>" + VAR_HEAD + "<tbody>" + _vb + "</tbody></table>" if _vb else ""

    # financing structures, for the two main plants
    FIN_HEAD = ("<thead><tr><th>Life,<br>years</th><th class=\"num\">S1: refurbishment<br>paid by equity</th>"
                "<th class=\"num\">S2: refurbishment<br>loans</th><th class=\"num\">S3: S2 + re-levered<br>in year 23</th>"
                "<th class=\"num\">S4 (upside): S3 +<br>refinanced in year 5</th><th class=\"num\">Extra spend<br>for the life,<br>USD m</th>"
                "<th class=\"num\">Refurbishment<br>loans, USD m</th><th class=\"num\">Re-levering<br>loan, USD m</th>"
                "<th class=\"num\">Year-5 loan,<br>USD m</th><th class=\"num\">Lowest<br>cover, S3</th></tr></thead>")

    def fin_rows(n):
        out = ""
        for r in LFC[n]["rows"]:
            m = lambda x: f"{x / 1e6:,.0f}" if x else "&ndash;"
            out += (f"<tr><th scope=\"row\">{r['life']}</th>"
                    + "".join(f"<td class=\"num{' key' if k == 'S3' else ''}\">{kwh(r[k]['tariff'])}</td>"
                              for k in ("S1", "S2", "S3", "S4"))
                    + f"<td class=\"num\">{m(r['ext_usd'])}</td><td class=\"num\">{m(r['S3']['refi_debt'])}</td>"
                    f"<td class=\"num\">{m(r['S3']['relever'])}</td><td class=\"num\">{m(r['S4']['early'])}</td>"
                    f"<td class=\"num\">{r['S3']['min_dscr']:.2f}</td></tr>")
        return out
    _fb = ""
    for n, g in ((CAV, "Hydrogen plant, rock cavern"), (DIESEL, "PV + battery + one LM6000 on diesel")):
        if n in LFC:
            _fb += f"<tr class=\"group\"><th colspan=\"10\" scope=\"rowgroup\">{esc(g)}</th></tr>" + fin_rows(n)
    T["life_fin"] = "<table class=\"wide\">" + FIN_HEAD + "<tbody>" + _fb + "</tbody></table>" if _fb else ""

    # what a 50-year life takes, event by event, for the two main plants
    _ev = {}
    for n in (CAV, DIESEL):
        for e in LFC.get(n, {}).get("schedule50", []):
            k = (e["year"], e["event"])
            _ev.setdefault(k, {})[n] = e["usd"]
    _er = ""
    for (yr, ev), v in sorted(_ev.items()):
        _er += (f"<tr><td class=\"num\">{yr}</td><th scope=\"row\">{esc(ev)}</th>"
                + "".join(f"<td class=\"num\">{v[n] / 1e6:,.1f}</td>" if n in v else "<td class=\"num\">&ndash;</td>" for n in (CAV, DIESEL))
                + "</tr>")
    _tot = {n: sum(e["usd"] for e in LFC[n]["schedule50"] if not e.get("base")) for n in (CAV, DIESEL) if n in LFC}
    T["life_refurb"] = ("<table><thead><tr><th class=\"num\">Year</th><th>What is replaced or refurbished</th>"
                        "<th class=\"num\">Hydrogen plant,<br>USD m</th><th class=\"num\">Diesel-backed plant,<br>USD m</th></tr></thead><tbody>"
                        + _er + "<tr class=\"total\"><td></td><th scope=\"row\">Spend a 25-year plant does not have, in all</th>"
                        + "".join(f"<td class=\"num\">{_tot.get(n, 0) / 1e6:,.0f}</td>" for n in (CAV, DIESEL))
                        + "</tr></tbody></table>")

    # chart data: LCOE against life, and the hydrogen plant's debt through a 50-year life (S3)
    _ls = [(DIESEL, "PV + battery + LM6000 on diesel", 1), (PD, "Same, with peak sales", 2), (CAV, "Hydrogen plant, rock cavern", 3),
           ("W_bb_cavern_robust", "Benban hydrogen plant with wind (not measured)", 4), ("W_rg_salt_robust", "Ras Ghareb, wind + salt cavern", 5)]
    D["life"] = dict(lcoe=[dict(name=lab, slot=sl, pts=[dict(x=r["life"], y=r["lcoe"]) for r in LFC[n]["rows"]])
                           for n, lab, sl in _ls if n in LFC])
    _ly = [p["y"] for s_ in D["life"]["lcoe"] for p in s_["pts"]]
    D["life"]["range"] = [5 * math.floor(min(_ly) / 5) - 5, 5 * math.ceil(max(_ly) / 5) + 5]
    if CAV in LFC:
        _tr = LFC[CAV]["debt50"]["S3_tranches"]
        D["life"]["debt"] = [dict(name=nm, slot=sl, pts=[dict(x=i + 1, y=v / 1e6) for i, v in enumerate(_tr[k])])
                             for k, nm, sl in (("first", "First loan, from construction", 1),
                                               ("relever", "Re-levering loan, second contract", 3),
                                               ("refurb", "Refurbishment loans", 2)) if any(_tr.get(k, []))]
        _nl = len(D["life"]["debt"])
        F["life_debt_title"] = ({1: "One loan", 2: "Two loans", 3: "Three loans", 4: "Four loans"}.get(_nl, f"{_nl} loans")
                                + " carry a 50-year hydrogen plant")

    # facts
    for n, k in ((DIESEL, "dsl"), (CAV, "cav"), (PD, "pd"), (PC, "pc"), ("W_bb_cavern_robust", "bbw"), ("W_rg_salt_robust", "rgs")):
        if n not in LFC:
            continue
        for L in LF["lives"]:
            r = _lrow(n, L)
            F[f"lf_{k}_{L}"] = kwh(r["lcoe"])
            F[f"lf_{k}_{L}_one"] = kwh(r["lcoe_one_rate"])
            F[f"lf_{k}_{L}_flat"] = kwh(r["lcoe_flat"])
            if r.get("lcoe_exp") is not None:
                F[f"lf_{k}_{L}_exp"] = kwh(r["lcoe_exp"])
            for x in ("S1", "S2", "S3", "S4"):
                F[f"lf_{k}_{L}_t{x[1]}"] = kwh(r[x]["tariff"])
                F[f"lf_{k}_{L}_t{x[1]}m"] = f"{r[x]['tariff']:.1f}"
            if r["ext_price"] is not None:
                F[f"lf_{k}_{L}_xp"] = kwh(r["ext_price"])
                F[f"lf_{k}_{L}_xp_mwh"] = n0(r["ext_price"])
                F[f"lf_{k}_{L}_xs"] = pct(r["ext_share"], 0)
            F[f"lf_{k}_{L}_ext"] = n0(r["ext_usd"] / 1e6)
        r25, r40, r45, r50 = _lrow(n, 25), _lrow(n, 40), _lrow(n, 45), _lrow(n, 50)
        F[f"lf_{k}_gain40"] = f"{r25['lcoe'] - r40['lcoe']:.1f}"
        F[f"lf_{k}_gain50"] = f"{r25['lcoe'] - r50['lcoe']:.1f}"
        F[f"lf_{k}_gain50_exp"] = f"{r25['lcoe'] - r50['lcoe_exp']:.1f}"
        F[f"lf_{k}_gain40_50"] = f"{r40['lcoe'] - r50['lcoe']:.1f}"
        F[f"lf_{k}_monotone"] = all(a["lcoe"] > b["lcoe"] for a, b in zip(LFC[n]["rows"], LFC[n]["rows"][1:]))
        F[f"lf_{k}_late_small"] = (r40["lcoe"] - r50["lcoe"]) < 0.25 * (r25["lcoe"] - r40["lcoe"])
        F[f"lf_{k}_ext50_pct"] = pct(r50["ext_usd"] / LFC[n]["capex"], 0)
        F[f"lf_{k}_rp_add"] = f"{r50['lcoe_pv_repower'] - r50['lcoe']:.1f}" if r50.get("lcoe_pv_repower") else ""
        F[f"lf_{k}_rate_add"] = f"{r50['lcoe'] - r50['lcoe_one_rate']:.1f}"
        _fl = min(LFC[n]["rows"], key=lambda r: r["lcoe_flat"])
        F[f"lf_{k}_flat_min"], F[f"lf_{k}_flat_min_life"] = kwh(_fl["lcoe_flat"]), str(_fl["life"])
        F[f"lf_{k}_flat_gain"] = f"{r25['lcoe_flat'] - _fl['lcoe_flat']:.1f}"
        F[f"lf_{k}_flat_rises"] = _fl["life"] < 50
        F[f"lf_{k}_relever"] = n0(r50["S3"]["relever"] / 1e6)
        F[f"lf_{k}_refi"] = n0(r50["S3"]["refi_debt"] / 1e6)
        F[f"lf_{k}_ppa2"] = kwh(r50["S3"]["ppa2"]) if r50["S3"].get("ppa2") else ""
        F[f"lf_{k}_ppa2_ok"] = bool(r50["S3"].get("ppa2")) and r50["ext_price"] < r50["S3"]["ppa2"]
        F[f"lf_{k}_early"] = n0(r25["S4"]["early"] / 1e6)
        F[f"lf_{k}_early_net"] = n0(r25["S4"]["early_net"] / 1e6)
        F[f"lf_{k}_early_cut"] = f"{r25['S2']['tariff'] - r25['S4']['tariff']:.1f}"
        F[f"lf_{k}_life_t_cut"] = f"{r25['S2']['tariff'] - r50['S1']['tariff']:.1f}"
        F[f"lf_{k}_relever_cut"] = f"{r50['S1']['tariff'] - r50['S3']['tariff']:.1f}"
        F[f"lf_{k}_dscr"] = f"{min(r['S3']['min_dscr'] for r in LFC[n]['rows']):.2f}"
        F[f"lf_{k}_dscr4"] = f"{min(r['S4']['min_dscr'] for r in LFC[n]['rows']):.2f}"
        F[f"lf_{k}_xs_max"] = max(r["ext_share"] for r in LFC[n]["rows"] if r.get("ext_share") is not None)
    # cents at financial close of a dollar earned in operating years 40 and 50 (years 26 on at the extension's rate);
    # and at the equity hurdle
    _C1 = len(_FB.constr_split) - 1
    _dfl = lambda y: (1.0 + _FB.wacc) ** -(_C1 + _FB.ppa1_end) * (1.0 + _FB.wacc_late) ** -(y - _FB.ppa1_end)
    F["lf_df40"], F["lf_df50"] = f"{100.0 * _dfl(40):.1f}", f"{100.0 * _dfl(50):.1f}"
    F["lf_dfe30"] = f"{100.0 * (1.0 + _FB.target_equity_irr) ** -(_C1 + 30):.1f}"
    if CAV in LFC:
        _sch = LFC[CAV]["schedule50"]
        _sum = lambda f: n0(sum(e["usd"] for e in _sch if f(e)) / 1e6)
        F["lf_cav_batt40"] = _sum(lambda e: e["event"].startswith("Battery DC") and e["year"] > 25)
        F["lf_cav_gt30"] = _sum(lambda e: e["event"].startswith("LM6000 life"))
        F["lf_cav_ely25"] = _sum(lambda e: e["event"].startswith("Electrolyser balance"))
        F["lf_cav_swaps"] = _sum(lambda e: e["event"].startswith("PV failed modules"))
    F["wacc_ext"] = pct(_FB.wacc_ext, 2)
    F["wacc_late"] = pct(_FB.wacc_late, 2)
    F["ppa2_pct"] = pct(_FB.ppa2_share, 0)
    F["ext_p"] = f"{_EXT_P:.0%}"
    F["refi_rate"] = pct(_FB.refi_rate, 1)
    F["pv_repower_kwdc"] = n0(_PB.pv_repower_per_kwdc)
    F["pv_swap_kwdc"] = n0(_PB.pv_swap_per_kwdc)
    F["wind_repower_pct"] = pct(_PB.wind_repower_frac, 0)
    F["gt_ext_pct"] = pct(_PB.gt_life_ext_frac, 0)
    F["ely_bop_pct"] = pct(_PB.ely_bop_refurb_frac, 0)
    F["bop_ref_pct"] = pct(_PB.bop_refurb_frac, 1)
    F["life_basis"] = LIFE_BASIS
    F["life_title"] = ("Most of the gain from a longer life comes by 40 years"
                       if F.get("lf_cav_late_small") else "LCOE against the plant's life")
    P("life_paragraph_1",
      "Every plant above is costed over 25 years, and every part of it is paid off within them. A plant built today "
      "can run much longer, and what it needs depends on how long. The PV modules are not replaced: they run to the "
      "end, their faster fade after 25 years made up by more modules, and a rising share of failed ones swapped "
      "string by string, 0.3% of the DC a year to year 30, 1% to year 40 and 2% to year 50 (USD {lf_cav_swaps} m "
      "for the hydrogen plant over 50 years). Around them the plant is renewed: tracker drives in year 25 and again in "
      "year 40, string cables and connectors in year 30, inverters in years 28 and 42 and MV transformers in year 35. "
      "The electrolyser's balance of plant and compressors are refurbished in year 25 (USD {lf_cav_ely25} m), the "
      "LM6000 gets a life-extension package in year 30 (USD {lf_cav_gt30} m) and the battery blocks are replaced "
      "again in year 40 (USD {lf_cav_batt40} m), if eight years follow. Wind turbines get life-extension packages up "
      "to 40 years and are replaced in year 30 for a life of 45 or 50. Fixed O&M rises by 5% to 55% from year 26, "
      "depending on the part, and a second and a third contract must be arranged. In all, the spending a 25-year "
      "plant does not have comes to USD {lf_cav_40_ext} m for a 40-year hydrogen plant and USD {lf_cav_50_ext} m for "
      "a 50-year one, {lf_cav_ext50_pct} of its first cost, in 2026 dollars with owner's costs and contingency.")
    P("life_paragraph_2",
      ("The LCOE falls with every five years added, but by less each time. " if F.get("lf_cav_monotone") and F.get("lf_dsl_monotone")
       else "The LCOE falls with life, though not at every step. ")
      + "The diesel-backed plant goes from USD {lf_dsl_25} per kWh at 25 years to {lf_dsl_30} at 30, {lf_dsl_35} at "
      "35, {lf_dsl_40} at 40, {lf_dsl_45} at 45 and {lf_dsl_50} at 50; the hydrogen plant from {lf_cav_25} to "
      "{lf_cav_30}, {lf_cav_35}, {lf_cav_40}, {lf_cav_45} and {lf_cav_50}. The ten years from 40 to 50 take off only "
      "USD {lf_cav_gain40_50} per MWh. Years 26 to 50 are discounted at {wacc_late}, the cost of capital of an "
      "extension with no development-bank loans or guarantees behind it, so a dollar earned in year 40 is worth "
      "{lf_df40} cents at financial close and one earned in year 50 only {lf_df50}; at the {wacc} of the first 25 "
      "years the 50-year hydrogen plant would cost USD {lf_cav_rate_add} per MWh less. These costs assume the "
      "extension happens. Neither the PPA nor the NREA land usufruct gives a right to renew; if a second contract is "
      "{ext_p} likely, a plant planned for 50 years has an expected LCOE of {lf_cav_50_exp} (hydrogen) and "
      "{lf_dsl_50_exp} (diesel-backed). "
      + ("Repowering the PV in year 30 instead would add USD {lf_cav_rp_add} per MWh at 50 years; the modules are "
         "worth running on. " if F.get("lf_cav_rp_add") and float(F["lf_cav_rp_add"]) > 0 else "")
      + "The gain also rests on the tariff rising with inflation, like the costs. With a tariff flat in nominal "
      "dollars the hydrogen plant falls only USD {lf_cav_flat_gain} per MWh, from {lf_cav_25_flat} to "
      "{lf_cav_flat_min} at {lf_cav_flat_min_life} years"
      + (", and a life longer than that costs more, because the refurbishments rise with inflation and the revenue "
         "does not."
         if F.get("lf_cav_flat_rises") else "."))
    P("life_paragraph_3",
      "Seen as its own decision when the second contract is signed, the extension is cheap power. Valued at the "
      "{wacc_ext} cost of capital of an extension, the years after 25 need only USD {lf_cav_30_xp_mwh} per MWh for a "
      "30-year life, {lf_cav_40_xp_mwh} for 40 and {lf_cav_50_xp_mwh} for 50 (hydrogen plant; {lf_dsl_30_xp_mwh}, "
      "{lf_dsl_40_xp_mwh} and {lf_dsl_50_xp_mwh} for the diesel-backed plant), in 2026 money rising with inflation. "
      "That pays for O&M, fuel, the refurbishments, arranging the contracts and the tax, and for a 50-year hydrogen "
      "plant it is {lf_cav_50_xs} of the first contract's tariff. EETC, the single buyer, owes the plant no extension "
      "and would bargain between that cost and the cost of new firm power at the time. The tariffs below assume the "
      "later contracts pay {ppa2_pct} of the first contract's price (USD {lf_cav_ppa2} per kWh for the hydrogen plant; "
      "range 35% to 90%)"
      + (", well above what the extension costs." if F.get("lf_cav_ppa2_ok") and F.get("lf_dsl_ppa2_ok") else "."))
    P("life_paragraph_4",
      "Refinancing changes the tariff, not the LCOE, which is set on cash flow before any debt. At a 14% equity return "
      "a dollar earned in year 30 is worth {lf_dfe30} cents at financial close, so a longer life barely moves the "
      "tariff on its own: the hydrogen plant's goes from USD {lf_cav_25_t2m} per MWh at 25 years to {lf_cav_50_t1m} "
      "at 50 with the refurbishments paid by equity (S1). Loans for 70% of each refurbishment or one-off replacement "
      "of USD 20 m or more, at {refi_rate} and repaid within the contract in force (USD {lf_cav_refi} m), "
      + ("leave it there" if abs(_lrow(CAV, 50)["S1"]["tariff"] - _lrow(CAV, 50)["S2"]["tariff"]) < 0.05 else
         "change it little ({lf_cav_50_t2m})" if abs(_lrow(CAV, 50)["S1"]["tariff"] - _lrow(CAV, 50)["S2"]["tariff"]) < 1.0
         else "take it to {lf_cav_50_t2m}")
      + ". Re-levering in year 23, when the second contract is signed, with a loan of up to 10 years sculpted so "
      "that contracted electricity at the second contract's price covers all debt service 1.40 times (USD "
      "{lf_cav_relever} m to equity), takes it to {lf_cav_50_t3m} (S3). A maintenance reserve, funded over the three "
      "years before each replacement and refurbishment, keeps every loan covered at least {lf_cav_dscr} times. These "
      "loans need the second contract signed by year 23, with the NREA land usufruct, the EgyptERA generation licence "
      "and the grid connection agreement renewed with it, and a third around year 38 for a life past 40. Paying the "
      "re-levering out to equity would need a capital reduction or shareholder-loan repayments under Egyptian company "
      "law, and dividends to foreign holders pay withholding tax, which the 14% return leaves out. An early "
      "refinancing is shown only as an upside (S4): if commercial lenders would take out the first loan after five "
      "years with a loan to year 21 at 8% and a cover of 1.35, raising USD {lf_cav_early_net} m above its balance, the "
      "25-year tariff would fall by USD {lf_cav_early_cut} per MWh. The panel knew of no Egyptian renewable plant "
      "refinanced on such terms.")
# does a longer life change the best design? one-year sizing for 25 and 50 years, each design priced over 50
_R1 = LF.get("reopt1", {})
_r1 = {k: _R1.get(b) for k, b in (("dsl", "L_diesel_turbine_robust"), ("cav", "L_lean_cavern_robust"))}
if all(v and "25" in v and "50" in v for v in _r1.values()):
    def _chg(v, key):
        a, b = v["25"]["design"].get(key, 0.0), v["50"]["design"].get(key, 0.0)
        return (b - a) / a if a else 0.0
    for k, v in _r1.items():
        F[f"r1_{k}_pv_chg"] = pct(abs(_chg(v, "pv_mwac")), 1)
        F[f"r1_{k}_bess_chg"] = pct(abs(_chg(v, "bess_mwh")), 1)
        F[f"r1_{k}_gain"] = v["25"]["priced"]["50"]["lcoe"] - v["50"]["priced"]["50"]["lcoe"]   # USD/MWh
        F[f"r1_{k}_max_chg"] = max(abs(_chg(v, x)) for x in ("pv_mwac", "bess_mw", "bess_mwh", "h2_store_t", "gt_mw_iso"))
        F[f"r1_{k}_pv25"], F[f"r1_{k}_pv50"] = n0(v["25"]["design"]["pv_mwac"]), n0(v["50"]["design"]["pv_mwac"])
        F[f"r1_{k}_b25"], F[f"r1_{k}_b50"] = n0(v["25"]["design"]["bess_mwh"]), n0(v["50"]["design"]["bess_mwh"])
    _small = all(F[f"r1_{k}_max_chg"] < 0.03 for k in _r1)
    _g = max(F["r1_dsl_gain"], F["r1_cav_gain"], 0.0)
    F["r1_max_gain"] = "0.1" if _g < 0.1 else f"{math.ceil(_g * 10) / 10:.1f}"
    P("life_paragraph_5",
      ("A longer life does not change the best plant. " if _small else "A longer life changes the best plant a little. ")
      + "Sized on the 2009 weather for a 50-year life, the diesel-backed plant has {r1_dsl_pv50} MW of PV and "
      "{r1_dsl_b50} MWh of battery against {r1_dsl_pv25} and {r1_dsl_b25} for 25 years; the hydrogen plant "
      "{r1_cav_pv50} MW and {r1_cav_b50} MWh against {r1_cav_pv25} and {r1_cav_b25}. Run for 50 years, the "
      "re-sized plants are cheaper than the 25-year designs by under USD {r1_max_gain} per MWh. The optimiser prices "
      "each MW at the tariff that repays it, and a longer life lowers that by only a few per cent, because the years "
      "past 25 are discounted heavily and need refurbishment of their own. So the plant can be built to the 25-year "
      "design and the decision on its life left until about year 20.")
for k in ("life_paragraph_1", "life_paragraph_2", "life_paragraph_3", "life_paragraph_4", "life_paragraph_5", "life_title",
          "pv_repower_kwdc", "wind_repower_pct", "gt_ext_pct", "ely_bop_pct", "bop_ref_pct", "life_debt_title",
          "life_basis", "wacc_late", "wacc_ext", "ppa2_pct", "ext_p", "refi_rate", "pv_swap_kwdc"):
    F.setdefault(k, "")
for k in ("life", "life_fin", "life_refurb", "life_var"):
    T.setdefault(k, "")

# ---- the opening paragraph and the first tiles: lowest LCOE first ----
_lev = []
if DIESEL in C and PD in C and lc_all(DIESEL) - lc_all(PD) >= 0.5:
    _lev.append(f"selling up to 50 MW more into the evening peak at the plant's own tariff, which takes USD "
                f"{lc_all(DIESEL) - lc_all(PD):.1f} per MWh off the diesel-backed plant")
if "mx_bbw_gain" in F and float(F["mx_bbw_gain"]) >= 0.5:
    _lev.append(f"adding wind that blows at night, USD {F['mx_bbw_gain']} off the hydrogen plant at Benban if its wind "
                f"is confirmed" + (f", and USD {_lc(CAV) - _lc(BB850):.1f} if wind costs USD 850 per kW" if BB850 in C else ""))
if "lf_dsl_gain40" in F:
    _lev.append(f"a longer life with a second contract, USD {F['lf_dsl_gain40']} off the diesel-backed plant at 40 years "
                f"and {F['lf_dsl_gain50']} at 50 ({F['lf_dsl_gain50_exp']} if that contract is {F['ext_p']} likely)")
elif "life30_gain" in F:
    _lev.append(f"a 30-year life, USD {F['life30_gain']} off")
if "best_label" in F and F["best_label"]:
    F["best_h2_label_cap"] = F.get("best_h2_label", "")[:1].upper() + F.get("best_h2_label", "")[1:]
    P("lede_0",
      "Ranked by levelised cost, the cheapest way to hold a firm 100 MW at Benban is {best_label}: USD {best_lcoe_kwh} "
      "per kWh at the {wacc} cost of capital, or USD {best_tariff_kwh} as a tariff that gives a 14% equity return. "
      "Without diesel the cheapest is {best_h2_label}, at USD {best_h2_lcoe_kwh} per kWh. "
      + ("The operating choices that lower the LCOE most are "
         + ("; ".join(_lev[:-1]) + "; and " + _lev[-1] if len(_lev) > 1 else _lev[0]) + "." if _lev else "")
      )
F.setdefault("lede_0", "")
for k in ("mix_paragraph_1", "mix_paragraph_2", "mix_paragraph_3", "mix_paragraph_4"):
    F.setdefault(k, "")
T.setdefault("design_mix", "")
for k in ("export_paragraph_1", "export_paragraph_2", "export_paragraph_3", "lcoe_paragraph_1", "lcoe_paragraph_2",
          "best_label", "best_lcoe_kwh", "best_tariff_kwh", "export_title"):
    F.setdefault(k, "")
T.setdefault("design_export", "")
T.setdefault("lcoe_rank", "")
F.update({f"table_{k}": v for k, v in T.items()})

# ------------------------------------------------------------------------------------------------------------
# every sale at what the state pays for imported fuel; hydrogen sales; the Benban wind against other sources
# ------------------------------------------------------------------------------------------------------------
IPD, H2S, XC = S.get("import_parity", {}), S.get("h2_sales", {}), S.get("wind_xcheck", {})
GD, GC, W070 = "G_diesel_x80_robust", "G_cavern_x80_robust", "W_bb_cavern_w070_robust"
LABEL.setdefault(GD, "Diesel-backed plant, surplus sold to the grid at USD 80 in any hour")
LABEL.setdefault(GC, "Hydrogen plant, rock cavern, surplus sold to the grid at USD 80 in any hour")
IP_LABEL = [("L_diesel_turbine_robust", "Diesel-backed plant: PV + battery + one LM6000 on diesel"),
            ("P_diesel_own_robust", "Same, selling up to 50 MW more at the evening peak"),
            (GD, "Same, selling surplus to the grid at USD 80 per MWh in any hour"),
            ("L_lean_cavern_robust", "Hydrogen plant with a rock-cavern store, hydrogen sold"),
            ("P_cavern_own_robust", "Same, selling up to 50 MW more at the evening peak"),
            (GC, "Same, selling surplus to the grid at USD 80 per MWh in any hour"),
            ("L_lean_cavern_no_sales_robust", "Hydrogen plant with a rock-cavern store, no hydrogen sold"),
            ("F_recommended", "Hydrogen plant with a steel-tube store"),
            ("B_pv_battery", "PV + battery only"),
            ("W_bb_diesel_robust", "Benban wind + PV + LM6000 on diesel (wind not measured)"),
            ("W_bb_cavern_robust", "Benban hydrogen plant with wind (wind not measured)"),
            ("W_rg_salt_robust", "Ras Ghareb hydrogen plant, wind + salt cavern")]
if IPD.get("plants"):
    _bl = IPD["blocks"]
    _lk, _sk = list(_bl["long"]["power"]), list(_bl["spot"]["power"])
    _rows = ""
    for n, lab in IP_LABEL:
        r = IPD["plants"].get(n)
        if not r:
            continue
        lo, sp = r["long"], r["spot"]
        cells = (f"<td class=\"num\">{kwh(lo['tariff'])}</td>"
                 + "".join(f"<td class=\"num key\">{pct(lo['irr'][k]['equity_irr'])}</td>" for k in _lk[:2])
                 + f"<td class=\"num\">{lo['irr'][_lk[1]]['saving_y1'] / 1e6:,.0f}</td>"
                 + f"<td class=\"num\">{kwh(sp['tariff'])}{'*' if sp['resized'] else ''}</td>"
                 + "".join(f"<td class=\"num key\">{pct(sp['irr'][k]['equity_irr'])}</td>" for k in _sk[:2])
                 + f"<td class=\"num\">{sp['irr'][_sk[1]]['saving_y1'] / 1e6:,.0f}</td>")
        _rows += f"<tr><th scope=\"row\">{esc(lab)}</th>{cells}</tr>"
    T["import_parity"] = (
        "<table class=\"wide\"><thead><tr><th rowspan=\"2\">Plant</th>"
        f"<th class=\"num\" colspan=\"4\">Long-run import prices: diesel USD {_bl['long']['diesel']:.2f}/L, LNG USD {_bl['long']['lng']:.1f}/MMBtu</th>"
        f"<th class=\"num\" colspan=\"4\">Late-2026 import prices: diesel USD {_bl['spot']['diesel']:.2f}/L, LNG USD {_bl['spot']['lng']:.0f}/MMBtu</th></tr><tr>"
        "<th class=\"num\">Tariff for 14%<br>USD/kWh</th>"
        + "".join(f"<th class=\"num\">Equity IRR if paid<br>{esc(BM_SHORT.get(k, k))}, {kwh(_bl['long']['power'][k])}</th>" for k in _lk[:2])
        + "<th class=\"num\">State saves a year<br>against the fleet, USD m</th>"
        "<th class=\"num\">Tariff for 14%<br>USD/kWh</th>"
        + "".join(f"<th class=\"num\">Equity IRR if paid<br>{esc(BM_SHORT.get(k, k))}, {kwh(_bl['spot']['power'][k])}</th>" for k in _sk[:2])
        + "<th class=\"num\">State saves a year<br>against the fleet, USD m</th></tr></thead><tbody>" + _rows + "</tbody></table>")
    _d, _c = IPD["plants"].get("L_diesel_turbine_robust"), IPD["plants"].get("L_lean_cavern_robust")
    if _d and _c:
        fl, sfl = _lk[1], _sk[1]
        F["ip_dsl_eq_fleet"], F["ip_cav_eq_fleet"] = pct(_d["long"]["irr"][fl]["equity_irr"]), pct(_c["long"]["irr"][fl]["equity_irr"])
        F["ip_dsl_eq_ccgt"], F["ip_cav_eq_ccgt"] = pct(_d["long"]["irr"][_lk[0]]["equity_irr"]), pct(_c["long"]["irr"][_lk[0]]["equity_irr"])
        F["ip_dsl_save"], F["ip_cav_save"] = n0(_d["long"]["irr"][fl]["saving_y1"] / 1e6), n0(_c["long"]["irr"][fl]["saving_y1"] / 1e6)
        F["ip_dsl_save_spot"], F["ip_cav_save_spot"] = n0(_d["spot"]["irr"][sfl]["saving_y1"] / 1e6), n0(_c["spot"]["irr"][sfl]["saving_y1"] / 1e6)
        F["ip_dsl_eq_spot"], F["ip_cav_eq_spot"] = pct(_d["spot"]["irr"][sfl]["equity_irr"]), pct(_c["spot"]["irr"][sfl]["equity_irr"])
        F["ip_dsl_fuel"], F["ip_dsl_fuel_spot"] = n0(_d["long"]["fuel_imports_saved_y1"] / 1e6), n0(_d["spot"]["fuel_imports_saved_y1"] / 1e6)
        F["ip_cav_fuel"], F["ip_cav_fuel_spot"] = n0(_c["long"]["fuel_imports_saved_y1"] / 1e6), n0(_c["spot"]["fuel_imports_saved_y1"] / 1e6)
        F["ip_dsl_burn_ml"] = f"{_d['long']['diesel_burned_l'] / 1e6:.1f}"
        F["ip_cav_h2_ml"] = f"{_c['long']['diesel_displaced_l'] / 1e6:.1f}"
        F["ip_fleet_hr"] = f"{IPD['fleet_mmbtu_per_mwh']:.1f}"
        F["ip_fleet"], F["ip_fleet_spot"] = n0(_bl["long"]["power"][fl]), n0(_bl["spot"]["power"][sfl])
        F["ip_ccgt"] = n0(_bl["long"]["power"][_lk[0]])
        _hur = S["base"]["equity_hurdle"]
        _short_lab = {"F_recommended": "the steel-tube hydrogen plant", "B_pv_battery": "PV and battery alone",
                      "L_lean_cavern_no_sales_robust": "the rock-cavern plant with no hydrogen sold"}
        _below = [_short_lab.get(n, lab) for n, lab in IP_LABEL if n in IPD["plants"] and not n.startswith("W_bb")
                  and (IPD["plants"][n]["long"]["irr"][fl]["equity_irr"] or 0.0) < _hur]
        F["ip_below"] = (" Of the plants in the table only " + _join(_below) + (" falls" if len(_below) == 1 else " fall")
                         + " short of it there." if _below else " Every plant in the table clears it there.")
        P("ip_paragraph_1",
          "At the long-run LNG import price the thermal fleet's power costs the state USD {ip_fleet} per MWh. Paid that, "
          "the diesel-backed plant returns {ip_dsl_eq_fleet} on equity and the rock-cavern hydrogen plant "
          "{ip_cav_eq_fleet}, against the 14% hurdle.{ip_below} Bought instead at each plant's own tariff for a 14% "
          "return, the same energy costs the state USD {ip_dsl_save} million and {ip_cav_save} million a year less "
          "than from the fleet; that gap is what a contract would share between the state and the investors. Paid "
          "only the cost of a new combined cycle, USD {ip_ccgt}, the two return {ip_dsl_eq_ccgt} and {ip_cav_eq_ccgt}.")
        P("ip_paragraph_2",
          "At late-2026 import prices the fleet's power costs USD {ip_fleet_spot} per MWh. Paid that, the plants "
          "return {ip_dsl_eq_spot} and {ip_cav_eq_spot}, which no buyer would sign for 25 years: they show how far "
          "today's fuel prices are above what solar costs, not a likely contract. The fuel bill falls either way. "
          "If each MWh from the plant replaces a fleet MWh burning about {ip_fleet_hr} MMBtu of imported LNG, the "
          "diesel-backed plant saves USD {ip_dsl_fuel} million a year of fuel imports at long-run prices and "
          "{ip_dsl_fuel_spot} million at late-2026 prices, net of the {ip_dsl_burn_ml} million litres of diesel it "
          "imports. The hydrogen plant saves USD {ip_cav_fuel} million and {ip_cav_fuel_spot} million, with its "
          "hydrogen sales replacing {ip_cav_h2_ml} million litres of imported diesel.")
for k in ("ip_paragraph_1", "ip_paragraph_2"):
    F.setdefault(k, "")
T.setdefault("import_parity", "")

# ---- hydrogen sold as fuel ----
H2S_GROUPS = [
    ("Firm 100 MW plants selling what they make, hydrogen at long-run import-parity diesel", [
        ("L_lean_cavern_robust", "Rock-cavern hydrogen plant"), ("L_lean_500_robust", "Buried-pipe hydrogen plant"),
        ("F_recommended", "Steel-tube hydrogen plant"), ("P_cavern_own_robust", "Rock-cavern plant selling up to 50 MW more at the peak"),
        (GC, "Rock-cavern plant selling surplus to the grid at USD 80 per MWh"),
        ("L_diesel_h2_free_robust", "Diesel-backed plant, free to add an electrolyser"),
        ("W_bb_cavern_robust", "Benban hydrogen plant with wind (wind not measured)"), ("W_rg_salt_robust", "Ras Ghareb, wind + salt cavern")]),
    ("The same at late-2026 import-parity diesel", [
        ("L_lean_cavern_d100_robust", "Rock-cavern hydrogen plant"), ("L_diesel_h2_free_d100_robust", "Diesel-backed plant, free to add an electrolyser"),
        ("W_rg_salt_d100_robust", "Ras Ghareb, wind + salt cavern")]),
    ("A level daily contract: the same tonnage every day of every year", [
        ("L_lean_cavern_daily_robust", "Rock-cavern plant, contract size chosen by the optimiser"),
        ("W_bb_cavern_daily_robust", "Benban with wind, contract size chosen"), ("W_bb_cavern_daily10_robust", "Benban with wind, 10 t a day"),
        ("W_rg_salt_daily_robust", "Ras Ghareb, contract size chosen"), ("W_rg_salt_daily5_robust", "Ras Ghareb, 5 t a day"),
        ("W_rg_salt_daily_d100_robust", "Ras Ghareb, contract size chosen, late-2026 diesel")]),
    ("Plants built to sell hydrogen, with no turbine to serve", [
        ("C_pv_battery_h2_free", "PV + battery + electrolyser, long-run price"), ("S_diesel_1.00_free", "Same, late-2026 price")]),
]
if H2S.get("rows"):
    _R = H2S["rows"]
    _body = ""
    for g, rows in H2S_GROUPS:
        rows = [(n, lab) for n, lab in rows if n in _R]
        if not rows:
            continue
        _body += f"<tr class=\"group\"><th colspan=\"10\" scope=\"rowgroup\">{esc(g)}</th></tr>"
        for n, lab in rows:
            r = _R[n]
            ely = f"{r['ely_mw']:,.1f}" if 0.5 <= r["ely_mw"] < 9.5 else f"{r['ely_mw']:,.0f}"
            _body += (f"<tr><th scope=\"row\">{esc(lab)}</th><td class=\"num\">{ely}</td><td class=\"num\">{r['made_t'] / 1000:,.1f}</td>"
                      f"<td class=\"num\">{r['burned_t'] / 1000:,.1f}</td><td class=\"num key\">{r['sold_t'] / 1000:,.1f}</td>"
                      f"<td class=\"num\">{r['sold_t'] / 365:,.1f}</td><td class=\"num\">{r['price']:.2f}</td>"
                      f"<td class=\"num\">{r['revenue_y1'] / 1e6:,.1f}</td><td class=\"num\">{pct(r['share_y1'], 0)}</td>"
                      f"<td class=\"num\">{r['lcoe_no_h2'] - r['lcoe']:,.1f}</td></tr>")
    T["h2_sales"] = ("<table class=\"wide\"><thead><tr><th>Plant</th><th class=\"num\">Electro-<br>lyser, MW</th>"
                     "<th class=\"num\">Made<br>kt/yr</th><th class=\"num\">Burned in<br>the LM6000, kt/yr</th><th class=\"num\">Sold<br>kt/yr</th>"
                     "<th class=\"num\">Sold, t a day<br>on average</th><th class=\"num\">Price<br>USD/kg</th>"
                     "<th class=\"num\">Revenue, year 1<br>USD m</th><th class=\"num\">Share of<br>revenue</th>"
                     "<th class=\"num\">Takes off<br>the LCOE, USD/MWh</th></tr></thead><tbody>" + _body + "</tbody></table>")
    _firm = [n for n in ("L_lean_cavern_robust", "L_lean_500_robust", "W_rg_salt_robust") if n in _R]
    if _firm and "L_lean_cavern_robust" in _R:
        c0 = _R["L_lean_cavern_robust"]
        F["h2s_lo_kt"] = f"{min(_R[n]['sold_t'] for n in _firm) / 1000:.1f}"
        F["h2s_hi_kt"] = f"{max(_R[n]['sold_t'] for n in _firm) / 1000:.1f}"
        F["h2s_cav_kt"], F["h2s_cav_tpd"] = f"{c0['sold_t'] / 1000:.1f}", n0(c0["sold_t"] / 365)
        F["h2s_cav_rev"], F["h2s_cav_share"] = f"{c0['revenue_y1'] / 1e6:.1f}", pct(c0["share_y1"], 0)
        F["h2s_cav_gain"] = f"{c0['lcoe_no_h2'] - c0['lcoe']:.1f}"
        F["h2s_cav_ml"] = f"{c0['diesel_l'] / 1e6:.1f}"
        F["h2s_val_lr"], F["h2s_val_spot"] = n0(H2S["value_per_mwh"]["0.65"]), n0(H2S["value_per_mwh"]["1.00"])
        F["h2s_kg_mwh"] = f"{1000.0 / H2S['kwh_per_kg']:.1f}"
        F["h2s_steel_kt"] = f"{_R['F_recommended']['sold_t'] / 1000:.1f}" if "F_recommended" in _R else "??"
        _dc = [(n, _R[n]) for n in ("L_lean_cavern_daily_robust", "W_bb_cavern_daily_robust") if n in _R]
        _who = {"L_lean_cavern_daily_robust": "the rock-cavern plant", "W_bb_cavern_daily_robust": "the Benban plant with wind"}
        F["h2s_daily_text"] = ("Left to choose the contract's size, " + _join(
            [f"{_who[n]} signs for " + (f"{r['sold_t'] / 365:.1f} t a day" if r["sold_t"] > 1 else "none") for n, r in _dc])
            if _dc else "Left to choose, the plants sign little")
        if "W_bb_cavern_daily10_robust" in _R and "W_bb_cavern_robust" in _R:
            F["h2s_daily10_cost"] = f"{_R['W_bb_cavern_daily10_robust']['lcoe'] - _R['W_bb_cavern_robust']['lcoe']:.1f}"
        if "L_lean_cavern_d100_robust" in _R:
            c1 = _R["L_lean_cavern_d100_robust"]
            F["h2s_cav100_kt"], F["h2s_cav100_rev"] = f"{c1['sold_t'] / 1000:.1f}", f"{c1['revenue_y1'] / 1e6:.1f}"
            F["h2s_cav100_share"], F["h2s_cav100_gain"] = pct(c1["share_y1"], 0), f"{c1['lcoe_no_h2'] - c1['lcoe']:.1f}"
            F["h2s_cav100_ely"] = n0(c1["ely_mw"])
        if "C_pv_battery_h2_free" in _R:
            F["h2s_free_kt"] = f"{_R['C_pv_battery_h2_free']['sold_t'] / 1000:.0f}"
        if "S_diesel_1.00_free" in _R:
            F["h2s_free100_kt"] = f"{_R['S_diesel_1.00_free']['sold_t'] / 1000:.0f}"
        P("h2_sales_paragraph_1",
          "Hydrogen is sold at what imported diesel costs the state, energy for energy: USD {h2_price} per kg at the "
          "long-run import price of USD {diesel} a litre, USD {spot_h2} at the late-2026 price. A firm plant sells "
          "what is left after the load, the battery and the turbine's reserve: {h2s_lo_kt} to {h2s_hi_kt} kt a year "
          "for the rock-cavern, buried-pipe and Ras Ghareb plants. The steel-tube plant sells {h2s_steel_kt} kt only "
          "because its costly store makes it carry a far larger PV field and battery, which leave more surplus. "
          "The rock-cavern plant sells {h2s_cav_kt} kt, about {h2s_cav_tpd} t a day on average, worth USD "
          "{h2s_cav_rev} million in the first year, {h2s_cav_share} of its revenue; that takes USD {h2s_cav_gain} per "
          "MWh off its LCOE and replaces {h2s_cav_ml} million litres of diesel a year."
          + (" At the late-2026 price the same plant, re-sized, builds a {h2s_cav100_ely} MW electrolyser and sells "
             "{h2s_cav100_kt} kt worth USD {h2s_cav100_rev} million, {h2s_cav100_share} of revenue and USD "
             "{h2s_cav100_gain} per MWh off the LCOE." if "L_lean_cavern_d100_robust" in _R else ""))
        P("h2_sales_paragraph_2",
          "The volume is small because the electrolyser has to pay for itself. A MWh of surplus makes {h2s_kg_mwh} kg, "
          "worth USD {h2s_val_lr} at the long-run price and USD {h2s_val_spot} at the late-2026 price, before the "
          "electrolyser's own capital, and the surplus comes mostly at spring and summer middays. Only a plant built to "
          "sell hydrogen, with no turbine to serve, sells much more: {h2s_free_kt} kt a year at the long-run price"
          + (" and {h2s_free100_kt} kt at the late-2026 price." if "h2s_free100_kt" in F else ".") +
          " A fuel buyer wants the same tonnage every day. {h2s_daily_text}, because winter has little surplus and every "
          "winter tonne must be made in summer and stored for months."
          + (" Held to 10 t a day, the Benban plant with wind has an LCOE USD {h2s_daily10_cost} per MWh above selling "
             "as made (see the daily contract below)." if "h2s_daily10_cost" in F else ""))
        P("h2_sales_paragraph_3",
          "The diesel price that counts is the import price, not the pump price. Egypt sells diesel at about USD 0.37 a "
          "litre and pays the difference to the import price itself; a hydrogen sale priced at the pump would hand that "
          "subsidy to the buyer. The plant-gate price used here is also before inland haulage, which a buyer in Aswan "
          "would otherwise pay on diesel, so it is on the low side. A fertiliser works such as KIMA in Aswan would weigh "
          "hydrogen against natural gas rather than diesel; at the long-run LNG import price hydrogen made from gas costs "
          "about USD 2.5 per kg (about 0.17 MMBtu of gas per kg plus plant cost, a recalled figure), a little above diesel "
          "parity, so diesel parity is not a generous price for either buyer.")
for k in ("h2_sales_paragraph_1", "h2_sales_paragraph_2", "h2_sales_paragraph_3"):
    F.setdefault(k, "")
if "h2s_lo_kt" in F:
    _sh = [H2S["rows"][n]["share_y1"] for n in ("L_lean_cavern_robust", "L_lean_500_robust", "W_rg_salt_robust") if n in H2S["rows"]]
    F["lede_2"] = F["lede_2"].replace(
        " a litre. Sold to a signed buyer",
        f" a litre. The cavern and buried-pipe hydrogen plants sell {F['h2s_lo_kt']} to {F['h2s_hi_kt']} kt of it a year, "
        f"{pct(min(_sh), 0)} to {pct(max(_sh), 0)} of their revenue. Sold to a signed buyer", 1)
T.setdefault("h2_sales", "")

# ---- surplus sold as electricity at its import-parity fuel value ----
_g = []
for n, base, lab in ((GD, DIESEL, "diesel-backed plant"), (GC, CAV, "rock-cavern hydrogen plant")):
    if n in C and base in C:
        d, o, ob = C[n]["design"], ops(n), ops(base)
        _g.append(f"the {lab} builds {d['pv_mwac']:,.0f} MW of PV against {C[base]['design']['pv_mwac']:,.0f}, sells "
                  f"{o.get('export_mwh', 0.0) / 1e3:,.0f} GWh a year to the grid"
                  + (f", sells {o['h2_sold_t'] / 1000:.1f} kt of hydrogen against {ob['h2_sold_t'] / 1000:.1f}"
                     if C[base]["design"]["ely_mw"] > 0.5 else "")
                  + f", and its firm 100 MW costs USD {lc_firm(n):.1f} per MWh against {lc_firm(base):.1f}")
F["grid_value_paragraph"] = (
    "Surplus power can be sold as electricity instead of hydrogen. Priced at the fuel it saves, a MWh that is not firm "
    "is worth what a combined cycle burns to make it: 6.4 MMBtu of LNG, USD 80 at the long-run import price, nearly "
    f"twice the USD {F.get('h2s_val_lr', '??')} the same MWh earns as hydrogen. Paid USD 80 in any hour for up to 50 MW "
    "above the firm 100 MW, " + "; ".join(_g) + ". Whether the grid around Benban can take daytime power at that price "
    "is the question: Egypt is adding solar fast, and at noon the power it displaces will increasingly be other solar."
) if _g else ""

# ---- the Benban wind against ERA5 and the Global Wind Atlas ----
if XC.get("benban_scales"):
    bs, rs, st = XC["benban_scales"], XC["ras_ghareb_scales"], XC["sites"]
    _xr = [("NASA POWER (MERRA-2), the model's source, carried to 100 m", st["benban"]["merra2"]["ws100"], st["ras_ghareb"]["merra2"]["ws100"],
            bs["MERRA-2 as it is"]),
           ("Global Wind Atlas v4, 250 m cells", st["benban"]["gwa"]["ws100"], st["ras_ghareb"]["gwa"]["ws100"], bs["Global Wind Atlas, absolute"]),
           ("ERA5 at 100 m (Open-Meteo archive)", st["benban"]["era5"]["ws100"], st["ras_ghareb"]["era5"]["ws100"], bs["ERA5, absolute"]),
           ("ERA5, Ras Ghareb held to what its farms deliver", bs["ERA5, ratio to Ras Ghareb"]["ws100"],
            st["ras_ghareb"]["merra2"]["ws100"], bs["ERA5, ratio to Ras Ghareb"]),
           ("Global Wind Atlas, Ras Ghareb held to what its farms deliver", bs["Global Wind Atlas, ratio to Ras Ghareb"]["ws100"],
            st["ras_ghareb"]["merra2"]["ws100"], bs["Global Wind Atlas, ratio to Ras Ghareb"])]
    _lc = {1.0: "W_bb_cavern_w100_robust", 0.89: BBW, 0.78: "W_bb_cavern_w078_robust", 0.70: W070}

    def _case_near(k):
        best = min(_lc, key=lambda x: abs(x - k))
        return _lc[best] if abs(best - k) < 0.025 and _lc[best] in C else None
    _rows = ""
    for lab, b, r, v in _xr:
        cn = _case_near(v["speed_scale"])
        _rows += (f"<tr><th scope=\"row\">{esc(lab)}</th><td class=\"num\">{b:.2f}</td><td class=\"num\">{r:.2f}</td>"
                  f"<td class=\"num\">{b / r:.2f}</td><td class=\"num\">{v['speed_scale']:.2f}</td>"
                  f"<td class=\"num key\">{pct(v['net_cf'], 0)}</td>"
                  f"<td class=\"num\">{kwh(lc_all(cn)) if cn else 'not run'}</td></tr>")
    T["wind_xcheck"] = ("<table class=\"wide\"><thead><tr><th>Source</th><th class=\"num\">Benban, mean wind<br>at 100 m, m/s</th>"
                        "<th class=\"num\">Ras Ghareb, mean<br>wind at 100 m, m/s</th><th class=\"num\">Benban /<br>Ras Ghareb</th>"
                        "<th class=\"num\">Benban speed<br>factor on MERRA-2</th><th class=\"num\">Benban net<br>capacity factor</th>"
                        "<th class=\"num\">LCOE, hydrogen plant<br>with wind, USD/kWh</th></tr></thead><tbody>" + _rows + "</tbody></table>")
    F["xc_gwa_bb"], F["xc_gwa_rg"] = f"{st['benban']['gwa']['ws100']:.1f}", f"{st['ras_ghareb']['gwa']['ws100']:.1f}"
    F["xc_era_bb"], F["xc_era_rg"] = f"{st['benban']['era5']['ws100']:.1f}", f"{st['ras_ghareb']['era5']['ws100']:.1f}"
    F["xc_model_bb"], F["xc_model_rg"] = f"{st['benban']['model']['ws100']:.1f}", f"{st['ras_ghareb']['merra2']['ws100']:.1f}"
    F["xc_gwa_cf"] = pct(bs["Global Wind Atlas, absolute"]["net_cf"], 0)
    F["xc_era_cf"] = pct(bs["ERA5, absolute"]["net_cf"], 0)
    F["xc_era_ratio_cf"] = pct(bs["ERA5, ratio to Ras Ghareb"]["net_cf"], 0)
    F["xc_gwa_ratio_cf"] = pct(bs["Global Wind Atlas, ratio to Ras Ghareb"]["net_cf"], 0)
    F["xc_gwa_rg_cf"] = pct(rs["Global Wind Atlas"]["net_cf"], 0)
    F["xc_central_cf"] = pct(XC["benban_cf_at"]["0.89"], 0)
    F["xc_corr"] = f"{st['benban']['era5']['hourly_corr_100m_with_merra2']:.2f}"
    _bh_m, _bh_e = st["benban"]["by_local_hour_100m"]["merra2"], st["benban"]["by_local_hour_100m"]["era5"]
    F["xc_night_day_m"] = f"{(sum(_bh_m[19:]) + sum(_bh_m[:6])) / 11 / (sum(_bh_m[9:17]) / 8):.1f}"
    F["xc_night_day_e"] = f"{(sum(_bh_e[19:]) + sum(_bh_e[:6])) / 11 / (sum(_bh_e[9:17]) / 8):.1f}"
    _w = [(k, n) for k, n in ((0.78, "W_bb_cavern_w078_robust"), (0.70, W070)) if n in C]
    F["xc_lcoe_text"] = ("" if not _w or BBW not in C else
                         " Re-sized at those levels, the Benban hydrogen plant with wind has an LCOE of USD "
                         + _join([f"{kwh(lc_all(n))} per kWh at {k:.2f} of MERRA-2" for k, n in _w])
                         + f", against {kwh(lc_all(BBW))} in the central case and {kwh(lc_all(CAV))} with no wind at all.")
    P("wind_xcheck_paragraph",
      "How the Benban wind is set without a measurement. The model takes NASA POWER's hourly MERRA-2 reanalysis at 10 "
      "and 50 m, carries it to the hub with each hour's own wind shear, and multiplies it by a site factor. At Ras "
      "Ghareb the factor is 1.0 because that already gives the 45% that the Gulf of Suez farms are expected to deliver. "
      "At Benban there is nothing to check against, so two other models were compared. The Global Wind Atlas, "
      "ERA5 downscaled over the terrain to 250 m cells, gives {xc_gwa_bb} m/s at 100 m, the same as the model's central "
      "case ({xc_model_bb} m/s, a net capacity factor of {xc_central_cf}). ERA5 itself gives {xc_era_bb} m/s, a "
      "capacity factor of {xc_era_cf}. But the same atlas puts Ras Ghareb at {xc_gwa_rg} m/s, which would make its "
      "farms run at {xc_gwa_rg_cf}, far above what their developers expect, so it probably overstates Benban too. "
      "Held to the level the Ras Ghareb farms deliver, Benban's capacity factor is {xc_era_ratio_cf} on ERA5's ratio "
      "between the two sites and {xc_gwa_ratio_cf} on the atlas's. The central case is therefore the top of the "
      "plausible range, not its middle.{xc_lcoe_text} The sources agree on the shape that matters: MERRA-2 and ERA5 "
      "both put the night-time wind at Benban well above the midday wind, {xc_night_day_m} and {xc_night_day_e} times "
      "as strong, and their hourly series correlate at {xc_corr}.")
for k in ("wind_xcheck_paragraph",):
    F.setdefault(k, "")
T.setdefault("wind_xcheck", "")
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
    if _UNFILLED:
        print("UNFILLED {fields} in paragraphs:", sorted(_UNFILLED))
    return out


def results_md():
    """results/RESULTS.md: the main plants in one table, from the same numbers as the report."""
    rows = [(DIESEL, "PV + battery + one LM6000 on diesel"), (DIESEL2, "PV + battery + two LM6000 on diesel"),
            (DPEAK, "PV + battery + one LM6000 on diesel, plus a 40 MW block 18:00 to 22:00 every day"),
            (DIESELP, "PV + battery + one LM6000, diesel at the Egyptian pump price"),
            (REF, "PV + battery + electrolyser + one hydrogen LM6000, steel-tube store"),
            (L500, "Same, buried-pipe store (500 USD/kg)"), (CAV, "Same, rock-cavern store (100 USD/kg)"),
            (NOSALE, "Steel-tube plant, all hydrogen to the turbine, none sold"),
            (NS500, "Buried-pipe plant, all hydrogen to the turbine, none sold"),
            (CAV_NS, "Rock-cavern plant, all hydrogen to the turbine, none sold"),
            (HYB, "PV + battery + one LM6000 on diesel, optimiser free to add an electrolyser"),
            (DUAL, "A limit: PV + battery + electrolyser + one hydrogen LM6000, hydrogen stored at the cost of a diesel tank "
                   "(5 USD/kg), spare hydrogen sold, no diesel bought"),
            (PVB, "PV + battery only"), (FREE, "PV + battery + electrolyser selling hydrogen, no turbine"),
            (HIF, "Same, hydrogen at 0.80 USD/L diesel parity"), (EXPORT, "PV + battery, surplus sold to the grid at 20 USD/MWh"),
            (LIT, "Original concept: PV + nightly hydrogen turbine, no battery (2009 only)"),
            (CSP, "CSP tower alone (2009 only)")]
    out = ["# Results", "",
           "Each plant serves a flat 100 MW. Money is in 2026 US dollars. The tariff gives a 14 % levered equity IRR and "
           "rises 2.3 % a year with inflation; the flat column is the same price held fixed for 25 years. LCOE is at the "
           f"{F['wacc']} after-tax WACC, net of hydrogen sales. Plants not marked \"2009 only\" hold 100 MW in every hour of 2005 "
           "to 2023, each year run on its own, and are costed on the 19-year average operation.", "",
           "| Plant | PV MWac | Battery MW / MWh | Electrolyser MW | Fuel store | LM6000 units | Turbine h/yr | H2 sold kt/yr "
           "| Capex USD m | LCOE USD/kWh | Tariff USD/kWh | Tariff, flat | Equity IRR at 0.093 | Equity IRR at 0.120 | Project IRR at the tariff |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, lab in rows:
        if n not in C:
            continue
        f, o, d = fin(n), ops(n), C[n]["design"]
        ely, sold = d["ely_mw"], o["h2_sold_t"] / 1000
        if n == EXPORT:          # the "electrolyser" of this case is a grid connection and its "hydrogen" is exported MWh
            lab += f" ({d['ely_mw']:,.0f} MW connection, {o['ely_mwh'] / 1e3:,.0f} GWh a year exported)"
            ely, sold = 0.0, 0.0
        if n in NOT_FIRM:
            lab += " (short in some years)"
        out.append(f"| {lab} | {d['pv_mwac']:,.0f} | {d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f} | {ely:,.0f} | {store_cell(n)} "
                   f"| {d['gt_mw_iso'] / 50:.0f} | {o['gt_hours']:,.0f} | {sold:.1f} | {f['capex_total'] / 1e6:,.0f} "
                   f"| {kwh(f['lcoe'])} | {kwh(f['tariff'])} | {kwh(f['tariff_flat'])} "
                   f"| {pct(f['at_tariff']['CCGT on imported LNG']['equity_irr'])} | {pct(f['at_tariff']['Thermal fleet at LNG parity']['equity_irr'])} "
                   f"| {pct(f['project_irr_at_hurdle'])} |")
    out += ["", "Benchmarks (USD/kWh): " + "; ".join(f"{k} {v / 1000:.3f}" for k, v in BM.items()) + ".", ""]
    wrows = [(n, lab) for n, lab in WIND_ROWS if n in C]
    if wrows:
        out += ["## Wind, and a salt cavern for the hydrogen", "",
                "Same basis. Benban as above; Ras Ghareb is the Gulf of Suez coast. Salt cavern at 30 USD per usable kg unless "
                "stated, lined rock cavern at Benban 100 USD/kg. Wind 1,100 USD/kW.", "",
                "| Plant | Wind MW | PV MWac | Battery MW / MWh | Electrolyser MW | Fuel store | LM6000 units | Turbine h/yr "
                "| H2 made kt/yr | H2 sold kt/yr | Capex USD m | LCOE USD/kWh | Tariff USD/kWh | Tariff, flat |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for n, lab in wrows:
            f, o, d = fin(n), ops(n), C[n]["design"]
            if n in NOT_FIRM:
                lab += " (short in some years)"
            made = o.get("h2_prod_t", 0.0) / 1000 if d["ely_mw"] >= 0.5 else 0.0
            sold = o["h2_sold_t"] / 1000 if d["ely_mw"] >= 0.5 else 0.0
            out.append(f"| {lab} | {d.get('wind_mw', 0.0):,.0f} | {d['pv_mwac']:,.0f} | {d['bess_mw']:,.0f} / {d['bess_mwh']:,.0f} "
                       f"| {d['ely_mw']:,.0f} | {store_cell(n)} | {d['gt_mw_iso'] / 50:.0f} | {o['gt_hours']:,.0f} | {made:.1f} "
                       f"| {sold:.1f} | {f['capex_total'] / 1e6:,.0f} | {kwh(f['lcoe'])} | {kwh(f['tariff'])} | {kwh(f['tariff_flat'])} |")
        out.append("")
    open(os.path.join(HERE, "results", "RESULTS.md"), "w").write("\n".join(out))


SWEEP_FIGS = {"fig-bess-sweep": "bess", "fig-bess-h2": "bess", "fig-wind-sweep": "wsweep", "fig-wind-h2": "wsweep",
              "fig-ely-sweep": "ely", "fig-ely-h2": "ely", "fig-store-sweep": "store", "fig-contract-sweep": "contract"}


def drop_empty_figures(body: str) -> str:
    """Leave out a sweep chart whose sweep did not finish, rather than show an empty frame."""
    for fid, key in SWEEP_FIGS.items():
        if not D.get("wind", {}).get(key):
            body, n = re.subn(r'\s*<figure class="chart" id="' + fid + r'">.*?</figure>', "", body, flags=re.S)
            if n:
                print("left out (no sweep):", fid)
    return re.sub(r'\s*<div class="grid2">\s*</div>', "", body)


def main():
    body = fill(open(os.path.join(SRC, "body.html")).read().replace("{{checks_html}}", F["checks_html"]))
    body = drop_empty_figures(body)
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
    results_md()
    os.makedirs(os.path.join(HERE, "report"), exist_ok=True)
    open(os.path.join(HERE, "report", "index.html"), "w").write(doc)
    print("report/index.html", len(doc) // 1024, "kB; data", len(data) // 1024, "kB")
    json.dump(F, open(os.path.join(HERE, "results", "report_facts.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
