import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
name, year, mode = sys.argv[1], int(sys.argv[2]), sys.argv[3]
A = BASE.with_(**RS.cases()[name].get("over", {}))
d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
prof = M.profiles(A, year); tech, costs = M.lp_inputs(A)
tech = replace(tech, h2_reserve_hours=0.0)       # as model.simulate() does now
so = {"ipm": {}, "verbose": {}, "xover": dict(crossover="on"), "simplex": dict(solver="simplex"),
      "bessvom": {}}[mode]
if mode == "bessvom":
    costs = replace(costs, bess_vom=0.01)
t0 = time.time()
r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat,
                   solver_opts=so, verbose=(mode == "verbose"), time_limit=300.0)
print("== %s %d mode %s -> %s in %.0f s" % (name, year, mode, r["status"], time.time() - t0))
if "annual" in r:
    a = r["annual"]
    print("   unserved %.3f MWh, hours_short %d, gt_mwh %.1f, gt_hours %d, h2 sold %.1f, ely_mwh %.0f" % (a["unserved_mwh"], a["hours_short"], a["gt_mwh"], a["gt_hours"], a["h2_sold_t"], a["ely_mwh"]))
