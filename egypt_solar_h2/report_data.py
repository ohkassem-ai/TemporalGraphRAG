"""Post-process the study results into one JSON (results/summary.json) for the report, on the clean basis CB1:
robustly sized plants only (firm in every weather year 2005-2023), costed on 19-year mean operation, long-run
import-parity prices (diesel 0.65 USD/L, hydrogen 2.17 USD/kg) with late-2026 prices (1.00 USD/L, 3.34 USD/kg) beside
them, one LCOE definition (firm 876 GWh a year, by-products credited at fixed prices) and one finance case.

    python report_data.py
"""
from __future__ import annotations

import glob
import json
import os
from dataclasses import replace

import numpy as np

import finance as F
import model as M
import run_study as RS
from optimize import Design
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L

L_PER_KG = H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L   # litres of diesel with the energy of 1 kg of hydrogen

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(HERE, "results", "cases")

def _round(o, nd=6):
    if isinstance(o, dict):
        return {k: _round(v, nd) for k, v in o.items()}
    if isinstance(o, np.ndarray):
        return [_round(v, 2) for v in o.tolist()]
    if isinstance(o, (list, tuple)):
        return [_round(v, nd) for v in o]
    if isinstance(o, (float, np.floating)):
        return None if not np.isfinite(o) else round(float(o), nd)
    if isinstance(o, np.integer):
        return int(o)
    return o


def load_cases() -> dict:
    out, current = {}, RS.cases()
    for f in sorted(glob.glob(os.path.join(CASES, "*.json"))):
        j = json.load(open(f))
        if "design" in j and j["name"] in current:
            out[j["name"]] = j
    return out


def assumptions(name: str):
    return RS.case_assumptions(name)


def fin_summary(A, design: dict, ops: dict) -> dict:
    f = M.financials(A, Design(**design), ops)
    ah = f["at_hurdle"]
    bk = f["bank_case"]
    return dict(
        tariff_flat=f["tariff_flat_for_equity_hurdle"], lcoe_flat=f["lcoe_flat"],
        bank_tariff=bk["tariff"], bank_gearing=bk["gearing"], bank_constrained=bk["constrained"],
        min_dscr_elec_only=ah["min_dscr_elec_only"], avg_dscr_elec_only=ah["avg_dscr_elec_only"],
        h2_share_y1=ah["rev_h2_y1"] / ah["revenue_y1"] if ah["revenue_y1"] else 0.0,
        capex_total=f["capex_total"], capex=f["capex"], fixed_opex_y1=f["fixed_opex_y1"], var_opex_y1=f["var_opex_y1"],
        energy_mwh=f["energy_mwh"], h2_sold_t=f["h2_sold_t"], h2_price_per_kg=f["h2_price_per_kg"],
        h2_revenue_y1=f["h2_revenue_y1"], lcoe=f["lcoe"], lcoe_no_h2=f["lcoe_no_h2_credit"],
        export_mwh=f["export_mwh"], export_revenue_y1=f["export_revenue_y1"], lcoe_all_mwh=f["lcoe_all_mwh"],
        tariff=f["tariff_for_equity_hurdle"], tariff_no_h2=f["tariff_for_equity_hurdle_no_h2"],
        project_irr_at_hurdle=ah["project_irr"], min_dscr=ah["min_dscr"], avg_dscr=ah["avg_dscr"],
        debt=ah["debt"], idc=ah["idc"], equity=ah["equity"], payback=ah["payback_years"],
        wacc=f["wacc"], equity_hurdle=f["equity_hurdle"],
        at_tariff={k: dict(tariff=v["tariff"], equity_irr=v["equity_irr"], project_irr=v["project_irr"],
                           min_dscr=v["min_dscr"]) for k, v in f["at_tariff"].items()},
    )


def irr_curve(A, design: dict, ops: dict, tariffs) -> list:
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, Design(**design), ops)
    out = []
    for p in tariffs:
        e = F.evaluate(s, fin, float(p))
        out.append(dict(tariff=float(p), equity_irr=e["equity_irr"], project_irr=e["project_irr"], min_dscr=e["min_dscr"]))
    return out


def at_diesel(A, price: float):
    """The same plant with hydrogen sold, and any diesel bought, at another diesel import price."""
    return A.with_(diesel_price_per_l=price,
                   gt_fuel_buy_diesel_per_l=None if A.gt_fuel_buy_diesel_per_l is None else price)


def mean_ops(rows: list) -> dict:
    keys = [k for k, v in rows[0].items() if isinstance(v, (int, float)) and k not in ("year",)]
    return {k: float(np.mean([r[k] for r in rows])) for k in keys}


def dispatch_window(h: dict, start: int, hours: int, tech_comp: float) -> dict:
    sl = slice(start, start + hours)
    pv_to_load = np.minimum(h["pv"][sl], h["load"][sl])
    return dict(
        start_hour=int(start),
        pv_avail=h["pv_avail"][sl], pv=h["pv"][sl], bess_charge=h["bc"][sl], bess_discharge=h["bd"][sl],
        soc=h["be"][sl], ely=h["el"][sl] * (1.0 + tech_comp), gt=h["gt"][sl], load=h["load"][sl],
        h2_store=h["hs"][sl], unserved=h["ue"][sl],
    )


MONTH_END = np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]) * 24


LIVES = (25, 30, 35, 40, 45, 50)
# the finalists, re-priced over longer lives (appendix only)
LIFE_CASES = ("L_diesel_turbine_robust", "L_diesel_h2asmade_e20_robust", "L_hybrid_cap320_robust", "L_lean_cavern_robust",
              "W_bb_h2asmade_e20_w078_robust", "W_bb_hybrid_cap320_w078_robust", "W_bb_cavern_w078_robust")
BOP_EVENT = "Common facilities: substation, SCADA, buildings, HV transformer"
PLANT_EVENT = {"bop": BOP_EVENT, "gridcode": "Plant controller upgraded to the grid code then"}


EXT_P = 0.8            # probability that the extension happens (range 0.6-0.95), for the expected LCOE
EARLY_REFI_YEAR = 5    # S4, an upside case: the first loan refinanced at the end of this year


def structures(fin):
    """The financing structures compared. A life past 25 years assumes a second contract signed in fin.ppa2_sign."""
    long_ = fin.life > fin.ppa1_end
    return {"S1": replace(fin, refi_capex_share=0.0),                              # refurbishment paid by equity
            "S2": replace(fin, mra_years=3),                                       # refurbishment loans
            "S3": replace(fin, relever_year=fin.ppa2_sign if long_ else None,      # S2 + re-levered on the new contract
                          mra_years=3),
            "S4": replace(fin, relever_year=fin.ppa2_sign if long_ else None,      # S3 + first loan refinanced in year 5
                          early_refi_year=EARLY_REFI_YEAR, mra_years=3)}


def refurb_schedule(A, design: dict) -> list:
    """Events of a life by year, in year-1 USD: the replacements inside the first 25 years (base=True, as in the
    25-year model), the events after them, and PV module swaps summed by rate band."""
    agg = {}
    # events the 25-year plant has as well
    in_base = {(e["year"], e["event"]) for v in M.component_costs(A.with_(fin_life=A.fin.ppa1_end)).values()
               for e in v["events"]}
    for k, v in M.component_costs(A).items():
        q = design.get(k, 0.0)
        if q <= 0:
            continue
        for e in v["events"]:
            lab = PLANT_EVENT.get(e["event"], e["event"])
            comp = e["event"] if e["event"] in PLANT_EVENT else k
            key = (e["year"], lab)
            r = agg.setdefault(key, dict(component=comp, event=lab, year=e["year"], usd=0.0,
                                         base=(e["year"], e["event"]) in in_base))
            r["usd"] += e["usd"] * q
        bands = sorted(A.pv_swap_rates)
        for i, (y0, rate) in enumerate(bands):
            y1 = (bands[i + 1][0] - 1) if i + 1 < len(bands) else A.fin.life
            tot = sum(v for y, v in v.get("swaps", {}).items() if y0 <= y <= y1) * q
            if tot > 0:
                lab = "PV failed modules swapped, years %d-%d (%.1f %% of DC a year)" % (y0, min(y1, A.fin.life), 100 * rate)
                agg[(y0, lab)] = dict(component=k, event=lab, year=y0, usd=tot, base=False)
    dev = M.ext_dev_years(A)
    for j in range(0, len(dev), 3):
        lab = ("Second" if j == 0 else "Third") + " contract, permits and lenders' due diligence"
        agg[(dev[j], lab)] = dict(component="ext", event=lab, year=dev[j], usd=A.ext_dev_usd, base=False)
    rows = [r for r in agg.values() if r["usd"] > 1.0]
    for r in rows:
        if not r["base"]:
            r.pop("base")
    return sorted(rows, key=lambda r: (r["year"], -r["usd"]))


def life_summary(cases: dict, S: dict) -> dict:
    out = dict(lives=list(LIVES), cases={})
    for name in LIFE_CASES:
        if name not in cases:
            continue
        ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
        A0, d = assumptions(name), Design(**cases[name]["design"])
        fin0 = replace(A0.fin, elec_revenue_levy=A0.land_levy)
        s0 = M.streams(A0, d, ops)
        lc25 = F.lcoe(replace(s0, energy_mwh=s0.energy_mwh + s0.export_mwh, export_mwh=0.0), fin0)
        rows = []
        for life in LIVES:
            A = A0.with_(fin_life=life)
            fin = replace(A.fin, elec_revenue_levy=A.land_levy)
            s = M.streams(A, d, ops)
            s_all = replace(s, energy_mwh=s.energy_mwh + s.export_mwh, export_mwh=0.0)
            s0a = replace(s0, energy_mwh=s0.energy_mwh + s0.export_mwh, export_mwh=0.0)
            r = dict(life=life, lcoe=F.lcoe(s_all, fin), refurb_usd=sum(s.capital.values()),
                     replace_usd=sum(v for y, v in s.sustaining.items()),
                     # every event the 25-year plant does not have, PV module swaps and arranging contracts included
                     ext_usd=sum(e["usd"] for e in refurb_schedule(A, cases[name]["design"]) if not e.get("base")),
                     # the same with one discount rate for the whole life, with a tariff flat in nominal USD, and
                     # weighted by the chance that the extension happens
                     lcoe_one_rate=F.lcoe(s_all, replace(fin, wacc_late=None)),
                     lcoe_flat=F.lcoe(s_all, replace(fin, tariff_escalation=0.0)),
                     lcoe_exp=F.lcoe_expected(s_all, fin, s0a, fin0, EXT_P) if life > fin.ppa1_end else None)
            if life >= 45:      # stress case: the PV modules repowered in year 30
                Ar = A.with_(pv_repower=True)
                sr = M.streams(Ar, d, ops)
                r["lcoe_pv_repower"] = F.lcoe(replace(sr, energy_mwh=sr.energy_mwh + sr.export_mwh, export_mwh=0.0), fin)
            for key, f in structures(fin).items():
                t = F.tariff_for_equity_irr(s, f)
                if f.early_refi_year:
                    # a tariff that counts on the refinancing must still let the first loan be covered until then;
                    # the floor only applies if the early loan is drawn at that tariff
                    t2 = max(t, F.tariff_for_min_dscr(s, f, f.early_refi_dscr, f.early_refi_year))
                    if F.cashflows(s, f, t2)["early_refi"] > 0:
                        t = t2
                e = F.evaluate(s, f, t)
                # loan amounts in year-1 (2026) dollars, like the refurbishment costs
                r[key] = dict(tariff=t, min_dscr=e["min_dscr"], refi_debt=e["refi_debt_real"], relever=e["relever_real"],
                              early=e["early_refi_real"], early_net=e["early_refi_net_real"], equity=e["equity"],
                              ppa2=t * f.ppa2_share if life > f.ppa1_end and f.ppa2_share is not None else None)
            if life > 25:
                # the extension as its own decision: the cash flows it adds to a plant closed at 25
                r["ext_price"] = F.extension_price(s_all, fin, s0a, fin0, lc25)
                r["ext_price_fid"] = F.extension_price(s_all, fin, s0a, fin0, lc25, rate=fin.wacc)
                r["ext_share"] = r["ext_price"] / rows[0]["S2"]["tariff"]      # of the first contract's tariff
            else:
                r["ext_price"] = None
            rows.append(r)
        # the 50-year plant's refurbishment, and its debt through life under each structure
        A50 = A0.with_(fin_life=max(LIVES))
        fin50 = replace(A50.fin, elec_revenue_levy=A50.land_levy)
        s50 = M.streams(A50, d, ops)
        debt = {}
        for key, f in structures(fin50).items():
            cf = F.cashflows(s50, f, rows[-1][key]["tariff"])
            debt[key] = [float(x) for x in cf["debt_balance"]]
            debt[key + "_tranches"] = {k: [max(float(x), 0.0) for x in v] for k, v in cf["tranches"].items()}
        out["cases"][name] = dict(lcoe25=lc25, rows=rows, schedule50=refurb_schedule(A50, cases[name]["design"]),
                                  capex=s0.capex, debt50=debt)
    # re-optimised designs for a long life, where they were run
    out["reopt"] = {}
    for name, j in cases.items():
        if "_life" in name:
            ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or j["ops"]
            A = assumptions(name)
            fin = replace(A.fin, elec_revenue_levy=A.land_levy)
            s = M.streams(A, Design(**j["design"]), ops)
            st = structures(fin)
            out["reopt"][name] = dict(life=A.fin.life, design=j["design"], lcoe=F.lcoe(s, fin),
                                      tariff={k: F.tariff_for_equity_irr(s, f) for k, f in st.items()})
    # one-year sizing for 25, 35 and 50 years (verify/life/reopt_one_year.py)
    p = os.path.join(HERE, "verify", "life", "reopt_one_year.json")
    out["reopt1"] = json.load(open(p)) if os.path.exists(p) else {}
    return out



