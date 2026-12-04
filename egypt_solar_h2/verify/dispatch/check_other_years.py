"""Is the 2009-sized design F firm in the other weather years even WITH perfect foresight?
(a) rolling LP with a 7-day look-ahead on the continuous chronology, (b) my own cyclic full-year LP."""
import sys, time
import numpy as np
from common import *
j, A, P = case(sys.argv[1] if len(sys.argv) > 1 else 'F_recommended')
E = econ(A)
env = np.tile(envelope(), len(YEARS))
pv_cf, load, gt_av = prof(YEARS)
N = S.night_need(P.pv_mwac * env, load)
o = S.simulate_rolling(P, pv_cf, load, gt_av, N, E, horizon=168, step=24, soc_margin=0.0, reserve_usable=False)
ue = o['ue']
idx = np.where(ue > 0.05)[0]
print('7-day look-ahead, continuous chronology: unserved hours')
for t in idx:
    y = YEARS[t // 8760]; h = t % 8760
    print('  %d doy %3d hod %2d  ue %.1f MW  be %.0f  hs %.1f' % (y, h // 24, h % 24, ue[t], o['be'][t], o['hs'][t]))
day_pv = (P.pv_mwac * pv_cf).reshape(-1, 24).sum(axis=1)
for t0 in sorted({int(t // 24) for t in idx}):
    y = YEARS[t0 // 365]; d = t0 % 365
    print('  daily PV avail around %d doy %d:' % (y, d), np.round(day_pv[t0 - 5:t0 + 2]).astype(int))
# worst 3-day and 4-day PV windows per year
for k in (1, 2, 3, 4):
    roll = np.convolve(day_pv, np.ones(k), 'valid')
    print('lowest %d-day PV energy (MWh) by year:' % k, ' '.join('%d:%.0f' % (y, roll[i * 365:(i + 1) * 365 - k + 1].min()) for i, y in enumerate(YEARS)))
for yr in [int(a) for a in sys.argv[2:]]:
    t0 = time.time()
    p, l, g = prof(yr)
    r = S.perfect_foresight(P, p, l, g, dict(E, bd_eps=0.01))
    s = S.summarise(P, r)
    print('full-year cyclic LP (mine) %d: served %.6f ue %.1f MWh %d h | H2 sold %.0f | GT %.0f MWh %d h | cyc_net %.0f | %.0fs' % (
        yr, s['served_frac'], s['unserved_mwh'], s['hours_short'], s['h2_sold_t'], s['gt_mwh'], s['gt_hours'], s['x']['bess_cycles_net'], time.time() - t0), flush=True)
    idx = np.where(r['ue'] > 0.05)[0]
    print('    unserved at:', [(int(t // 24), int(t % 24), round(float(r['ue'][t]), 1)) for t in idx])
