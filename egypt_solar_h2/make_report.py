"""Build the report page (report/index.html) from results/summary.json, on the clean basis CB1.

    python report_data.py && python make_report.py

Every number in the text and tables is computed here from summary.json; report_src/body.html holds the page layout
with {{key}} slots, report_src/page.js draws the charts from the data block D.
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "report_src")
S = json.load(open(os.path.join(HERE, "results", "summary.json")))
P = S["plants"]
B = S["base"]
BM, BMS = B["benchmarks"], B["benchmarks_spot"]
CCGT, FLEET = BM["CCGT on imported LNG"], BM["Thermal fleet at LNG parity"]
CCGT_S, FLEET_S = BMS["CCGT on imported LNG"], BMS["Thermal fleet at LNG parity"]
H2L, H2S = S["meta"]["h2_long"], S["meta"]["h2_spot"]
L_PER_KG = B["l_per_kg"]
F: dict = {}          # text slots
D: dict = {}          # chart data

# ---------------------------------------------------------------------------------------------------------------------
# labels
# ---------------------------------------------------------------------------------------------------------------------
LABEL = {
    "dsl": "PV + battery + one LM6000 on diesel",
    "asm": "Same + electrolyser selling hydrogen as made (size chosen by the optimiser)",
    "asm20": "Same + 20 MW electrolyser selling hydrogen as made",
    "hyb": "Hydrogen-first hybrid: own hydrogen in a rock cavern, diesel capped at 320 t a year",
    "hyb130": "Hybrid with diesel capped at 130 t a year",
    "hybp": "Hybrid, 320 t cap, hydrogen in buried pipe (500 USD/kg)",
    "cav": "PV + battery + electrolyser + LM6000 on own hydrogen, rock cavern (100 USD/kg)",
    "pipe": "Same, hydrogen in buried pipe (500 USD/kg, proven)",
    "s300": "Same, hydrogen store at 300 USD/kg",
    "tube": "Same, hydrogen in steel tubes (830 USD/kg)",
    "pvb": "PV + battery only, no turbine",
    "dsl2": "PV + battery + two LM6000 on diesel (N-1)",
    "bbd": "Benban PV + Benban wind (0.78) on one site + battery + LM6000 on diesel",
    "bbc": "Benban PV + Benban wind (0.78) on one site + battery + LM6000 on own hydrogen, rock cavern",
    "bba20": "Benban PV + Benban wind (0.78) on one site, diesel-backed + 20 MW electrolyser selling hydrogen as made",
    "bba": "Benban PV + Benban wind (0.78), diesel-backed + electrolyser selling hydrogen as made (size chosen by the optimiser)",
    "bbhyb": "Benban PV + Benban wind (0.78), hydrogen-first hybrid: rock cavern, diesel capped at 320 t a year",
    "bbd70": "Benban wind at 0.70, diesel-backed", "bbc70": "Benban wind at 0.70, hydrogen (cavern)",
    "bbd89": "Benban wind at 0.89, diesel-backed", "bbc89": "Benban wind at 0.89, hydrogen (cavern)",
    "spd": "Wheeled: Benban PV + Ras Ghareb wind over the grid + battery + LM6000 on diesel",
    "spc": "Wheeled: Benban PV + Ras Ghareb wind over the grid + battery + LM6000 on own hydrogen, rock cavern",
    "spa": "Wheeled: Benban PV + Ras Ghareb wind, diesel-backed + electrolyser selling hydrogen as made (free size)",
    "spa20": "Wheeled: Benban PV + Ras Ghareb wind, diesel-backed + 20 MW electrolyser selling hydrogen as made",
    "sphyb": "Wheeled: Benban PV + Ras Ghareb wind, hydrogen-first hybrid, diesel capped at 320 t a year",
    "rgd": "Ras Ghareb: PV + wind on one site + battery + LM6000 on diesel",
    "rga20": "Ras Ghareb: PV + wind on one site, diesel-backed + 20 MW electrolyser selling hydrogen as made",
    "rga": "Ras Ghareb: PV + wind, diesel-backed + electrolyser selling hydrogen as made (size chosen by the optimiser)",
    "rghyb": "Ras Ghareb: PV + wind on one site, hydrogen-first hybrid in a salt cavern, diesel capped at 320 t a year",
    "rgs": "Ras Ghareb: PV + wind on one site + battery + LM6000 on hydrogen in a salt cavern (100 USD/kg)",
    "rgs_ns": "Ras Ghareb salt cavern, no hydrogen sales",
    "u_ph1_gx": "Phase 1 (Benban PV, diesel-backed + 20 MW electrolyser): every MWh used, surplus to the grid or hydrogen",
    "u_bba20_gx": "Phase 1 with Benban wind: every MWh used, surplus to the grid or hydrogen",
    "u_dsl_gx": "Benban PV only, diesel-backed: every MWh used, surplus to the grid or hydrogen",
    "u_dsl_h2": "Benban PV only, diesel-backed: every MWh used, surplus to hydrogen only",
    "u_dsl_best": "Benban PV only, diesel-backed: grid or hydrogen, surplus left if it does not pay",
    "u_hyb_gx": "Benban hybrid: every MWh used, surplus to the grid or hydrogen",
    "u_hyb_h2": "Benban hybrid: every MWh used, surplus to hydrogen only",
    "u_bbd_gx": "Benban PV + wind, diesel-backed: every MWh used, surplus to the grid or hydrogen",
    "u_bbd_h2": "Benban PV + wind, diesel-backed: every MWh used, surplus to hydrogen only",
    "u_bbc_gx": "Benban PV + wind, all-hydrogen: every MWh used, surplus to the grid or hydrogen",
    "u_bbc_h2": "Benban PV + wind, all-hydrogen: every MWh used, surplus to hydrogen only",
    "u_rgd_gx": "Ras Ghareb PV + wind, diesel-backed: every MWh used, surplus to the grid or hydrogen",
    "rgs60": "Ras Ghareb, salt cavern at 60 USD/kg", "rgs30": "Ras Ghareb, salt cavern at 30 USD/kg (large cavern)",
}
SHORT = {
    "dsl": "Diesel-backed", "asm": "Diesel-backed + H2 sales (free size)", "asm20": "Diesel-backed + 20 MW H2 sales",
    "hyb": "Hybrid, diesel cap 320 t", "hyb130": "Hybrid, diesel cap 130 t", "hybp": "Hybrid 320 t, pipe store",
    "cav": "Hydrogen, rock cavern", "pipe": "Hydrogen, buried pipe", "s300": "Hydrogen, store 300 USD/kg",
    "tube": "Hydrogen, steel tubes", "pvb": "PV + battery only", "bbd": "Benban wind, diesel", "bbc": "Benban wind, hydrogen",
    "bba20": "Benban wind, diesel + 20 MW H2 sales", "bba": "Benban wind, diesel + H2 sales (free size)",
    "spd": "Wheeled wind, diesel", "spc": "Wheeled wind, hydrogen", "spa": "Wheeled wind, diesel + H2 sales (free size)",
    "spa20": "Wheeled wind, diesel + 20 MW H2 sales", "sphyb": "Wheeled wind, hybrid 320 t", "rgd": "Ras Ghareb, diesel",
    "rga20": "Ras Ghareb, diesel + 20 MW H2 sales", "rga": "Ras Ghareb, diesel + H2 sales (free size)",
    "rghyb": "Ras Ghareb, hybrid 320 t", "bbhyb": "Benban wind, hybrid 320 t", "rgs_ns": "Ras Ghareb salt, no H2 sales",
    "rgs": "Ras Ghareb, salt cavern", "rgs60": "Ras Ghareb, salt 60", "rgs30": "Ras Ghareb, salt 30", "dsl2": "Diesel-backed, two LM6000",
    "bbc89": "Benban wind 0.89, hydrogen", "bbd89": "Benban wind 0.89, diesel", "bbc70": "Benban wind 0.70, hydrogen",
    "bbd70": "Benban wind 0.70, diesel", "u_dsl_gx": "Diesel-backed, every MWh used (grid)",
    "u_ph1_gx": "Phase 1, every MWh used (grid)", "u_bba20_gx": "Phase 1 + wind, every MWh used (grid)",
    "u_dsl_h2": "Diesel-backed, every MWh used (H2 only)", "u_dsl_best": "Diesel-backed, best use of surplus",
    "u_hyb_gx": "Hybrid, every MWh used (grid)", "u_hyb_h2": "Hybrid, every MWh used (H2 only)",
    "u_bbd_gx": "Benban wind, diesel, every MWh used (grid)", "u_bbd_h2": "Benban wind, diesel, every MWh used (H2 only)",
    "u_bbc_gx": "Benban wind, hydrogen, every MWh used (grid)", "u_bbc_h2": "Benban wind, hydrogen, every MWh used (H2 only)",
    "u_rgd_gx": "Ras Ghareb, diesel, every MWh used (grid)",
}


def has(*ks):
    return all(k in P for k in ks)


def num(x, d=1):
    if x is None:
        return "n/a"
    return f"{x:,.{d}f}"


def n0(x):
    return num(x, 0)


def pct(x, d=0):
    return "n/a" if x is None else f"{100.0 * x:.{d}f}%"


def kt(t, d=1):
    return num(t / 1000.0, d)


def signed(x, d=1):
    if x is None:
        return "n/a"
    if abs(x) < 0.5 * 10 ** -d:
        return f"{0:.{d}f}"
    return f"+{x:,.{d}f}" if x > 0 else f"{x:,.{d}f}"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def table(head, rows, cls="wide", first_is_th=True):
    th = "".join(f'<th class="{"num" if i else ""}">{h}</th>' for i, h in enumerate(head))
    body = []
    for r in rows:
        if isinstance(r, dict) and r.get("group"):
            body.append(f'<tr class="group"><th colspan="{len(head)}">{r["group"]}</th></tr>')
            continue
        cells, rc = (r["cells"], r.get("cls", "")) if isinstance(r, dict) else (r, "")
        tds = "".join((f"<th>{c}</th>" if i == 0 and first_is_th else f'<td class="num">{c}</td>') for i, c in enumerate(cells))
        body.append(f'<tr class="{rc}">{tds}</tr>')
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table>'


H = S["h2_costs"]
PR = S["prices"]
REG = S["registry"]


def g(k, f="lcoe"):
    return P[k][f] if k in P else None


def ely(k):
    return P[k]["design"].get("ely_mw", 0.0)


def store_t(k):
    return P[k]["design"].get("h2_store_t", 0.0)


def unused_share(r):
    """Share of the PV and wind output available that the plant leaves unused (curtailed or spilled), or None."""
    av = r.get("gen_avail_mwh")
    return (r.get("pv_curtail_mwh", 0.0) + r.get("wind_curtail_mwh", 0.0)) / av if av else None


def pct_range(xs):
    """'20-22%' for a list of shares (a single value if they round alike), 'n/a' if empty."""
    xs = [x for x in xs if x is not None]
    if not xs:
        return "n/a"
    lo, hi = pct(min(xs)), pct(max(xs))
    return hi if lo == hi else f"{lo[:-1]}-{hi}"


# ---------------------------------------------------------------------------------------------------------------------
# the plan: phase 1 and phase 2 picked from the results
# ---------------------------------------------------------------------------------------------------------------------
dsl = P["dsl"]
# phase 1: the diesel-backed plant with a sales electrolyser: the optimiser's own size if it builds a useful one, else 20 MW
PH1 = "asm20" if has("asm20") else "dsl"
if has("asm") and ely("asm") >= 10.0:
    PH1 = "asm"
PH2 = "hyb" if has("hyb") else "cav"
p1, p2 = P[PH1], P[PH2]

# ---------------------------------------------------------------------------------------------------------------------
# decision table
# ---------------------------------------------------------------------------------------------------------------------
def h2_cost_cell(k):
    h = H.get(k, {})
    if "p_marginal" in h:
        return num(h["p_marginal"], 2) + "<sup>m</sup>"
    if k.startswith(("asm", "spa", "bba", "rga")) and "p_full" in h:
        return num(h["p_full"], 2) + "<sup>s</sup>"
    if "p_full" in h:
        return num(h["p_full"], 2) + "<sup>f</sup>"
    return "–"


def flags(k):
    f = []
    over = P[k]["over"]
    if over.get("h2_store_per_kg", 0) == 100.0 and over.get("site") != "ras_ghareb":
        f.append("rock cavern unproven at Benban")
    if over.get("site") == "ras_ghareb" and over.get("h2_store_per_kg", 0) >= 30:
        f.append("salt cavern to prove")
    if over.get("allow_wind") and over.get("site") == "benban" and not over.get("wind_site"):
        f.append("Benban wind not measured")
    if over.get("wind_site"):
        f.append("wheeling terms to agree")
    if over.get("fuel_tank_separate"):
        f.append("two-fuel dispatch")
    if P[k]["h2_sold_t"] > 50:
        f.append("needs a hydrogen buyer")
    if P[k].get("export_mwh", 0.0) > 1000.0:
        f.append("grid sales need an EETC contract")
    return "; ".join(f)


# the decision table, by site: co-located plants first, the wheeled split as the alternative, then the plants that use
# every MWh (surplus to the grid or hydrogen)
DEC_GROUPS = [("Benban, PV only", ("dsl", "asm", "asm20", "hyb", "hyb130", "cav", "pipe", "pvb")),
              ("Benban PV + Benban wind on one site (wind 0.78 of MERRA-2, not yet measured)", ("bbd", "bba20", "bbhyb", "bbc")),
              ("Ras Ghareb PV + Ras Ghareb wind on one site, salt cavern", ("rgd", "rga20", "rghyb", "rgs")),
              ("Alternative: Benban PV + Ras Ghareb wind wheeled over the grid", ("spd", "spa20", "sphyb", "spc")),
              ("Every MWh used: surplus sold to the grid at 80 USD/MWh or as hydrogen (not contracted)",
               ("u_ph1_gx", "u_bba20_gx", "u_dsl_gx", "u_bbd_gx", "u_hyb_gx", "u_bbc_gx"))]
DEC = [k for _, ks in DEC_GROUPS for k in ks if k in P]
PH1W = "bba20" if has("bba20") else None     # phase 1 with co-located wind, if the mast confirms it
DEC_FIRM = [k for k in DEC if not k.startswith("u_")]   # the plants paid for firm power alone


def site_group(k):
    """Index of the decision-table group a plant belongs to: listed there, else by its key's site prefix."""
    for i, (_, ks) in enumerate(DEC_GROUPS):
        if k in ks:
            return i
    return 4 if k.startswith("u_") else 1 if k.startswith("bb") else 2 if k.startswith("rg") else 3 if k.startswith("sp") else 0