# ======================================================================================================================
# The clean basis (CB1): one firmness standard, one set of metrics, one price set at a time
# ======================================================================================================================
CO2_KG_PER_L = 2.68                     # kg CO2 per litre of diesel burned
TANKER_M3 = 33.0                        # one road tanker
FLEET_MMBTU_PER_MWH = 8.4               # the thermal fleet's heat rate behind "Thermal fleet at LNG parity"
LONG, SPOT = BASE.diesel_price_per_l, BASE.spot_diesel_per_l       # 0.65 and 1.00 USD/L
GENSET = BASE.benchmark_tariffs["Diesel genset, import-parity diesel"]      # what a shortfall costs to cover, USD/MWh

# grid sales of surplus at the fuel a combined cycle saves: 6.4 MMBtu/MWh at the long-run LNG price of 12.5 USD/MMBtu
CCGT_MMBTU_PER_MWH = 6.4
LNG_EXPORT = CCGT_MMBTU_PER_MWH * 12.5            # 80 USD/MWh

# every plant the report names, by short key
P = dict(
    dsl="L_diesel_turbine_robust", asm="L_diesel_h2asmade_robust", asm20="L_diesel_h2asmade_e20_robust",
    hyb="L_hybrid_cap320_robust", hyb130="L_hybrid_cap130_robust", hybp="L_hybrid_cap320_pipe_robust",
    cav="L_lean_cavern_robust", s300="L_lean_300_robust", pipe="L_lean_500_robust", tube="F_recommended",
    pvb="B_pv_battery", dsl2="L_diesel_two_turbines_robust",
    bbd="W_bb_diesel_w078_robust", bbc="W_bb_cavern_w078_robust", bbd70="W_bb_diesel_w070_robust",
    bbc70="W_bb_cavern_w070_robust", bbd89="W_bb_diesel_robust", bbc89="W_bb_cavern_robust",
    bbc100="W_bb_cavern_w100_robust", bbc_era5="W_bb_cavern_era5_robust",
    bba="W_bb_h2asmade_w078_robust", bba20="W_bb_h2asmade_e20_w078_robust", bbhyb="W_bb_hybrid_cap320_w078_robust",
    rga="W_rg_h2asmade_robust", rga20="W_rg_h2asmade_e20_robust", rghyb="W_rg_hybrid_cap320_robust",
    spa20="W_split_h2asmade_e20_robust", rgs_ns="W_rg_salt_100_no_sales_robust",
    tbc1="T_bb_cavern_train1_robust", tbc2="T_bb_cavern_train2_robust", tcav1="T_cavern_train1_robust",
    tbh1="T_bb_hybrid_train1_robust", nbc="N_bb_cavern_nobess_robust", ncav="N_cavern_nobess_robust",
    spd="W_split_diesel_robust", spc="W_split_cavern_robust", spa="W_split_h2asmade_robust",
    sphyb="W_split_hybrid_cap320_robust",
    rgd="W_rg_diesel_robust", rgs="W_rg_salt_100_robust", rgs60="W_rg_salt_60_robust", rgs30="W_rg_salt_robust",
    rgs115="W_rg_salt_w115_robust", rgs_big="W_rg_salt_big_robust",
    cav_ns="L_lean_cavern_no_sales_robust", pipe_ns="L_lean_500_no_sales_robust", bbc_ns="W_bb_cavern_w078_no_sales_robust",
    bbc89_ns="W_bb_cavern_no_sales_robust", spc_ns="W_split_cavern_no_sales_robust", rgs30_ns="W_rg_salt_no_sales_robust",
    dsl_d100="L_diesel_turbine_d100_robust", cav_d100="L_lean_cavern_d100_robust", asm_d100="L_diesel_h2asmade_d100_robust",
    hyb_d100="L_hybrid_cap320_d100_robust", spc_d100="W_split_cavern_d100_robust", bbc_d100="W_bb_cavern_w078_d100_robust",
    cav_d120="L_lean_cavern_d120_robust", cav_h400="L_lean_cavern_h400_robust",
    cav_e535="L_lean_cavern_e535_robust", asm20_e535="L_diesel_h2asmade_e20_e535_robust",
    dsl_pv95="L_diesel_turbine_pv95_robust", cav_pv95="L_lean_cavern_pv95_robust",
    cav_s200="L_lean_cavern_s200_robust", cav_band5="L_lean_cavern_band5_robust",
    dsl_x25="G_diesel_x25_robust", cav_x25="G_cavern_x25_robust", dsl_x80="G_diesel_x80_robust", cav_x80="G_cavern_x80_robust",
    dsl_p120="P_diesel_p120_robust", cav_p120="P_cavern_p120_robust", spc_p120="P_split_cavern_p120_robust",
    # every MWh used (no curtailment), PV and wind held at the base plant's
    u_dsl_h2="U_diesel_h2_robust", u_dsl_gx="U_diesel_gx_robust", u_dsl_best="U_diesel_best_robust",
    u_hyb_h2="U_hybrid_h2_robust", u_hyb_gx="U_hybrid_gx_robust", u_bbd_h2="U_bb_diesel_h2_robust",
    u_bbd_gx="U_bb_diesel_gx_robust", u_bbc_h2="U_bb_cavern_h2_robust", u_bbc_gx="U_bb_cavern_gx_robust",
    u_rgd_gx="U_rg_diesel_gx_robust", u_ph1_gx="U_ph1_gx_robust", u_bba20_gx="U_bb_ph1_gx_robust",
)
# each base plant and its full-use variants
FULL_USE = (("asm20", ("u_ph1_gx",)), ("bba20", ("u_bba20_gx",)), ("dsl", ("u_dsl_h2", "u_dsl_gx", "u_dsl_best")), ("hyb", ("u_hyb_h2", "u_hyb_gx")),
            ("bbd", ("u_bbd_h2", "u_bbd_gx")), ("bbc", ("u_bbc_h2", "u_bbc_gx")), ("rgd", ("u_rgd_gx",)))
KEY = {v: k for k, v in P.items()}
# the decision table: plants a buyer could sign for (each must be robust); the rest support them
MAIN = ("dsl", "asm", "asm20", "hyb", "hyb130", "hybp", "cav", "pipe",
        "bbd", "bba", "bba20", "bbhyb", "bbc",                 # Benban PV + Benban wind, on one site
        "rgd", "rga", "rga20", "rghyb", "rgs",                 # Ras Ghareb PV + Ras Ghareb wind, on one site
        "spd", "spa", "spa20", "sphyb", "spc",                 # alternative: Benban PV + Ras Ghareb wind wheeled
        "pvb")
# the solar + wind plants by site: co-located first, the wheeled split last
SITES = (("benban_pv", "Benban, PV only", ("dsl", "asm20", "hyb", "cav")),
         ("benban_wind", "Benban PV + Benban wind on the same site (wind 0.78 of MERRA-2, unmeasured)",
          ("bbd", "bba20", "bbhyb", "bbc")),
         ("rg_wind", "Ras Ghareb (Gulf of Suez) PV + wind on the same site, salt cavern", ("rgd", "rga20", "rghyb", "rgs")),
         ("wheeled", "Alternative: Benban PV + Ras Ghareb wind wheeled through the grid", ("spd", "spa20", "sphyb", "spc")))
# a hydrogen plant and its twin with no hydrogen sales (marginal cost of the hydrogen sold)
TWINS = dict(cav="cav_ns", pipe="pipe_ns", bbc="bbc_ns", bbc89="bbc89_ns", spc="spc_ns", rgs30="rgs30_ns", rgs="rgs_ns")
# the diesel-backed plant on the same site and resource, for each plant
SITE_DIESEL = dict(asm="dsl", asm20="dsl", asm20_e535="dsl", hyb="dsl", hyb130="dsl", hybp="dsl", cav="dsl", pipe="dsl",
                   s300="dsl", tube="dsl", cav_e535="dsl", cav_s200="dsl", bbc="bbd", bbc89="bbd89", bbc70="bbd70",
                   spc="spd", spa="spd", sphyb="spd", bba="bbd", bba20="bbd", bbhyb="bbd", rga="rgd", rga20="rgd", rghyb="rgd", spa20="spd", tbc1="bbd", tbc2="bbd", tcav1="dsl", tbh1="bbd",
                   nbc="bbd", ncav="dsl", rgs="rgd", rgs60="rgd", rgs30="rgd", asm_d100="dsl_d100",
                   cav_d100="dsl_d100", hyb_d100="dsl_d100")
# re-sized at the late-2026 diesel price (1.00 USD/L, hydrogen 3.34 USD/kg)
RESIZED_D100 = dict(dsl="dsl_d100", cav="cav_d100", asm="asm_d100", hyb="hyb_d100", spc="spc_d100", bbc="bbc_d100")
RETIRED = {
    "L_diesel_h2_free_robust": "proxy: sold hydrogen held in a 5 USD/kg diesel tank; replaced by the as-made plant",
    "L_diesel_h2_free_d100_robust": "proxy: sold hydrogen held in a 5 USD/kg diesel tank; replaced by the as-made plant",
    "L_dual_fuel_robust": "proxy: the turbine's hydrogen held in a 5 USD/kg diesel tank; kept only as a bound",
    "L_dual_fuel_no_sales_robust": "proxy: the turbine's hydrogen held in a 5 USD/kg diesel tank",
    "L_dual_fuel_d100_robust": "proxy: the turbine's hydrogen held in a 5 USD/kg diesel tank",
    "S_diesel_0.80_cap5kt": "price scenario on the steel-tube plant",
    "X_surplus_export_20": "exports counted in the LCOE denominator",
    "L_diesel_peak_robust": "peak sales paid the plant's own tariff (circular)",
}
SUBSIDISED = ("S_diesel_0.37", "S_diesel_0.37_free", "L_diesel_turbine_pump_robust")


