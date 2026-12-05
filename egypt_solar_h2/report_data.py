"""Post-process the study results into one JSON (results/summary.json) used by the report page.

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
OPS_KEYS = None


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


# Plants priced at what Egypt pays for imported fuel: (case, case re-sized at late-2026 diesel or None)
IP_PLANTS = (("L_diesel_turbine_robust", "L_diesel_turbine_d100_robust"), ("P_diesel_own_robust", None),
             ("L_lean_cavern_robust", "L_lean_cavern_d100_robust"), ("P_cavern_own_robust", None),
             ("L_lean_cavern_no_sales_robust", None), ("F_recommended", "S_diesel_1.00"),
             ("W_bb_cavern_robust", None), ("W_rg_salt_robust", "W_rg_salt_d100_robust"), ("W_bb_diesel_robust", None),
             ("G_diesel_x80_robust", None), ("G_cavern_x80_robust", None), ("B_pv_battery", None))
FLEET_MMBTU_PER_MWH = 8.4        # the thermal fleet's heat rate behind "Thermal fleet at LNG parity"


def import_parity(cases: dict, S: dict) -> dict:
    """Every price at what Egypt pays for imported fuel, long run and late 2026: power at the cost of LNG-fired
    power, hydrogen at import-parity diesel, the turbine's diesel at import parity. Equity and project IRR if the
    plant is paid each power price, its own tariff for a 14% equity return, and what the state saves a year by
    buying from it instead of from LNG-fired plant (year-1 USD)."""
    bm_long = dict(BASE.benchmark_tariffs)
    blocks = dict(long=dict(diesel=BASE.diesel_price_per_l, lng=12.5, power=bm_long),
                  spot=dict(diesel=BASE.spot_diesel_per_l, lng=BASE.spot_lng_per_mmbtu, power=BASE.benchmark_tariffs_spot))
    out = dict(blocks=blocks, fleet_mmbtu_per_mwh=FLEET_MMBTU_PER_MWH, plants={})
    for name, spot_name in IP_PLANTS:
        if name not in cases:
            continue
        row = {}
        for tag, b in blocks.items():
            n = spot_name if (tag == "spot" and spot_name in cases) else name
            A = at_diesel(assumptions(n), b["diesel"])
            d = cases[n]["design"]
            ops = S["validation"].get(f"{n}|pvgis", {}).get("mean_ops") or cases[n]["ops"]
            f = M.financials(A, Design(**d), ops, tariffs=b["power"])
            # MWh paid the tariff (exports included when they are paid the plant's own tariff), and all MWh sold
            paid = f["energy_mwh"]
            mwh = paid + (f["export_mwh"] if A.export_price_per_mwh is not None else 0.0)
            h2_l = f["h2_sold_t"] * 1000.0 * L_PER_KG
            # a turbine on bought diesel: the model books the diesel as hydrogen-equivalent kilograms
            gt_l = ops.get("h2_to_gt_t", 0.0) * 1000.0 * L_PER_KG if A.gt_fuel_buy_diesel_per_l is not None else 0.0
            row[tag] = dict(case=n, resized=(n != name), tariff=f["tariff_for_equity_hurdle"], lcoe=f["lcoe"],
                            h2_price=f["h2_price_per_kg"], h2_sold_t=f["h2_sold_t"], h2_revenue_y1=f["h2_revenue_y1"],
                            mwh=mwh, paid_mwh=paid,
                            # fixed-price exports earn the fuel they save and are left out of the saving
                            irr={k: dict(price=p, equity_irr=f["at_tariff"][k]["equity_irr"],
                                         project_irr=f["at_tariff"][k]["project_irr"],
                                         saving_y1=(p - f["tariff_for_equity_hurdle"]) * paid) for k, p in b["power"].items()},
                            # fuel imports: LNG the fleet no longer burns, diesel replaced by hydrogen sold, less diesel burned
                            lng_avoided_y1=mwh * FLEET_MMBTU_PER_MWH * b["lng"],
                            diesel_displaced_l=h2_l, diesel_burned_l=gt_l,
                            fuel_imports_saved_y1=mwh * FLEET_MMBTU_PER_MWH * b["lng"] + (h2_l - gt_l) * b["diesel"])
        out["plants"][name] = row
    return out


H2_SALES = ("F_recommended", "L_lean_500_robust", "L_lean_cavern_robust", "L_lean_cavern_d100_robust", "P_cavern_own_robust",
            "G_cavern_x80_robust", "L_lean_cavern_daily_robust", "W_bb_cavern_robust", "W_bb_cavern_daily_robust",
            "W_bb_cavern_daily10_robust", "W_rg_salt_robust", "W_rg_salt_d100_robust", "W_rg_salt_daily5_robust",
            "W_rg_salt_daily_robust", "W_rg_salt_daily_d100_robust", "L_diesel_h2_free_robust", "L_diesel_h2_free_d100_robust",
            "C_pv_battery_h2_free", "S_diesel_1.00_free", "S_diesel_0.80_cap5kt")


def h2_sales(cases: dict, S: dict) -> dict:
    """Hydrogen made, burned and sold by the main plants (19-year mean operation) and what the sales are worth."""
    rows = {}
    for n in H2_SALES:
        if n not in cases:
            continue
        A = assumptions(n)
        d = cases[n]["design"]
        ops = S["validation"].get(f"{n}|pvgis", {}).get("mean_ops") or cases[n]["ops"]
        f = fin_summary(A, d, ops)
        rows[n] = dict(ely_mw=d["ely_mw"], made_t=ops.get("h2_prod_t", 0.0), burned_t=ops.get("h2_to_gt_t", 0.0),
                       sold_t=ops["h2_sold_t"], tpd=d.get("h2_sale_tpd", 0.0), daily=bool(A.h2_sale_daily),
                       price=f["h2_price_per_kg"], revenue_y1=f["h2_revenue_y1"], share_y1=f["h2_share_y1"],
                       lcoe=f["lcoe"], lcoe_no_h2=f["lcoe_no_h2"], tariff=f["tariff"], diesel_l=ops["h2_sold_t"] * 1000.0 * L_PER_KG,
                       export_mwh=f["export_mwh"])
    # what a MWh of surplus earns as hydrogen at the plant gate, before the electrolyser is paid for
    kwh_kg = BASE.ely_kwh_per_kg + BASE.h2_comp_kwh_per_kg
    value = {f"{p:.2f}": (p * L_PER_KG - BASE.water_cost_per_kg_h2) * 1000.0 / kwh_kg for p in (0.65, 1.00)}
    return dict(rows=rows, kwh_per_kg=kwh_kg, value_per_mwh=value)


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


def wind_summary(cases: dict) -> dict:
    """Resource profiles (19-year means, local time), monthly balances of the wind plants' design year from their
    hourly files, and the battery-size and wind-size sweeps."""
    import solar_resource as R
    import wind_resource as W
    import pandas as pd
    out = dict(sites={}, season={}, sweeps={})
    for site in ("benban", "ras_ghareb"):
        A = BASE.with_(site=site, allow_wind=True)
        wcf = W.wind_profile(site)
        w = R.load_weather("pvgis", True, site)
        pv = R.pv_profile(w)
        loc_w = wcf.index + pd.Timedelta(hours=R.UTC_OFFSET_H)
        loc_p = pv.index + pd.Timedelta(hours=R.UTC_OFFSET_H)
        keep_w, keep_p = loc_w.year <= 2023, loc_p.year <= 2023
        out["sites"][site] = dict(
            speed_scale=W.SITE_WIND[site]["speed_scale"], hub_m=W.SITE_WIND[site]["hub_m"],
            specific_power=W.SITE_WIND[site]["specific_power"],
            hub_speed=float(W.hub_speed(site)[keep_w].mean()), wind_cf=float(wcf[keep_w].mean()),
            wind_cf_scale_1=float(W.wind_profile(site, speed_scale=1.0)[keep_w].mean()),
            wind_cf_by_month=wcf[keep_w].groupby(loc_w[keep_w].month).mean().tolist(),
            wind_cf_by_hour=wcf[keep_w].groupby(loc_w[keep_w].hour).mean().tolist(),
            wind_cf_by_year=wcf[keep_w].groupby(loc_w[keep_w].year).mean().tolist(),
            pv_cf=float(pv[keep_p].mean()),
            pv_cf_by_month=pv[keep_p].groupby(loc_p[keep_p].month).mean().tolist(),
            pv_cf_by_hour=pv[keep_p].groupby(loc_p[keep_p].hour).mean().tolist(),
            pv_kwh_per_kwp=float(pv[keep_p].sum() / A.pv_dc_ac / 19.0),
            winter_wind_cf=float(wcf[keep_w][np.isin(loc_w[keep_w].month, [11, 12, 1, 2])].mean()),
            night_wind_cf=float(wcf[keep_w][(loc_w[keep_w].hour >= 19) | (loc_w[keep_w].hour < 6)].mean()),
        )
    for name in sorted(cases):
        hp = os.path.join(CASES, name + "_hourly.npz")
        if not (name.startswith("W_") or "daily" in name) or not os.path.exists(hp):
            continue
        h = {k: v.astype(float) for k, v in np.load(hp).items()}
        A = assumptions(name)
        k_h2 = 1.0 / (A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac))       # t per MWh of electrolyser input
        m = lambda a: [float(a[MONTH_END[i]:MONTH_END[i + 1]].sum()) for i in range(12)]
        out["season"][name] = dict(
            year=cases[name].get("robust_years", [RS.DESIGN_YEAR])[-1],
            wind_avail_mwh=m(h["wind_avail"]), wind_used_mwh=m(h["wind"]), pv_avail_mwh=m(h["pv_avail"]),
            pv_used_mwh=m(h["pv"]), ely_mwh=m(h["el"]), h2_made_t=[x * k_h2 for x in m(h["el"])],
            h2_burned_t=[x * A.gt_kg_h2_per_mwh / 1000.0 for x in m(h["gt"])], h2_sold_t=m(h["hx"]), gt_mwh=m(h["gt"]),
            store_end_t=[float(h["hs"][MONTH_END[i + 1] - 1]) for i in range(12)],
            store_min_t=[float(h["hs"][MONTH_END[i]:MONTH_END[i + 1]].min()) for i in range(12)],
            store_max_t=[float(h["hs"][MONTH_END[i]:MONTH_END[i + 1]].max()) for i in range(12)],
            store_cap_t=float(cases[name]["design"]["h2_store_t"]),
        )
    for f in sorted(glob.glob(os.path.join(HERE, "results", "sweeps", "*.json"))):
        j = json.load(open(f))
        if j["case"] in cases and j.get("design_sig") == RS.design_sig(j["case"]):
            out["sweeps"][f"{j['case']}__{j['variable']}"] = j
    return out


LIVES = (25, 30, 35, 40, 45, 50)
LIFE_CASES = ("L_diesel_turbine_robust", "P_diesel_own_robust", "L_lean_cavern_robust", "P_cavern_own_robust",
              "F_recommended", "W_bb_diesel_robust", "W_bb_cavern_robust", "W_rg_salt_robust", "W_split_cavern_robust")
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


def main():
    cases = load_cases()
    S = dict(cases={}, meta=dict(design_year=RS.DESIGN_YEAR, years=RS.YEARS))
    for name, j in cases.items():
        A = assumptions(name)
        S["cases"][name] = dict(arch=j["arch"], over=j["over"], design=j["design"], ops=j["ops"],
                                sizing_years=j.get("robust_years") or [RS.DESIGN_YEAR],
                                # robustly sized plants: True only if all 19 re-dispatch years solved and none is short
                                robust_ok=(None if not j.get("robust_validation") else bool(
                                    len(j["robust_validation"]) == len(RS.YEARS) and
                                    all(v.get("unserved_mwh", float("inf")) <= 1.0 and v.get("h2_short_t", 0.0) <= 0.1
                                        for v in j["robust_validation"]))),
                                gt_units=j.get("gt_units"), lp_obj_per_mwh=j["lp_objective"] / j["ops"]["load_mwh"],
                                fin=fin_summary(A, j["design"], j["ops"]))

    # ---- multi-year validation -----------------------------------------------------------------------------
    vpath = os.path.join(HERE, "results", "validation.json")
    val = json.load(open(vpath)) if os.path.exists(vpath) else []
    V = {}
    for r in val:
        # only runs made on the design that is stored now
        if "served_frac" in r and r["case"] in cases and r.get("design_sig") == RS.design_sig(r["case"]):
            V.setdefault(f"{r['case']}|{r['source']}", []).append(r)
    for name, j in cases.items():            # robustly sized cases carry their own 19-year re-dispatch
        if j.get("robust_validation") and f"{name}|pvgis" not in V:
            V[f"{name}|pvgis"] = [dict(r, case=name) for r in j["robust_validation"] if "served_frac" in r]
    S["validation"] = {}
    for key, rows in V.items():
        rows.sort(key=lambda r: r["year"])
        name, source = key.split("|")
        entry = dict(case=name, source=source, n_years=len(rows),
                     years=[dict(year=r["year"], served_frac=r["served_frac"], unserved_mwh=r["unserved_mwh"],
                                 hours_short=r["hours_short"], h2_sold_t=r["h2_sold_t"], gt_mwh=r["gt_mwh"],
                                 gt_hours=r["gt_hours"], pv_avail_mwh=r["pv_avail_mwh"],
                                 pv_curtailed_mwh=r["pv_curtailed_mwh"], ely_hours_fl=r["ely_hours_fl"],
                                 bess_cycles=r["bess_cycles"]) for r in rows])
        if name in cases:
            mo = mean_ops(rows)
            entry["mean_ops"] = mo
            entry["fin_mean"] = fin_summary(assumptions(name), cases[name]["design"], mo)
        S["validation"][key] = entry

    # ---- IRR versus tariff for the main designs (19-year mean operation where available) ------------------
    grid = np.arange(40.0, 260.1, 5.0)
    S["irr_curves"] = {}
    for name in ("F_recommended", "C_pv_battery_h2_free", "B_pv_battery", "F_no_h2_sales", "L_dual_fuel_robust",
                 "L_lean_cavern_robust", "L_lean_500_robust", "L_diesel_turbine_robust", "S_diesel_0.80",
                 "S_diesel_0.80_free", "S_diesel_0.37", "X_surplus_export_20", "W_bb_cavern_robust", "W_bb_diesel_robust",
                 "W_rg_salt_robust", "W_bb_pv_battery_robust"):
        if name not in cases:
            continue
        ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
        S["irr_curves"][name] = irr_curve(assumptions(name), cases[name]["design"], ops, grid)

    # ---- late-2026 spot fuel prices: the benchmarks rebuilt at those prices and each plant's return if paid them ----
    spot_bm = BASE.benchmark_tariffs_spot
    S["spot"] = dict(lng=BASE.spot_lng_per_mmbtu, diesel=BASE.spot_diesel_per_l, benchmarks=spot_bm, irr={})
    for name in ("L_diesel_turbine_robust", "L_diesel_turbine_d100_robust", "L_diesel_two_turbines_robust", "B_pv_battery",
                 "F_recommended", "S_diesel_1.00", "C_pv_battery_h2_free", "S_diesel_1.00_free", "L_lean_cavern_robust",
                 "L_lean_cavern_d100_robust", "L_dual_fuel_robust", "L_dual_fuel_d100_robust", "L_diesel_h2_free_robust",
                 "L_diesel_h2_free_d100_robust", "W_bb_cavern_robust", "W_bb_diesel_robust", "W_rg_salt_robust",
                 "W_rg_salt_d100_robust", "W_bb_pv_battery_robust"):
        if name in cases:
            ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
            # hydrogen sold and diesel bought at the same late-2026 import price as the power benchmarks
            cur = irr_curve(at_diesel(assumptions(name), BASE.spot_diesel_per_l), cases[name]["design"], ops, list(spot_bm.values()))
            S["spot"]["irr"][name] = {k: dict(equity_irr=c["equity_irr"], project_irr=c["project_irr"]) for k, c in zip(spot_bm, cur)}
    S["import_parity"] = import_parity(cases, S)
    xc = os.path.join(HERE, "verify", "wind", "xcheck.json")          # Benban wind against ERA5 and the Global Wind Atlas
    if os.path.exists(xc):
        S["wind_xcheck"] = json.load(open(xc))
    S["h2_sales"] = h2_sales(cases, S)

    # ---- the diesel-backed plants with the design held fixed: delivered diesel price, turbine site rating, fuel use ----
    S["diesel_fixed"] = {}
    for name in ("L_diesel_turbine_robust", "L_diesel_two_turbines_robust"):
        if name not in cases:
            continue
        A, d = assumptions(name), cases[name]["design"]
        ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
        row = dict(base=fin_summary(A, d, ops)["tariff"])
        for p in (0.80, 1.00):
            row[f"diesel_{p:.2f}"] = fin_summary(A.with_(gt_fuel_buy_diesel_per_l=p), d, ops)["tariff"]
        # a 50 MW ISO machine gives about 48 MW at the site: buy 4 % more turbine for 50 MW at the fence
        row["site_rating"] = fin_summary(A.with_(gt_capex_per_kw=A.gt_capex_per_kw / 0.96, gt_fom_per_kw=A.gt_fom_per_kw / 0.96),
                                         d, ops)["tariff"]
        # part load and starts on liquid fuel: 5 % more fuel than the flat heat rate
        row["fuel_plus5"] = fin_summary(A, d, dict(ops, fuel_bought_t=ops.get("fuel_bought_t", 0.0) * 1.05))["tariff"]
        # the sensitivity ranges of the report's tornado chart, applied to this plant without re-sizing it
        sens = RS.cases()
        for k in ("S_bess_low", "S_bess_high", "S_pv_low", "S_pv_high", "S_equity_11", "S_equity_17", "S_debt_6", "S_debt_9"):
            over = {kk: vv for kk, vv in sens[k]["over"].items() if kk not in RS.REC}
            row[k] = fin_summary(A.with_(**over), d, ops)["tariff"]
        S["diesel_fixed"][name] = row
    # a second LM6000 held purely as a spare: the one-turbine plant's PV, battery, tank and operation, two units paid for
    if "L_diesel_turbine_robust" in cases and "L_diesel_two_turbines_robust" in cases:
        name = "L_diesel_turbine_robust"
        d = dict(cases[name]["design"], gt_mw_iso=2.0 * cases[name]["design"]["gt_mw_iso"])
        ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
        f = fin_summary(assumptions("L_diesel_two_turbines_robust"), d, ops)
        S["diesel_fixed"][name]["spare_unit"] = dict(tariff=f["tariff"], tariff_flat=f["tariff_flat"], capex_total=f["capex_total"])

    # ---- hourly dispatch windows: the diesel-backed plant if its hourly file exists, else the hydrogen plant ----
    for shown in ("L_diesel_turbine_robust", "F_recommended"):
        hp = os.path.join(CASES, shown + "_hourly.npz")
        if os.path.exists(hp) and shown in cases:
            break
    else:
        shown = None
    if shown:
        h = {k: v.astype(float) for k, v in np.load(hp).items()}
        A = assumptions(shown)
        comp = A.h2_comp_kwh_per_kg / (A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac))
        d = cases[shown]["design"]
        day_pv = h["pv_avail"].reshape(365, 24).sum(1)
        day_gt = h["gt"].reshape(365, 24).sum(1)
        worst = int(np.argmin(np.convolve(day_pv, np.ones(7), "valid")))     # start day of the poorest 7-day PV window
        winter = np.convolve(day_gt, np.ones(7), "valid")
        winter[60:300] = -1.0                                                # busiest turbine week of the winter
        busy = int(np.argmax(winter))
        best = 171                                                           # 21 June
        S["dispatch"] = dict(
            case=shown, design=d,
            stress=dispatch_window(h, worst * 24, 7 * 24, comp),
            winter=dispatch_window(h, busy * 24, 7 * 24, comp),
            summer=dispatch_window(h, best * 24, 7 * 24, comp),
            monthly_pv_cf=[float(h["pv_avail"][a:b].mean() / d["pv_mwac"]) for a, b in
                           zip(np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30]) * 24,
                               np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]) * 24)],
        )
    mp = os.path.join(HERE, "results", "L_diesel_turbine_robust_monthly.json")
    if os.path.exists(mp):
        rows = [r for r in json.load(open(mp))["years"] if "gt_hours" in r]
        S["turbine_months"] = dict(
            n_years=len(rows),
            hours=[float(np.mean([r["gt_hours"][m] for r in rows])) for m in range(12)],
            hours_max=[int(max(r["gt_hours"][m] for r in rows)) for m in range(12)],
            mwh=[float(np.mean([r["gt_mwh"][m] for r in rows])) for m in range(12)],
            by_hour=[float(np.mean([r["gt_hours_by_hour_of_day"][k] for r in rows])) for k in range(24)],
            days=float(np.mean([r["days_with_turbine"] for r in rows])),
            days_min=int(min(r["days_with_turbine"] for r in rows)), days_max=int(max(r["days_with_turbine"] for r in rows)),
            longest_run_h=int(max(r["longest_run_h"] for r in rows)))
        if "surplus_mwh" in rows[0]:
            A0 = BASE
            kwh_kg = A0.ely_kwh_per_kg / (1.0 - A0.h2_loss_frac) + A0.h2_comp_kwh_per_kg      # electricity per kg, with compression
            S["turbine_months"]["surplus_mwh"] = [float(np.mean([r["surplus_mwh"][m] for r in rows])) for m in range(12)]
            S["turbine_months"]["h2_possible_t"] = [x / kwh_kg for x in S["turbine_months"]["surplus_mwh"]]
            S["turbine_months"]["h2_needed_t"] = [x * A0.gt_kg_h2_per_mwh / 1000.0 for x in S["turbine_months"]["mwh"]]
            # an electrolyser fed by this surplus alone: share captured, full-load hours and its own cost per kg
            sizes = [5, 10, 20, 30, 50, 75, 100, 150]
            if "surplus_cap_mwh" in rows[0]:
                cap = {X: float(np.mean([r["surplus_cap_mwh"][str(X)] for r in rows])) for X in sizes}
                tot, basis = float(sum(S["turbine_months"]["surplus_mwh"])), "average of 2005 to 2023"
            else:
                hh = np.load(os.path.join(CASES, "L_diesel_turbine_robust_hourly.npz"))
                sp = hh["pv_avail"].astype(float) - hh["pv"].astype(float)
                cap = {X: float(np.minimum(sp, X).sum()) for X in sizes}
                tot, basis = float(sp.sum()), "2009 weather"
            hpz = os.path.join(CASES, "L_diesel_turbine_robust_hourly.npz")
            if os.path.exists(hpz) and "surplus_cap_mwh" in rows[0]:
                hh = np.load(hpz)
                sp = hh["pv_avail"].astype(float) - hh["pv"].astype(float)
                S["turbine_months"]["surplus_hours"] = float((sp > 0.01).sum() * (cap[5] / 5.0) / (np.minimum(sp, 5.0).sum() / 5.0))
            ely_cost = M.lp_inputs(A0)[1].cap["ely_mw"]
            S["turbine_months"]["capture"] = dict(basis=basis, ely_annual_per_mw=ely_cost, kwh_per_kg=kwh_kg, rows=[
                dict(mw=X, share=cap[X] / tot, flh=cap[X] / X,
                     h2_t=cap[X] / kwh_kg, usd_per_kg=ely_cost * X / (cap[X] * 1000.0 / kwh_kg)) for X in sizes])

    # ---- wind: the resource at both sites, the cavern plants month by month, and the capacity sweeps ----------
    S["wind"] = wind_summary(cases)

    # ---- the same plants over a 30-year life instead of 25 (finance only: same design, 19-year mean operation) ----
    S["life30"] = {}
    for name in ("L_diesel_turbine_robust", "L_lean_cavern_robust", "F_recommended", "W_bb_diesel_robust",
                 "W_bb_cavern_robust", "W_rg_salt_robust", "P_diesel_own_robust", "P_cavern_own_robust",
                 "P_bbw_diesel_own_robust", "P_bbw_cavern_own_robust", "P_rg_salt_own_robust"):
        if name in cases:
            ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
            f = fin_summary(assumptions(name).with_(fin_life=30), cases[name]["design"], ops)
            S["life30"][name] = dict(lcoe=f["lcoe"], tariff=f["tariff"], tariff_flat=f["tariff_flat"])

    # ---- 25 to 50 years: refurbishment, refinancing, the price the extension years need ------------------------
    S["life"] = life_summary(cases, S)

    # ---- peak sales paid the plant's own tariff: the firm 100 MW's LCOE with the sales credited at that tariff ------
    S["export_firm"] = {}
    for name in cases:
        if name.startswith("P_") and "own" in name:
            A = assumptions(name)
            ops = S["validation"].get(f"{name}|pvgis", {}).get("mean_ops") or cases[name]["ops"]
            t = S["validation"].get(f"{name}|pvgis", {}).get("fin_mean", S["cases"][name]["fin"])["tariff"]
            f = fin_summary(A.with_(export_price_per_mwh=t), cases[name]["design"], ops)
            S["export_firm"][name] = dict(price=t, lcoe_firm=f["lcoe"], tariff_firm=f["tariff"])

    # ---- peak sales: where the exported energy came from, design year (hourly files) ----------------------------
    S["export_src"] = {}
    for name in cases:
        hp = os.path.join(CASES, name + "_hourly.npz")
        if name.startswith("P_") and os.path.exists(hp):
            h = np.load(hp)
            if "gx" in h.files and float(h["gx"].sum()) > 0:
                gx = h["gx"].astype(float)
                # the turbine's share of exports: its output above what the firm load and battery charging take
                gt_share = float(np.minimum(h["gt"], gx).sum() / gx.sum())
                S["export_src"][name] = dict(export_mwh=float(gx.sum()), gt_mwh_in_export_hours=float(h["gt"][gx > 0.5].sum()),
                                             gt_share_max=gt_share, days=int((gx.reshape(-1, 24).sum(1) > 1).sum()))

    # ---- assumptions snapshot ---------------------------------------------------------------------------
    a = BASE
    S["base"] = dict(
        h2_price_per_kg=a.h2_price_per_kg, diesel=a.diesel_price_per_l, gt_kg_h2_per_mwh=a.gt_kg_h2_per_mwh,
        wacc=a.fin.wacc, equity_hurdle=a.fin.target_equity_irr, gearing=a.fin.gearing, debt_rate=a.fin.debt_rate,
        debt_tenor=a.fin.debt_tenor, tax=a.fin.tax, inflation=a.fin.inflation, life=a.fin.life,
        benchmarks=a.benchmark_tariffs, benchmarks_subsidised=a.benchmark_subsidised, bess_eta_d=float(np.sqrt(a.bess_rte)),
        tariff_escalation=a.fin.tariff_escalation,
        flat_factor=F.levelisation_factor(a.fin, a.fin.tariff_escalation),
        revenue_share_elec=replace(a.fin, elec_revenue_levy=a.land_levy).revenue_shares()[0],
        ely_capex_per_kw=a.ely_capex_per_kw, h2_store_per_kg=a.h2_store_per_kg, ely_kwh_per_kg=a.ely_kwh_per_kg,
        h2_per_l_diesel=a.h2_price_per_kg / a.diesel_price_per_l,
        unit_costs={k: dict(capex=v["capex"], fom=v["fom"]) for k, v in M.component_costs(a).items()},
        lp_annual_cost={k: v for k, v in M.lp_inputs(a)[1].cap.items()},
        ely_vom_per_mwh=M.variable_costs(a)["ely"], csp_pb_gross_eff=a.csp_pb_gross_eff,
        h2_loss_frac=a.h2_loss_frac, h2_comp_kwh_per_kg=a.h2_comp_kwh_per_kg,
    )
    json.dump(_round(S), open(os.path.join(HERE, "results", "summary.json"), "w"), indent=1)
    print("cases:", len(S["cases"]), " validation sets:", {k: v["n_years"] for k, v in S["validation"].items()})


if __name__ == "__main__":
    main()