def by_site(keys, rowfn):
    """Rows for the given plant keys under the decision table's site headers: groups in its order, plants listed there
    in its order, other plants of the site after them in the order given."""
    keys = list(keys)
    out = []
    for i, (lab, ks) in enumerate(DEC_GROUPS):
        sel = [k for k in ks if k in keys] + [k for k in keys if k not in ks and site_group(k) == i]
        if sel:
            out.append(dict(group=lab))
            out += [rowfn(k) for k in sel]
    return out


def full_label(k):
    """The plant's label, standing on its own outside the decision table."""
    return (LABEL[k].replace("Same + ", "PV + battery + LM6000 on diesel + ")
            .replace("Same, hydrogen", "PV + battery + electrolyser + LM6000 on own hydrogen,"))


def dec_row(k):
    r = P[k]
    tag = (' <span class="flag">(phase 1)</span>' if k == PH1 else ' <span class="flag">(phase 2)</span>' if k == PH2 else
           ' <span class="flag">(phase 1 if the wind mast confirms)</span>' if k == PH1W else "")
    return dict(cls="rec" if k in (PH1, PH2, PH1W) else "", cells=[
        esc(LABEL[k]) + tag + (f'<br><span class="flag">{flags(k)}</span>' if flags(k) else ""), n0(r["capex_m"]),
        # a plant whose debt cannot rest on its power contract alone shows the tariff lenders would finance (debt sized
        # on power revenue), with the tariff if they counted the uncontracted sales in brackets
        (f'{num(r["bank_tariff"])} <span class="flag">({num(r["tariff"])})</span>' if r.get("bank_constrained") else num(r["tariff"])),
        num(r["tariff_flat"]), num(r["lcoe"]),
        (kt(r["h2_sold_t"]) + f" ({kt(r['h2_sold_p90_t'])})") if r["h2_sold_t"] > 50 else "–", h2_cost_cell(k),
        num(r["diesel_ml"], 2) if r["diesel_ml"] > 0.005 else "–", num(r["co2_kt"], 1) if r["co2_kt"] > 0.05 else "–",
        num(r["spot"]["tariff"]), num(r["min_dscr_power"], 2)])


F["table_decision"] = table(
    ["Plant (firm 100 MW in every hour of 2005-2023)", "Capex<br>USD m", "Tariff<br>indexed", "Tariff<br>flat", "LCOE",
     "Hydrogen sold<br>kt/yr (P90)", "Cost of H2 sold<br>USD/kg", "Diesel<br>ML/yr", "CO2<br>kt/yr",
     "Tariff at late-2026<br>prices", "Min DSCR<br>power only"],
    [x for lab, ks in DEC_GROUPS if any(k in P for k in ks)
     for x in [dict(group=lab)] + [dec_row(k) for k in ks if k in P]], cls="wide decision")

# ---------------------------------------------------------------------------------------------------------------------
# headline numbers
# ---------------------------------------------------------------------------------------------------------------------
cav = P["cav"]
F.update(
    dsl_tariff=num(dsl["tariff"]), dsl_lcoe=num(dsl["lcoe"]), dsl_flat=num(dsl["tariff_flat"]), dsl_capex=n0(dsl["capex_m"]),
    dsl_capex_kw=n0(dsl["capex_per_kw"]), dsl_diesel=num(dsl["diesel_ml"], 1), dsl_co2=num(dsl["co2_kt"], 1),
    dsl_gt_hours=n0(dsl["gt_hours"]), dsl_pv=n0(dsl["design"]["pv_mwac"]), dsl_bmw=n0(dsl["design"]["bess_mw"]),
    dsl_bmwh=num(dsl["design"]["bess_mwh"] / 1000.0, 2), dsl_dscr=num(dsl["min_dscr_power"], 2),
    dsl_spot=num(dsl["spot"]["tariff"]), dsl_tankers=n0(dsl["tankers"]),
    dsl_eq_ccgt=pct(dsl["irr_long"]["CCGT on imported LNG"], 1), dsl_co2_mwh=n0(dsl["co2_kt"] * 1e6 / 876000.0),
    dsl_curtail=pct(dsl["pv_curtail_share"]), dsl_unused_gwh=n0(dsl["pv_curtail_mwh"] / 1000.0),
    cav_tariff=num(cav["tariff"]), cav_lcoe=num(cav["lcoe"]), cav_capex=n0(cav["capex_m"]), cav_sold=kt(cav["h2_sold_t"]),
    cav_p90=kt(cav["h2_sold_p90_t"]), cav_ely=n0(ely("cav")), cav_store=n0(store_t("cav")),
    cav_spot=num(cav["spot"]["tariff"]),      # cav_dt / cav_dl (signed) come from the per-plant loop below
    cav_pstar=num(H["cav"].get("p_marginal"), 2), cav_pfull=num(H["cav"].get("p_full"), 2),
    cav_dscr=num(cav["min_dscr_power"], 2),
    pipe_tariff=num(g("pipe", "tariff")), pipe_lcoe=num(g("pipe")), pipe_pstar=num(H.get("pipe", {}).get("p_marginal"), 2),
    tube_tariff=num(g("tube", "tariff")),
    pvb_tariff=num(g("pvb", "tariff")),
    bm_ccgt=n0(CCGT), bm_fleet=n0(FLEET), bm_ccgt_s=n0(CCGT_S), bm_fleet_s=n0(FLEET_S),
    h2l=num(H2L, 2), h2s=num(H2S, 2), wacc=pct(B["wacc"], 2), flat_pct=pct(dsl["tariff_flat"] / dsl["tariff"] - 1.0),
    genset=n0(B["genset"]), n_cases=str(len(REG)), n_excluded=str(sum(1 for r in REG.values() if r["tier"] == "excluded")),
)
F["dsl2_tariff"] = num(g("dsl2", "tariff"))
F["dsl2_dt"] = signed(g("dsl2", "tariff") - dsl["tariff"]) if has("dsl2") else "n/a"

# crossovers
cx = PR["cross"].get("cav", {})
F["x_diesel"] = num(cx.get("resized"), 2)
F["x_diesel_fixed"] = num(cx.get("fixed"), 2)
F["x_co2"] = n0(cx.get("resized_co2"))
F["x_h2"] = num(PR["h2_price_cross"].get("cav"), 1)
F["x_gap_spot"] = num(cx.get("resized_gaps", {}).get("1.0"))
bx = PR["cross"].get("bbc", {})
F["x_diesel_bbc"] = num(bx.get("resized") or bx.get("fixed"), 2)
F["x_diesel_bbc_basis"] = "re-sized" if bx.get("resized") else "designs held fixed"
F["x_diesel_bbc_fixed"] = num(bx.get("fixed"), 2)
F["x_co2_bbc_fixed"] = n0(bx.get("fixed_co2"))
F["x_co2_fixed"] = n0(cx.get("fixed_co2"))
# the re-sized all-hydrogen run at 1.20 USD/L, against the diesel-backed design re-priced there (cheaper by this much)
_rgap = {float(a): b for a, b in cx.get("resized_gaps", {}).items()}
F["x_gap_120"] = num(-_rgap[1.2]) if _rgap.get(1.2) is not None else "n/a"
# the same crossovers on the tariff (14% equity return) rather than the LCOE
F["x_diesel_t"] = num(cx.get("resized_tariff"), 2)
F["x_co2_t"] = n0(cx.get("resized_tariff_co2"))
F["x_diesel_bbc_t"] = num(bx.get("resized_tariff") or bx.get("fixed_tariff"), 2)
F["x_diesel_bbc_t_x"] = (", extrapolated past the 1.00 USD/L run" if bx.get("resized_tariff") and bx.get("resized_tariff_extrapolated") else "")
# carbon: the crossovers move the hydrogen sale price with diesel (buyers pay carbon-inclusive diesel parity). If only
# the diesel the plant buys carried the carbon price, the all-hydrogen plant's LCOE would not move and the diesel-backed
# plant's would rise along its own curve (it sells no hydrogen), design held fixed.
_xs = PR["prices"]
_i = lambda x: min(range(len(_xs)), key=lambda j: abs(_xs[j] - x))
_cv = PR["curves"]
if "dsl" in _cv and "cav" in _cv:
    _slope = (_cv["dsl"][_i(1.0)] - _cv["dsl"][_i(0.65)]) / (_xs[_i(1.0)] - _xs[_i(0.65)])
    _xonly = 0.65 + (_cv["cav"][_i(0.65)] - _cv["dsl"][_i(0.65)]) / _slope
    F["x_co2_dieselonly"] = n0((_xonly - 0.65) / 0.00268)
    F["x_diesel_only"] = num(_xonly, 2)      # diesel price for parity with hydrogen still sold at the long-run price
else:
    F["x_co2_dieselonly"] = F["x_diesel_only"] = "n/a"
# the same on the main case, with Benban wind: the all-hydrogen plant against the diesel-backed plant on the same site
if "bbd" in _cv and "bbc" in _cv:
    _slw = (_cv["bbd"][_i(1.0)] - _cv["bbd"][_i(0.65)]) / (_xs[_i(1.0)] - _xs[_i(0.65)])
    _xw = 0.65 + (_cv["bbc"][_i(0.65)] - _cv["bbd"][_i(0.65)]) / _slw
    F["x_diesel_only_bbc"] = num(_xw, 2)
    F["x_co2_dieselonly_bbc"] = n0((_xw - 0.65) / 0.00268)
else:
    F["x_diesel_only_bbc"] = F["x_co2_dieselonly_bbc"] = "n/a"
# PV and wind output left unused by the plants that make their own turbine fuel, on the design table's basis (PV + wind):
# on solar alone, and with wind (co-located, Ras Ghareb and wheeled)
F["own_curtail"] = pct_range([unused_share(P[k]) for k in ("hyb", "cav", "pipe") if k in P])
F["own_curtail_all"] = pct_range([unused_share(P[k]) for k in ("bbhyb", "bbc", "rghyb", "rgs", "sphyb", "spc") if k in P])
# share of the wheeled plants' Ras Ghareb wind left unwheeled (spilled rather than pay the grid charge on it)
F["sp_wind_spill"] = pct_range([P[k].get("wind_curtail_mwh", 0.0) / (P[k].get("wind_used_mwh", 0.0) + P[k].get("wind_curtail_mwh", 0.0))
                                for k in ("spd", "spa20", "sphyb", "spc")
                                if k in P and P[k].get("wind_used_mwh", 0.0) + P[k].get("wind_curtail_mwh", 0.0) > 0.0])
