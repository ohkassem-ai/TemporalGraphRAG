"""Hourly hydrogen sale pattern of the reference design (reads the stored npz only)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, run_study as RS
from params import BASE
C = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
h = {k: v.astype(float) for k, v in np.load(C + 'F_recommended_hourly.npz').items()}
j = json.load(open(C + 'F_recommended.json'))
A = BASE.with_(**RS.cases()['F_recommended']['over'])
tech, costs = M.lp_inputs(A)
print('LP hydrogen price USD/t (levelised):', round(costs.h2_price_per_t, 1), ' = year-1', round(A.h2_price_per_kg*1000, 1), 'x', round(costs.h2_price_per_t/(A.h2_price_per_kg*1000), 4))
print('reserve t:', 8.0*50.0*tech.gt_kg_h2_per_mwh/1000.0, ' store t:', j['design']['h2_store_t'])
hx, hs, el = h['hx'], h['hs'], h['el']
print('annual sold t %.0f ; mean per day %.1f t' % (hx.sum(), hx.sum()/365))
d = hx.reshape(365, 24).sum(1)
print('daily sales t: min %.1f p5 %.1f median %.1f p95 %.1f max %.1f ; days with <5 t: %d' % (d.min(), np.percentile(d, 5), np.median(d), np.percentile(d, 95), d.max(), (d < 5).sum()))
print('hourly sale rate t/h: max %.3f (ely max output %.3f t/h) ; hours with sale > 0.01 t/h: %d' % (hx.max(), j['design']['ely_mw']/tech.ely_kwh_per_kg, (hx > 0.01).sum()))
print('store level t: min %.2f max %.2f mean %.2f' % (hs.min(), hs.max(), hs.mean()))
# sales by hour of day
hod = hx.reshape(365, 24).mean(0)
print('mean sale by hour of day (t/h):', np.round(hod, 2))
print('electrolyser MW by hour of day:', np.round(el.reshape(365, 24).mean(0), 0))
# how much of the electrolyser energy is fed from battery discharge at night (pv == 0)
night = h['pv_avail'] < 1.0
print('electrolyser MWh in hours with no PV: %.0f of %.0f (%.0f %%)' % (el[night].sum(), el.sum(), 100*el[night].sum()/el.sum()))
print('hx - production correlation: sale equals production within 0.05 t/h in %d of 8760 hours' % (np.abs(hx - el/tech.ely_kwh_per_kg) < 0.05).sum())
# tube trailer arithmetic (own engineering knowledge): 0.4-1.0 t per trailer
print('trailer loads per day at 0.4 / 1.0 t per trailer: %.0f / %.0f' % (hx.sum()/365/0.4, hx.sum()/365/1.0))
