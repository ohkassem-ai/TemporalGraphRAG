"""Re-dispatch every stored design with the CURRENT code/params (reliability objective, about 3 s each) and compare with the
stored annual results: detects stale result files and confirms that each stored design is feasible (no unserved energy)."""
import sys, json, glob, os, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
allc = RS.cases()
ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
only = sys.argv[1:]
print("%-30s %-8s %9s %9s | %9s %9s | %8s %8s | %10s %10s %7s" % ("case", "status", "ue_MWh", "h_short", "h2 store", "h2 redisp", "gt store", "gt redisp", "obj stored", "obj recomputed", "diff%"))
for f in sorted(glob.glob(ROOT + "*.json")):
    j = json.load(open(f)); name = j["name"]
    if only and name not in only: continue
    if "design" not in j or name not in allc: continue
    spec = allc[name]; over = spec.get("over", {})
    if over.get("max_unserved_frac", 0) > 0: continue
    A = BASE.with_(**over)
    d = O.Design(**j["design"])
    t0 = time.time()
    r = M.simulate(A, d, RS.DESIGN_YEAR)
    if "h2_sold_t" not in r:
        print("%-30s %s" % (name, r["status"])); continue
    tech, costs = M.lp_inputs(A)
    dd = d.as_dict()
    obj = sum(costs.cap[k] * dd[k] for k in O.CAP_KEYS) + costs.gt_vom * r["gt_mwh"] + costs.pb_vom * r["csp_e_mwh"] + costs.ely_vom * r["ely_mwh"] - costs.h2_price_per_t * r["h2_sold_t"]
    o = j["ops"]
    print("%-30s %-8s %9.2f %9.0f | %9.1f %9.1f | %8.1f %8.1f | %10.0f %10.0f %7.3f  (%.0f s)" % (name, r["status"], r["unserved_mwh"], r["hours_short"], o["h2_sold_t"], r["h2_sold_t"],
          o["gt_mwh"], r["gt_mwh"], j["lp_objective"], obj, 100 * (obj / j["lp_objective"] - 1), time.time() - t0), flush=True)