# diesel's share of the phase-2 turbine's fuel
F["ph2_diesel_share"] = pct(1.0 - P[PH2]["h2_fuel_share"]) if P[PH2].get("h2_fuel_share") is not None else "n/a"
# what each litre of diesel avoided costs the hybrid, against the diesel-backed plant on the same site (LCOE)
for _k in ("hyb", "bbhyb"):
    _sk = S.get("site_diesel", {}).get(_k, "dsl")
    _dd = (P[_sk]["diesel_ml"] - P[_k]["diesel_ml"]) if _k in P and _sk in P else 0.0
    F[f"{_k}_usd_l"] = num((P[_k]["lcoe"] - P[_sk]["lcoe"]) * 876000.0 / (_dd * 1e6), 2) if _dd > 1e-6 else "n/a"
# phase 1's LCOE without the hydrogen credit (gross), on solar alone and with Benban wind
F["ph1_gross"] = num(H.get(PH1, {}).get("G"))
F["bba20_gross"] = num(H.get("bba20", {}).get("G"))
_ny = [len(r["sizing_years"] or [1]) for r in P.values() if r.get("tier") == "main"]
F["n_years_max"] = str(max(_ny)) if _ny else "n/a"
F["x_h2_co2"] = num(H2L * cx["resized"] / 0.65, 1) if cx.get("resized") else "n/a"
def _cross(a, b):
    """Diesel price at which plant a's fixed-design LCOE falls to plant b's (first crossing), or None."""
    if a not in _cv or b not in _cv:
        return None
    d = [x - y for x, y in zip(_cv[a], _cv[b])]
    for j in range(len(d) - 1):
        if d[j] > 0 >= d[j + 1]:
            return _xs[j] + (_xs[j + 1] - _xs[j]) * d[j] / (d[j] - d[j + 1])
    return None


_x21 = _cross(PH2, PH1)
F["x_ph2_ph1"] = num(_x21, 2) if _x21 else "above 1.50"
F["x_ph2_ph1_co2"] = n0((_x21 - 0.65) / 0.00268) if _x21 else "n/a"
# the same on the wind path: phase 2 with Benban wind (sized from scratch) against phase 1 with Benban wind
if "bbhyb" in _cv and "bba20" in _cv:
    _x21w = _cross("bbhyb", "bba20")
    F["x_ph2w_ph1w"] = num(_x21w, 2) if _x21w else f"above {num(max(_xs), 2)}"
    F["x_ph2w_ph1w_co2"] = n0((_x21w - 0.65) / 0.00268) if _x21w else "n/a"
else:
    F["x_ph2w_ph1w"] = F["x_ph2w_ph1w_co2"] = "n/a"
SC = S.get("store_cost", {}).get(PH2, {})
F["ph2_pipe_tariff"] = num(SC.get("500")) if SC else "n/a"
F["ph2_pipe_dt"] = signed(SC["500"] - SC["100"]) if SC else "n/a"
hx = PR["cross"].get("hyb", {})
F["x_diesel_hyb"] = num(hx.get("fixed"), 2)
F["x_co2_hyb"] = n0(hx.get("fixed_co2"))
# how the re-sized crossover was found: past the last run, or between the two runs where the gap changes sign
_g = sorted((float(a), b) for a, b in cx.get("resized_gaps", {}).items())
_seg = next(((a0, a1) for (a0, g0), (a1, g1) in zip(_g, _g[1:]) if g0 > 0 >= g1), None)
F["x_extrap"] = ("an extrapolation past the last run" if cx.get("resized_extrapolated") else
                 f"interpolated between the {_seg[0]:.2f} and {_seg[1]:.2f} USD/L runs" if _seg else "interpolated between runs")
# the re-sized gap at late-2026 prices on both bases
if has("cav_d100") and has("dsl_d100"):
    F["x_tgap_spot"] = num(P["cav_d100"]["tariff"] - P["dsl_d100"]["tariff"])
    F["cav_d100_tariff"], F["dsl_d100_tariff"] = num(P["cav_d100"]["tariff"]), num(P["dsl_d100"]["tariff"])
else:
    F["x_tgap_spot"] = F["cav_d100_tariff"] = F["dsl_d100_tariff"] = "n/a"
# marginal cost of extra hydrogen, over the all-hydrogen plants that have a no-sales twin
_pm = [H[k]["p_marginal"] for k in ("cav", "pipe", "bbc", "spc", "rgs") if H.get(k, {}).get("p_marginal") is not None]
F["pm_lo"], F["pm_hi"] = (num(min(_pm), 2), num(max(_pm), 2)) if _pm else ("n/a", "n/a")
if "h400" in PR:
    F["h400_lcoe"] = num(PR["h400"]["lcoe"])
    F["h400_gap"] = signed(PR["h400"]["lcoe"] - dsl["lcoe"])
    F["h400_sold"] = kt(PR["h400"]["sold_t"])
    F["h400_tariff"] = num(PR["h400"].get("tariff"))
    F["h400_tgap"] = signed(PR["h400"]["tariff"] - dsl["tariff"]) if PR["h400"].get("tariff") is not None else "n/a"
else:
    F["h400_lcoe"] = F["h400_gap"] = F["h400_sold"] = F["h400_tariff"] = F["h400_tgap"] = "n/a"

# ---------------------------------------------------------------------------------------------------------------------
# hydrogen sales: the price menu
# ---------------------------------------------------------------------------------------------------------------------
MENU = []
SA_PREFIX = ("asm", "spa", "bba", "rga")      # electrolysers on a diesel-backed plant: stand-alone cost
for k in (PH1, "asm", "asm20", "hyb", "cav", "pipe", "bba20", "bba", "bbhyb", "bbc", "rga20", "rghyb", "rgs", "rgs30", "spa20", "spa",
          "sphyb", "spc", PH2):
    if k not in H or k in [m["key"] for m in MENU]:
        continue
    h, r = H[k], P[k]
    kind = "stand-alone" if k.startswith(SA_PREFIX) else ("marginal" if "p_marginal" in h else "full")
    cost = h.get("p_marginal") if kind == "marginal" else h.get("p_full")
    MENU.append(dict(key=k, kind=kind, cost=cost, full=h.get("p_full"), sold=r["h2_sold_t"], p90=r["h2_sold_p90_t"],
                     mn=r["h2_sold_min_t"], dt=h.get("tariff_vs_diesel"), pt=h.get("p_tariff")))
F["table_menu"] = table(
    ["Where the hydrogen comes from", "Sold, kt/yr<br>mean", "P90 year<br>kt", "Lowest year<br>kt", "Cost per kg sold<br>USD",
     "Measured against", "Fully charged<br>USD/kg", "Price that holds the<br>same-site diesel plant's<br>tariff, USD/kg",
     "Tariff vs same-site<br>diesel plant at 2.17/kg"],
    by_site([m["key"] for m in MENU], lambda k: (lambda m: [
        esc(full_label(m["key"])), kt(m["sold"]), kt(m["p90"]), kt(m["mn"]), num(m["cost"], 2),
        {"stand-alone": "the diesel-backed plant on the same site", "marginal": "the same plant selling none",
         "full": "the diesel-backed plant on the same site, fully charged (overstates: the premium also buys the plant's "
                 "own turbine fuel)"}[m["kind"]], num(m["full"], 2), num(m["pt"], 2), signed(m["dt"])])(
        next(x for x in MENU if x["key"] == k))))
D["menu"] = [dict(label=SHORT.get(m["key"], m["key"]), value=m["cost"], kind=m["kind"], sold=m["sold"] / 1000.0,
                  note=f'{kt(m["sold"])} kt/yr; ' + {"stand-alone": "cost over the diesel-backed plant",
                                                     "marginal": "cost over the same plant with no sales",
                                                     "full": "fully charged over the diesel-backed plant (overstates)"}[m["kind"]])
             for m in MENU if m["cost"] is not None]
D["h2_refs"] = dict(long=H2L, spot=H2S)

# ---------------------------------------------------------------------------------------------------------------------
# hybrid curve
# ---------------------------------------------------------------------------------------------------------------------
HY = S["hybrid"]["rows"]
F["table_hybrid"] = table(
    ["Plant", "Diesel cap<br>t H2-eq/yr", "Diesel burned<br>ML/yr", "Turbine fuel<br>from own H2", "H2 store<br>t (USD/kg)",
     "Diesel tank<br>t H2-eq", "Hydrogen sold<br>kt/yr", "LCOE", "Tariff", "Tariff vs<br>diesel plant", "Cost per litre<br>of diesel avoided"],
    [[esc(full_label(r["key"])), "no cap" if r["cap_t"] is None else n0(r["cap_t"]), num(r["diesel_ml"], 2), pct(r["h2_fuel_share"]),
      f'{n0(r["store_t"])} ({n0(r["store_usd_kg"])})' if r["store_t"] > 1 else "–",
      n0(r["tank_t"]) if r.get("tank_t", 0) > 1 else "–", kt(r["h2_sold_t"]) if r["h2_sold_t"] > 50 else "–",
      num(r["lcoe"]), num(r["tariff"]), signed(r["d_tariff"]), num(r["usd_per_l_avoided"], 2) if r["usd_per_l_avoided"] else "–"]
     for r in HY])
D["hybrid"] = [dict(key=r["key"], label=SHORT.get(r["key"], r["key"]), x=100.0 * r["h2_fuel_share"], y=r["lcoe"],
                    pipe=r["key"] in ("hybp", "pipe")) for r in HY]

# ---------------------------------------------------------------------------------------------------------------------
# waterfall: diesel plant -> hydrogen plants
# ---------------------------------------------------------------------------------------------------------------------
D["waterfall"] = {}
for key, w in S["waterfall"].items():
    acc = w["lcoe_a"]
    rows = []
    # fold a negligible 'Other' step into variable O&M, so that the chart shows no '-0.0' bar
    steps = [dict(s) for s in w["steps"]]
    _oth = next((s for s in steps if s["name"] == "Other"), None)
    _vom = next((s for s in steps if s["name"] == "Variable O&M and wheeling"), None)
    if _oth and _vom and abs(_oth["delta"]) < 0.05:
        _vom["delta"] += _oth["delta"]
        _vom["name"] = "Variable O&M, wheeling and other"
        steps.remove(_oth)
    for stp in steps:
        rows.append(dict(label=stp["name"], low=acc, high=acc + stp["delta"], delta=stp["delta"]))
        acc += stp["delta"]
    D["waterfall"][key] = dict(base=w["lcoe_a"], end=w["lcoe_b"], rows=rows, a=SHORT.get(w["a"]), b=SHORT.get(w["b"]))
_wf = S["waterfall"].get("dsl__cav", {"steps": []})
wf = {x["name"]: x["delta"] for x in _wf["steps"]}
F["wf_store"] = num(wf.get("Hydrogen store", 0.0))
F["wf_ely"] = num(wf.get("Electrolyser and compressors", 0.0))
F["wf_pvb"] = num(wf.get("PV", 0.0) + wf.get("Battery", 0.0))
F["wf_fuel"] = num(-wf.get("Diesel fuel", 0.0))
F["wf_credit"] = num(-wf.get("Hydrogen sales credit", 0.0))
# everything the text does not name (turbine, variable O&M, any 'Other' step), its true value (the items are rounded,
# so they need not add to the printed gap)
_WF_NAMED = ("Hydrogen store", "Electrolyser and compressors", "PV", "Battery", "Diesel fuel", "Hydrogen sales credit")
F["wf_other"] = signed(sum(v for n, v in wf.items() if n not in _WF_NAMED))

# ---------------------------------------------------------------------------------------------------------------------
# diesel-price chart
# ---------------------------------------------------------------------------------------------------------------------
COL = dict(dsl=1, asm20=3, asm=3, hyb=4, cav=2, bbc=6, spc=7, pipe=5, bbd=8, spd=8, hyb130=5, bba20=6, bba=6)
D["dprice"] = dict(prices=PR["prices"], series=[
    dict(key=k, name=SHORT[k] + ", design fixed", color=COL.get(k, 5), points=[dict(x=x, y=y) for x, y in zip(PR["prices"], PR["curves"][k])])
    for k in dict.fromkeys(("dsl", PH1, PH2, "cav")) if k in PR["curves"]], dots=[
    dict(key=k, name=SHORT[k] + ", re-sized at each price", color=COL.get(k, 5), points=[dict(x=m["x"], y=m["y"]) for m in PR["resized"].get(k, [])])
    for k in ("cav", "hyb") if len(PR["resized"].get(k, [])) >= 2])

# ---------------------------------------------------------------------------------------------------------------------
# late-2026 table
# ---------------------------------------------------------------------------------------------------------------------
RS100 = dict(dsl="dsl_d100", cav="cav_d100", asm="asm_d100", hyb="hyb_d100", spc="spc_d100", bbc="bbc_d100")


SD = {k: S.get("site_diesel", {}).get(k, "dsl") for k in P}
for _k in ("dsl", "bbd", "rgd", "spd", "bbd89", "bbd70"):
    SD[_k] = _k                                  # a diesel-backed plant is its own reference