def val_rows(j: dict) -> list:
    return [r for r in (j.get("robust_validation") or []) if "served_frac" in r]


def robust_check(j: dict) -> tuple:
    """The one firmness test for every plant: all 19 years solved, none short by more than 1 MWh or 0.1 t."""
    rv = j.get("robust_validation") or []
    if not j.get("robust_years"):
        return None, "sized on 2009 only"
    solved = [r for r in rv if "served_frac" in r]
    short = [r["year"] for r in solved if r.get("unserved_mwh", 0.0) > 1.0 or r.get("h2_short_t", 0.0) > 0.1]
    if len(solved) < len(RS.YEARS):
        return False, f"{len(RS.YEARS) - len(solved)} of 19 years not solved"
    if short:
        return False, f"short in {len(short)} of 19 years ({', '.join(map(str, short[:4]))}{'...' if len(short) > 4 else ''})"
    return True, "firm in all 19 years"


def registry(cases: dict) -> dict:
    """Every stored case with its tier: main (decision table), support (twins, re-sized and price points), appendix
    (robust but off the main question), design_year, excluded (sized robustly but not firm), retired, subsidised."""
    reg = {}
    regress = {}
    rp = os.path.join(HERE, "verify", "cb1", "regress.json")
    if os.path.exists(rp):
        regress = json.load(open(rp))
    for n, j in sorted(cases.items()):
        ok, why = robust_check(j)
        k = KEY.get(n)
        if n in RETIRED:
            tier, why = "retired", RETIRED[n]
        elif n in SUBSIDISED or n.startswith("S_diesel_0.37"):
            tier, why = "subsidised", "fuel at subsidised prices (reference only)"
        elif ok is None:
            tier = "design_year"
        elif ok is False:
            tier = "excluded"
        elif n.startswith("P_") and n.endswith("_own_robust") or "_own_" in n:
            tier, why = "retired", "peak sales paid the plant's own tariff (circular)"
        elif k in MAIN:
            tier = "main"
        elif k is not None:
            tier = "support"
        else:
            tier = "appendix"
        st = j.get("stamps")
        reg[n] = dict(key=k, tier=tier, robust_ok=ok, note=why, over=j.get("over", {}),
                      basis=(st or {}).get("basis", "pre-CB1"), code_rev=(st or {}).get("code_rev"),
                      assump_sig=(st or {}).get("assump_sig"), lp_sig=(st or {}).get("lp_sig"),
                      sizing_years=j.get("robust_years"), regress=regress.get(n))
    return reg


def quick(A, design: dict, ops: dict) -> dict:
    """LCOE, gross LCOE and tariff of a fixed design and operation (no lender sizing): for re-pricing sweeps."""
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, Design(**design), ops)
    return dict(lcoe=F.lcoe(s, fin), gross=F.lcoe(replace(s, h2_t=0.0), fin), tariff=F.tariff_for_equity_irr(s, fin))


def fuel_split(A, mo: dict) -> dict:
    """Turbine fuel by source, tonnes of hydrogen (diesel as hydrogen-equivalent)."""
    burned = mo.get("h2_to_gt_t", 0.0) + mo.get("diesel_to_gt_t", 0.0)
    if A.fuel_tank_separate:
        diesel = mo.get("diesel_to_gt_t", 0.0)
    else:
        diesel = min(mo.get("fuel_bought_t", 0.0), burned)
    return dict(burned_t=burned, diesel_burned_t=diesel, own_h2_burned_t=max(burned - diesel, 0.0),
                h2_fuel_share=(burned - diesel) / burned if burned > 1e-6 else None)


def plant(cases: dict, name: str, full: bool = True) -> dict:
    """One plant on the clean basis: design, 19-year mean operation, hydrogen volumes, fuel, CO2, costs and returns."""
    j = cases[name]
    A = assumptions(name)
    d = j["design"]
    rows = val_rows(j)
    mo = mean_ops(rows) if rows else j["ops"]
    f = fin_summary(A, d, mo) if full else None
    q = quick(A, d, mo)
    sold = np.array([r["h2_sold_t"] for r in rows]) if rows else np.array([mo["h2_sold_t"]])
    fs = fuel_split(A, mo)
    diesel_l = mo.get("fuel_bought_t", 0.0) * 1000.0 * L_PER_KG
    wu, pu = mo.get("wind_used_mwh", 0.0), mo.get("pv_used_mwh", 0.0)
    r = dict(
        case=name, key=KEY.get(name), over=j.get("over", {}),
        # a store priced as a diesel tank (no separate tank) holds diesel: shown as the diesel tank, not a hydrogen store
        design=tank_as_diesel(dict(case=name, design={k: v for k, v in d.items() if v})), sizing_years=j.get("robust_years"),
        lcoe=q["lcoe"], gross=q["gross"], tariff=q["tariff"],
        h2_made_t=mo.get("h2_prod_t", 0.0), h2_sold_t=float(sold.mean()), h2_sold_p90_t=float(np.percentile(sold, 10)),
        h2_sold_min_t=float(sold.min()), h2_sold_max_t=float(sold.max()), **fs,
        diesel_ml=diesel_l / 1e6, tankers=diesel_l / 1000.0 / TANKER_M3, co2_kt=diesel_l * CO2_KG_PER_L / 1e6,
        diesel_displaced_ml=float(sold.mean()) * 1000.0 * L_PER_KG / 1e6,
        gt_hours=mo.get("gt_hours", 0.0), gt_mwh=mo.get("gt_mwh", 0.0), gt_starts=mo.get("gt_starts", 0.0),
        pv_curtail_share=mo.get("pv_curtailed_mwh", 0.0) / mo["pv_avail_mwh"] if mo.get("pv_avail_mwh") else 0.0,
        pv_curtail_mwh=mo.get("pv_curtailed_mwh", 0.0), wind_curtail_mwh=mo.get("wind_curtailed_mwh", 0.0),
        gen_avail_mwh=mo.get("pv_avail_mwh", 0.0) + mo.get("wind_avail_mwh", 0.0),
        bess_cycles=mo.get("bess_cycles", 0.0), ely_flh=mo.get("ely_hours_fl", 0.0),
        wind_share=wu / (wu + pu) if wu + pu > 0 else 0.0, wind_used_mwh=wu, pv_used_mwh=pu,
        export_mwh=mo.get("export_mwh", 0.0) if d.get("grid_x_mw", 0.0) > 0 else 0.0,
        n_years=len(rows), years_short=sum(1 for x in rows if x["unserved_mwh"] > 1.0),
        # a freight train fed every day (firm), on top of the sales above
        h2_train_t=mo.get("h2_train_t", 0.0), train_tpd=A.h2_train_tpd,
        train_short_years=sum(1 for x in rows if x.get("h2_short_t", 0.0) > 0.1) if A.h2_train_tpd > 0 else 0,
        bess_out_mwh=mo.get("bess_discharge_mwh", 0.0), h2_to_gt_t=mo.get("h2_to_gt_t", 0.0),
    )
    r["diesel_displaced_ml"] += r["h2_train_t"] * 1000.0 * L_PER_KG / 1e6
    if full:
        r.update(capex_m=f["capex_total"] / 1e6, capex_per_kw=f["capex_total"] / 1e5,
                 capex_parts=parts_as_diesel(dict(case=name, capex_parts=f["capex"])),
                 tariff_flat=f["tariff_flat"], bank_tariff=f["bank_tariff"], bank_gearing=f["bank_gearing"],
                 bank_constrained=f["bank_constrained"], min_dscr=f["min_dscr"], min_dscr_power=f["min_dscr_elec_only"],
                 avg_dscr_power=f["avg_dscr_elec_only"], h2_rev_share=f["h2_share_y1"], equity_m=f["equity"] / 1e6,
                 debt_m=f["debt"] / 1e6, project_irr=f["project_irr_at_hurdle"],
                 irr_long={k: v["equity_irr"] for k, v in f["at_tariff"].items()},
                 h2_price=A.h2_price_per_kg)
        # late 2026, column A: the same design and operation re-priced at 1.00 USD/L (hydrogen 3.34 USD/kg)
        As = at_diesel(A, SPOT)
        if A.export_price_per_mwh is not None and abs(A.export_price_per_mwh - LNG_EXPORT) < 1e-6:
            # energy sold to the grid at the fuel a combined cycle saves: re-priced at late-2026 LNG as well
            As = As.with_(export_price_per_mwh=CCGT_MMBTU_PER_MWH * A.spot_lng_per_mmbtu)
        fs_ = M.financials(As, Design(**d), mo, tariffs=BASE.benchmark_tariffs_spot)
        r["spot"] = dict(lcoe=fs_["lcoe"], tariff=fs_["tariff_for_equity_hurdle"],
                         irr={k: v["equity_irr"] for k, v in fs_["at_tariff"].items()})
    return r


def pstar(G: float, N: float, N0: float, price: float):
    """Marginal cost of the hydrogen sold, USD/kg: the cost the sales add over the no-sales twin, per kg sold."""
    return price * (G - N0) / (G - N) if G - N > 0.05 else None


def tariff_breakeven(cases: dict, R: dict, k: str, dk: str) -> float | None:
    """Hydrogen sale price at which plant k needs the same tariff as the diesel-backed plant dk (equity view)."""
    if P[k] not in cases or P[dk] not in cases:
        return None
    A, d, mo = assumptions(P[k]), cases[P[k]]["design"], R[k]["_mo"]
    Ad = assumptions(P[dk])
    target = quick(Ad, cases[P[dk]]["design"], R[dk]["_mo"])["tariff"]
    t = lambda p: quick(A.with_(diesel_price_per_l=p / L_PER_KG), d, mo)["tariff"] - target
    p0, p1 = 2.0, 4.0
    f0, f1 = t(p0), t(p1)
    for _ in range(4):                       # secant; the tariff is close to linear in the hydrogen price
        if abs(f1 - f0) < 1e-9:
            return None
        p0, f0, p1 = p1, f1, p1 - f1 * (p1 - p0) / (f1 - f0)
        f1 = t(p1)
        if abs(f1) < 0.005:
            break
    return p1


def hydrogen_costs(R: dict, cases: dict | None = None) -> dict:
    """p* (marginal, against the no-sales twin), p_sa (stand-alone, against the diesel-backed plant) and the cost of
    hydrogen fully attributed against the diesel plant, for every plant that sells hydrogen."""
    out = {}
    for k, r in R.items():
        if r["h2_sold_t"] < 50.0 or r["gross"] - r["lcoe"] < 0.05:
            continue
        price = r.get("h2_price") or BASE.h2_price_per_kg
        row = dict(sold_t=r["h2_sold_t"], p90_t=r["h2_sold_p90_t"], min_t=r["h2_sold_min_t"], price=price,
                   G=r["gross"], N=r["lcoe"])
        tw = TWINS.get(k)
        if tw and tw in R:
            row["N0"] = R[tw]["lcoe"]
            row["p_marginal"] = pstar(r["gross"], r["lcoe"], R[tw]["lcoe"], price)
        dk = SITE_DIESEL.get(k)
        if dk and dk in R:
            row["N_diesel"] = R[dk]["lcoe"]
            # every USD/MWh the plant costs above the diesel-backed plant, charged to the hydrogen sold
            row["p_full"] = pstar(r["gross"], r["lcoe"], R[dk]["lcoe"], price)
            row["tariff_vs_diesel"] = r["tariff"] - R[dk]["tariff"]
            if cases is not None:
                # the same on the tariff, so the equity investor is no worse off than with the diesel-backed plant
                row["p_tariff"] = tariff_breakeven(cases, R, k, dk)
            row["lcoe_vs_diesel"] = r["lcoe"] - R[dk]["lcoe"]
        out[k] = row
    return out


