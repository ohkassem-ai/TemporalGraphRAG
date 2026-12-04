"""Unserved-energy allowance in the cost objective: is ue[t] kept below the load, and what does the allowance buy?
B-type plant (PV + battery only), design year 2009."""
import sys, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE

frac = float(sys.argv[1]) if len(sys.argv) > 1 else 0.05
arch = sys.argv[2] if len(sys.argv) > 2 else "PV + battery (no H2)"
A = BASE.with_(max_unserved_frac=frac)
prof = M.profiles(A, 2009)
tech, costs = M.lp_inputs(A)
fx = {k: 0.0 for k in M.ARCHITECTURES[arch]}; fx["heater_mw"] = 0.0
if "gt_mw_iso" not in fx:
    fx["gt_mw_iso"] = 0.0          # C-type plant, no turbine (one LP instead of three)
orig_var = O.LP.var
def run(bound):
    def var(self, name, size=1, lb=0.0, ub=np.inf, cost=0.0):
        if name == "ue" and bound:
            ub = prof.load.copy()
        return orig_var(self, name, size, lb, ub, cost)
    O.LP.var = var
    t0 = time.time()
    r = O.solve_design(prof, tech, costs, fixed=fx, upper={"pv_mwac": A.pv_max_mwac}, max_unserved_frac=frac)
    O.LP.var = orig_var
    d, a, ue = r["design"], r["annual"], r["hourly"]["ue"]
    print("ue<=load bound %-5s: obj %.0f (%.2f /MWh load, %.2f /MWh served)  PV %.1f  BESS %.1f MW / %.1f MWh  ely %.1f | ue %.0f MWh (cap %.0f)  max ue %.1f MW  hours ue>load+0.01: %d  energy above load %.0f MWh  hours_short %d  h2 sold %.0f  [%.0f s]"
          % (bound, r["objective"], r["objective"] / 876000, r["objective"] / (876000 - a["unserved_mwh"]), d.pv_mwac, d.bess_mw, d.bess_mwh, d.ely_mw,
             ue.sum(), frac * 876000, ue.max(), (ue > prof.load + 0.01).sum(), np.clip(ue - prof.load, 0, None).sum(), a["hours_short"], a["h2_sold_t"], time.time() - t0))
    return r
print("max_unserved_frac", frac, arch)
r0 = run(False); r1 = run(True)
print("objective change from bounding ue by the load: %.3f %%" % (100 * (r1["objective"] / r0["objective"] - 1)))