def spot_row(k):
    r = P[k]
    rz = P.get(RS100.get(k, ""))
    return [esc(LABEL[k]), num(r["tariff"]), num(r["spot"]["tariff"]), num(rz["tariff"]) if rz else "–",
            signed(r["spot"]["tariff"] - P[SD[k]]["spot"]["tariff"]) if SD.get(k, "dsl") != k and SD.get(k) in P else "–",
            pct(r["spot"]["irr"]["CCGT on imported LNG"], 0), pct(r["spot"]["irr"]["Thermal fleet at LNG parity"], 0)]


F["table_spot"] = table(["Plant", "Tariff at long-run prices", "Re-priced at late-2026 prices", "Re-sized at late-2026 prices",
                         "Re-priced, vs same-site diesel plant", f"Equity IRR if paid the late-2026 CCGT cost ({n0(CCGT_S)})",
                         f"Equity IRR if paid the late-2026 fleet cost ({n0(FLEET_S)})"],
                        by_site([k for k in DEC_FIRM if k != "pvb"], spot_row))

# ---------------------------------------------------------------------------------------------------------------------
# solar and wind
# ---------------------------------------------------------------------------------------------------------------------
W = S["wind"]
NOWIND = dict(bbd="dsl", bbd70="dsl", bbd89="dsl", spd="dsl", rgd="dsl", bbc="cav", bbc70="cav", bbc89="cav", spc="cav",
              rgs="cav", rgs60="cav", rgs30="cav", spa="asm", bba20="asm20", bba="asm", spa20="asm20", rga20="asm20",
              rga="asm", bbhyb="hyb", rghyb="hyb", sphyb="hyb")


def wind_row(k):
    r = P[k]
    d = r["design"]
    base = NOWIND.get(k)
    return [esc(LABEL.get(k, k)), n0(d.get("pv_mwac", 0)), n0(d.get("wind_mw", 0)), pct(r["wind_share"]),
            f'{n0(d.get("bess_mw", 0))} / {num(d.get("bess_mwh", 0) / 1000, 2)}', n0(d.get("ely_mw", 0)),
            n0(d["h2_store_t"]) if d.get("h2_store_t") else "–", n0(d["fuel_tank_t"]) if d.get("fuel_tank_t") else "–",
            kt(r["h2_sold_t"]) if r["h2_sold_t"] > 50 else "–", num(r["diesel_ml"], 2) if r["diesel_ml"] > 0.005 else "–",
            num(r["lcoe"]), num(r["tariff"]), signed(r["lcoe"] - P[base]["lcoe"]) if base in P and base != k else "–"]


WROWS = []
for grp in W["groups"]:
    if grp["keys"]:
        WROWS.append(dict(group=grp["label"]))
        WROWS += [wind_row(k) for k in grp["keys"]]
F["table_wind"] = table(["Plant", "PV<br>MWac", "Wind<br>MW", "Wind share<br>of energy", "Battery<br>MW / GWh",
                         "Electrolyser<br>MW", "H2 store<br>t", "Diesel tank<br>t H2-eq", "H2 sold<br>kt/yr", "Diesel<br>ML/yr",
                         "LCOE", "Tariff", "LCOE vs Benban plant<br>with no wind, same fuel"], WROWS)
AB = W.get("as_built", {})
ST_LABEL = dict(w078="wind at 0.78", w070="wind at 0.70", era5="ERA5 hourly shape", rg93="wheeled wind 7% slower, 6% line loss",
                rgw93="Ras Ghareb wind 7% slower",
                # at Benban the ERA5 series is held to the Ras Ghareb level, so it changes the level as well as the shape
                era5_bb="ERA5 hourly wind, held to the Ras Ghareb level (above the 0.78 design)")
F["table_asbuilt"] = table(
    ["Design, as built", "Wind it meets", "Years short<br>of 19", "Hours short<br>in 19 years", "Energy short<br>MWh in 19 years",
     "LCOE as designed", "LCOE as met, shortfall<br>bought at the genset cost", "Hydrogen sold<br>kt/yr"],
    [[esc(LABEL.get(v["key"], v["key"])),
      ST_LABEL.get(v["state"] + ("_bb" if v["state"] == "era5" and v["key"].startswith("bb") else ""), v["state"]),
      str(v["years_short"]), n0(v["hours_short"]),
      n0(v["unserved_mwh"]), num(v["base_lcoe"]), num(v["lcoe_pen"]), kt(v["h2_sold_t"]) if v["h2_sold_t"] > 50 else "–"]
     for v in AB.values()]) if AB else '<p class="meta">The as-built re-dispatch had not finished when this page was built.</p>'
lv = W.get("levels", {})
D["wind_levels"] = [dict(name="Diesel-backed plant" if fam == "diesel" else "Hydrogen plant (rock cavern)", color=1 if fam == "diesel" else 2,
                         points=[dict(x=x, y=y) for x, y in zip(v["levels"], v["lcoe"])]) for fam, v in lv.items()]
RES = S["resource"]
bw, rw = RES["benban"]["wind"], RES["ras_ghareb"]["wind"]
dcac = B.get("pv_dc_ac", 1.25)
RGP = RES["ras_ghareb"]
D["profiles"] = dict(series=[
    dict(name="Benban PV, per MWac", color=4, y=list(RES["benban"]["pv_by_hour"])),
    dict(name="Ras Ghareb PV, per MWac", color=5, y=list(RGP["pv_by_hour"])),
    dict(name="Benban wind, central (0.78)", color=2, y=bw["merra2_0.78"]["by_hour"]),
    dict(name="Benban wind, ERA5 shape", color=6, y=bw["era5_1.00"]["by_hour"]),
    dict(name="Ras Ghareb wind", color=1, y=rw["merra2_1.00"]["by_hour"])],
    months=[dict(name="Benban PV, per MWac", color=4, y=list(RES["benban"]["pv_by_month"])),
            dict(name="Ras Ghareb PV, per MWac", color=5, y=list(RGP["pv_by_month"])),
            dict(name="Benban wind, central (0.78)", color=2, y=bw["merra2_0.78"]["by_month"]),
            dict(name="Ras Ghareb wind", color=1, y=rw["merra2_1.00"]["by_month"])])
F["bb_pv_yield"] = f'{RES["benban"]["pv_kwh_per_kwp"]:,.0f}'
F["rg_pv_yield"] = f'{RGP["pv_kwh_per_kwp"]:,.0f}'
_bs = S["wind_xcheck"]["benban_scales"].get("ERA5, ratio to Ras Ghareb", {})
F["era5_level"] = num(_bs.get("speed_scale"), 2)
F["m2_at_era5_cf"] = pct(_bs.get("net_cf"), 1) if _bs else "n/a"
F["bbd_night_mw"] = n0(P["bbd"]["design"].get("wind_mw", 0.0) * bw["merra2_0.78"]["night"]) if has("bbd") else "n/a"
F.update(bb78_cf=pct(bw["merra2_0.78"]["cf"], 1), bb78_night=pct(bw["merra2_0.78"]["night"]), bb70_cf=pct(bw["merra2_0.70"]["cf"], 1),
         bb89_cf=pct(bw["merra2_0.89"]["cf"], 1), era5_cf=pct(bw["era5_1.00"]["cf"], 1), era5_night=pct(bw["era5_1.00"]["night"]),
         rg_cf=pct(rw["merra2_1.00"]["cf"], 1), rg_night=pct(rw["merra2_1.00"]["night"]), rg_winter=pct(rw["merra2_1.00"]["winter"]),
         bb78_winter=pct(bw["merra2_0.78"]["winter"]))
WR = W.get("repriced", {})

# ---------------------------------------------------------------------------------------------------------------------
# grid sales
# ---------------------------------------------------------------------------------------------------------------------
GR = S["grid"]
GROWS = []
for base, rows in GR.items():
    if len(rows) < 2:
        continue
    GROWS.append(dict(group=LABEL[base]))
    for r in rows:
        sch = "No grid sales" if r["scheme"] == "none" else (
            f"Evening peak, up to 50 MW at {n0(r['price'])}" if r["scheme"] == "peak" else f"Any hour, up to 50 MW at {n0(r['price'])}")
        GROWS.append([sch, num(r["export_gwh"], 0) if r["export_gwh"] else "–", num(r["lcoe"]), num(r["tariff"]), num(r["bank_tariff"]),
                      n0(r["ely_mw"]) if r["ely_mw"] > 0.5 else "–", kt(r["h2_sold_t"], 2) if r["h2_sold_t"] > 1 else "–",
                      num(r.get("worth"), 0) if r.get("worth") else "–",
                      " / ".join(num(r.get(f"at_{p}"), 1) for p in (20, 30, 40)) if r.get("at_20") else "–"])
F["table_grid"] = table(["Grid sales", "Sold to grid<br>GWh/yr", "Firm LCOE", "Tariff", "Tariff if lenders<br>count no grid sales",
                         "Electrolyser<br>MW", "H2 sold<br>kt/yr", "Firm cost saved<br>per MWh sold", "LCOE if paid<br>20 / 30 / 40"], GROWS)

# ---------------------------------------------------------------------------------------------------------------------
# every MWh used: no PV or wind curtailed
# ---------------------------------------------------------------------------------------------------------------------
FU = S.get("full_use", [])
FU_KIND = dict(base="As sized: surplus left unused", h2="Every MWh used: bigger storage, hydrogen sold at 2.17/kg",
               grid="Every MWh used: grid at 80 USD/MWh or hydrogen, whichever pays more",
               best="Grid or hydrogen, curtailment allowed (battery free to cycle)")
FU_SHORT = dict(base="as sized", h2="all used, hydrogen only", grid="all used, grid or hydrogen", best="best use")
FUROWS = []
for g_ in FU:
    _gb = g_["base"]
    FUROWS.append(dict(group=esc(full_label(_gb) if _gb in LABEL else _gb) + (
        " (phase 1)" if _gb == PH1 else " (phase 1 if the wind mast confirms)" if _gb == PH1W else "")))
    for r in g_["rows"]:
        FUROWS.append(dict(cls="rec" if r["kind"] == "grid" else "", cells=[
            FU_KIND[r["kind"]], f'{n0(r["unused_gwh"])} ({pct(r["unused_share"])})',
            f'{n0(r["bess_mw"])} / {num(r["bess_mwh"] / 1000.0, 2)}', n0(r["ely_mw"]) if r["ely_mw"] > 0.5 else "–",
            n0(r["grid_mw"]) if r["grid_mw"] > 0.5 else "–", n0(r["export_gwh"]) if r["export_gwh"] > 0.5 else "–",
            kt(r["h2_sold_t"]) if r["h2_sold_t"] > 50 else "–", num(r["lcoe"]),
            signed(r["d_lcoe"]) if "d_lcoe" in r else "–", num(r["tariff"]), num(r["tariff_unpaid"]), num(r["spot_lcoe"]),
            n0(r["worth_per_mwh"]) if r.get("worth_per_mwh") is not None else "–"]))
# unused share of PV + wind across the main plants as sized, and what a MWh of surplus earns as hydrogen
_ush = [(P[k]["pv_curtail_mwh"] + P[k].get("wind_curtail_mwh", 0.0)) / P[k]["gen_avail_mwh"]
        for k in ("dsl", "asm20", "hyb", "cav", "bbd", "bba20", "bbhyb", "bbc", "rgd", "rgs") if k in P and P[k].get("gen_avail_mwh")]
F["unused_lo"], F["unused_hi"] = (pct(min(_ush))[:-1], pct(max(_ush))) if _ush else ("n/a", "n/a")
F["h2_per_mwh"] = n0(H2L * 1000.0 / (B["ely_kwh_per_kg"] + B["h2_comp_kwh_per_kg"]))
F["h2_grid_parity"] = num(80.0 * (B["ely_kwh_per_kg"] + B["h2_comp_kwh_per_kg"]) / 1000.0, 1)   # USD/kg that earns 80/MWh
MU = S.get("monthly_unused", {})
MU_SHOW = (("dsl", "Benban PV only, diesel-backed", 1), ("asm20", "Benban PV only, + 20 MW H2 sales", 3),
           ("hyb", "Benban PV only, hydrogen-first hybrid", 7), ("bba20", "Benban PV + wind, + 20 MW H2 sales", 2))
D["unused_months"] = [dict(name=f"{lab} ({MU[k]['year']})", color=c, y=[(p + w) / 1000.0 for p, w in zip(MU[k]["pv_mwh"], MU[k]["wind_mwh"])])
                      for k, lab, c in MU_SHOW if k in MU]
