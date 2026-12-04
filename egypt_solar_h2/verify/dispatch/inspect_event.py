import json, sys
import numpy as np, pandas as pd
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
BASE_DIR = '/home/user/TemporalGraphRAG/egypt_solar_h2'
h = dict(np.load(f'{BASE_DIR}/results/cases/F_recommended_hourly.npz'))
T = 8760
np.set_printoptions(linewidth=250, suppress=True)
print('hour doy hod  pv_av   pv    bc    bd    be     el    gt    hs    hx')
for t in range(123*24+12, 130*24+12):
    print('%5d %3d %2d %6.0f %6.0f %6.0f %6.0f %7.0f %6.1f %5.1f %5.1f %5.2f' % (t, t//24, t%24, h['pv_avail'][t], h['pv'][t], h['bc'][t], h['bd'][t], h['be'][t], h['el'][t], h['gt'][t], h['hs'][t], h['hx'][t]))
# simultaneous charge/discharge vs curtailment
sim = np.minimum(h['bc'], h['bd']); cur = h['pv_avail'] - h['pv']
m = sim > 1
print('sim hours', m.sum(), 'of which curtailing >1 MW', (m & (cur > 1)).sum(), ' sim hours w/o curtailment', (m & (cur <= 1)).sum(), 'sim MWh w/o curtailment', sim[m & (cur <= 1)].sum())
print('sim by hod', np.bincount(np.arange(T)[m] % 24, minlength=24))
# is the sim in no-curtailment hours during full battery or el at max?
mm = m & (cur <= 1)
print('in those: el at max frac', (h['el'][mm] > 0.99*h['el'].max()).mean(), 'be mean', h['be'][mm].mean(), 'pv_avail mean', h['pv_avail'][mm].mean())