def crossover(xs, ys) -> float | None:
    """First x where y crosses zero, by linear interpolation (None if it does not)."""
    for i in range(1, len(xs)):
        if ys[i - 1] > 0 >= ys[i] or ys[i - 1] < 0 <= ys[i]:
            return xs[i - 1] + (xs[i] - xs[i - 1]) * ys[i - 1] / (ys[i - 1] - ys[i])
    return None


def price_curves(cases: dict, R: dict) -> dict:
    """LCOE against the diesel import price, designs held fixed (hydrogen sold at diesel parity and diesel bought at
    that price), with re-sized points as markers; and the crossovers on diesel, carbon and hydrogen price."""
    prices = [round(x, 2) for x in np.arange(0.50, 1.501, 0.05)]
    keys = [k for k in ("dsl", "asm20", "asm", "hyb", "hyb130", "cav", "pipe", "bbd", "bba20", "bba", "bbhyb", "bbc", "spd", "spc")
            if k in R]
    curves, tcurves = {}, {}
    for k in keys:
        n = P[k]
        A, d, mo = assumptions(n), cases[n]["design"], R[k]["_mo"]
        qs = [quick(at_diesel(A, p), d, mo) for p in prices]
        curves[k] = [q["lcoe"] for q in qs]
        tcurves[k] = [q["tariff"] for q in qs]          # the same on the tariff (14 % equity return)
    marks, tmarks = {}, {}
    for k, pts in (("dsl", (("dsl", LONG), ("dsl_d100", SPOT))), ("cav", (("cav", LONG), ("cav_d100", SPOT), ("cav_d120", 1.20))),
                   ("asm", (("asm", LONG), ("asm_d100", SPOT))), ("hyb", (("hyb", LONG), ("hyb_d100", SPOT))),
                   ("spc", (("spc", LONG), ("spc_d100", SPOT))), ("bbc", (("bbc", LONG), ("bbc_d100", SPOT)))):
        marks[k] = [dict(x=p, y=R[c]["lcoe"], case=P[c]) for c, p in pts if c in R]
        tmarks[k] = [dict(x=p, y=R[c]["tariff"], case=P[c]) for c, p in pts if c in R]
    out = dict(prices=prices, curves=curves, resized=marks, tariff_curves=tcurves, resized_tariff=tmarks)
    # diesel price at which the hydrogen plant matches the diesel plant, on the LCOE ("fixed", "resized") and on the
    # tariff ("fixed_tariff", "resized_tariff")
    x = {}
    for k in ("cav", "hyb", "bbc", "spc", "asm20", "pipe"):
        dk = SITE_DIESEL.get(k)
        if k in curves and dk in curves:
            x[k] = {}
            for sfx, cv, mk in (("", curves, marks), ("_tariff", tcurves, tmarks)):
                x[k]["fixed" + sfx] = crossover(prices, [a - b for a, b in zip(cv[k], cv[dk])])
                # re-sized hydrogen points against the diesel plant re-sized at the same price where that run exists,
                # else the diesel design re-priced (re-sizing the diesel plant moves its LCOE by under 2 USD/MWh)
                m = mk.get(k, [])
                dm = {round(mm["x"], 4): mm["y"] for mm in mk.get(dk, [])}
                if len(m) >= 2:
                    dd = [mm["y"] - dm.get(round(mm["x"], 4), float(np.interp(mm["x"], prices, cv[dk]))) for mm in m]
                    x[k]["resized" + sfx + "_vs_resized"] = [round(mm["x"], 4) in dm for mm in m]
                    xs = [mm["x"] for mm in m]
                    c = crossover(xs, dd)
                    if c is None and dd[-1] > 0 and len(xs) >= 2 and dd[-1] < dd[-2]:     # extrapolate the last segment
                        c = xs[-1] + (xs[-1] - xs[-2]) * dd[-1] / (dd[-2] - dd[-1])
                        x[k]["resized" + sfx + "_extrapolated"] = True
                    x[k]["resized" + sfx] = c
                    x[k]["resized" + sfx + "_gaps"] = dict(zip([str(v) for v in xs], dd))
            for t in ("fixed", "resized", "fixed_tariff", "resized_tariff"):
                if x[k].get(t):
                    x[k][t + "_co2"] = (x[k][t] - LONG) / (CO2_KG_PER_L / 1000.0)      # USD/t CO2 on diesel at 0.65
    out["cross"] = x
    # hydrogen price alone (diesel bought at 0.65): where the fixed cavern design matches the diesel plant
    hp = {}
    for k in ("cav", "hyb", "bbc", "spc"):
        dk = SITE_DIESEL.get(k)
        if k in R and dk in R:
            r = R[k]
            hp[k] = r["h2_price"] * (r["gross"] - R[dk]["lcoe"]) / (r["gross"] - r["lcoe"]) if r["gross"] - r["lcoe"] > 0.05 else None
    out["h2_price_cross"] = hp
    if "cav_h400" in R:
        out["h400"] = dict(lcoe=R["cav_h400"]["lcoe"], tariff=R["cav_h400"]["tariff"], sold_t=R["cav_h400"]["h2_sold_t"],
                           ely_mw=R["cav_h400"]["design"].get("ely_mw", 0.0), price=4.0)
    return out


def waterfall(cases: dict, R: dict, a: str, b: str) -> dict:
    """What plant b costs over plant a, by component, USD/MWh of firm power. The two cash items are each plant's own:
    the diesel fuel (the LCOE less the LCOE with diesel bought at 0) and the hydrogen credit (gross LCOE less LCOE).
    The rest, each component's annualised capital and fixed cost (the optimiser's own coefficients) and variable
    O&M, are scaled so that each plant's parts add up to its LCOE. Steps under 0.05 are gathered in "Other", so the
    steps add up to the change in LCOE."""
    def parts(k):
        n = P[k]
        A, d, mo = assumptions(n), cases[n]["design"], R[k]["_mo"]
        tech, costs = M.lp_inputs(A)
        cap = costs.cap
        g = lambda *ks: sum(cap.get(x, 0.0) * d.get(x, 0.0) for x in ks) / 876000.0
        out = {"PV": g("pv_mwac"), "Battery": g("bess_mw", "bess_mwh"), "Wind": g("wind_mw"), "Turbine": g("gt_mw_iso"),
               "Electrolyser and compressors": g("ely_mw"), "Hydrogen store": g("h2_store_t"),
               "Diesel tank": g("fuel_tank_t"), "Grid export connection": g("grid_x_mw")}
        out["Variable O&M and wheeling"] = (costs.gt_vom * mo.get("gt_mwh", 0.0) + costs.ely_vom * mo.get("ely_mwh", 0.0)
                                            + costs.wind_vom * mo.get("wind_used_mwh", 0.0)) / 876000.0
        lcoe = R[k]["lcoe"]
        # the cash items as they stand in the plant's LCOE (not scaled): diesel bought, and the hydrogen sold
        fuel = (lcoe - quick(A.with_(gt_fuel_buy_diesel_per_l=0.0), d, mo)["lcoe"]
                if A.gt_fuel_buy_diesel_per_l is not None else 0.0)
        credit = -(R[k]["gross"] - lcoe)
        tot = sum(out.values())
        scale = (lcoe - fuel - credit) / tot if tot else 1.0
        out = {kk: v * scale for kk, v in out.items()}
        vom = out.pop("Variable O&M and wheeling")
        out.update({"Diesel fuel": fuel, "Variable O&M and wheeling": vom, "Hydrogen sales credit": credit})
        return out, scale
    pa, sa = parts(a)
    pb, sb = parts(b)
    steps = [dict(name=kk, delta=pb[kk] - pa[kk]) for kk in pa if abs(pb[kk] - pa[kk]) > 0.05]
    other = (R[b]["lcoe"] - R[a]["lcoe"]) - sum(s["delta"] for s in steps)
    if abs(other) > 1e-6:
        steps.append(dict(name="Other", delta=other))
    return dict(a=a, b=b, lcoe_a=R[a]["lcoe"], lcoe_b=R[b]["lcoe"], steps=steps, scale=dict(a=sa, b=sb))


def stress_load() -> dict:
    out = {}
    for f in glob.glob(os.path.join(HERE, "verify", "cb1", "stress", "*.json")):
        j = json.load(open(f))
        out[f"{j['case']}__{j['state']}"] = j
    return out


def stressed(cases: dict, ST: dict, name: str, state: str, price: float = LONG) -> dict | None:
    """A fixed design in a stress state: its cost on the re-dispatched operation, with any energy short bought at
    the diesel genset benchmark."""
    j = ST.get(f"{name}__{state}")
    if not j or not j.get("n_years"):
        return None
    A = at_diesel(assumptions(name).with_(**j["over"]), price)
    mo = j["mean_ops"]
    q = quick(A, cases[name]["design"], mo)
    pen = mo.get("unserved_mwh", 0.0) * (GENSET if price <= LONG + 1e-9 else BASE.benchmark_tariffs_spot[
        "Diesel genset, import-parity diesel"]) / 876000.0
    return dict(lcoe=q["lcoe"], lcoe_pen=q["lcoe"] + pen, tariff=q["tariff"], tariff_pen=q["tariff"] + pen,
                years_short=j["years_short"],
                hours_short=j["hours_short"], unserved_mwh=j["unserved_mwh"], h2_sold_t=mo.get("h2_sold_t", 0.0),
                fuel_bought_t=mo.get("fuel_bought_t", 0.0), worst_year=j.get("worst_year"))


def regret(cases: dict, R: dict, ST: dict) -> dict:
    """Each candidate design held fixed across states of the world; regret = its cost minus the best candidate's in
    that state. Price states are re-priced on fixed operation; PV-yield and wind states use the stress re-dispatch."""
    cands = [k for k in ("dsl", "asm", "asm20", "hyb", "cav", "bbd", "bba20", "bbhyb", "bbc", "rgd", "rga20", "rghyb", "rgs",
                         "spd", "spc") if k in R]
    # the wind state is each site's own low case: Benban 0.70 of MERRA-2, Ras Ghareb 7 % slower, the wheeled split
    # 7 % slower with a 6 % line loss; PV-only plants are unaffected
    WLO = dict(bb="w070", rg="rgw93", sp="rg93")
    states = [("base", "Long-run prices (diesel 0.65 USD/L, hydrogen sold at 2.17/kg)", LONG, None),
              ("d100", "Late-2026 prices persist (diesel 1.00 USD/L, hydrogen 3.34/kg)", SPOT, None),
              ("d120", "Diesel at 1.20 USD/L, hydrogen sold at 4.01/kg", 1.20, None),
              ("pv95", "PV yield 5% lower, long-run prices", LONG, "pv95"),
              ("pv95_d100", "PV yield 5% lower, late-2026 prices", SPOT, "pv95"),
              ("wlo", "Wind at the low end of each site's range, long-run prices", LONG, "wlo")]
    M_, MT = {}, {}          # LCOE and, in parallel, the tariff (14 % equity return), each with any shortfall penalty
    for k in cands:
        n = P[k]
        row, trow = {}, {}
        for sk, _, price, st in states:
            if st == "wlo":
                st = WLO.get(k[:2])
            if st is None:
                q = quick(at_diesel(assumptions(n), price), cases[n]["design"], R[k]["_mo"])
                row[sk], trow[sk] = q["lcoe"], q["tariff"]
            else:
                s = stressed(cases, ST, n, st, price)
                row[sk], trow[sk] = (s["lcoe_pen"], s["tariff_pen"]) if s else (None, None)
        M_[k], MT[k] = row, trow

    def regrets(mat):
        reg = {k: {} for k in cands}
        for sk, *_ in states:
            vals = [mat[k][sk] for k in cands if mat[k][sk] is not None]
            if len(vals) < len(cands):
                continue
            best = min(vals)
            for k in cands:
                reg[k][sk] = mat[k][sk] - best
        complete = [sk for sk, *_ in states if all(sk in reg[k] for k in cands)]
        maxreg = {k: max(reg[k][s] for s in complete) for k in cands} if complete else {}
        return reg, complete, maxreg
    reg, complete, maxreg = regrets(M_)
    reg_t, _, maxreg_t = regrets(MT)
    return dict(cands=cands, states=[dict(key=s[0], label=s[1]) for s in states], lcoe=M_, regret=reg,
                complete=complete, max_regret=maxreg,
                choice=min(maxreg, key=maxreg.get) if maxreg else None,
                tariff=MT, regret_tariff=reg_t, max_regret_tariff=maxreg_t,
                choice_tariff=min(maxreg_t, key=maxreg_t.get) if maxreg_t else None)


