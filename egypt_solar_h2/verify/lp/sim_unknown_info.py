"""What does HiGHS actually hold when solve_design() discards an 'Unknown' re-dispatch? (F_no_h2_sales, 2006)"""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np, scipy.sparse as sp, highspy
import model as M, optimize as O
from params import BASE
import run_study as RS
name, year = sys.argv[1], int(sys.argv[2])
A = BASE.with_(**RS.cases()[name].get("over", {}))
d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
prof = M.profiles(A, year); tech, costs = M.lp_inputs(A); tech = replace(tech, h2_reserve_hours=0.0)
captured = {}
orig = O.LP.solve
def solve(self, time_limit=900.0, verbose=False, solver="ipm", crossover="off", obj_scale=1e-6):
    Am = sp.csc_matrix((np.concatenate(self.rows_v), (np.concatenate(self.rows_i), np.concatenate(self.rows_j))), shape=(self.m, self.n))
    h = highspy.Highs(); h.setOptionValue("output_flag", False)
    h.setOptionValue("solver", solver); h.setOptionValue("run_crossover", crossover); h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("primal_feasibility_tolerance", 1e-6); h.setOptionValue("dual_feasibility_tolerance", 1e-6); h.setOptionValue("ipm_optimality_tolerance", 1e-7)
    lp = highspy.HighsLp(); lp.num_col_, lp.num_row_ = self.n, self.m
    lp.col_cost_ = np.concatenate(self.c) * obj_scale
    lp.col_lower_, lp.col_upper_ = np.concatenate(self.lb), np.concatenate(self.ub)
    lp.row_lower_, lp.row_upper_ = np.concatenate(self.rlo), np.concatenate(self.rhi)
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = Am.indptr, Am.indices, Am.data
    h.passModel(lp); h.run()
    info = h.getInfo()
    captured.update(status=h.modelStatusToString(h.getModelStatus()), primal_status=info.primal_solution_status, dual_status=info.dual_solution_status,
                    max_pinf=info.max_primal_infeasibility, max_dinf=info.max_dual_infeasibility, obj=info.objective_function_value,
                    x=np.array(h.getSolution().col_value), names=dict(self.names))
    return captured["status"], captured["x"], info.objective_function_value / obj_scale
O.LP.solve = solve
r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t)
x, nm = captured["x"], captured["names"]
print("status %s | primal solution status %s (2 = feasible) | dual status %s | max primal infeas %.2e | max dual infeas %.2e | objective %.4f"
      % (captured["status"], captured["primal_status"], captured["dual_status"], captured["max_pinf"], captured["max_dinf"], captured["obj"]))
print("discarded solution: unserved %.4f MWh, gt %.1f MWh, el %.0f MWh, hx %.3f t" % (x[nm["ue"]].sum(), x[nm["gt"]].sum(), x[nm["el"]].sum(), x[nm["hx"]].sum()))
