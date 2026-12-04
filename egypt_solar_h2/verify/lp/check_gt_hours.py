"""Item 5: turbine hours / starts metric (threshold 1e-3 MW) on interior-point solutions versus a vertex solution."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS
allc = RS.cases()
def stats(gt, unit):
    def starts(th): return int(np.sum((gt[1:] > th) & (gt[:-1] <= th)))
    e = gt.sum()
    return ("MWh %.0f | hours >1e-3: %d, >0.5 MW: %d, >10%% unit: %d, >25%% unit: %d | starts @1e-3: %d, @0.5: %d, @25%%: %d | energy below 25%% load: %.1f%%, below 50%%: %.1f%% | EFLH %.0f"
            % (e, (gt > 1e-3).sum(), (gt > 0.5).sum(), (gt > 0.1 * unit).sum(), (gt > 0.25 * unit).sum(), starts(1e-3), starts(0.5), starts(0.25 * unit),
               100 * gt[gt < 0.25 * unit].sum() / max(e, 1e-9), 100 * gt[gt < 0.5 * unit].sum() / max(e, 1e-9), e / unit))
for name in sys.argv[1:]:
    j = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))
    A = BASE.with_(**allc[name].get("over", {}))
    d = O.Design(**j["design"])
    prof = M.profiles(A, 2009); tech, costs = M.lp_inputs(A)
    unit = d.gt_mw_iso
    print("== %s  GT %.0f MW ISO ; stored metrics: gt_hours %.0f, gt_starts %.0f, gt_mwh %.0f" % (name, unit, j["ops"]["gt_hours"], j["ops"]["gt_starts"], j["ops"]["gt_mwh"]))
    for label, so in (("ipm no crossover", {}), ("vertex (crossover)", dict(crossover="on"))):
        t0 = time.time()
        r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat, solver_opts=so, time_limit=240.0)
        if "hourly" not in r:
            print("   %-20s %s (%.0f s)" % (label, r["status"], time.time() - t0)); continue
        print("   %-20s %s  [h2 sold %.0f, ue %.2f, %.0f s]" % (label, stats(r["hourly"]["gt"], unit), r["annual"]["h2_sold_t"], r["annual"]["unserved_mwh"], time.time() - t0), flush=True)
