import sys, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import optimize as O, model as M
T = 8760
day = ((np.arange(T) % 24) < 12).astype(float)
cf = np.concatenate([day * 1.0, day * 0.8])
prof = O.Profiles(pv_cf=cf, csp_q=np.zeros(2 * T), t_amb=np.full(2 * T, 25.0), load=np.full(2 * T, 100.0), gt_avail=np.ones(2 * T), pb_eff=np.full(2 * T, 0.4))
w = M.scenario_weights([2001, 2002], probs=[3, 1])
ec = ed = np.sqrt(0.86); comp = 2.0 / 49.0
tech = O.Tech(ely_kwh_per_kg=49.0, h2_comp_kwh_per_kg=2.0, gt_kg_h2_per_mwh=80.0, bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=0.0, bess_min_hours=1.0)
zero = {k: 0.0 for k in ("csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw", "gt_mw_iso")}
bc = 100 / 0.86; e = 1200 / ed; pvc = (100 + bc) / 0.8
el = (pvc - 100 - bc) / (1 + comp); h2y1 = el * 4380 / 49.0
mode = sys.argv[1]
costs2 = O.Costs(cap=dict(pv_mwac=100000.0, bess_mw=30000.0, bess_mwh=20000.0, ely_mw=1000.0, h2_store_t=10.0), h2_price_per_t=100.0)
so = dict(crossover="on") if mode == "xover" else (dict(solver="simplex") if mode == "simplex" else {})
t0 = time.time()
r = O.solve_design(prof, tech, costs2, fixed=zero, weights=w, h2_sale_cap_t=3000.0, solver_opts=so, verbose=(mode == "verbose"))
print("(ii) store at 10 $/t-yr, 3,000 t/yr offtake cap, free sizing, mode %s: %s  %.0f s" % (mode, r["status"], time.time() - t0))
if "per_year" in r:
    d = r["design"]
    print("   PV %.2f (hand %.2f)  ely %.2f  store %.1f t" % (d.pv_mwac, pvc, d.ely_mw, d.h2_store_t))
    print("   H2 produced: year 1 %.1f t, year 2 %.1f t ; H2 sold: year 1 %.1f t, year 2 %.1f t (year 2 has no surplus of its own)"
          % (r["per_year"][0]["h2_prod_t"], r["per_year"][1]["h2_prod_t"], r["per_year"][0]["h2_sold_t"], r["per_year"][1]["h2_sold_t"]))
    print("   inventory at the scenario boundary (hour 8760): %.1f t ; at hour 0: %.1f t" % (r["hourly"]["hs"][8760], r["hourly"]["hs"][0]))
