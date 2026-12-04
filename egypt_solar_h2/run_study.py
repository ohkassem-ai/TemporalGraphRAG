"""Run the study: architectures, the recommended plant, sensitivities and multi-year validation.

Each case is one sizing LP on the stress weather year (2009, the hardest of 2005-2023); results are written to
results/cases/<name>.json as they finish. Validation re-dispatches fixed designs on every weather year.

    python run_study.py core | sens | validate | all      [--workers N]
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

import model as M
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results", "cases")
DESIGN_YEAR = 2009
YEARS = list(range(2005, 2024))
ARCH_FULL = "CSP tower + PV + battery + H2 turbine"
ARCH_PBH = "PV + battery + H2 turbine"
ARCH_PB = "PV + battery (no H2)"

# The recommended plant: PV + battery + electrolyser + one hydrogen LM6000 with 8 h of fuel always in reserve.
REC = dict(gt_units=1, h2_reserve_hours=8.0)
VALIDATE = ("F_recommended", "C_pv_battery_h2_free", "B_pv_battery", "F_no_h2_sales", "S_store_cavern", "S_store_500",
            "L_lean_cavern_robust", "L_lean_300_robust", "S_store_300", "S_store_high")


def cases() -> dict:
    c = {}
    # ---- architectures (diesel-parity hydrogen at the base price) --------------------------------------------
    c["A_pv_h2_no_battery"] = dict(arch="PV + H2 turbine (no battery)")
    c["B_pv_battery"] = dict(arch=ARCH_PB)
    c["C_pv_battery_h2_free"] = dict(arch=ARCH_PBH)
    c["D_csp_h2"] = dict(arch="CSP tower + H2 turbine")
    c["E_full_hybrid_free"] = dict(arch=ARCH_FULL)
    c["F_recommended"] = dict(arch=ARCH_PBH, over=REC, hourly=True)
    c["F_two_turbines"] = dict(arch=ARCH_PBH, over=dict(gt_units=2, h2_reserve_hours=8.0))
    c["F_peak_block"] = dict(arch=ARCH_PBH, over=dict(**REC, peak_mw=40.0))
    c["F_no_h2_sales"] = dict(arch=ARCH_PBH, over=dict(**REC, h2_sale_cap_t=0.0), hourly=True)
    # CSP variants in the full hybrid
    # one real tower: 110 MWe-gross steam turbine, solar multiple 2.4, 10 h of salt storage (SAM reference plant)
    pb = 110.0 / BASE.csp_pb_gross_eff
    one_tower = dict(pb_mwt=pb, csp_field_mwt=2.4 * pb, tes_mwht=10.0 * pb)
    c["E_one_tower_forced"] = dict(arch=ARCH_FULL, over=REC, lower=one_tower)
    c["E_csp_china_cost"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=0.58))
    c["E_csp_china_cost_heater"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=0.58, allow_heater=True))
    # ---- sensitivities around the recommended plant ---------------------------------------------------------
    s = {}
    for d in (0.37, 0.60, 1.00, 1.20):
        s[f"S_diesel_{d:.2f}"] = dict(diesel_price_per_l=d)
    for cap in (2500.0, 5000.0, 10000.0):
        s[f"S_h2cap_{int(cap)}"] = dict(h2_sale_cap_t=cap)
    s["S_bess_low"] = dict(bess_energy_per_kwh=85.0, bess_power_per_kw=80.0, bess_owner_adder=0.06)
    s["S_bess_high"] = dict(bess_energy_per_kwh=140.0, bess_power_per_kw=230.0, bess_owner_adder=0.15)
    s["S_pv_low"] = dict(pv_capex_per_kwdc=380.0)
    s["S_pv_high"] = dict(pv_capex_per_kwdc=560.0)
    s["S_ely_low"] = dict(ely_capex_per_kw=800.0)
    s["S_ely_high"] = dict(ely_capex_per_kw=2000.0)
    s["S_ely_53p5"] = dict(ely_kwh_per_kg=53.5)
    s["S_equity_11"] = dict(fin_target_equity_irr=0.11)
    s["S_equity_17"] = dict(fin_target_equity_irr=0.17)
    s["S_debt_6"] = dict(fin_debt_rate=0.06)
    s["S_debt_9"] = dict(fin_debt_rate=0.09)
    s["S_gt_combined_cycle"] = dict(gt_eff_lhv=0.50, gt_capex_per_kw=2500.0, gt_unit_mw_iso=65.0)
    s["S_store_cavern"] = dict(h2_store_per_kg=100.0)
    s["S_store_high"] = dict(h2_store_per_kg=1000.0)
    s["S_reserve_24h"] = dict(h2_reserve_hours=24.0)
    s["S_store_300"] = dict(h2_store_per_kg=300.0)
    s["S_store_500"] = dict(h2_store_per_kg=500.0)
    s["S_store_cavern_no_h2_sales"] = dict(h2_store_per_kg=100.0, h2_sale_cap_t=0.0)
    s["S_store_cavern_diesel_0.37"] = dict(h2_store_per_kg=100.0, diesel_price_per_l=0.37)
    s["S_store_cavern_peak_block"] = dict(h2_store_per_kg=100.0, peak_mw=40.0)
    s["S_store_500_peak_block"] = dict(h2_store_per_kg=500.0, peak_mw=40.0)
    # proxy for a liquid-fuel fallback on the dual-fuel LM6000: storing the rare-event fuel costs next to nothing
    # (hydrogen is priced at diesel energy parity, so burning bought diesel costs the same per MWh as burning H2)
    s["S_store_liquid_fuel_proxy"] = dict(h2_store_per_kg=5.0)
    s["S_gearing_60"] = dict(fin_gearing=0.60)
    s["S_gearing_80"] = dict(fin_gearing=0.80)
    s["S_diesel_1.10"] = dict(diesel_price_per_l=1.10)
    # above ~1.1 USD/L hydrogen export pays on its own and only offtake limits it: hold offtake at the base volume
    s["S_diesel_1.20_cap16kt"] = dict(diesel_price_per_l=1.20, h2_sale_cap_t=16000.0)
    s["S_diesel_1.00_cap16kt"] = dict(diesel_price_per_l=1.00, h2_sale_cap_t=16000.0)
    for k, v in s.items():
        c[k] = dict(arch=ARCH_PBH, over={**REC, **v})
    # lean hydrogen-reserve plants sized on the five hardest weather years together (2009 alone is not the
    # binding year for them: long poor winters drain the hydrogen store)
    hard = [2005, 2008, 2013, 2022, 2009]
    c["L_lean_cavern_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0}, year=hard)
    c["L_lean_300_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 300.0}, year=hard)
    c["L_lean_cavern_no_sales_robust"] = dict(arch=ARCH_PBH, over={**REC, "h2_store_per_kg": 100.0, "h2_sale_cap_t": 0.0}, year=hard)
    # CSP + hydrogen turbine when 5 % of the energy may be missed (fair test of the tower without the 100 % rule)
    c["D_csp_h2_95pct"] = dict(arch="CSP tower + H2 turbine", over=dict(max_unserved_frac=0.05))
    c["B_pv_battery_95pct"] = dict(arch=ARCH_PB, over=dict(max_unserved_frac=0.05))
    # diesel at the Egyptian pump price, optimiser free to drop the hydrogen loop
    for d in (0.37, 0.60, 1.00, 1.20):
        c[f"S_diesel_{d:.2f}_free"] = dict(arch=ARCH_PBH, over=dict(diesel_price_per_l=d))
    # tower cost at which CSP starts to displace PV + battery
    for m in (0.45, 0.35):
        c[f"E_csp_cost_x{m:.2f}"] = dict(arch=ARCH_FULL, over=dict(**REC, csp_cost_mult=m))
    # ---- value of firmness: PV + battery only, allowing a small share of unserved energy ------------------
    for f in (0.001, 0.005, 0.01, 0.03, 0.05):
        c[f"R_pv_battery_unserved_{f:.3f}"] = dict(arch=ARCH_PB, over=dict(max_unserved_frac=f))
    for f in (0.001, 0.005, 0.01, 0.03, 0.05):
        c[f"R_h2_unserved_{f:.3f}"] = dict(arch=ARCH_PBH, over=dict(max_unserved_frac=f))
    return c


def run_case(name: str, spec: dict) -> dict:
    t0 = time.time()
    A = BASE.with_(**spec.get("over", {}))
    r = M.optimise(A, spec["arch"], spec.get("year", DESIGN_YEAR), lower=spec.get("lower"), fixed=spec.get("fixed"))
    out = dict(name=name, arch=spec["arch"], over=spec.get("over", {}), status=r.get("status"),
               seconds=round(time.time() - t0, 1))
    if "design" in r:
        out.update(design=r["design"].as_dict(), ops=r["annual"], gt_units=r["gt_units"],
                   relaxed_gt_mw=r.get("relaxed_gt_mw"), lp_objective=r["objective"])
        if spec.get("hourly"):
            np.savez_compressed(os.path.join(OUT, name + "_hourly.npz"),
                                **{k: v.astype(np.float32) for k, v in r["hourly"].items()})
    json.dump(out, open(os.path.join(OUT, name + ".json"), "w"), indent=1)
    return out


def run_validation(name: str, year: int, source: str) -> dict:
    spec = cases()[name]
    A = BASE.with_(**spec.get("over", {}))
    d = json.load(open(os.path.join(OUT, name + ".json")))["design"]
    from optimize import Design
    r = M.simulate(A, Design(**d), year, source)
    r["case"] = name
    return r


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 3
    os.makedirs(OUT, exist_ok=True)
    allc = cases()
    core = [k for k in allc if k[0] in "ABCDEF"]
    sens = [k for k in allc if k[0] in "SR"]
    todo = {"core": core, "sens": sens, "all": core + sens}.get(what, [])
    if what == "only":                       # python run_study.py only NAME1,NAME2 [--force]
        todo = [k for k in sys.argv[2].split(",") if k in allc]
    todo = [k for k in todo if not os.path.exists(os.path.join(OUT, k + ".json")) or "--force" in sys.argv]
    if what in ("core", "sens", "all"):
        todo = [k for k in todo if not k.startswith("L_")] + [k for k in todo if k.startswith("L_")]   # slow ones last
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(run_case, k, allc[k]): k for k in todo}
        for f in as_completed(futs):
            try:
                o = f.result()
                d = o.get("design", {})
                print(f"{o['name']:32s} {o['status']} {o['seconds']:6.0f}s  PV {d.get('pv_mwac', 0):6.0f}  "
                      f"BESS {d.get('bess_mwh', 0):6.0f} MWh  ELY {d.get('ely_mw', 0):5.0f}  GT {d.get('gt_mw_iso', 0):4.0f}  "
                      f"obj/MWh {o.get('lp_objective', float('nan')) / 876000.0:6.1f}", flush=True)
            except Exception as e:  # keep the batch going
                print("FAILED", futs[f], repr(e), flush=True)
        if what in ("validate", "all"):
            jobs = [(n, y, "pvgis") for n in VALIDATE for y in YEARS]
            jobs += [(n, y, "nasa") for n in ("F_recommended", "S_store_500", "L_lean_cavern_robust") for y in YEARS]
            path = os.path.join(HERE, "results", "validation.json")
            done = json.load(open(path)) if os.path.exists(path) else []
            seen = {(r["case"], r["year"], r["source"]) for r in done}
            futs = {ex.submit(run_validation, *j): j for j in jobs if j not in seen}
            for f in as_completed(futs):
                try:
                    r = f.result()
                    done.append(r)
                    json.dump(done, open(path, "w"), indent=0)
                    print(f"validate {r['case']:24s} {r['source']} {r['year']}  served {r.get('served_frac', float('nan')):.5f}  "
                          f"short h {r.get('hours_short', float('nan')):.0f}  H2 sold {r.get('h2_sold_t', float('nan')):7.0f} t  "
                          f"GT {r.get('gt_mwh', float('nan')):7.0f} MWh", flush=True)
                except Exception as e:
                    print("FAILED", futs[f], repr(e), flush=True)


if __name__ == "__main__":
    main()
