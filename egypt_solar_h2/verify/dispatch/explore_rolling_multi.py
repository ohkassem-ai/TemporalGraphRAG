"""Exploration: rolling LP over the continuous 2005-2023 chronology."""
import sys, time
import numpy as np
from common import *

name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
j, A, P = case(name)
E = econ(A)
env = np.tile(envelope(), len(YEARS))
pv_cf, load, gt_av = prof(YEARS)
N = S.night_need(P.pv_mwac * env, load)
lp = j['ops']


def run(H, step, margin, usable):
    t0 = time.time()
    o = S.simulate_rolling(P, pv_cf, load, gt_av, N, E, horizon=H, step=step, soc_margin=margin, reserve_usable=usable)
    per = [S.summarise(P, o, slice(i * 8760, (i + 1) * 8760)) for i in range(len(YEARS))]
    s = S.summarise(P, o)
    ue = [p['unserved_mwh'] for p in per]
    f = financials(A, j['design'], s)
    print('H%3d st%2d m%4d %s (%3.0fs) avg: served %.5f ue %5.0f MWh/yr %4.1f h/yr | H2 %6.0f t/yr | GT %5.0f MWh %4.1f h %4.1f st | tariff %6.2f | yrs with ue %2d ; worst %d %.0f MWh' % (
        H, step, margin, 'usable' if usable else 'inviol', time.time() - t0, s['served_frac'], s['unserved_mwh'], s['hours_short'], s['h2_sold_t'], s['gt_mwh'], s['gt_hours'], s['gt_starts'],
        f['tariff'], sum(1 for u in ue if u > 1.0), YEARS[int(np.argmax(ue))], max(ue)), flush=True)
    print('     ue by year:', ' '.join('%d:%.0f' % (y, u) for y, u in zip(YEARS, ue)))
    print('     H2 by year:', ' '.join('%d:%.0f' % (y, p['h2_sold_t']) for y, p in zip(YEARS, per)))
    print('     GT MWh by year:', ' '.join('%d:%.0f' % (y, p['gt_mwh']) for y, p in zip(YEARS, per)), flush=True)
    return s, per, o


for c in sys.argv[2:]:
    H, st, m, u = c.split(',')
    run(int(H), int(st), float(m), u == 'u')