if "dsl" in MU:
    _u = MU["dsl"]
    _t = [p + w for p, w in zip(_u["pv_mwh"], _u["wind_mwh"])]
    F["mu_dsl_year"] = str(_u["year"])
    F["mu_dsl_total"] = n0(sum(_t) / 1000.0)
    F["mu_dsl_junjul"] = pct((_t[5] + _t[6]) / max(sum(_t), 1.0))
    F["mu_dsl_dec"] = n0(_t[11] / 1000.0)
    F["mu_dsl_peak"] = n0(max(_t) / 1000.0)
F["table_fulluse"] = table(["Variant", "Unused PV + wind<br>GWh/yr (share)", "Battery<br>MW / GWh", "Electrolyser<br>MW",
                            "Grid link<br>MW", "Sold to grid<br>GWh/yr", "H2 sold<br>kt/yr", "LCOE", "LCOE vs<br>as sized",
                            "Tariff", "Tariff if grid<br>sales go unpaid", "LCOE at late-2026<br>prices",
                            "Firm cost saved per<br>MWh sold to the grid<br>(hydrogen only: per MWh recovered)"], FUROWS)
D["fulluse"] = [dict(label=SHORT.get(g_["base"], g_["base"]) + ": " + FU_SHORT[r["kind"]], value=r["lcoe"],
                     kind=r["kind"], note=(f'{n0(r["unused_gwh"])} GWh/yr unused' if r["unused_gwh"] > 0.5 else "nothing unused"))
                for g_ in FU for r in g_["rows"]]
_fu = {r["key"]: r for g_ in FU for r in g_["rows"]}


def fu(k, f, fmt=num):
    return fmt(_fu[k][f]) if k in _fu and _fu[k].get(f) is not None else "n/a"


F.update(
    fu_dsl_unused=fu("dsl", "unused_gwh", n0), fu_dsl_share=fu("dsl", "unused_share", pct),
    fu_dsl_gx_lcoe=fu("u_dsl_gx", "lcoe"), fu_dsl_gx_dl=fu("u_dsl_gx", "d_lcoe", signed), fu_dsl_gx_export=fu("u_dsl_gx", "export_gwh", n0),
    fu_dsl_gx_grid=fu("u_dsl_gx", "grid_mw", n0), fu_dsl_gx_ely=fu("u_dsl_gx", "ely_mw", n0), fu_dsl_gx_bank=fu("u_dsl_gx", "bank_tariff"), fu_dsl_gx_unpaid=fu("u_dsl_gx", "tariff_unpaid"),
    fu_dsl_gx_ely_text=("no electrolyser" if _fu.get("u_dsl_gx", {}).get("ely_mw", 0.0) < 0.5
                        else f'only {n0(_fu["u_dsl_gx"]["ely_mw"])} MW of electrolyser') if "u_dsl_gx" in _fu else "n/a",
    fu_dsl_gx_unpaid_dt=signed(_fu["u_dsl_gx"]["tariff_unpaid"] - dsl["tariff"]) if "u_dsl_gx" in _fu else "n/a",
    fu_dsl_gx_tariff=fu("u_dsl_gx", "tariff"), fu_dsl_gx_spot=fu("u_dsl_gx", "spot_lcoe"), fu_dsl_gx_worth=fu("u_dsl_gx", "worth_per_mwh", n0),
    fu_dsl_h2_lcoe=fu("u_dsl_h2", "lcoe"), fu_dsl_h2_dl=fu("u_dsl_h2", "d_lcoe", signed), fu_dsl_h2_ely=fu("u_dsl_h2", "ely_mw", n0),
    fu_dsl_h2_bess=fu("u_dsl_h2", "bess_mwh", lambda x: num(x / 1000.0, 2)), fu_dsl_h2_sold=fu("u_dsl_h2", "h2_sold_t", kt),
    fu_dsl_best_lcoe=fu("u_dsl_best", "lcoe"), fu_dsl_best_unused=fu("u_dsl_best", "unused_gwh", n0),
    fu_bbd_gx_lcoe=fu("u_bbd_gx", "lcoe"), fu_bbd_gx_dl=fu("u_bbd_gx", "d_lcoe", signed), fu_bbd_h2_lcoe=fu("u_bbd_h2", "lcoe"),
    fu_bbd_h2_dl=fu("u_bbd_h2", "d_lcoe", signed), fu_bbc_gx_lcoe=fu("u_bbc_gx", "lcoe"), fu_bbc_gx_dl=fu("u_bbc_gx", "d_lcoe", signed),
    fu_bbc_h2_lcoe=fu("u_bbc_h2", "lcoe"), fu_bbc_h2_dl=fu("u_bbc_h2", "d_lcoe", signed), fu_hyb_gx_lcoe=fu("u_hyb_gx", "lcoe"),
    fu_hyb_gx_dl=fu("u_hyb_gx", "d_lcoe", signed), fu_hyb_h2_lcoe=fu("u_hyb_h2", "lcoe"), fu_hyb_h2_dl=fu("u_hyb_h2", "d_lcoe", signed),
    fu_rgd_gx_lcoe=fu("u_rgd_gx", "lcoe"), fu_rgd_gx_dl=fu("u_rgd_gx", "d_lcoe", signed),
    fu_dsl_h2_flh=n0(P["u_dsl_h2"]["ely_flh"]) if has("u_dsl_h2") else "n/a",
    fu_hyb_gx_spot=fu("u_hyb_gx", "spot_lcoe"), fu_bbc_gx_spot=fu("u_bbc_gx", "spot_lcoe"),
)
for _k, _t, _b in (("u_ph1_gx", "fu_ph1", PH1), ("u_bba20_gx", "fu_bba20", "bba20")):
    _r = _fu.get(_k)
    F.update({f"{_t}_lcoe": fu(_k, "lcoe"), f"{_t}_dl": fu(_k, "d_lcoe", signed), f"{_t}_export": fu(_k, "export_gwh", n0),
              f"{_t}_grid": fu(_k, "grid_mw", n0), f"{_t}_bank": fu(_k, "bank_tariff"), f"{_t}_tariff": fu(_k, "tariff"),
              f"{_t}_unpaid": fu(_k, "tariff_unpaid"), f"{_t}_sold": fu(_k, "h2_sold_t", kt),
              f"{_t}_unpaid_dt": signed(_r["tariff_unpaid"] - P[_b]["tariff"]) if _r and _b in P else "n/a",
              f"{_t}_bank_dt": signed(_r["bank_tariff"] - P[_b]["tariff"]) if _r and _b in P else "n/a"})


def _fu_d(a, b, f="lcoe"):
    """Full-use row a minus row b on field f, or None."""
    return _fu[a][f] - _fu[b][f] if a in _fu and b in _fu and _fu[a].get(f) is not None and _fu[b].get(f) is not None else None


# phase 1 with the grid outlet against the diesel-backed plant with the same outlet (mostly the idle electrolyser)
F["fu_ph1_vs_dsl"] = signed(_fu_d("u_ph1_gx", "u_dsl_gx"))
# phase 1's full-use design back on selling hydrogen, with grid sales unpaid: its own operation re-priced on that design
_fb = _fu.get("u_ph1_gx", {}).get("tariff_fallback")
F["fu_ph1_fallback_dt"] = signed(_fb - P[PH1]["tariff"]) if _fb is not None else "n/a"
F["fu_ph1_fallback"] = num(_fb) if _fb is not None else "n/a"
# the diesel-backed plant with curtailment allowed against every MWh used: the battery rule, not the last MWh
F["fu_best_gap"] = num(_fu_d("u_dsl_gx", "u_dsl_best"))
_gx = [r["bank_gearing"] for r in P.values() if r.get("export_mwh", 0.0) > 0 and r.get("bank_constrained")]
F["gx_gear_lo"], F["gx_gear_hi"] = (pct(min(_gx))[:-1], pct(max(_gx))) if _gx else ("n/a", "n/a")

# ---------------------------------------------------------------------------------------------------------------------
# the all-hydrogen plant: its battery, and a freight train fed every day
# ---------------------------------------------------------------------------------------------------------------------
TB = S.get("train_battery", {"train": [], "nobess": [], "work_price": 2.85})
TB_ADD = dict(pv_mwac="MWac of PV", wind_mw="MW of wind", ely_mw="MW of electrolyser", h2_store_t="t of hydrogen store")
TB_MIN = dict(pv_mwac=1.0, wind_mw=1.0, bess_mw=1.0, bess_mwh=1.0, ely_mw=0.5, h2_store_t=5.0)


def tb_adds(dd):
    """How the plant is re-sized: every change of at least 1 MW, MWac or MWh (0.5 MW of electrolyser, 5 t of store),
    reductions included."""
    parts = []
    for k in ("pv_mwac", "wind_mw", "bess", "ely_mw", "h2_store_t"):
        if k == "bess":
            mw, mwh = dd.get("bess_mw", 0.0), dd.get("bess_mwh", 0.0)
            if abs(mw) >= TB_MIN["bess_mw"] and abs(mwh) >= TB_MIN["bess_mwh"]:
                parts.append(f"{signed(mw, 0)} MW / {signed(mwh, 0)} MWh of battery")
            elif abs(mwh) >= TB_MIN["bess_mwh"]:
                parts.append(f"{signed(mwh, 0)} MWh of battery")
            elif abs(mw) >= TB_MIN["bess_mw"]:
                parts.append(f"{signed(mw, 0)} MW of battery power")
        elif abs(dd.get(k, 0.0)) >= TB_MIN[k]:
            parts.append(f"{signed(dd[k], 0)} {TB_ADD[k]}")
    return ", ".join(parts) if parts else "almost nothing"


F["table_train"] = table(
    ["Plant, with the train", "Train<br>t/day", "LCOE", "vs no<br>train", "Tariff", "vs no<br>train",
     "Train price that leaves<br>the LCOE unchanged, USD/kg", f"LCOE if the train<br>pays {num(TB['work_price'], 2)}/kg",
     "Other H2 sold, kt/yr<br>(no train)", "How the plant is re-sized for the train"],
    [[esc(LABEL.get(t["base"], t["base"])), num(t["tpd"], 0), num(t["lcoe"]), signed(t["d_lcoe"], 2), num(t["tariff"]),
      signed(t["d_tariff"], 2), num(t["breakeven_lcoe"], 2), num(t["lcoe_work"]),
      f'{kt(t["sold_t"], 2)} ({kt(t["base_sold_t"], 2)})', tb_adds(t["d_design"])] for t in TB["train"]]
) if TB["train"] else '<p class="meta">The train runs had not finished when this page was built.</p>'
F["table_nobess"] = table(
    ["All-hydrogen plant", "Battery<br>MW / GWh", "LM6000<br>units", "PV<br>MWac", "Wind<br>MW", "Electrolyser<br>MW",
     "H2 store<br>t", "H2 burned<br>kt/yr", "Capex<br>USD m", "LCOE", "Tariff"],
    [x for n in TB["nobess"] for x in (
        [esc(LABEL.get(n["base"], n["base"])) + ", as designed",
         f'{n0(n["base_design"].get("bess_mw", 0))} / {num(n["base_design"].get("bess_mwh", 0) / 1000, 2)}',
         n0(n["base_design"].get("gt_mw_iso", 0) / 50.0), n0(n["base_design"].get("pv_mwac", 0)),
         n0(n["base_design"].get("wind_mw", 0)) if n["base_design"].get("wind_mw") else "–", n0(n["base_design"].get("ely_mw", 0)),
         n0(n["base_design"].get("h2_store_t", 0)), kt(n["base_h2_to_gt_t"], 2), n0(n["base_capex_m"]), num(n["base_lcoe"]),
         num(n["base_tariff"])],
        dict(cls="rec", cells=["Same, with no battery", "–", n0(n["design"].get("gt_mw_iso", 0) / 50.0), n0(n["design"].get("pv_mwac", 0)),
         n0(n["design"].get("wind_mw", 0)) if n["design"].get("wind_mw") else "–", n0(n["design"].get("ely_mw", 0)),
         n0(n["design"].get("h2_store_t", 0)), kt(n["h2_to_gt_t"], 1), n0(n["capex_m"]), num(n["lcoe"]), num(n["tariff"])]))]
) if TB["nobess"] else '<p class="meta">The no-battery runs had not finished when this page was built.</p>'
_tr = {t["key"]: t for t in TB["train"]}
_nb = {n["key"]: n for n in TB["nobess"]}


def _tdiff(t, a, b, d=2):
    """signed(t[a] - t[b]) for a train row, 'n/a' if either is missing."""
    return signed(t[a] - t[b], d) if t and t.get(a) is not None and t.get(b) is not None else "n/a"


