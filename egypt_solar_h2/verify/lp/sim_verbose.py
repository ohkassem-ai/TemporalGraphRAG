import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
year, source, name = int(sys.argv[1]), sys.argv[2], sys.argv[3]
spec = RS.cases()[name]
A = BASE.with_(**spec.get("over", {}))
d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
prof = M.profiles(A, year, source)
tech, costs = M.lp_inputs(A)
r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat, verbose=True)
print("STATUS", r["status"])
