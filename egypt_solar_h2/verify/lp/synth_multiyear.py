"""Two 8,760-h scenario years back to back (weights 0.75 / 0.25): PV 12 h on / 12 h off, cf 1.0 in year 1 and 0.8 in year 2."""
import sys, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import optimize as O, model as M

def check(label, got, want, rtol=3e-4, atol=1e-2):
    print("   %-58s got %14.4f  hand %14.4f  %s" % (label, got, want, "ok" if abs(got - want) <= atol + rtol * abs(want) else "<<<<< MISMATCH"))

T = 8760
day = ((np.arange(T) % 24) < 12).astype(float)
cf = np.concatenate([day * 1.0, day * 0.8])
prof = O.Profiles(pv_cf=cf, csp_q=np.zeros(2 * T), t_amb=np.full(2 * T, 25.0), load=np.full(2 * T, 100.0), gt_avail=np.ones(2 * T), pb_eff=np.full(2 * T, 0.4))
w = M.scenario_weights([2001, 2002], probs=[3, 1])
print("weights: sum %.1f, year-1 weight %.3f, year-2 weight %.3f" % (w.sum(), w[0], w[-1]))
ec = ed = np.sqrt(0.86); comp = 2.0 / 49.0
tech = O.Tech(ely_kwh_per_kg=49.0, h2_comp_kwh_per_kg=2.0, gt_kg_h2_per_mwh=80.0, bess_eta_c=ec, bess_eta_d=ed, bess_self_discharge_per_h=0.0, bess_min_hours=1.0)
zero = {k: 0.0 for k in ("csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw", "gt_mw_iso")}
bc = 100 / 0.86; e = 1200 / ed; pvc = (100 + bc) / 0.8
el = (pvc - 100 - bc) / (1 + comp); h2y1 = el * 4380 / 49.0
# (i) store expensive -> no carry-over between the scenario years
costs = O.Costs(cap=dict(pv_mwac=100000.0, bess_mw=30000.0, bess_mwh=20000.0, ely_mw=1000.0, h2_store_t=1e6), h2_price_per_t=100.0)
t0 = time.time()
r = O.solve_design(prof, tech, costs, fixed=zero, weights=w) if len(sys.argv) < 2 else None
d = r["design"]
print("(i) expensive store:", r["status"], "%.0f s" % (time.time() - t0))
check("pv_mwac (sized by the weak year)", d.pv_mwac, pvc); check("bess_mw", d.bess_mw, bc); check("bess_mwh", d.bess_mwh, e); check("ely_mw", d.ely_mw, el)
check("H2 sold year 1", r["per_year"][0]["h2_sold_t"], h2y1); check("H2 sold year 2", r["per_year"][1]["h2_sold_t"], 0.0)
check("objective = capacity + 0.75 x year-1 revenue", r["objective"], 100000 * pvc + 30000 * bc + 20000 * e + 1000 * el - 0.75 * 100 * h2y1, rtol=1e-5)
check("res['annual'] H2 sold (= LAST year, not the expectation %.0f)" % (0.75 * h2y1), r["annual"]["h2_sold_t"], 0.0)
# (ii) free store and a 3,000 t/yr offtake cap: hydrogen made in scenario year 1 is sold in scenario year 2
costs2 = O.Costs(cap=dict(pv_mwac=100000.0, bess_mw=30000.0, bess_mwh=20000.0, ely_mw=1000.0, h2_store_t=1.0), h2_price_per_t=100.0)
r = O.solve_design(prof, tech, costs2, fixed={**zero, "pv_mwac": pvc * 1.001, "bess_mw": bc * 1.001, "bess_mwh": e * 1.001}, weights=w, h2_sale_cap_t=3000.0)
print("(ii) store at 1 $/t-yr, 3,000 t/yr cap:", r["status"])
check("H2 sold year 1 (cap)", r["per_year"][0]["h2_sold_t"], 3000.0)
print("   H2 produced year 1 %.1f t, year 2 %.1f t ; H2 SOLD in year 2 %.1f t  (physically year 2 has no surplus: hand value if scenarios were independent = 0)"
      % (r["per_year"][0]["h2_prod_t"], r["per_year"][1]["h2_prod_t"], r["per_year"][1]["h2_sold_t"]))
print("   store size %.1f t ; inventory at the year boundary (hour 8760) %.1f t" % (r["design"].h2_store_t, r["hourly"]["hs"][8760]))
