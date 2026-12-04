import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np, pandas as pd
import model as M, solar_resource as R
from params import BASE
A = BASE
prof = M.profiles(A, 2009)
w = R.load_weather("pvgis")
gap = R.year_slice(w["gap"].astype(float), 2009)
daily = prof.pv_cf.reshape(365, 24).sum(1)
gapd = gap.reshape(365, 24).sum(1)
print("2009 daily PV yield (MWh per MWac): mean %.2f  min %.2f  p1 %.2f  p5 %.2f" % (daily.mean(), daily.min(), np.percentile(daily, 1), np.percentile(daily, 5)))
order = np.argsort(daily)[:12]
print("lowest days (doy, yield, repaired gap hours):", [(int(i), round(float(daily[i]), 2), int(gapd[i])) for i in order])
print("days 120-132:", [(int(i), round(float(daily[i]), 2), int(gapd[i])) for i in range(120, 133)])
print("total repaired gap hours in 2009:", int(gap.sum()), " days with gaps:", int((gapd > 0).sum()))
h = np.load('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/F_recommended_hourly.npz')
be = h["be"].astype(float); cap = be.max()
dmin = be.reshape(365, 24).min(1)
print("F_recommended: days with battery emptied (<1%% of capacity): %d ; days with min SOC < 5%%: %d" % ((dmin < 0.01 * cap).sum(), (dmin < 0.05 * cap).sum()))
el = h["el"].astype(float).reshape(365, 24).sum(1)
print("days with electrolyser energy < 10 %% of full-day: %d ; doy list: %s" % ((el < 0.1 * 24 * h["el"].max()).sum(), np.where(el < 0.1 * 24 * h["el"].max())[0].tolist()))
# all years: worst 3-day and 5-day PV yields
pv = R.pv_profile(w, dc_ac_ratio=A.pv_dc_ac)
rows = []
for y in range(2005, 2024):
    d = R.year_slice(pv, y).reshape(365, 24).sum(1)
    g = R.year_slice(w["gap"].astype(float), y).reshape(365, 24).sum(1)
    r3 = np.convolve(d, np.ones(3), "valid"); r5 = np.convolve(d, np.ones(5), "valid")
    rows.append((y, d.sum(), d.min(), int(np.argmin(d)), r3.min() / 3, int(np.argmin(r3)), r5.min() / 5, int(np.argmin(r5)), int(g.sum())))
print("year  annual  minday(doy)  worst3d-avg(doy)  worst5d-avg(doy)  gap hours")
for r in rows:
    print("%d  %6.0f  %5.2f (%3d)  %5.2f (%3d)  %5.2f (%3d)  %4d" % r)
