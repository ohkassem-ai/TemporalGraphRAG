"""Exploration: rolling-horizon LP (perfect PV knowledge for the next H hours only) on one year."""
import sys, time
import numpy as np
from common import *

name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
year = int(sys.argv[2]) if len(sys.argv) > 2 else 2009
j, A, P = case(name)
E = econ(A)
env = envelope()
pv_cf, load, gt_av = prof(year)
# two copies of the year back to back: the second pass gives the cyclic steady state and the look-ahead can
# run past 31 December
pv2, load2, gt2 = np.tile(pv_cf, 2), np.tile(load, 2), np.tile(gt_av, 2)
N2 = S.night_need(P.pv_mwac * np.tile(env, 2), load2)
lp = j['ops']
f_lp = financials(A, j['design'], lp)
print('LP: H2 sold %.0f  gt %.0f MWh  tariff %.2f' % (lp['h2_sold_t'], lp['gt_mwh'], f_lp['tariff']))


def show(tag, s):
    f = financials(A, j['design'], s)
    x = s['x']
    print('%-34s served %.5f ue %6.0f MWh %4.0f h (max %3.0f MW) | H2 sold %6.0f t (%5.1f%%) | GT %5.0f MWh %4.0f h %3.0f st | curt %4.0f GWh | cyc %3.0f | socmin %4.1f%% <5%%: %4.0f h | ely idle %4.0f part %4.0f ramp %4.0f st %3.0f | tariff %6.2f (%+.1f)' % (
        tag, s['served_frac'], s['unserved_mwh'], s['hours_short'], x['max_unserved_mw'], s['h2_sold_t'], 100 * s['h2_sold_t'] / max(lp['h2_sold_t'], 1e-9),
        s['gt_mwh'], s['gt_hours'], s['gt_starts'], s['pv_curtailed_mwh'] / 1e3, x['bess_cycles_net'], 100 * x['soc_min_frac'], x['hours_soc_below_5pct'],
        x.get('ely_hours_idle', 0), x.get('ely_hours_part', 0), x.get('ely_hours_ramping_10pct', 0), x.get('ely_starts', 0), f['tariff'], f['tariff'] - f_lp['tariff']), flush=True)


def run(H, step, margin, usable=False, fsh=6):
    t0 = time.time()
    o = S.simulate_rolling(P, pv2, load2, gt2, N2, E, horizon=H, step=step, first_solve_hour=fsh, soc_margin=margin, reserve_usable=usable)
    s = S.summarise(P, o, slice(8760, 17520))
    show('H%3d step%2d m%4d %s (%.0fs)' % (H, step, margin, 'usable' if usable else 'inviol', time.time() - t0), s)
    return s, o


cfgs = [(36, 12, 0), (36, 12, 200), (36, 12, 400), (24, 12, 0), (48, 12, 0), (72, 12, 0), (168, 24, 0), (36, 1, 0), (24, 1, 0)]
if len(sys.argv) > 3:
    cfgs = [tuple(int(v) for v in c.split(',')) for c in sys.argv[3:]]
for H, st, m in cfgs:
    run(H, st, float(m))
    run(H, st, float(m), usable=True)