for k in ("tbc1", "tbc2", "tcav1", "tbh1"):
    t = _tr.get(k)
    # the LCOE break-even split, from the printed (rounded) totals so that the printed parts add up
    _be_r = round(t["breakeven_lcoe"], 2) if t else None
    _lost_r = round((t["base_sold_t"] - t["sold_t"]) * t["h2_price"] / t["train_t"], 2) if t else None
    F.update({f"{k}_dl": signed(t["d_lcoe"], 2) if t else "n/a", f"{k}_dt": signed(t["d_tariff"], 2) if t else "n/a",
              f"{k}_be": num(t["breakeven_lcoe"], 2) if t else "n/a", f"{k}_work": num(t["lcoe_work"]) if t else "n/a",
              f"{k}_work_dl": signed(t["lcoe_work"] - t["base_lcoe"], 2) if t else "n/a",
              f"{k}_adds": tb_adds(t["d_design"]) if t else "n/a", f"{k}_train_kt": kt(t["train_t"], 2) if t else "n/a",
              f"{k}_lcoe": num(t["lcoe"]) if t else "n/a", f"{k}_tariff": num(t["tariff"]) if t else "n/a",
              f"{k}_sold": kt(t["sold_t"], 2) if t else "n/a", f"{k}_base_sold": kt(t["base_sold_t"], 2) if t else "n/a",
              f"{k}_diverted": n0(t["base_sold_t"] - t["sold_t"]) if t else "n/a",
              # the train's tonnes come from three places: sales given up, extra electrolysis, and hydrogen the
              # turbine no longer burns (made = sold + train + burned closes in every plant)
              f"{k}_new_t": n0(t["made_t"] - t["base_made_t"]) if t else "n/a",
              f"{k}_unburned_t": n0(t["base_to_gt_t"] - t["to_gt_t"]) if t else "n/a",
              f"{k}_train_t": n0(t["train_t"]) if t else "n/a",
              # the LCOE break-even split: sales given up (at the sale price) and extra plant and operation
              f"{k}_be_lost": num(_lost_r, 2) if t else "n/a",
              f"{k}_be_cost": num(_be_r - _lost_r, 2) if t else "n/a",
              f"{k}_prem": num(_be_r - round(t["h2_price"], 2), 2) if t else "n/a",
              # a train paying work parity at late-2026 prices, against the same plant with no train at those prices
              f"{k}_spotwork_dl": _tdiff(t, "lcoe_work_spot", "base_spot_lcoe_q"),
              f"{k}_spotwork_dt": _tdiff(t, "tariff_work_spot", "base_spot_tariff"),
              f"{k}_be_spot": num(t.get("breakeven_spot"), 2) if t else "n/a",
              f"{k}_work_dt": signed(t["tariff_work"] - t["base_tariff"], 2) if t else "n/a",
              f"{k}_be_t": num(t["breakeven_tariff"], 2) if t and t.get("breakeven_tariff") is not None else "n/a",
              f"{k}_dcapex": n0(t["capex_m"] - t["base_capex_m"]) if t else "n/a"})
for k in ("nbc", "ncav"):
    n = _nb.get(k)
    F.update({f"{k}_lcoe": num(n["lcoe"]) if n else "n/a", f"{k}_dl": signed(n["lcoe"] - n["base_lcoe"]) if n else "n/a",
              f"{k}_tariff": num(n["tariff"]) if n else "n/a", f"{k}_capex": n0(n["capex_m"]) if n else "n/a",
              f"{k}_dcapex": signed(n["capex_m"] - n["base_capex_m"], 0) if n else "n/a",
              f"{k}_burn": kt(n["h2_to_gt_t"], 1) if n else "n/a", f"{k}_base_burn": kt(n["base_h2_to_gt_t"], 2) if n else "n/a",
              f"{k}_ely": n0(n["design"].get("ely_mw", 0)) if n else "n/a", f"{k}_pv": n0(n["design"].get("pv_mwac", 0)) if n else "n/a",
              f"{k}_wind": n0(n["design"].get("wind_mw", 0)) if n else "n/a",
              f"{k}_base_wind": n0(n["base_design"].get("wind_mw", 0)) if n else "n/a",
              f"{k}_base_pv": n0(n["base_design"].get("pv_mwac", 0)) if n else "n/a",
              f"{k}_store": n0(n["design"].get("h2_store_t", 0)) if n else "n/a",
              f"{k}_sold": kt(n["sold_t"], 1) if n else "n/a", f"{k}_base_sold": kt(n["base_sold_t"], 1) if n else "n/a",
              f"{k}_gt_share": pct(n["gt_mwh"] / 876000.0) if n else "n/a",
              f"{k}_base_capex": n0(n["base_capex_m"]) if n else "n/a"})
for k in ("bbc", "cav"):
    r = P[k]
    F[f"{k}_bess_share"] = pct(r["bess_out_mwh"] / 876000.0)
    F[f"{k}_gt_share"] = pct(r["gt_mwh"] / 876000.0, 1)
    F[f"{k}_burn_t"] = n0(r["h2_to_gt_t"])
    F[f"{k}_bess_mwh"] = num(r["design"].get("bess_mwh", 0) / 1000.0, 2)
    F[f"{k}_bess_mw"] = n0(r["design"].get("bess_mw", 0))
    F[f"{k}_bess_capex"] = n0(r["capex_parts"].get("Battery", 0) / 1e6)
F["h2_round_trip"] = pct(33.33 / (B["ely_kwh_per_kg"] / 0.995 + B["h2_comp_kwh_per_kg"]) * B.get("gt_eff_lhv", 0.375))
F["train_work_price"] = num(TB["work_price"], 2)
F["train_work_price_spot"] = num(TB.get("work_price_spot"), 2)     # work parity at late-2026 diesel prices


# ---------------------------------------------------------------------------------------------------------------------
# financing
# ---------------------------------------------------------------------------------------------------------------------
LD = S["lender"]


def conc_cell(v):
    if "concessional_vs" not in v:
        return "–"
    r = v.get("concessional_rate")
    if v.get("concessional_none_needed"):
        return "none needed"
    return "not reached at 0%" if r is None else pct(r, 1)


F["table_lender"] = table(
    ["Plant", "Tariff", "Debt on power alone, DSCR 1.30:<br>tariff (gearing)", "DSCR 1.40:<br>tariff (gearing)",
     "Min DSCR on power,<br>mean year", "Min DSCR,<br>worst weather year", "Min DSCR,<br>combined downside",
     "Equity IRR,<br>combined downside", "Min DSCR, downside,<br>diesel passed through", "Equity IRR,<br>same",
     "Hydrogen share<br>of revenue", "Debt rate that brings it<br>to the same-site<br>diesel plant's tariff"],
    by_site(LD.keys(), lambda k: [esc(LABEL[k]), num(LD[k]["tariff"]), f'{num(LD[k]["bank_tariff_130"])} ({pct(LD[k]["gearing_130"])})',
      f'{num(LD[k]["bank_tariff_140"])} ({pct(LD[k]["gearing_140"])})', num(LD[k]["min_dscr_power"], 2), num(LD[k]["min_dscr_worst"], 2),
      num(LD[k]["min_dscr_downside"], 2), pct(LD[k]["equity_irr_downside"], 1),
      num(LD[k].get("min_dscr_downside_pt"), 2), pct(LD[k].get("equity_irr_downside_pt"), 1), pct(LD[k]["h2_rev_share"]),
      conc_cell(LD[k])]))
# combined downside with diesel bought at 1.40 USD/L, and with diesel passed through (bought at its base price)
for k, v in LD.items():
    F[f"{k}_dscr_dn"] = num(v.get("min_dscr_downside"), 2)
    F[f"{k}_dscr_dn_pt"] = num(v.get("min_dscr_downside_pt"), 2)
# cover on power alone and the concessional debt rate for the plants with Benban wind
_ldb, _ldh = LD.get("bbc", {}), LD.get("bbhyb", {})
F["bbc_dscr"] = num(_ldb.get("min_dscr_power"), 2)
F["bbc_h2share"] = pct(_ldb.get("h2_rev_share"))
F["rgs_dscr"] = num(LD.get("rgs", {}).get("min_dscr_power"), 2)
F["bbc_conc"] = conc_cell(_ldb) if _ldb else "n/a"
F["bbhyb_conc"] = conc_cell(_ldh) if _ldh else "n/a"
# the finance charts: the phases, on solar alone and with Benban wind, and the all-hydrogen plants
FIN_KEYS = tuple(dict.fromkeys(("dsl", PH1, "bba20", PH2, "bbhyb", "cav", "bbc")))
FIN_COL = dict(COL, bba20=7, bbhyb=8)          # distinct colours for the seven lines
D["dscr"] = [dict(name=SHORT[k], color=FIN_COL.get(k, 5), points=[dict(x=i + 1, y=y) for i, y in enumerate(LD[k]["dscr_profile"])
                                                                   if y is not None])
             for k in FIN_KEYS if k in LD and LD[k].get("dscr_profile")]
D["irr"] = dict(hurdle=100.0 * B["equity_hurdle"], benchmarks=[dict(value=CCGT, short="CCGT " + n0(CCGT)), dict(value=FLEET, short="Fleet " + n0(FLEET))],
                series=[dict(name=SHORT[k], color=FIN_COL.get(k, 5), pts=[dict(x=c["tariff"], y=100.0 * c["equity_irr"])
                                                                          for c in S["irr_curves"][k] if c["equity_irr"] is not None])
                        for k in FIN_KEYS if k in S["irr_curves"]])

# ---------------------------------------------------------------------------------------------------------------------
# sensitivities and regret
# ---------------------------------------------------------------------------------------------------------------------
D["tornado"] = {k: dict(base=v["base"], label=SHORT[k], rows=[dict(label=r["label"], low=r["low"], high=r["high"],
                                                                     lowLabel=r["low_label"], highLabel=r["high_label"]) for r in v["rows"]])
                for k, v in S["tornado"].items()}
D["tornado_order"] = [k for k in ("dsl", PH1, "bba20", PH2, "bbhyb", "cav", "bbc") if k in D["tornado"]]
RG = S["regret"]
_RG_STATES = [s_["key"] for s_ in RG.get("states", [])]
# regret on the tariff (14% equity return), if report_data has built it: the largest per design, and the regret matrix
_MRT, _RGT, _TT = RG.get("max_regret_tariff", {}), RG.get("regret_tariff", {}), RG.get("tariff", {})
if RG.get("complete"):
    st_lab = {s["key"]: s["label"] for s in RG["states"]}
    rows = []
    for k in RG["cands"]:
        rows.append(dict(cls="rec" if k == RG.get("choice") else "", cells=[esc(LABEL[k])] + [
            f'{num(RG["lcoe"][k][s])} <span class="flag">({signed(RG["regret"][k][s])})</span>' for s in RG["complete"]] +
            [num(RG["max_regret"][k]), num(_MRT.get(k))]))
    F["table_regret"] = table(["Design, held fixed"] + [st_lab[s] for s in RG["complete"]] +
                              ["Largest regret", "Largest regret<br>on the tariff"], rows)
    F["regret_choice"] = LABEL.get(RG["choice"], "")
    # the state labels sit mid-sentence here: lower-case their first letter unless they start with an acronym (PV)
    _lc = lambda l: l if l[:2].isupper() else l[:1].lower() + l[1:]
    F["regret_states"] = "; ".join(_lc(st_lab[s_]) for s_ in RG["complete"])
    _pend = [_lc(st_lab[s_["key"]]) for s_ in RG["states"] if s_["key"] not in RG["complete"]]
    F["regret_pending"] = ("still running: " + "; ".join(_pend)) if _pend else "every state has been run"
    F["regret_ph1"] = num(RG["max_regret"].get(PH1))
    F["regret_ph1w"] = num(RG["max_regret"].get(PH1W))
    F["regret_dsl"] = num(RG["max_regret"].get("dsl"))
    F["regret_ph2"] = num(RG["max_regret"].get(PH2))
    F["regret_cav"] = num(RG["max_regret"].get("cav"))
    # every design's largest regret, and its regret in each state (LCOE)
    for k in RG["cands"]:
        F[f"regret_{k}"] = num(RG["max_regret"].get(k))
        for s_ in dict.fromkeys(_RG_STATES + list(RG["complete"])):
            F[f"rgt_{k}_{s_}"] = signed(RG["regret"][k][s_]) if s_ in RG["complete"] and RG["regret"].get(k, {}).get(s_) is not None else "n/a"
else:
    F["table_regret"] = '<p class="meta">The stress re-dispatch behind this table had not finished when this page was built.</p>'
    F["regret_choice"] = F["regret_ph1"] = F["regret_dsl"] = F["regret_ph2"] = F["regret_cav"] = F["regret_states"] = "n/a"
    F["regret_pending"] = F["regret_ph1w"] = "n/a"
    for k in RG.get("cands", []):
        F[f"regret_{k}"] = "n/a"
        for s_ in _RG_STATES:
            F[f"rgt_{k}_{s_}"] = "n/a"
