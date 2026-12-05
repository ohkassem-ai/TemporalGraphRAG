"""Tariff against one fixed capacity, everything else re-optimised: the battery-size and wind-size curves.

    python sweep.py CASE VARIABLE V1,V2,...      e.g.  python sweep.py W_rg_salt_robust bess_mwh 0,500,1000,1500,2000,3000

For each value the case is re-sized with that capacity fixed, on the same weather years its robust sizing ended
with, so the curve passes through the case's own optimum. Points are design-year results (the last sizing year,
as for the robust cases), not 19-year averages. Writes results/sweeps/<CASE>__<VARIABLE>.json.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import model as M
import run_study as RS
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results", "sweeps")
KEEP = ("pv_avail_mwh", "pv_used_mwh", "wind_avail_mwh", "wind_used_mwh", "bess_cycles", "ely_mwh", "ely_hours_fl",
        "h2_prod_t", "h2_to_gt_t", "h2_sold_t", "gt_hours", "gt_mwh", "fuel_bought_t", "unserved_mwh")


def point(job):
    name, var, val = job
    spec = RS.cases()[name]
    A = BASE.with_(**spec.get("over", {}))
    stored = json.load(open(os.path.join(RS.OUT, name + ".json")))
    years = stored.get("robust_years") or [RS.DESIGN_YEAR]
    fixed = {**(spec.get("fixed") or {}), var: float(val)}
    if var == "bess_mwh" and val == 0:
        fixed["bess_mw"] = 0.0
    t0 = time.time()
    r = M.optimise(A, spec["arch"], years if len(years) > 1 else years[0], fixed=fixed, lower=spec.get("lower"))
    if "design" not in r:
        return dict(value=val, status=r.get("status"))
    f = M.financials(A, r["design"], r["annual"])
    return dict(value=val, status=r["status"], seconds=round(time.time() - t0), design=r["design"].as_dict(),
                ops={k: r["annual"].get(k, 0.0) for k in KEEP}, tariff=f["tariff_for_equity_hurdle"], lcoe=f["lcoe"],
                capex_total=f["capex_total"], capex=f["capex"], lp_objective=r["objective"])


def main():
    name, var = sys.argv[1], sys.argv[2]
    vals = [float(x) for x in sys.argv[3].split(",")]
    os.makedirs(OUT, exist_ok=True)
    with ProcessPoolExecutor(int(os.environ.get("WORKERS", "3"))) as ex:
        pts = list(ex.map(point, [(name, var, v) for v in vals]))
    stored = json.load(open(os.path.join(RS.OUT, name + ".json")))
    out = dict(case=name, variable=var, design_sig=RS.design_sig(name), years=stored.get("robust_years"),
               optimum=dict(value=stored["design"][var], lp_objective=stored.get("lp_objective")), points=pts)
    json.dump(out, open(os.path.join(OUT, f"{name}__{var}.json"), "w"), indent=1)
    for p in pts:
        print(f"{name} {var}={p['value']:.0f}  tariff {p.get('tariff', float('nan')):.1f}  "
              f"{ {k: round(v) for k, v in p.get('design', {}).items() if v} }", flush=True)


if __name__ == "__main__":
    main()
