"""Reported battery cycles / curtailment versus the same dispatch with a 0.01 $/MWh battery throughput cost (removes pointless
simultaneous charge+discharge; economics unchanged)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
for name in sys.argv[1:]:
    j = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = O.Design(**j["design"]); prof = M.profiles(A, 2009); tech, costs = M.lp_inputs(A)
    r = O.solve_design(prof, tech, replace(costs, bess_vom=0.01), fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t,
                       solver_opts=dict(crossover="on"))
    a, o = r["annual"], j["ops"]
    print("%-24s stored: cycles %.0f, discharge %.0f MWh, curtailed %.0f MWh (%.1f %% of available), pv_used %.0f | clean: cycles %.0f, discharge %.0f, curtailed %.0f (%.1f %%), pv_used %.0f | h2 sold %.0f vs %.0f, gt %.0f vs %.0f, ue %.2f"
          % (name, o["bess_cycles"], o["bess_discharge_mwh"], o["pv_curtailed_mwh"], 100 * o["pv_curtailed_mwh"] / o["pv_avail_mwh"], o["pv_used_mwh"],
             a["bess_cycles"], a["bess_discharge_mwh"], a["pv_curtailed_mwh"], 100 * a["pv_curtailed_mwh"] / a["pv_avail_mwh"], a["pv_used_mwh"],
             o["h2_sold_t"], a["h2_sold_t"], o["gt_mwh"], a["gt_mwh"], a["unserved_mwh"]), flush=True)
