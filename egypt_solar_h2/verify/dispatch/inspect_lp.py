"""Inspect the perfect-foresight LP hourly solution for things a real plant could not do."""
import json, sys, math
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
BASE_DIR = '/home/user/TemporalGraphRAG/egypt_solar_h2'
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
h = dict(np.load(f'{BASE_DIR}/results/cases/{name}_hourly.npz'))
case = json.load(open(f'{BASE_DIR}/results/cases/{name}.json'))
d = case['design']
print({k: (v.shape, float(v.min()), float(v.max()), float(v.sum())) for k, v in h.items() if v.max() > 0})
T = 8760
bc, bd, be, el, hs, gt, hx, pv, pva, load = (h[k].astype(float) for k in ('bc','bd','be','el','hs','gt','hx','pv','pv_avail','load'))
print('design', {k: round(v, 2) for k, v in d.items() if v})
# simultaneous charge/discharge
sim = np.minimum(bc, bd)
print('simultaneous charge+discharge: hours >1 MW', int((sim > 1).sum()), 'energy through min(bc,bd) MWh', sim.sum())
print('  hours >0.1 MW', int((sim > 0.1).sum()))
# SOC
print('be min %.1f max %.1f  cap %.1f; hours at <1%%: %d ; hours at >99%%: %d' % (be.min(), be.max(), d['bess_mwh'], (be < 0.01*d['bess_mwh']).sum(), (be > 0.99*d['bess_mwh']).sum()))
print('be[0] (start of year, cyclic) %.1f' % be[0])
# electrolyser
E = d['ely_mw']
print('ely: hours at >99%% %d, hours at <1%% %d, hours between 1 and 10%% %d, between 10 and 20%% %d, between 20 and 99%% %d' % (
    (el > 0.99*E).sum(), (el < 0.01*E).sum(), ((el >= 0.01*E) & (el < 0.10*E)).sum(), ((el >= 0.10*E) & (el < 0.2*E)).sum(), ((el >= 0.2*E) & (el <= 0.99*E)).sum()))
del_ = np.abs(np.diff(el))
print('ely ramps: hours with |d el| > 10%% of rating: %d ; >50%%: %d ; on/off transitions (cross 1%%): %d' % ((del_ > 0.1*E).sum(), (del_ > 0.5*E).sum(),
      int(np.sum((el[1:] > 0.01*E) != (el[:-1] > 0.01*E)))))
hod = np.arange(T) % 24
night = pva < 1.0
print('ely energy at night (pv_avail<1 MW) MWh: %.0f of %.0f (%.1f%%)' % (el[night].sum(), el.sum(), 100*el[night].sum()/el.sum()))
# ely fed while battery discharging
print('ely energy in hours where bd>bc: %.0f MWh' % el[bd > bc + 1e-3].sum())
# H2
print('hs min %.2f max %.2f store %.2f reserve %.2f' % (hs.min(), hs.max(), d['h2_store_t'], 8*50*1000/(33.33*0.375)/1000))
print('hx: max t/h %.2f, mean t/h %.2f, hours with hx>0.01: %d ; hours hx > 1.05*ely max production: %d' % (hx.max(), hx.mean(), (hx > 0.01).sum(), (hx > 1.05*E/49.246).sum()))
day = np.arange(T) // 24
hx_d = np.bincount(day, hx)
print('daily H2 sales t: min %.1f p5 %.1f median %.1f max %.1f' % (hx_d.min(), np.percentile(hx_d, 5), np.median(hx_d), hx_d.max()))
print('days with sales < 10 t:', int((hx_d < 10).sum()), ' <1 t:', int((hx_d < 1).sum()))
# GT
on = gt > 1e-3
print('gt hours', on.sum(), 'MWh', gt.sum(), 'values:', np.round(gt[on], 1), 'at hours', np.where(on)[0], 'hod', hod[on], 'doy', day[on])
# balance check
comp = 1.4/(49/0.995)
res = pv + bd + gt + h['ue'] - bc - el*(1+comp) - load
print('balance residual max abs', np.abs(res).max())
# tightest periods: lowest SOC days
idx = np.argsort(be)[:10]
print('lowest SOC hours (idx, doy, hod, be):', [(int(i), int(day[i]), int(hod[i]), round(be[i], 1)) for i in idx])
# daily PV availability
pv_d = np.bincount(day, pva)
print('daily PV avail MWh: min %.0f (doy %d) p1 %.0f p5 %.0f median %.0f' % (pv_d.min(), pv_d.argmin(), np.percentile(pv_d, 1), np.percentile(pv_d, 5), np.median(pv_d)))
worst = np.argsort(pv_d)[:12]
print('worst PV days (doy, MWh):', [(int(i), int(pv_d[i])) for i in sorted(worst)])
# curtailment
cur = pva - pv
print('curtail MWh %.0f, hours >1MW %d' % (cur.sum(), (cur > 1).sum()))
# battery throughput and C-rate
print('max bc %.1f max bd %.1f (PCS %.1f); max (bc+bd) %.1f' % (bc.max(), bd.max(), d['bess_mw'], (bc+bd).max()))
# foresight signature: electrolyser idled while battery is not empty and curtailment is zero => waiting for future need
idle_wait = (el < 0.5*E) & (be > 0.2*d['bess_mwh'])
print('hours ely <50%% while SOC >20%%: %d' % idle_wait.sum())
# how far ahead does LP begin withholding? find ely-off episodes
off = el < 0.01*E
starts = np.where(off[1:] & ~off[:-1])[0] + 1
ends = np.where(~off[1:] & off[:-1])[0] + 1
print('number of ely-off episodes', len(starts))
runs = []
i = 0
cur_s = None
for t in range(T):
    if off[t] and cur_s is None: cur_s = t
    if (not off[t]) and cur_s is not None:
        runs.append((cur_s, t - cur_s)); cur_s = None
if cur_s is not None: runs.append((cur_s, T - cur_s))
runs.sort(key=lambda r: -r[1])
print('longest ely-off runs (start doy, hod, hours):', [(r[0]//24, r[0] % 24, r[1]) for r in runs[:12]])
