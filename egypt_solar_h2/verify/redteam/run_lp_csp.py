"""Red-team solve 3: full hybrid, tower at Chinese cost (x0.58), hydrogen only worth Egyptian pump-price parity
(diesel 0.37 USD/L -> 1.24 USD/kg; the optimiser sells none at that price). One LP: turbine fixed at one unit.
Same inputs as model.optimise(); only the HiGHS crossover option is 'choose' because the first attempt
(h2_sale_cap_t=0, IPM without crossover) ended with status Unknown."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
name = 'RT3_csp_china_pump_parity'
A = BASE.with_(gt_units=1, h2_reserve_hours=8.0, csp_cost_mult=0.58, diesel_price_per_l=0.37)
prof = M.profiles(A, 2009)
tech, costs = M.lp_inputs(A)
t0 = time.time()
r = O.solve_design(prof, tech, costs, fixed={'heater_mw': 0.0, 'gt_mw_iso': 50.0}, upper={'pv_mwac': A.pv_max_mwac},
                   max_unserved_frac=0.0, time_limit=1500.0, solver_opts=dict(crossover='choose'))
out = dict(name=name, status=r.get('status'), seconds=round(time.time() - t0, 1))
if 'design' in r:
    f = M.financials(A, r['design'], r['annual'])
    out.update(design=r['design'].as_dict(), ops=r['annual'], lp_objective=r['objective'], tariff=f['tariff_for_equity_hurdle'],
               lcoe=f['lcoe'], capex=f['capex_total'], capex_parts=f['capex'])
json.dump(out, open(name + '.json', 'w'), indent=1, default=float)
print(name, out['status'], out['seconds'], 's', {k: round(v, 1) for k, v in out.get('design', {}).items()}, 'tariff', out.get('tariff'), flush=True)
