"""Exploration: causal rule over the continuous 2005-2023 chronology (166,440 h), per-year results."""
import sys, time
import numpy as np
from common import *

name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
j, A, P = case(name)
env = np.tile(envelope(), len(YEARS))
pv_cf, load, gt_av = prof(YEARS)
N = S.night_need(P.pv_mwac * env, load)
C = S.clear_sky_credit(P, P.pv_mwac * env, load)
Nrem = np.where(load - P.pv_mwac * env > 0, N, 0.0)
lp = j['ops']
f_lp = financials(A, j['design'], lp)


def run(margin, clock=True, kappa=0.0, **kw):
    R = S.reserve_level(P, N, margin, clock, kappa, C)
    o = S.simulate_rules(P, pv_cf, load, gt_av, R, Nrem, **kw)
    per = [S.summarise(P, o, slice(i * 8760, (i + 1) * 8760)) for i in range(len(YEARS))]
    return S.summarise(P, o), per, o


def line(tag, s, per):
    ue = [p['unserved_mwh'] for p in per]
    f = financials(A, j['design'], s)
    yrs_short = sum(1 for u in ue if u > 1.0)
    print('%-26s avg: served %.5f ue %6.0f MWh/yr %5.1f h/yr | H2 %6.0f t/yr | GT %5.0f MWh %4.0f h | tariff %6.2f | years with ue: %2d ; worst yr %d ue %.0f MWh (%.0f h) ; 2009 ue %.0f H2 %.0f' % (
        tag, s['served_frac'], s['unserved_mwh'], s['hours_short'], s['h2_sold_t'], s['gt_mwh'], s['gt_hours'], f['tariff'], yrs_short,
        YEARS[int(np.argmax(ue))], max(ue), per[int(np.argmax(ue))]['hours_short'], per[4]['unserved_mwh'], per[4]['h2_sold_t']))
    return ue


t0 = time.time()
for kappa in (0.0, 0.5, 1.0):
    for m in (0, 100, 200, 300, 400, 600, 800, 1000, 1200, 2700):
        s, per, o = run(float(m), kappa=kappa)
        ue = line('k%.1f m%4d last' % (kappa, m), s, per)
        if m in (0, 200):
            print('     ue by year:', ' '.join('%d:%.0f' % (y, u) for y, u in zip(YEARS, ue)))
            print('     H2 by year:', ' '.join('%d:%.0f' % (y, p['h2_sold_t']) for y, p in zip(YEARS, per)))
print('--- assist + usable reserve')
for kappa in (0.0, 0.5):
    for m in (0, 100, 200, 400, 600, 800, 1000):
        for gm in (0.0, 200.0):
            s, per, o = run(float(m), kappa=kappa, gt_mode='assist', gt_margin=gm, reserve_usable=True)
            ue = line('k%.1f m%4d assist gm%3.0f' % (kappa, m, gm), s, per)
print('time', round(time.time() - t0, 1))
