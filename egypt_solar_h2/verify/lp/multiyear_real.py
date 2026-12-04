"""Scenario years chained end-to-end (as coded) versus each scenario year closing its own storage balance.
Lean cavern plant (H2 store 100 USD/kg, one LM6000, 8 h reserve), designed on two weather years together.
usage: multiyear_real.py Y1 Y2"""
import sys, json, time, types
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS

years = [int(a) for a in sys.argv[1:3]]
src = open('/home/user/TemporalGraphRAG/egypt_solar_h2/optimize.py').read()
assert src.count("nxt = (t + 1) % T") == 1
OP = types.ModuleType("optimize_peryear"); sys.modules["optimize_peryear"] = OP
exec(compile(src.replace("nxt = (t + 1) % T", "nxt = (t // 8760) * 8760 + (t + 1) % 8760   # every scenario year is cyclic on its own"), "optimize_peryear", "exec"), OP.__dict__)

A = BASE.with_(**{**RS.REC, "h2_store_per_kg": 100.0})
prof = M.profiles(A, years); tech, costs = M.lp_inputs(A)
fx = {k: 0.0 for k in M.ARCHITECTURES[RS.ARCH_PBH]}; fx["heater_mw"] = 0.0; fx["gt_mw_iso"] = A.gt_units * A.gt_unit_mw_iso
w = M.scenario_weights(years)
out = {}
for label, mod in (("chained (as coded)", O), ("per-year cyclic", OP)):
    t0 = time.time()
    p2 = mod.Profiles(**prof.__dict__); t2 = mod.Tech(**tech.__dict__); c2 = mod.Costs(**costs.__dict__)
    r = mod.solve_design(p2, t2, c2, fixed=fx, upper={"pv_mwac": A.pv_max_mwac}, weights=w, h2_sale_cap_t=A.h2_sale_cap_t)
    print("== %s: %s in %.0f s" % (label, r["status"], time.time() - t0), flush=True)
    if "design" not in r:
        continue
    d = r["design"]
    hs = r["hourly"]["hs"]
    print("   obj %.0f = %.2f USD/MWh | PV %.1f  BESS %.1f MW / %.1f MWh  ely %.1f  store %.1f t | store level at the start of each scenario year: %s t ; end of each: %s t"
          % (r["objective"], r["objective"] / 876000, d.pv_mwac, d.bess_mw, d.bess_mwh, d.ely_mw, d.h2_store_t,
             [round(float(hs[a]), 1) for a in range(0, len(hs), 8760)], [round(float(hs[(a + 8760) % len(hs)]), 1) for a in range(0, len(hs), 8760)]))
    for i, y in enumerate(years):
        py = r["per_year"][i]
        print("   in-LP year %d: h2 made %.0f t, to GT %.0f t, sold %.0f t  -> net inventory change %.0f t ; GT %.0f MWh" % (y, py["h2_prod_t"], py["h2_to_gt_t"], py["h2_sold_t"], py["h2_prod_t"] - py["h2_to_gt_t"] - py["h2_sold_t"], py["gt_mwh"]))
    # stand-alone re-dispatch of each design year with model.simulate() (single year, cyclic)
    for y in years:
        s = M.simulate(A, O.Design(**d.as_dict()), y)
        print("   stand-alone re-dispatch %d: %s unserved %.0f MWh (%.3f %%), hours short %s, GT %.0f MWh" % (y, s.get("status"), s.get("unserved_mwh", float("nan")), 100 * s.get("unserved_mwh", float("nan")) / 876000, s.get("hours_short"), s.get("gt_mwh", float("nan"))), flush=True)
    out[label] = dict(design=d.as_dict(), objective=r["objective"])
json.dump(out, open("multiyear_real_%d_%d.json" % tuple(years), "w"), indent=1)
if len(out) == 2:
    a, b = out["chained (as coded)"]["objective"], out["per-year cyclic"]["objective"]
    print("cost understated by chaining: %.2f %% (%.2f USD/MWh)" % (100 * (b / a - 1), (b - a) / 876000))