def lender(cases: dict, R: dict, keys) -> dict:
    """Debt on the power contract alone, at DSCR 1.30 and 1.40; the DSCR profile on power revenue at the tariff;
    a combined downside at that tariff; the concessional debt rate that would bring each plant to the diesel
    plant's tariff."""
    out = {}
    for k in keys:
        if k not in R:
            continue
        n = P[k]
        A, d, mo = assumptions(n), Design(**cases[n]["design"]), R[k]["_mo"]
        fin = replace(A.fin, elec_revenue_levy=A.land_levy)
        s = M.streams(A, d, mo)
        t = R[k]["tariff"]
        b14 = F.bank_case(s, fin, 1.40)
        cf = F.cashflows(replace(s, h2_t=0.0, export_mwh=0.0), fin, t)
        n_t = fin.debt_tenor
        dscr = [float(x) if np.isfinite(x) else None for x in cf["dscr"][:n_t]]
        # worst weather year's operation every year
        rows = val_rows(cases[n])
        worst = min(rows, key=lambda r: r.get("pv_avail_mwh", 0.0) + r.get("wind_avail_mwh", 0.0)) if rows else None
        s_w = M.streams(A, d, worst) if worst else s
        lw = F.lender_case(s_w, fin, t)
        # downside: capex +10 %, hydrogen sold at 1.30 USD/kg, diesel bought at 1.40 USD/L, worst-year operation
        Ad = A.with_(diesel_price_per_l=1.30 / L_PER_KG,
                     gt_fuel_buy_diesel_per_l=None if A.gt_fuel_buy_diesel_per_l is None else 1.40)
        s_d = M.streams(Ad, d, worst or mo)
        s_d = replace(s_d, capex=s_d.capex * 1.10)
        ld = F.lender_case(s_d, fin, t)
        e_d = F.evaluate(s_d, fin, t)
        # the same downside with diesel passed through to the buyer: the diesel bought stays at its base price
        Ad_pt = A.with_(diesel_price_per_l=1.30 / L_PER_KG)
        s_pt = M.streams(Ad_pt, d, worst or mo)
        s_pt = replace(s_pt, capex=s_pt.capex * 1.10)
        out[k] = dict(tariff=t, bank_tariff_130=R[k]["bank_tariff"], gearing_130=R[k]["bank_gearing"],
                      bank_tariff_140=b14["tariff"], gearing_140=b14["gearing"], min_dscr_power=R[k]["min_dscr_power"],
                      dscr_profile=dscr, worst_year=worst["year"] if worst else None, min_dscr_worst=lw["min_dscr"],
                      min_dscr_downside=ld["min_dscr"], equity_irr_downside=e_d["equity_irr"],
                      min_dscr_downside_pt=F.lender_case(s_pt, fin, t)["min_dscr"],
                      equity_irr_downside_pt=F.evaluate(s_pt, fin, t)["equity_irr"],
                      h2_rev_share=R[k]["h2_rev_share"])
    # the debt rate at which each hydrogen plant's tariff equals that of the diesel-backed plant on its own site
    for k in keys:
            dk = SITE_DIESEL.get(k)
            if k not in out or not dk or dk not in R:
                continue
            target = R[dk]["tariff"]
            out[k]["concessional_vs"] = dk
            n = P[k]
            A, d, mo = assumptions(n), Design(**cases[n]["design"]), R[k]["_mo"]
            def tar(rate):
                fin = replace(A.fin, elec_revenue_levy=A.land_levy, debt_rate=rate)
                return F.tariff_for_equity_irr(M.streams(A, d, mo), fin)
            lo, hi = 0.0, A.fin.debt_rate
            if tar(hi) <= target:            # already at or below the diesel plant's tariff: no concession needed
                out[k]["concessional_rate"] = hi
                out[k]["concessional_none_needed"] = True
                continue
            if tar(lo) > target:             # not reached even with interest-free debt
                out[k]["concessional_rate"] = None
                continue
            for _ in range(25):              # the tariff rises with the debt rate
                mid = 0.5 * (lo + hi)
                lo, hi = (lo, mid) if tar(mid) > target else (mid, hi)
            out[k]["concessional_rate"] = 0.5 * (lo + hi)
    return out


def tornado(cases: dict, R: dict, ST: dict, k: str) -> dict:
    """Fixed-design re-pricing around one plant: each input moved to its low and high value, tariff in USD/MWh."""
    n = P[k]
    A, d, mo = assumptions(n), cases[n]["design"], R[k]["_mo"]
    base = R[k]["tariff"]
    tests = [
        ("PV capex, USD/kWdc", "380", dict(pv_capex_per_kwdc=380.0), "560", dict(pv_capex_per_kwdc=560.0)),
        ("Battery capex", "85/kWh + 80/kW", dict(bess_energy_per_kwh=85.0, bess_power_per_kw=80.0, bess_owner_adder=0.06),
         "140/kWh + 230/kW", dict(bess_energy_per_kwh=140.0, bess_power_per_kw=230.0, bess_owner_adder=0.15)),
        ("Turbine capex, USD/kW", "1,210", dict(gt_capex_per_kw=A.gt_capex_per_kw * 0.8), "1,820",
         dict(gt_capex_per_kw=A.gt_capex_per_kw * 1.2)),
        ("Equity return required", "11%", dict(fin_target_equity_irr=0.11), "17%", dict(fin_target_equity_irr=0.17)),
        ("Debt interest rate", "6%", dict(fin_debt_rate=0.06), "9%", dict(fin_debt_rate=0.09)),
    ]
    if d.get("ely_mw", 0.0) > 0.5:
        tests.append(("Electrolyser capex, USD/kW", "1,000", dict(ely_capex_per_kw=1000.0, ely_fom_pct=0.03, ely_stack_repl_frac=0.24),
                      "2,000", dict(ely_capex_per_kw=2000.0, ely_fom_pct=0.015, ely_stack_repl_frac=0.12)))
    if R[k]["h2_sold_t"] > 50:
        tests.append(("Hydrogen sale price, USD/kg", "1.30", dict(diesel_price_per_l=1.30 / L_PER_KG), "3.34",
                      dict(diesel_price_per_l=SPOT)))
    if A.gt_fuel_buy_diesel_per_l is not None:
        tests.append(("Diesel bought, USD/L", "0.50", dict(gt_fuel_buy_diesel_per_l=0.50), "1.00",
                      dict(gt_fuel_buy_diesel_per_l=SPOT)))
    if A.h2_store_per_kg >= 50.0 and d.get("h2_store_t", 0.0) > 0:
        tests.append(("Hydrogen store, USD/kg", "70", dict(h2_store_per_kg=70.0), "200", dict(h2_store_per_kg=200.0)))
    if d.get("wind_mw", 0.0) > 0.5:
        tests.append(("Wind capex, USD/kW", "850", dict(wind_capex_per_kw=850.0), "1,300", dict(wind_capex_per_kw=1300.0)))
        if A.wind_site:
            tests.append(("Wheeling charge, USD/MWh", "2", dict(wind_grid_charge_per_mwh=2.0), "15",
                          dict(wind_grid_charge_per_mwh=15.0)))
    rows = []
    for lab, lo_l, lo, hi_l, hi in tests:
        rows.append(dict(label=lab, low_label=lo_l, high_label=hi_l,
                         low=quick(A.with_(**lo), d, mo)["tariff"], high=quick(A.with_(**hi), d, mo)["tariff"]))
    # operating changes, from the stress re-dispatch (design fixed)
    for st, lab, l2 in (("pv95", "PV yield", "95% of modelled"), ("e535", "Electrolyser use, kWh/kg", "53.5")):
        s = stressed(cases, ST, n, st)
        if s:
            rows.append(dict(label=lab, low_label="as modelled", high_label=l2, low=base, high=s["tariff"],
                             short=s["years_short"]))
    # wind at the low end of the site's range (the regret table's state), any energy short bought at the genset price
    if d.get("wind_mw", 0.0) > 0.5:
        st = dict(bb="w070", rg="rgw93", sp="rg93").get(k[:2])
        s = stressed(cases, ST, n, st) if st else None
        if s:
            rows.append(dict(label="Wind resource", low_label="as modelled",
                             high_label=dict(bb="0.70 of MERRA-2", rg="7% slower", sp="7% slower, 6% line loss")[k[:2]],
                             low=base, high=s["tariff_pen"], short=s["years_short"]))
    rows.sort(key=lambda r: -abs(r["high"] - r["low"]))
    return dict(case=n, base=base, rows=rows)


def wind_pairs(cases: dict, R: dict, ST: dict) -> dict:
    """Solar and wind together: pairs of diesel-backed and hydrogen plants by wind resource, the as-built tests and
    the re-priced wheeling and wind-capex cases."""
    groups = [(lab, keys) for _, lab, keys in SITES]
    groups[2:2] = [("Benban wind at the low bracket, 0.70 (co-located)", ("bbd70", "bbc70")),
                   ("Benban wind at the high bracket, 0.89 (co-located)", ("bbd89", "bbc89"))]
    groups += [("Ras Ghareb, salt cavern at 60 USD/kg", ("rgs60",)),
               ("Ras Ghareb, salt cavern at 30 USD/kg (large cavern)", ("rgs30",))]
    out = dict(groups=[])
    for lab, keys in groups:
        out["groups"].append(dict(label=lab, keys=[k for k in keys if k in R]))
    asb = {}
    for n, st in (("W_bb_cavern_robust", "w078"), ("W_bb_diesel_robust", "w078"), ("W_bb_cavern_robust", "w070"),
                  ("W_bb_diesel_robust", "w070"), ("W_bb_cavern_w078_robust", "w070"), ("W_bb_diesel_w078_robust", "w070"),
                  ("W_bb_cavern_w078_robust", "era5"), ("W_bb_diesel_w078_robust", "era5"),
                  ("W_bb_h2asmade_e20_w078_robust", "w070"), ("W_bb_h2asmade_e20_w078_robust", "era5"),
                  ("W_bb_hybrid_cap320_w078_robust", "w070"),
                  ("W_rg_diesel_robust", "rgw93"), ("W_rg_h2asmade_e20_robust", "rgw93"), ("W_rg_salt_100_robust", "rgw93"),
                  ("W_rg_hybrid_cap320_robust", "rgw93"), ("W_rg_diesel_robust", "era5"), ("W_rg_h2asmade_e20_robust", "era5"),
                  ("W_split_cavern_robust", "rg93"), ("W_split_diesel_robust", "rg93")):
        s = stressed(cases, ST, n, st)
        if s and KEY.get(n) in R:
            asb[f"{KEY[n]}__{st}"] = dict(s, base_lcoe=R[KEY[n]]["lcoe"], key=KEY[n], state=st)
    out["as_built"] = asb
    rep = {}
    for k in ("spd", "spc", "bbd", "bbc", "bba20", "rgd", "rgs", "rga20"):
        if k not in R:
            continue
        n = P[k]
        A, d, mo = assumptions(n), cases[n]["design"], R[k]["_mo"]
        rep[k] = dict(wind_850=quick(A.with_(wind_capex_per_kw=850.0), d, mo)["lcoe"],
                      wind_1300=quick(A.with_(wind_capex_per_kw=1300.0), d, mo)["lcoe"])
        if A.wind_site:
            for w in (10.0, 15.0):
                rep[k][f"wheel_{w:.0f}"] = quick(A.with_(wind_grid_charge_per_mwh=w), d, mo)["lcoe"]
    out["repriced"] = rep
    # expected value of measuring Benban wind for a year before choosing (diesel-backed plants, hydrogen plants)
    ev = {}
    for fam, keys in (("diesel", ("bbd70", "bbd", "bbd89")), ("cavern", ("bbc70", "bbc", "bbc89"))):
        if all(k in R for k in keys):
            ev[fam] = dict(levels=[0.70, 0.78, 0.89], weights=[0.3, 0.4, 0.3], lcoe=[R[k]["lcoe"] for k in keys])
    out["levels"] = ev
    return out


