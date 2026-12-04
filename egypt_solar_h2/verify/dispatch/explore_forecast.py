"""Exploration: 36-h plan on an imperfect forecast, executed against actual weather (2005-2023 chronology)."""
import sys, time
import numpy as np
from common import *
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
j, A, P = case(name)
E = econ(A)
NY = len(YEARS)
env1 = envelope()
pvA, loadA, gtA = prof(YEARS)
envA = np.tile(env1, NY)
NA = S.night_need(P.pv_mwac * envA, loadA)
NremA = np.where(loadA - P.pv_mwac * envA > 0, NA, 0.0)
# persistence forecast: the same clock hour of the last fully observed day
pers = np.concatenate([pvA[:48], pvA[:-48]])
pers24 = np.concatenate([pvA[:24], pvA[:-24]])
lp = j['ops']


def run(tag, fc, margin, usable, H=36):
    t0 = time.time()
    o = S.simulate_forecast(P, pvA, fc, loadA, gtA, NA, NremA, E, horizon=H, step=12, soc_margin=margin, reserve_usable=usable)
    s = S.summarise(P, o)
    per = [S.summarise(P, o, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
    ue = [p['unserved_mwh'] for p in per]
    f = financials(A, j['design'], s)
    print('%-40s served %.5f ue %5.0f MWh/yr %4.1f h/yr yrs %2d worst %d %5.0f MWh | H2 %6.0f t/yr | GT %4.0f MWh/yr max %4.0f | tariff %6.2f | 2009: ue %5.0f H2 %6.0f | %3.0fs' % (
        tag, s['served_frac'], s['unserved_mwh'], s['hours_short'], sum(u > 1 for u in ue), YEARS[int(np.argmax(ue))], max(ue), s['h2_sold_t'], s['gt_mwh'],
        max(p['gt_mwh'] for p in per), f['tariff'], per[4]['unserved_mwh'], per[4]['h2_sold_t'], time.time() - t0), flush=True)
    return s, per


for usable in (True,):
    for margin in (1000.0,):
        run('perfect fc, m%d %s' % (margin, usable), pvA, margin, usable)
        for a in (0.9, 0.8, 0.6, 0.4, 0.0):
            run('skill %.1f, m%d %s' % (a, margin, usable), a * pvA + (1 - a) * envA, margin, usable)
        run('persistence(48h) m%d %s' % (margin, usable), pers, margin, usable)
for margin in (0.0, 400.0):
    run('perfect fc, m%d usable' % margin, pvA, margin, True)
    run('skill 0.6, m%d usable' % margin, 0.6 * pvA + 0.4 * envA, margin, True)
run('skill 0.6, m1000 inviolable', 0.6 * pvA + 0.4 * envA, 1000.0, False)
