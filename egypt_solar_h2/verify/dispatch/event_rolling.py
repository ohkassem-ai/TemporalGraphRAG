import sys, time
import numpy as np
from common import *
j, A, P = case('F_recommended')
E = econ(A)
env = envelope()
pv_cf, load, gt_av = prof(2009)
pv2, load2, gt2 = np.tile(pv_cf, 2), np.tile(load, 2), np.tile(gt_av, 2)
N2 = S.night_need(P.pv_mwac * np.tile(env, 2), load2)
usable = len(sys.argv) > 1 and sys.argv[1] == 'usable'
o = S.simulate_rolling(P, pv2, load2, gt2, N2, E, horizon=36, step=12, soc_margin=0.0, reserve_usable=usable)
s = S.summarise(P, o, slice(8760, 17520))
print({k: round(v, 1) for k, v in s.items() if k != 'x'})
ue = o['ue'][8760:]
print('unserved hours:', [(int(t), int(t // 24), int(t % 24), round(float(ue[t]), 1)) for t in np.where(ue > 0.05)[0]])
print('hour doy hod  pv_av   pv    bc    bd    be     el    gt    hs    hx   ue')
for t in list(range(8760 + 123 * 24 + 12, 8760 + 130 * 24 + 0)):
    tt = t - 8760
    if tt % 3 == 0 or o['ue'][t] > 0 or o['gt'][t] > 0:
        print('%5d %3d %2d %6.0f %6.0f %6.0f %6.0f %7.0f %6.1f %5.1f %5.1f %5.2f %5.1f' % (tt, tt // 24, tt % 24, o['pv_avail'][t], o['pv'][t], o['bc'][t], o['bd'][t], o['be'][t], o['el'][t], o['gt'][t], o['hs'][t], o['hx'][t], o['ue'][t]))