def grid_options(cases: dict, R: dict) -> dict:
    """Selling surplus to the grid, offered to the diesel-backed and the cavern plant alike: firm LCOE with the sales
    credited at a fixed price, what each exported MWh is worth to the firm plant, hydrogen crowded out."""
    out = {}
    for base, opts in (("dsl", ("dsl_x25", "dsl_x80", "dsl_p120")), ("cav", ("cav_x25", "cav_x80", "cav_p120")),
                       ("spc", ("spc_p120",))):
        if base not in R:
            continue
        rows = [dict(key=base, scheme="none", price=None, lcoe=R[base]["lcoe"], tariff=R[base]["tariff"],
                     bank_tariff=R[base]["bank_tariff"], export_gwh=0.0, h2_sold_t=R[base]["h2_sold_t"],
                     ely_mw=R[base]["design"].get("ely_mw", 0.0))]
        for k in opts:
            if k not in R:
                continue
            r = R[k]
            A = assumptions(P[k])
            row = dict(key=k, scheme=("peak" if k.endswith("p120") else "any hour"), price=A.export_price_per_mwh,
                       lcoe=r["lcoe"], tariff=r["tariff"], bank_tariff=r["bank_tariff"], export_gwh=r["export_mwh"] / 1000.0,
                       h2_sold_t=r["h2_sold_t"], ely_mw=r["design"].get("ely_mw", 0.0),
                       grid_mw=r["design"].get("grid_x_mw", 0.0),
                       worth=(R[base]["lcoe"] - r["lcoe"]) * 876000.0 / r["export_mwh"] if r["export_mwh"] > 1 else None)
            if k.endswith("x25"):
                for p in (20.0, 30.0, 40.0):
                    row[f"at_{p:.0f}"] = quick(A.with_(export_price_per_mwh=p), cases[P[k]]["design"], r["_mo"])["lcoe"]
            rows.append(row)
        out[base] = rows
    return out


def full_use(cases: dict, R: dict) -> dict:
    """Every MWh used: each base plant against the same PV and wind with no curtailment, the surplus going to a larger
    battery or store, hydrogen sold at diesel parity, or the grid at 80 USD/MWh in any hour; and the same outlets
    with curtailment allowed. LCOE credits hydrogen and grid sales; lenders count neither."""
    out = []
    for base, keys in FULL_USE:
        if base not in R:
            continue
        b = R[base]

        def row(k, r, kind):
            d = r["design"]
            A = assumptions(P[k]) if k != base else None
            unused = r["pv_curtail_mwh"] + r.get("wind_curtail_mwh", 0.0)
            return dict(key=k, kind=kind, lcoe=r["lcoe"], tariff=r["tariff"], bank_tariff=r["bank_tariff"],
                        spot_lcoe=r["spot"]["lcoe"], spot_tariff=r["spot"]["tariff"], capex_m=r["capex_m"],
                        unused_gwh=unused / 1000.0, unused_share=unused / max(r["gen_avail_mwh"], 1.0),
                        export_gwh=r["export_mwh"] / 1000.0, h2_sold_t=r["h2_sold_t"], diesel_ml=r["diesel_ml"],
                        pv_mwac=d.get("pv_mwac", 0.0), wind_mw=d.get("wind_mw", 0.0), bess_mw=d.get("bess_mw", 0.0),
                        bess_mwh=d.get("bess_mwh", 0.0), ely_mw=d.get("ely_mw", 0.0), store_t=d.get("h2_store_t", 0.0),
                        grid_mw=d.get("grid_x_mw", 0.0), export_price=(A.export_price_per_mwh if A else None),
                        min_dscr_power=r["min_dscr_power"], years_short=r["years_short"],
                        # the same design and operation if nobody pays for the energy sent to the grid
                        tariff_unpaid=(quick(A.with_(export_price_per_mwh=0.0), d, r["_mo"])["tariff"]
                                       if A and r["export_mwh"] > 1.0 else r["tariff"]),
                        # if grid sales go unpaid and the plant falls back to the base plant's operation (hydrogen
                        # sold as before) on this design: the cost of the link and the larger battery
                        tariff_fallback=(quick(A.with_(export_price_per_mwh=0.0), d, b["_mo"])["tariff"]
                                         if A and r["export_mwh"] > 1.0 else r["tariff"]))
        rows = [row(base, b, "base")]
        for k in keys:
            if k in R:
                rr = row(k, R[k], "best" if k.endswith("_best") else ("grid" if k.endswith("_gx") else "h2"))
                rec = rows[0]["unused_gwh"] - rr["unused_gwh"]
                rr["recovered_gwh"] = rec
                rr["d_lcoe"] = rr["lcoe"] - rows[0]["lcoe"]
                rr["d_tariff"] = rr["tariff"] - rows[0]["tariff"]
                # what each MWh is worth to the firm plant: the LCOE saving over 876 GWh per MWh sold to the grid (as
                # in the grid section), or, where nothing is sold to the grid, per MWh no longer left unused
                rr["worth_per_mwh"] = (-rr["d_lcoe"] * 876.0 / (rr["export_gwh"] if rr["export_gwh"] > 1.0 else rec)
                                       if rec > 1.0 else None)
                rows.append(rr)
        out.append(dict(base=base, rows=rows))
    return out


def imports_co2(R: dict, keys) -> dict:
    """What each plant means for Egypt's fuel imports and CO2: diesel burned and tanker loads, diesel displaced by
    the hydrogen sold, net CO2, abatement cost against the diesel-backed plant, and the state's saving against
    LNG-fired power at long-run and late-2026 prices."""
    out = {}
    dsl = R.get("dsl")
    for k in keys:
        if k not in R:
            continue
        r = R[k]
        net_l = (r["diesel_ml"] - r["diesel_displaced_ml"]) * 1e6
        row = dict(diesel_ml=r["diesel_ml"], tankers=r["tankers"], displaced_ml=r["diesel_displaced_ml"],
                   net_diesel_ml=net_l / 1e6, co2_kt=r["co2_kt"], net_co2_kt=net_l * CO2_KG_PER_L / 1e6,
                   lng_avoided_mmbtu=876000.0 * FLEET_MMBTU_PER_MWH,
                   saving_long={b: (p - r["tariff"]) * 876000.0 for b, p in BASE.benchmark_tariffs.items()},
                   saving_spot={b: (p - r["spot"]["tariff"]) * 876000.0 for b, p in BASE.benchmark_tariffs_spot.items()})
        # against the diesel-backed plant on the same site, so wind and site effects are not counted as abatement
        ref = R.get(SITE_DIESEL.get(k, "dsl"))
        if ref and ref is not r:
            dco2 = (ref["diesel_ml"] - ref["diesel_displaced_ml"]) * CO2_KG_PER_L * 1e3 - row["net_co2_kt"] * 1e3   # t/yr
            row["abatement_vs"] = SITE_DIESEL.get(k, "dsl")
            if dco2 > 100:
                row["abated_t"] = dco2
                row["abatement_long"] = (r["tariff"] - ref["tariff"]) * 876000.0 / dco2
                row["abatement_spot"] = (r["spot"]["tariff"] - ref["spot"]["tariff"]) * 876000.0 / dco2
        out[k] = row
    return out


def hybrid_curve(R: dict) -> dict:
    """Cost of fuel independence: from the diesel-backed plant (no hydrogen burned) through the hybrids (diesel capped
    a year) to the cavern plant (no diesel)."""
    rows = []
    for k, cap in (("dsl", None), ("asm20", None), ("asm", None), ("hyb", 320.0), ("hyb130", 130.0), ("cav", 0.0),
                   ("hybp", 320.0), ("pipe", 0.0)):
        if k not in R:
            continue
        r = R[k]
        dsl = R.get("dsl")
        avoided = (dsl["diesel_ml"] - r["diesel_ml"]) * 1e6 if dsl else 0.0
        rows.append(dict(key=k, cap_t=cap, diesel_ml=r["diesel_ml"], h2_fuel_share=r["h2_fuel_share"] or 0.0,
                         own_h2_burned_t=r["own_h2_burned_t"], lcoe=r["lcoe"], tariff=r["tariff"],
                         d_tariff=r["tariff"] - dsl["tariff"] if dsl else None, h2_sold_t=r["h2_sold_t"],
                         store_t=r["design"].get("h2_store_t", 0.0), store_usd_kg=assumptions(r["case"]).h2_store_per_kg,
                         tank_t=r["design"].get("fuel_tank_t", 0.0),
                         usd_per_l_avoided=(r["lcoe"] - dsl["lcoe"]) * 876000.0 / avoided if dsl and avoided > 1e5 else None))
    return dict(rows=rows)


def diesel_only_store(r: dict) -> bool:
    """A plant whose one store is priced as a diesel tank (no separate tank, store at <= 10 USD/kg H2-eq) keeps
    diesel in it, not hydrogen: its h2_store_t is a diesel tank in hydrogen-equivalent tonnes."""
    A = assumptions(r["case"])
    return (not A.fuel_tank_separate) and A.h2_store_per_kg <= 10.0


def tank_as_diesel(r: dict) -> dict:
    """The design with a diesel-only store moved from h2_store_t to fuel_tank_t."""
    d = dict(r["design"])
    if diesel_only_store(r) and d.get("h2_store_t"):
        d["fuel_tank_t"] = d.get("fuel_tank_t", 0.0) + d.pop("h2_store_t")
    return d


def parts_as_diesel(r: dict) -> dict:
    """capex_parts with a diesel-only store's 'H2 storage' moved to 'Diesel tank'."""
    c = dict(r.get("capex_parts") or {})
    if diesel_only_store(r) and c.get("H2 storage"):
        c["Diesel tank"] = c.get("Diesel tank", 0.0) + c.pop("H2 storage")
    return c


def staging(R: dict) -> dict:
    """Phase 1 (diesel-backed plant with a sales electrolyser) and phase 2 (the hydrogen-first hybrid): what phase 2
    adds, whether phase 1 is contained in it, and the tariff step."""
    out = {}
    for p1, p2 in (("asm20", "hyb"), ("dsl", "hyb"), ("dsl", "cav"), ("asm20", "cav"), ("bba20", "bbhyb")):
        if p1 not in R or p2 not in R:
            continue
        d1, d2 = tank_as_diesel(R[p1]), tank_as_diesel(R[p2])
        keys = sorted(set(d1) | set(d2))
        add = {k: d2.get(k, 0.0) - d1.get(k, 0.0) for k in keys}
        stranded = {k: -v for k, v in add.items() if v < -0.5}
        c1, c2 = parts_as_diesel(R[p1]), parts_as_diesel(R[p2])
        new_m = sum(max(0.0, c2.get(k, 0.0) - c1.get(k, 0.0)) for k in set(c1) | set(c2)) / 1e6
        out[f"{p1}__{p2}"] = dict(add=add, stranded=stranded, capex_add_m=R[p2]["capex_m"] - R[p1]["capex_m"],
                                  new_plant_m=new_m,
                                  tariff_step=R[p2]["tariff"] - R[p1]["tariff"], lcoe_step=R[p2]["lcoe"] - R[p1]["lcoe"])
    return out


