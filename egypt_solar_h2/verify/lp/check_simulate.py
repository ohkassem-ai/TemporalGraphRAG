"""Item 4: the 'reliability' re-dispatch used by model.simulate(), on the F_recommended design.
usage: check_simulate.py YEAR SOURCE MODE   (MODE: rel | cost | rel_xover)"""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, optimize as O
from params import BASE
import run_study as RS

year, source, mode = int(sys.argv[1]), sys.argv[2], sys.argv[3]
name = sys.argv[4] if len(sys.argv) > 4 else "F_recommended"
spec = RS.cases()[name]
A = BASE.with_(**spec.get("over", {}))
d = O.Design(**json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/%s.json' % name))["design"])
prof = M.profiles(A, year, source)
tech, costs = M.lp_inputs(A)
t0 = time.time()
if mode == "rel":            # exactly what simulate() does
    r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat)
elif mode == "rel_xover":    # same LP, vertex solution
    r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="reliability", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat,
                       solver_opts=dict(crossover="on"))
elif mode == "cost":         # economic dispatch of the fixed design with a hard no-unserved constraint
    r = O.solve_design(prof, tech, costs, fixed=d.as_dict(), objective="cost", h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat)
dt = time.time() - t0
print("== %s %s %d mode %s: status %s in %.0f s" % (name, source, year, mode, r["status"], dt))
if "hourly" in r:
    h, a = r["hourly"], r["annual"]
    ue, gt = h["ue"], h["gt"]
    print("   unserved MWh %.4f  served_frac %.6f  hours_short(>0.05) %d  hours ue>1e-3: %d  >1: %d  >10: %d  >50: %d  max ue %.2f"
          % (ue.sum(), a["served_frac"], a["hours_short"], (ue > 1e-3).sum(), (ue > 1).sum(), (ue > 10).sum(), (ue > 50).sum(), ue.max()))
    print("   h2 sold %.1f t  h2 prod %.1f t  gt_mwh %.1f  gt_hours(>1e-3) %d  gt hours>0.5: %d  >5: %d  gt_starts %d  ely FLH %.0f  bess cycles %.1f  curtailed %.0f"
          % (a["h2_sold_t"], a["h2_prod_t"], a["gt_mwh"], a["gt_hours"], (gt > 0.5).sum(), (gt > 5).sum(), a["gt_starts"], a["ely_hours_fl"], a["bess_cycles"], a["pv_curtailed_mwh"]))
    econ = costs.h2_price_per_t * h["hx"].sum() - costs.gt_vom * gt.sum() - costs.ely_vom * h["el"].sum()
    print("   levelised operating margin (H2 revenue - VOM): %.0f USD/yr = %.2f USD/MWh of firm energy" % (econ, econ / 876000))
    both = np.minimum(h["bc"], h["bd"])
    print("   simultaneous bc&bd energy %.0f MWh; el&gt simultaneous hours %d; hs min %.2f max %.2f; reserve %.2f t"
          % (both.sum(), (np.minimum(h["el"], gt) > 1e-3).sum(), h["hs"].min(), h["hs"].max(), tech.h2_reserve_hours * tech.gt_kg_h2_per_mwh / 1000 * d.gt_mw_iso))
    if ue.sum() > 1:
        idx = np.where(ue > 0.05)[0]
        days = sorted(set((idx // 24).tolist()))
        print("   shortfall days (day of year):", days[:40], "n days", len(days))
        print("   ue values on short hours (rounded):", np.round(ue[idx], 1).tolist()[:80])
    np.savez_compressed("sim_%s_%s_%d_%s.npz" % (name, source, year, mode), **{k: v.astype(np.float32) for k, v in h.items()})