# on the tariff: the all-hydrogen plant with Benban wind at 1.20 USD/L, and the design with the lowest tariff at long-run
# prices (its label)
F["rgt_tariff_bbc_d120"] = signed(_RGT.get("bbc", {}).get("d120"))
_tb = [k for k in _TT if _TT[k].get("base") is not None]
F["rgt_tariff_best_base"] = LABEL.get(min(_tb, key=lambda k: _TT[k]["base"]), "n/a") if _tb else "n/a"
# the wind gate: the Benban wind level at which phase 1 with wind, its 0.78 design held fixed, matches phase 1 on solar
# alone on the LCOE, interpolated between the low-wind (0.70) and central (0.78) runs
_rl = RG.get("lcoe", {})
_a, _b, _s = _rl.get("bba20", {}).get("wlo"), _rl.get("bba20", {}).get("base"), _rl.get(PH1, {}).get("base")
F["wind_gate"] = num(0.70 + 0.08 * (_a - _s) / (_a - _b), 2) if None not in (_a, _b, _s) and _a > _s > _b else "n/a"

# ---------------------------------------------------------------------------------------------------------------------
# value to Egypt
# ---------------------------------------------------------------------------------------------------------------------
IM = S["imports"]
_imk = [k for k in IM if k != "pvb"]
_sl = [IM[k]["saving_long"]["CCGT on imported LNG"] / 1e6 for k in _imk]
_ss = [IM[k]["saving_spot"]["CCGT on imported LNG"] / 1e6 for k in _imk]
F.update(save_long_max=n0(max(_sl)), save_spot_lo=n0(min(_ss)), save_spot_hi=n0(max(_ss)))


def sv(x):
    """A state saving in USD m/yr: whole millions, one decimal below 1 so that a small loss does not print as '-0'."""
    return "0" if abs(x) < 0.05 else num(x, 1) if abs(x) < 1.0 else num(x, 0)


F["table_imports"] = table(
    ["Plant", "Diesel burned<br>ML/yr", "Tanker loads<br>a year", "Diesel replaced by<br>hydrogen sold, ML/yr",
     "Net CO2<br>kt/yr", "Abatement cost vs same-site<br>diesel plant, USD/t, long run", "Same, late-2026<br>prices",
     "State saving vs CCGT,<br>USD m/yr, long run", "Same,<br>late 2026"],
    by_site([k for k in IM if k != "pvb"], lambda k: [
      esc(LABEL[k]), num(IM[k]["diesel_ml"], 2), n0(IM[k]["tankers"]), num(IM[k]["displaced_ml"], 2), num(IM[k]["net_co2_kt"], 1),
      n0(IM[k].get("abatement_long")) if IM[k].get("abatement_long") is not None else "–",
      n0(IM[k].get("abatement_spot")) if IM[k].get("abatement_spot") is not None else "–",
      sv(IM[k]["saving_long"]["CCGT on imported LNG"] / 1e6), sv(IM[k]["saving_spot"]["CCGT on imported LNG"] / 1e6)]))

# ---------------------------------------------------------------------------------------------------------------------
# design and capex
# ---------------------------------------------------------------------------------------------------------------------
def design_row(k):
    r = P[k]
    d = r["design"]
    return [esc(LABEL[k]), n0(d.get("pv_mwac", 0)), n0(d.get("wind_mw", 0)) if d.get("wind_mw") else "–",
            f'{n0(d.get("bess_mw", 0))} / {num(d.get("bess_mwh", 0) / 1000, 2)}', n0(d.get("ely_mw", 0)) if d.get("ely_mw") else "–",
            n0(d.get("h2_store_t", 0)) if d.get("h2_store_t") else "–", n0(d.get("fuel_tank_t", 0)) if d.get("fuel_tank_t") else "–",
            n0(r["gt_hours"]), pct(unused_share(r)), n0(r["bess_cycles"]), kt(r["h2_made_t"]) if r["h2_made_t"] > 50 else "–",
            pct(r["h2_fuel_share"]) if r["h2_fuel_share"] is not None else "–"]


F["table_design"] = table(["Plant", "PV<br>MWac", "Wind<br>MW", "Battery<br>MW / GWh", "Electrolyser<br>MW", "H2 store<br>t",
                           "Diesel tank<br>t H2-eq", "Turbine<br>hours/yr", "PV + wind<br>output unused", "Battery<br>cycles/yr",
                           "H2 made<br>kt/yr", "Turbine fuel<br>from own H2"], by_site(DEC_FIRM, design_row))
CAPC = {"PV": 4, "Wind": 6, "Battery": 2, "Electrolyser + compression": 3, "H2 storage": 7, "Diesel tank": 8, "LM6000 turbines": 5}
D["capex"] = dict(keys=[dict(key=c, name=c, color=v) for c, v in CAPC.items()],
                  rows=[dict(label=SHORT[k], values={c: v / 1e6 for c, v in P[k]["capex_parts"].items()},
                             total=P[k]["capex_m"]) for k in DEC_FIRM])
D["tariffs"] = [dict(label=SHORT[k], value=P[k]["tariff"], color=1 if k in (PH1, PH2) else 2 if P[k]["h2_fuel_share"] else 5,
                     note=LABEL[k]) for k in DEC_FIRM]
D["bm"] = dict(ccgt=CCGT, fleet=FLEET, ccgt_s=CCGT_S, fleet_s=FLEET_S)
D["monthly"] = {k: S["monthly_h2"][k] for k in dict.fromkeys((PH1, "bba20", PH2, "bbhyb", "rgs", "asm", "spc"))
                if k in S["monthly_h2"]}
D["monthly_labels"] = {k: SHORT.get(k, k) for k in D["monthly"]}
# phase 1's hydrogen sales in its last sizing year: December against its best month
_m = S["monthly_h2"].get(PH1)
F["mh_ph1_year"] = str(_m["year"]) if _m else "n/a"
F["mh_ph1_dec"] = n0(_m["sold_t"][11]) if _m else "n/a"
F["mh_ph1_peak"] = n0(max(_m["sold_t"])) if _m else "n/a"

# dispatch weeks
D["dispatch"] = {}
for k, v in S.get("dispatch", {}).items():
    out = {}
    for wk in ("winter", "summer"):
        w = v[wk]
        load, pv, bd, gt, bc, el = w["load"], w["pv"], w["bess_discharge"], w["gt"], w["bess_charge"], w["ely"]
        pv_grid = [max(0.0, min(p, l)) for p, l in zip(pv, load)]
        out[wk] = dict(start_hour=w["start_hour"], n=len(load), pv_grid=pv_grid,
                       bat_grid=[max(0.0, min(b, l - pg)) for b, l, pg in zip(bd, load, pv_grid)], gt=gt,
                       soc=[100.0 * x / max(P[k]["design"].get("bess_mwh", 1.0), 1.0) for x in w["soc"]], ely=el,
                       h2_store=w["h2_store"])
    D["dispatch"][k] = out
D["dispatch_labels"] = {k: SHORT[k] for k in D["dispatch"]}

# life (appendix)
LF = S["life"]["cases"]
KEYOF = {v["case"]: k for k, v in P.items()}
F["table_life"] = table(["Plant", "LCOE over 25 years", "30", "35", "40", "50", "Price years 26-50 must earn<br>(50-year life)"],
                        [[esc(LABEL[KEYOF[n]])] + [num(next((r["lcoe"] for r in v["rows"] if r["life"] == L), None)) for L in (25, 30, 35, 40, 50)]
                         + [num(next((r["ext_price"] for r in v["rows"] if r["life"] == 50), None))] for n, v in LF.items() if n in KEYOF])

# crosswalk and registry
F["table_crosswalk"] = table(["Earlier result", "Earlier value", "Clean basis", "Clean value", "Why it moved"],
                             [[esc(r["old"]), esc(r["old_value"]), esc(r["new"]),
                               # a number, or a string that already names its plants ('73.1 / 76.2')
                               num(r["new_value"]) if isinstance(r.get("new_value"), (int, float)) else
                               (esc(r["new_value"]) if r.get("new_value") else "–"), esc(r["why"])] for r in S["crosswalk"]])
# supporting-tier cases that appear in the decision table (the every-MWh-used plants)
n_dec_sup = sum(1 for k in DEC if REG.get(P[k]["case"], {}).get("tier") == "support")
F["n_dec_sup"] = str(n_dec_sup)
# main-tier plants outside the decision table, named by the kind of variant they are
_KEYOF = {v["case"]: k for k, v in P.items()}
_mv = list(dict.fromkeys(
    "free-size electrolyser" if _KEYOF[n] in ("asm", "bba", "rga", "spa") else
    {"hybp": "pipe-store hybrid", "sphyb": "wheeled hybrid"}.get(_KEYOF[n], SHORT.get(_KEYOF[n], _KEYOF[n]))
    for n in sorted(REG) if REG[n]["tier"] == "main" and n in _KEYOF and _KEYOF[n] not in DEC))
TIER_LAB = dict(main="Main: the firm-power plants of the decision table" + (f" and their variants ({', '.join(_mv)})" if _mv else ""),
                support=f"Supporting: no-sales twins, re-sized, bracket and every-MWh-used cases ({n_dec_sup} of these, "
                        "the every-MWh-used plants, appear in the decision table)",
                appendix="Robust, off the main question", design_year="Sized on 2009 only (appendix)",
                excluded="Excluded: sized robustly but not firm in every year", retired="Retired: proxies or circular pricing",
                subsidised="Subsidised prices (reference only)")
tiers = {}
for n, r in REG.items():
    tiers.setdefault(r["tier"], []).append(n)
F["table_registry"] = table(["Tier", "Cases", "Cases and reasons"],
                            [[TIER_LAB[t], str(len(v)), esc("; ".join((f"{n} ({REG[n]['note']})" if t in ("excluded", "retired") else n)
                                                                      for n in sorted(v)))]
                             for t, v in sorted(tiers.items(), key=lambda x: list(TIER_LAB).index(x[0]))], cls="")
F["n_cb1"] = str(sum(1 for r in REG.values() if r["basis"] == "CB1"))
regr = [r["regress"] for r in REG.values() if r.get("regress")]
F["n_regress"] = str(len(regr))
F["n_regress_ok"] = str(sum(1 for x in regr if x.get("ok")))

# stress results on the finalists
STR = S.get("stress", {})


def stress_cell(k, st):
    v = STR.get(f"{P[k]['case']}__{st}")
    if not v:
        return "–"
    y = v["years_short"]
    return "firm in all 19" if y == 0 else f'{y} {"year" if y == 1 else "years"} short, {n0(v["unserved_mwh"])} MWh in all'


_NA = S.get("nasa", {})


def nasa_cell(k):
    """The NASA POWER weather check (reserve drawn), with its energy short like the other columns."""
    if k not in _NA:
        return "–"
    y = _NA[k]["short"]
    return ("firm in all 19" if y == 0 else
            f'{y} {"year" if y == 1 else "years"} short, {n0(_NA[k].get("unserved"))} MWh in all')


STRESS_KEYS = [k for k in dict.fromkeys(("dsl", PH1, "bbd", "bba20", PH2, "bbhyb", "cav", "bbc")) if k in P]
F["table_stress"] = table(["Plant, design held fixed", "PV yield 5% lower", "Electrolyser at 53.5 kWh/kg", "NASA POWER weather",
                           "Benban wind at 0.70",
                           f"Benban wind, ERA5's hourly series<br>(about {F.get('era5_level', 'n/a')} of MERRA-2, above the 0.78 design)"],
                          [[esc(LABEL[k]), stress_cell(k, "pv95"), stress_cell(k, "e535") if P[k]["design"].get("ely_mw") else "no electrolyser",
                            nasa_cell(k),
                            stress_cell(k, "w070") if P[k]["design"].get("wind_mw") else "no wind",
                            stress_cell(k, "era5") if P[k]["design"].get("wind_mw") else "no wind"]
                           for k in STRESS_KEYS])
# the NASA POWER check: years short of 19, MWh short over the 19 years, and its share of the 19 years' firm energy
for k in ("dsl", "cav"):
    F[f"nasa_{k}_y"] = str(_NA[k]["short"]) if k in _NA else "n/a"
    F[f"nasa_{k}_mwh"] = n0(_NA[k].get("unserved")) if k in _NA else "n/a"
    F[f"nasa_{k}_share"] = (num(100.0 * _NA[k]["unserved"] / (876000.0 * _NA[k].get("n", 19)), 2) + "%"
                            if k in _NA and _NA[k].get("unserved") is not None else "n/a")