def monthly_h2(cases: dict, keys) -> dict:
    """Hydrogen made, burned and sold month by month in the plant's last sizing year (its hourly file)."""
    out = {}
    for k in keys:
        n = P.get(k)
        hp = os.path.join(CASES, f"{n}_hourly.npz")
        if not n or n not in cases or not os.path.exists(hp):
            continue
        h = {kk: v.astype(float) for kk, v in np.load(hp).items()}
        A = assumptions(n)
        k_h2 = 1.0 / (A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac))
        m = lambda a: [float(a[MONTH_END[i]:MONTH_END[i + 1]].sum()) for i in range(12)]
        gd = h.get("gd", np.zeros_like(h["gt"]))
        burned = [x * A.gt_kg_h2_per_mwh / 1000.0 for x in m(h["gt"] - gd)]
        out[k] = dict(year=(cases[n].get("robust_years") or [RS.DESIGN_YEAR])[-1], made_t=[x * k_h2 for x in m(h["el"])],
                      sold_t=m(h["hx"]), turbine_h2_t=burned if A.fuel_tank_separate or A.h2_store_per_kg > 10 else [0.0] * 12,
                      turbine_mwh=m(h["gt"]), store_end_t=[float(h["hs"][MONTH_END[i + 1] - 1]) for i in range(12)],
                      wind_mwh=m(h["wind"]) if "wind" in h else None, pv_mwh=m(h["pv"]))
    return out


TRAIN_BASE = dict(tbc1="bbc", tbc2="bbc", tcav1="cav", tbh1="bbhyb")      # the same plant with no train
NOBESS_BASE = dict(nbc="bbc", ncav="cav")                                   # the same plant with its battery
TRAIN_WORK_PRICE = 2.85      # USD/kg: diesel parity on work done (a fuel-cell locomotive ~1.3x as efficient as diesel)


def train_and_battery(cases: dict, R: dict) -> dict:
    """The freight train fed every day, against the same plant with no train: LCOE, tariff, what changes in the plant,
    the train price at which the LCOE is unchanged (the marginal cost of firm train hydrogen), and the LCOE if the train
    pays diesel parity on work done. The all-hydrogen plants with no battery, against the same plants with one."""
    # work parity scales with the diesel price: at late-2026 prices (1.00 USD/L) it is 2.85 x 1.00/0.65
    out = dict(train=[], nobess=[], work_price=TRAIN_WORK_PRICE, work_price_spot=TRAIN_WORK_PRICE * SPOT / LONG)
    for k, b in TRAIN_BASE.items():
        if k not in R or b not in R:
            continue
        r, rb = R[k], R[b]
        A, d, mo = assumptions(P[k]), cases[P[k]]["design"], r["_mo"]
        lc = lambda p: quick(A.with_(h2_train_price_per_kg=p), d, mo)
        q0, q1, qw = lc(0.0), lc(A.h2_price_per_kg), lc(TRAIN_WORK_PRICE)
        slope = (q1["lcoe"] - q0["lcoe"]) / A.h2_price_per_kg            # LCOE per USD/kg the train pays (negative)
        tslope = (q1["tariff"] - q0["tariff"]) / A.h2_price_per_kg
        be = (rb["lcoe"] - q0["lcoe"]) / slope if abs(slope) > 1e-9 else None
        be_t = (rb["tariff"] - q0["tariff"]) / tslope if abs(tslope) > 1e-9 else None
        # the same at late-2026 prices (design and operation fixed): the train at work parity there, the plant with
        # no train re-priced, and the train price at which the LCOE is unchanged
        As = at_diesel(A, SPOT)
        qs0 = quick(As.with_(h2_train_price_per_kg=0.0), d, mo)
        qs1 = quick(As.with_(h2_train_price_per_kg=As.h2_price_per_kg), d, mo)
        qsw = quick(As.with_(h2_train_price_per_kg=out["work_price_spot"]), d, mo)
        qbs = quick(at_diesel(assumptions(P[b]), SPOT), cases[P[b]]["design"], rb["_mo"])
        sslope = (qs1["lcoe"] - qs0["lcoe"]) / As.h2_price_per_kg
        be_s = (qbs["lcoe"] - qs0["lcoe"]) / sslope if abs(sslope) > 1e-9 else None
        dd = {kk: d.get(kk, 0.0) - cases[P[b]]["design"].get(kk, 0.0) for kk in
              ("pv_mwac", "wind_mw", "bess_mw", "bess_mwh", "ely_mw", "h2_store_t", "fuel_tank_t")}
        out["train"].append(dict(key=k, base=b, tpd=r["train_tpd"], train_t=r["h2_train_t"], lcoe=r["lcoe"], tariff=r["tariff"],
                                 base_lcoe=rb["lcoe"], base_tariff=rb["tariff"], d_lcoe=r["lcoe"] - rb["lcoe"],
                                 d_tariff=r["tariff"] - rb["tariff"], lcoe_work=qw["lcoe"], tariff_work=qw["tariff"],
                                 breakeven_lcoe=be, breakeven_tariff=be_t, spot_lcoe=r["spot"]["lcoe"],
                                 base_spot_lcoe=rb["spot"]["lcoe"], sold_t=r["h2_sold_t"], base_sold_t=rb["h2_sold_t"],
                                 capex_m=r["capex_m"], base_capex_m=rb["capex_m"], d_design=dd,
                                 short_years=r["train_short_years"], years_short=r["years_short"], n_years=r["n_years"],
                                 diesel_ml=r["diesel_ml"], base_diesel_ml=rb["diesel_ml"],
                                 # where the train's hydrogen comes from: taken from sales, made, or no longer burned
                                 made_t=r["h2_made_t"], base_made_t=rb["h2_made_t"], to_gt_t=r["h2_to_gt_t"],
                                 base_to_gt_t=rb["h2_to_gt_t"], h2_price=A.h2_price_per_kg,
                                 lcoe_work_spot=qsw["lcoe"], tariff_work_spot=qsw["tariff"],
                                 base_spot_lcoe_q=qbs["lcoe"], base_spot_tariff=qbs["tariff"], breakeven_spot=be_s))
    for k, b in NOBESS_BASE.items():
        if k not in R or b not in R:
            continue
        r, rb = R[k], R[b]
        out["nobess"].append(dict(key=k, base=b, lcoe=r["lcoe"], tariff=r["tariff"], base_lcoe=rb["lcoe"],
                                  base_tariff=rb["tariff"], capex_m=r["capex_m"], base_capex_m=rb["capex_m"],
                                  design=r["design"], base_design=rb["design"], gt_mwh=r["gt_mwh"], base_gt_mwh=rb["gt_mwh"],
                                  bess_out_mwh=rb["bess_out_mwh"], h2_to_gt_t=r["h2_to_gt_t"],
                                  base_h2_to_gt_t=rb["h2_to_gt_t"], sold_t=r["h2_sold_t"], base_sold_t=rb["h2_sold_t"],
                                  capex_parts=r["capex_parts"], base_capex_parts=rb["capex_parts"],
                                  years_short=r["years_short"], n_years=r["n_years"]))
    return out


def monthly_unused(cases: dict, keys) -> dict:
    """PV and wind the plant could have made but did not use, month by month, in its last sizing year (hourly file):
    available output minus output used, in MWh."""
    out = {}
    for k in keys:
        n = P.get(k)
        hp = os.path.join(CASES, f"{n}_hourly.npz")
        if not n or n not in cases or not os.path.exists(hp):
            continue
        h = {kk: v.astype(float) for kk, v in np.load(hp).items()}
        m = lambda a: [float(a[MONTH_END[i]:MONTH_END[i + 1]].sum()) for i in range(12)]
        pv_u = m(np.maximum(h["pv_avail"] - h["pv"], 0.0))
        wd_u = m(np.maximum(h["wind_avail"] - h["wind"], 0.0)) if "wind_avail" in h else [0.0] * 12
        out[k] = dict(year=(cases[n].get("robust_years") or [RS.DESIGN_YEAR])[-1], pv_mwh=pv_u, wind_mwh=wd_u,
                      avail_mwh=m(h["pv_avail"] + (h["wind_avail"] if "wind_avail" in h else 0.0)))
    return out


def crosswalk(R: dict, reg: dict) -> list:
    """Headline numbers of the earlier reports, and where each stands on the clean basis."""
    g = lambda k, f="lcoe": R[k][f] if k in R else None
    rows = [
        dict(old="Recommended plant: PV + battery + LM6000 on hydrogen in steel tubes", old_value="tariff 127.2",
             new="Steel-tube rung of the storage-cost ladder", new_value=g("tube", "tariff"),
             why="Steel tubes at 830 USD/kg are the costliest store; the diesel-backed plant and the cavern plant replace it as references"),
        dict(old="Benban wind with a rock cavern (wind at 0.89 of MERRA-2)", old_value="LCOE 74.5",
             new="Same at the central wind level, 0.78", new_value=g("bbc"),
             why="Cross-checks against ERA5 and the wind atlas put Benban at 0.70-0.82 once each source's Ras Ghareb error is removed; 0.89 is the wind atlas's uncorrected value, the top of the tested bracket"),
        dict(old="Benban wind, diesel-backed (0.89)", old_value="LCOE 68.0", new="Same at 0.78", new_value=g("bbd"),
             why="As above"),
        dict(old="Ras Ghareb, salt cavern at 30 USD/kg", old_value="LCOE 81.5", new="Salt cavern at 100 USD/kg",
             new_value=g("rgs"), why="30 USD/kg holds only for caverns of 2,500 t and more; the plant chooses one of about 700 t"),
        dict(old="Dual-fuel plant, hydrogen held in the diesel tank", old_value="LCOE 73.3",
             new="20 MW as-made electrolyser on the diesel-backed plant (phase 1) / hydrogen-first hybrid, rock cavern (phase 2)",
             new_value=(f"{g('asm20'):.1f} / {g('hyb'):.1f}" if g("asm20") is not None and g("hyb") is not None
                        else g("asm20") or g("asm")),
             why="The proxy kept hydrogen in a 5 USD/kg diesel tank, which cannot be built"),
        dict(old="Peak sales paid the plant's own tariff", old_value="LCOE over all MWh 70.7 (diesel) / 77.5 (cavern)",
             new="Peak sales at a fixed 120 USD/MWh (LCOE over the firm 876 GWh, net of the sales)",
             new_value=(f"{g('dsl_p120'):.1f} (diesel) / {g('cav_p120'):.1f} (cavern)"
                        if g("dsl_p120") is not None and g("cav_p120") is not None else g("dsl_p120")),
             why="Paying exports the plant's own tariff is circular and cannot be contracted"),
        dict(old="40- and 50-year lives in the LCOE ranking", old_value="", new="25 years in every comparison; longer lives in an appendix",
             new_value=None, why="A longer life needs a second contract that does not exist yet"),
        dict(old="Design-year (2009) plants beside robust plants", old_value="", new="Robust plants only; 2009 designs in an appendix",
             new_value=None, why="2009-only designs are 0.3-3 USD/MWh cheaper because they are not firm in other years"),
    ]
    rows.append(dict(old="Cases sized robustly but short in some years", old_value=", ".join(
        sorted(n for n, r in reg.items() if r["tier"] == "excluded")), new="Excluded from every table", new_value=None,
        why="They fail the one firmness test"))
    return rows


