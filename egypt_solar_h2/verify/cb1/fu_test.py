"""Quick check of the no-curtailment rule on one weather year: PV fully used in sizing, no same-hour battery
charge and discharge, where the surplus goes, and what a re-dispatch on another year leaves unused."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import model as M          # noqa: E402
import run_study as RS     # noqa: E402

C = RS.cases()
for name in sys.argv[1:] or ["U_diesel_gx_robust", "U_diesel_h2_robust"]:
    spec = C[name]
    A = RS.case_assumptions(name)
    res = M.optimise(A, spec["arch"], 2009, fixed=spec.get("fixed"))
    if "design" not in res:
        print(name, "status", res.get("status")); continue
    d, h = res["design"], res["hourly"]
    cur = h["pv_avail"] - h["pv"] + (h["wind_avail"] - h["wind"] if "wind_avail" in h else 0.0)
    both = int(((h["bc"] > 1e-3) & (h["bd"] > 1e-3)).sum())
    print(f"{name}: status {res.get('status')} obj {res['objective'] / 876000:.2f}/MWh polished {res.get('polished')}")
    print(f"  design PV {d.pv_mwac:.0f} wind {d.wind_mw:.0f} bess {d.bess_mw:.0f} MW/{d.bess_mwh:.0f} MWh ely {d.ely_mw:.1f} "
          f"store {d.h2_store_t:.0f} t export {d.grid_x_mw:.0f} MW")
    print(f"  curtailed {cur.sum():.1f} MWh of {h['pv_avail'].sum() / 1e3:.0f} GWh; hours with charge+discharge {both}")
    print(f"  export {h['gx'].sum() / 1e3:.0f} GWh; electrolyser {h['el'].sum() / 1e3:.0f} GWh; battery charge {h['bc'].sum() / 1e3:.0f} GWh")
    s = M.simulate(A, d, 2010, keep_reserve=True)
    print(f"  re-dispatch 2010: status {s.get('status')} unserved {s.get('unserved_mwh', 0):.1f} MWh "
          f"curtailed {s.get('pv_curtailed_mwh', 0) + s.get('wind_curtailed_mwh', 0):.0f} MWh "
          f"of {s.get('pv_avail_mwh', 0) / 1e3:.0f} GWh")