# per-plant stress slots: st_{k}_{state}_y (years short), st_{k}_{state}_mwh (MWh short over the 19 years)
for k in STRESS_KEYS:
    for st in ("pv95", "e535", "w070", "era5"):
        v = STR.get(f"{P[k]['case']}__{st}")
        F[f"st_{k}_{st}_y"] = str(v["years_short"]) if v else "n/a"
        F[f"st_{k}_{st}_mwh"] = n0(v["unserved_mwh"]) if v else "n/a"
        F[f"st_{k}_{st}_h"] = n0(v["hours_short"]) if v else "n/a"
# what PV 5% lower costs: the regret table's PV state (design fixed, any energy short bought at the genset cost),
# and the plants re-sized for it
_RG = S.get("regret", {})
for k in STRESS_KEYS:
    lc = _RG.get("lcoe", {}).get(k, {})
    F[f"rg_pv95_{k}"] = num(lc["pv95"] - lc["base"], 2) if lc.get("pv95") is not None and lc.get("base") is not None else "n/a"
for k, kp in (("dsl", "dsl_pv95"), ("cav", "cav_pv95")):
    q = P.get(kp)
    # named pvd_* so the generic per-plant slots (which compare against the diesel plant) do not overwrite them
    F[f"pvd_{k}_lcoe"] = num(q["lcoe"]) if q else "n/a"
    F[f"pvd_{k}_dl"] = signed(q["lcoe"] - P[k]["lcoe"], 2) if q else "n/a"
    F[f"pvd_{k}_pv"] = n0(q["design"].get("pv_mwac", 0.0)) if q else "n/a"
    F[f"pvd_{k}_base_pv"] = n0(P[k]["design"].get("pv_mwac", 0.0))
    F[f"pvd_{k}_bess"] = num(q["design"].get("bess_mwh", 0.0) / 1000.0, 2) if q else "n/a"
F["energy_19y_twh"] = num(876.0 * 19 / 1000.0, 1)


# ---------------------------------------------------------------------------------------------------------------------
# phase facts
# ---------------------------------------------------------------------------------------------------------------------
d1, d2 = p1["design"], p2["design"]
h1 = H.get(PH1, {})
F.update(
    ph1_label=full_label(PH1).replace("PV + battery", "Benban PV + battery", 1), ph2_label=LABEL[PH2], ph1_ely=n0(d1.get("ely_mw", 0.0)), ph1_sold=kt(p1["h2_sold_t"]),
    ph1_ptar=num(h1.get("p_tariff"), 2), ph1_p90=kt(p1["h2_sold_p90_t"]), ph1_min=kt(p1["h2_sold_min_t"]), ph1_cost=num(h1.get("p_full"), 2), ph1_tariff=num(p1["tariff"]),
    ph1_lcoe=num(p1["lcoe"]), ph1_dt=signed(p1["tariff"] - dsl["tariff"]), ph1_dl=signed(p1["lcoe"] - dsl["lcoe"]),
    ph1_capex=n0(p1["capex_m"]), ph1_spot=num(p1["spot"]["tariff"]), ph1_spot_dt=signed(p1["spot"]["tariff"] - dsl["spot"]["tariff"]),
    ph1_flat=num(p1["tariff_flat"]), ph1_dscr=num(p1["min_dscr_power"], 2), ph1_diesel=num(p1["diesel_ml"], 1),
    ph2_tariff=num(p2["tariff"]), ph2_lcoe=num(p2["lcoe"]), ph2_dt=signed(p2["tariff"] - dsl["tariff"]),
    ph2_dl=signed(p2["lcoe"] - dsl["lcoe"]), ph2_share=pct(p2["h2_fuel_share"]), ph2_diesel=num(p2["diesel_ml"], 2),
    ph2_sold=kt(p2["h2_sold_t"]), ph2_store=n0(d2.get("h2_store_t", 0.0)), ph2_ely=n0(d2.get("ely_mw", 0.0)),
    ph2_capex=n0(p2["capex_m"]), ph2_spot=num(p2["spot"]["tariff"]), ph2_spot_dt=signed(p2["spot"]["tariff"] - dsl["spot"]["tariff"]),
    ph2_pfull=num(H.get(PH2, {}).get("p_full"), 2), ph2_dscr=num(p2["min_dscr_power"], 2),
    ph2_vs_cav=signed(p2["tariff"] - cav["tariff"]),
)
sg = S["staging"].get(f"{PH1}__{PH2}", {})
F["stage_capex"] = n0(sg.get("capex_add_m"))
F["stage_new"] = n0(sg.get("new_plant_m"))
F["ph2_store_100"] = n0(P[PH2]["design"].get("h2_store_t", 0.0) * 100.0 * 1000.0 / 1e6)   # t x 100 USD/kg
F["stage_tariff"] = signed(sg.get("tariff_step"))
NAMES = dict(pv_mwac="MWac of PV", bess_mw="MW of battery power", bess_mwh="MWh of battery", ely_mw="MW of electrolyser",
             h2_store_t="t of hydrogen store", fuel_tank_t="t of diesel tank", gt_mw_iso="MW of turbine", wind_mw="MW of wind")
F["stage_adds"] = ", ".join(f"{n0(v)} {NAMES.get(k, k)}" for k, v in sg.get("add", {}).items() if v > 0.5 and k in NAMES) or "nothing"
F["stage_stranded"] = ", ".join(f"{n0(v)} {NAMES.get(k, k)}" for k, v in sg.get("stranded", {}).items() if k in NAMES) or "nothing"
# the wind path: phase 1 with Benban wind to the hybrid with Benban wind (sized from scratch, so a lower bound)
sgw = S["staging"].get("bba20__bbhyb", {})
F["stagew_new"] = n0(sgw.get("new_plant_m"))
F["stagew_tariff"] = (signed(sgw.get("tariff_step")) if sgw.get("tariff_step") is not None else
                      signed(P["bbhyb"]["tariff"] - P["bba20"]["tariff"]) if has("bbhyb", "bba20") else "n/a")
F["stagew_stranded"] = ((", ".join(f"{n0(v)} {NAMES.get(k, k)}" for k, v in sgw.get("stranded", {}).items() if k in NAMES)
                         or "nothing") if sgw else "n/a")
# the Ras Ghareb salt cavern at 30 USD/kg against the one built at 100 USD/kg
if has("rgs30", "rgs"):
    F["rgs30_store"], F["rgs_store"] = n0(store_t("rgs30")), n0(store_t("rgs"))
    F["rgs30_store_x"] = num(store_t("rgs30") / store_t("rgs"), 1) if store_t("rgs") > 0 else "n/a"
else:
    F["rgs30_store"] = F["rgs_store"] = F["rgs30_store_x"] = "n/a"
if has("asm"):
    F.update(asm_ely=num(ely("asm"), 1), asm_sold=kt(P["asm"]["h2_sold_t"], 2), asm_dl=signed(P["asm"]["lcoe"] - dsl["lcoe"], 2))
# per-plant slots for every plant: {k}_lcoe, {k}_tariff, ... ; _dl / _dt against the same plant with no wind (or the
# diesel-backed plant), _sl / _st against the diesel-backed plant on the same site
for k, r in P.items():
    if k in _tr or k in _nb:           # the train and no-battery plants have their own slots, against their base plant
        continue
    d_ = r["design"]
    F[f"{k}_lcoe"] = num(r["lcoe"])
    F[f"{k}_tariff"] = num(r["tariff"])
    F[f"{k}_ely"] = n0(d_.get("ely_mw", 0.0))
    F[f"{k}_wind"] = n0(d_.get("wind_mw", 0.0))
    F[f"{k}_pv"] = n0(d_.get("pv_mwac", 0.0))
    F[f"{k}_bess"] = num(d_.get("bess_mwh", 0.0) / 1000.0, 2)
    F[f"{k}_sold"] = kt(r["h2_sold_t"])
    F[f"{k}_diesel"] = num(r["diesel_ml"], 2)
    F[f"{k}_cost"] = num(H.get(k, {}).get("p_marginal") or H.get(k, {}).get("p_full"), 2)
    F[f"{k}_pfull"] = num(H.get(k, {}).get("p_full"), 2)
    F[f"{k}_ptar"] = num(H.get(k, {}).get("p_tariff"), 2)
    F[f"{k}_curtail"] = pct(r["pv_curtail_share"])
    F[f"{k}_bmw"] = n0(d_.get("bess_mw", 0.0))
    F[f"{k}_bmwh"] = num(d_.get("bess_mwh", 0.0) / 1000.0, 2)
    F[f"{k}_gt_hours"] = n0(r["gt_hours"])
    F[f"{k}_co2"] = num(r["co2_kt"], 1)
    F[f"{k}_flh"] = n0(r.get("ely_flh", 0.0))
    dk = NOWIND.get(k, "dsl")
    F[f"{k}_dl"] = signed(r["lcoe"] - P[dk]["lcoe"]) if dk in P else "n/a"
    F[f"{k}_dt"] = signed(r["tariff"] - P[dk]["tariff"]) if dk in P else "n/a"
    sk = S.get("site_diesel", {}).get(k, "dsl")
    F[f"{k}_sl"] = signed(r["lcoe"] - P[sk]["lcoe"]) if sk in P else "n/a"
    F[f"{k}_st"] = signed(r["tariff"] - P[sk]["tariff"]) if sk in P else "n/a"
    # the same tariff gap re-priced at late-2026 prices, design held fixed
    _sd = SD.get(k, "dsl")
    F[f"{k}_spot_st"] = (signed(r["spot"]["tariff"] - P[_sd]["spot"]["tariff"])
                         if _sd in P and (r.get("spot") or {}).get("tariff") is not None
                         and (P[_sd].get("spot") or {}).get("tariff") is not None else "n/a")
    F[f"{k}_tankers"] = n0(r.get("tankers", 0.0))
    F[f"{k}_displaced"] = num(r.get("diesel_displaced_ml", 0.0), 1)
F["ph1_co2"], F["ph2_co2"] = F.get(f"{PH1}_co2", "n/a"), F.get(f"{PH2}_co2", "n/a")
for k, v in WR.items():
    for kk, x in v.items():
        F[f"wr_{k}_{kk}"] = num(x)
_w10, _w15 = WR.get("spc", {}).get("wheel_10"), WR.get("spc", {}).get("wheel_15")
_b0 = P["spc"]["lcoe"] if has("spc") else None
F["wheel_text"] = ("n/a" if _w10 is None else
                   ("raises the split-site hydrogen plant's LCOE only from " + num(_b0) + " to about " + num(_w15)
                    + ", because it buys only " + n0(P["spc"]["design"].get("wind_mw", 0.0)) + " MW of wind")
                   if num(_w10) == num(_w15) or abs(_w15 - _b0) < 0.5 else
                   "raises the split-site hydrogen plant's LCOE to " + num(_w10) + " and " + num(_w15))

# reliability numbers carried over from the checks on the diesel-backed plant
VO = os.path.join(HERE, "verify", "outage", "outage_summary.json")
if os.path.exists(VO):
    vo = json.load(open(VO))
    t = vo.get("L_diesel_turbine_robust|turbine unavailable", {})
    F["out_turbine_hours"] = n0(t.get("hours_short", 0) / max(t.get("years", 19), 1))
VF = os.path.join(HERE, "verify", "lean_rules", "forecast_L_diesel_turbine_robust_h48_s0.8_m0.15_b300.json")
if os.path.exists(VF):
    vf = json.load(open(VF))
    F["fc_years_short"] = str(vf.get("years_short"))
    F["fc_hours"] = n0(vf.get("total_hours_short"))
FS = [json.load(open(p)) for p in sorted(__import__("glob").glob(os.path.join(
    HERE, "verify", "lean_rules", "forecast_L_diesel_turbine_robust_h48_s0.8_m0.15_b300_f0.02_r24_seed*.json")))]
if FS:
    F["fs_years_short"] = num(sum(x["years_short"] for x in FS) / len(FS), 1)
    F["fs_hours"] = num(sum(x["total_hours_short"] for x in FS) / len(FS) / 19.0, 1)
for _s in ("out_turbine_hours", "fc_years_short", "fc_hours", "fs_years_short", "fs_hours"):
    F.setdefault(_s, "n/a")


def fill(text: str) -> str:
    missing = set()

    def sub(m):
        k = m.group(1)
        if k not in F:
            missing.add(k)
            return "[" + k + "]"
        return str(F[k])
    out = re.sub(r"\{\{([a-zA-Z0-9_]+)\}\}", sub, text)
    if missing:
        print("UNFILLED:", sorted(missing))
    return out


def main():
    body = fill(open(os.path.join(SRC, "body.html")).read())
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
    json.dump(F, open(os.path.join(HERE, "results", "report_facts.json"), "w"), indent=1)
    print("report/index.html", len(doc) // 1024, "kB; data", len(data) // 1024, "kB; slots", len(F))


if __name__ == "__main__":
    main()