def resource_summary() -> dict:
    """PV and wind resource at both sites, by month and hour (19-year means, local time), with Benban wind at its
    three levels and with ERA5's hourly shape."""
    import solar_resource as Rs
    import wind_resource as W
    import pandas as pd
    out = {}
    for site in ("benban", "ras_ghareb"):
        w = Rs.load_weather("pvgis", True, site)
        pv = Rs.pv_profile(w)
        loc_p = pv.index + pd.Timedelta(hours=Rs.UTC_OFFSET_H)
        keep_p = loc_p.year <= 2023
        A = BASE.with_(site=site)
        out[site] = dict(pv_cf=float(pv[keep_p].mean()), pv_kwh_per_kwp=float(pv[keep_p].sum() / A.pv_dc_ac / 19.0),
                         pv_by_month=pv[keep_p].groupby(loc_p[keep_p].month).mean().tolist(),
                         pv_by_hour=pv[keep_p].groupby(loc_p[keep_p].hour).mean().tolist(), wind={})
        levels = ((0.70, "merra2"), (0.78, "merra2"), (0.89, "merra2"), (1.0, "era5")) if site == "benban" else \
            ((1.0, "merra2"), (0.93, "merra2"), (1.0, "era5"))
        for sc, src in levels:
            wcf = W.wind_profile(site, sc, source=src)
            loc = wcf.index + pd.Timedelta(hours=Rs.UTC_OFFSET_H)
            keep = loc.year <= 2023
            v, lk = wcf[keep], loc[keep]
            out[site]["wind"][f"{src}_{sc:.2f}"] = dict(
                scale=sc, source=src, cf=float(v.mean()), hub_speed=float(W.hub_speed(site, sc, src)[keep].mean()),
                by_month=v.groupby(lk.month).mean().tolist(), by_hour=v.groupby(lk.hour).mean().tolist(),
                night=float(v[(lk.hour >= 19) | (lk.hour < 6)].mean()), winter=float(v[np.isin(lk.month, [12, 1, 2])].mean()))
    return out


def main():
    cases = load_cases()
    reg = registry(cases)
    ST = stress_load()
    S = dict(meta=dict(basis="CB1", design_year=RS.DESIGN_YEAR, years=RS.YEARS, prices=dict(long=LONG, spot=SPOT),
                       h2_long=BASE.h2_price_per_kg, h2_spot=at_diesel(BASE, SPOT).h2_price_per_kg))
    S["registry"] = reg
    # ---- every plant the report names, on 19-year mean operation ----------------------------------------------------
    R = {}
    for k, n in P.items():
        if n in cases and reg[n]["robust_ok"]:
            R[k] = plant(cases, n, full=True)
            R[k]["_mo"] = mean_ops(val_rows(cases[n])) or cases[n]["ops"]
            R[k]["tier"] = reg[n]["tier"]
    S["plants"] = {k: {kk: vv for kk, vv in v.items() if kk != "_mo"} for k, v in R.items()}
    S["main"] = [k for k in MAIN if k in R]
    S["site_diesel"] = {k: v for k, v in SITE_DIESEL.items() if k in R}
    S["sites"] = [dict(key=key, label=lab, keys=[k for k in keys if k in R]) for key, lab, keys in SITES]
    S["h2_costs"] = hydrogen_costs(R, cases)
    S["prices"] = price_curves(cases, R)
    S["hybrid"] = hybrid_curve(R)
    S["waterfall"] = {f"{a}__{b}": waterfall(cases, R, a, b) for a, b in
                      (("dsl", "cav"), ("dsl", "hyb"), ("dsl", "asm20"), ("bbd", "bbc"), ("dsl", "pipe"), ("asm20", "bba20"))
                      if a in R and b in R}
    S["wind"] = wind_pairs(cases, R, ST)
    S["grid"] = grid_options(cases, R)
    S["full_use"] = full_use(cases, R)
    S["train_battery"] = train_and_battery(cases, R)
    S["regret"] = regret(cases, R, ST)
    fin_keys = [k for k in ("dsl", "asm20", "asm", "hyb", "cav", "pipe", "bbd", "bba20", "bbhyb", "bbc", "rgd", "rga20", "rghyb",
                            "rgs", "spd", "spa20", "sphyb", "spc", "pvb") if k in R]
    S["lender"] = lender(cases, R, fin_keys)
    S["tornado"] = {k: tornado(cases, R, ST, k) for k in ("dsl", "asm20", "hyb", "cav", "bba20", "bbhyb", "bbc", "rgs", "spc")
                    if k in R}
    S["imports"] = imports_co2(R, fin_keys)
    S["staging"] = staging(R)
    # the phase-2 hybrids on dearer stores, design and operation held fixed (re-sizing could only lower these)
    S["store_cost"] = {}
    for k in ("hyb", "bbhyb"):
        if k in R:
            n = P[k]
            A, d, mo = assumptions(n), cases[n]["design"], R[k]["_mo"]
            S["store_cost"][k] = {str(c): quick(A.with_(h2_store_per_kg=float(c)), d, mo)["tariff"] for c in (100, 300, 500)}
    S["monthly_unused"] = monthly_unused(cases, ("dsl", "asm20", "hyb", "cav", "bbd", "bba20", "bbc", "rgd", "u_dsl_gx", "u_dsl_h2"))
    S["monthly_h2"] = monthly_h2(cases, ("asm20", "asm", "bba20", "rga20", "hyb", "bbhyb", "cav", "bbc", "rgs", "spc", "spa"))
    S["stress"] = {k: {kk: vv for kk, vv in v.items() if kk not in ("years", "design")} for k, v in ST.items()}
    S["crosswalk"] = crosswalk(R, reg)
    S["resource"] = resource_summary()
    xc = os.path.join(HERE, "verify", "wind", "xcheck.json")
    if os.path.exists(xc):
        S["wind_xcheck"] = json.load(open(xc))

    # ---- equity IRR against the tariff for the finalists --------------------------------------------------------------
    grid = np.arange(50.0, 200.1, 5.0)
    S["irr_curves"] = {k: irr_curve(assumptions(P[k]), cases[P[k]]["design"], R[k]["_mo"], grid)
                       for k in ("dsl", "asm20", "bba20", "hyb", "bbhyb", "cav", "bbd", "bbc", "spc") if k in R}

    # ---- the NASA POWER cross-check of the weather, where it was run on the stored design ---------------------------
    vpath = os.path.join(HERE, "results", "validation.json")
    S["nasa"] = {}
    if os.path.exists(vpath):
        for r in json.load(open(vpath)):
            if r.get("source") == "nasa" and "served_frac" in r and r["case"] in cases and \
                    r.get("design_sig") == RS.design_sig(r["case"]) and KEY.get(r["case"]):
                e = S["nasa"].setdefault(KEY[r["case"]], dict(n=0, short=0, unserved=0.0, h2_sold=[]))
                e["n"] += 1
                e["short"] += int(r["unserved_mwh"] > 1.0)
                e["unserved"] += r["unserved_mwh"]
                e["h2_sold"].append(r["h2_sold_t"])
        for e in S["nasa"].values():
            e["h2_sold"] = float(np.mean(e["h2_sold"]))

    # ---- hourly dispatch weeks of the diesel-backed plant and the hybrid ---------------------------------------------
    S["dispatch"] = {}
    for k in ("dsl", "hyb", "asm20"):
        n = P.get(k)
        hp = os.path.join(CASES, f"{n}_hourly.npz")
        if k not in R or not os.path.exists(hp):
            continue
        h = {kk: v.astype(float) for kk, v in np.load(hp).items()}
        A = assumptions(n)
        comp = A.h2_comp_kwh_per_kg / (A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac))
        day_gt = h["gt"].reshape(365, 24).sum(1)
        winter = np.convolve(day_gt, np.ones(7), "valid")
        winter[60:300] = -1.0
        busy = int(np.argmax(winter))
        S["dispatch"][k] = dict(case=n, year=(cases[n].get("robust_years") or [RS.DESIGN_YEAR])[-1],
                                winter=dispatch_window(h, busy * 24, 7 * 24, comp),
                                summer=dispatch_window(h, 171 * 24, 7 * 24, comp))

    # ---- turbine use month by month: the diesel-backed plant, 19 years ------------------------------------------------
    mp = os.path.join(HERE, "results", "L_diesel_turbine_robust_monthly.json")
    if os.path.exists(mp):
        rows = [r for r in json.load(open(mp))["years"] if "gt_hours" in r]
        S["turbine_months"] = dict(
            n_years=len(rows), hours=[float(np.mean([r["gt_hours"][m] for r in rows])) for m in range(12)],
            hours_max=[int(max(r["gt_hours"][m] for r in rows)) for m in range(12)],
            mwh=[float(np.mean([r["gt_mwh"][m] for r in rows])) for m in range(12)],
            days=float(np.mean([r["days_with_turbine"] for r in rows])),
            longest_run_h=int(max(r["longest_run_h"] for r in rows)))
        if "surplus_mwh" in rows[0]:
            S["turbine_months"]["surplus_mwh"] = [float(np.mean([r["surplus_mwh"][m] for r in rows])) for m in range(12)]

    # ---- 25 to 50 years for the finalists (appendix) -----------------------------------------------------------------
    S["life"] = life_summary(cases, dict(validation={f"{n}|pvgis": dict(mean_ops=mean_ops(val_rows(cases[n])))
                                                     for n in LIFE_CASES if n in cases and val_rows(cases[n])}))

    # ---- assumptions snapshot ---------------------------------------------------------------------------------------
    a = BASE
    S["base"] = dict(
        h2_price_per_kg=a.h2_price_per_kg, diesel=a.diesel_price_per_l, gt_kg_h2_per_mwh=a.gt_kg_h2_per_mwh,
        wacc=a.fin.wacc, equity_hurdle=a.fin.target_equity_irr, gearing=a.fin.gearing, debt_rate=a.fin.debt_rate,
        debt_tenor=a.fin.debt_tenor, tax=a.fin.tax, inflation=a.fin.inflation, life=a.fin.life,
        benchmarks=a.benchmark_tariffs, benchmarks_spot=a.benchmark_tariffs_spot, benchmarks_subsidised=a.benchmark_subsidised,
        flat_factor=F.levelisation_factor(a.fin, a.fin.tariff_escalation), spot_lng=a.spot_lng_per_mmbtu,
        ely_capex_per_kw=a.ely_capex_per_kw, ely_kwh_per_kg=a.ely_kwh_per_kg, h2_comp_kwh_per_kg=a.h2_comp_kwh_per_kg,
        pv_capex_per_kwdc=a.pv_capex_per_kwdc, pv_dc_ac=a.pv_dc_ac, bess_energy_per_kwh=a.bess_energy_per_kwh,
        bess_power_per_kw=a.bess_power_per_kw, gt_capex_per_kw=a.gt_capex_per_kw, gt_eff_lhv=a.gt_eff_lhv,
        wind_capex_per_kw=a.wind_capex_per_kw, wind_fom_per_kw=a.wind_fom_per_kw, diesel_tank_per_kg=a.diesel_tank_per_kg,
        l_per_kg=L_PER_KG, co2_kg_per_l=CO2_KG_PER_L, genset=GENSET,
        unit_costs={k: dict(capex=v["capex"], fom=v["fom"]) for k, v in M.component_costs(a).items()},
    )
    json.dump(_round(S), open(os.path.join(HERE, "results", "summary.json"), "w"), indent=1)
    tiers = {}
    for r in reg.values():
        tiers[r["tier"]] = tiers.get(r["tier"], 0) + 1
    print("plants:", len(R), " tiers:", tiers, " stress:", len(ST))


if __name__ == "__main__":
    main()
