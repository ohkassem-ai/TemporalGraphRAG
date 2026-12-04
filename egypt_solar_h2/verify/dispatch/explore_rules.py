"""Exploration: causal rule on the 2009 stress year, sweeps of the SOC reserve margin / clear-sky credit."""
import sys, time
import numpy as np
from common import *

name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
year = int(sys.argv[2]) if len(sys.argv) > 2 else 2009
j, A, P = case(name)
env = envelope()
pv_cf, load, gt_av = prof(year)
N = S.night_need(P.pv_mwac * env, load)
C = S.clear_sky_credit(P, P.pv_mwac * env, load)
Nrem = np.where(load - P.pv_mwac * env > 0, N, 0.0)
print('night need N: max %.0f MWh AC; N/eta_d max %.0f ; battery %.0f ; clear-sky credit max %.0f' % (N.max(), N.max() / P.eta_d, P.bess_mwh, C.max()))
lp = j['ops']
f_lp = financials(A, j['design'], lp)
print('LP: H2 sold %.0f  gt %.0f MWh  tariff %.2f' % (lp['h2_sold_t'], lp['gt_mwh'], f_lp['tariff']))


def run(margin, clock=True, kappa=0.0, **kw):
    R = S.reserve_level(P, N, margin, clock, kappa, C)
    o = S.simulate_rules(P, pv_cf, load, gt_av, R, Nrem, **kw)
    o = S.simulate_rules(P, pv_cf, load, gt_av, R, Nrem, be0=o['be_end'], hs0=o['hs_end'], **kw)   # cyclic second pass
    return S.summarise(P, o), o


def show(tag, s):
    f = financials(A, j['design'], s)
    x = s['x']
    print('%-30s served %.5f ue %6.0f MWh %4.0f h (max %3.0f MW) | H2 sold %6.0f t (%5.1f%%) | GT %5.0f MWh %4.0f h %3.0f st | curt %4.0f GWh | cyc %3.0f | socmin %4.1f%% | ely idle %4.0f part %4.0f ramp %4.0f st %3.0f | tariff %6.2f (%+.1f)' % (
        tag, s['served_frac'], s['unserved_mwh'], s['hours_short'], x['max_unserved_mw'], s['h2_sold_t'], 100 * s['h2_sold_t'] / max(lp['h2_sold_t'], 1e-9),
        s['gt_mwh'], s['gt_hours'], s['gt_starts'], s['pv_curtailed_mwh'] / 1e3, x['bess_cycles_net'], 100 * x['soc_min_frac'],
        x.get('ely_hours_idle', 0), x.get('ely_hours_part', 0), x.get('ely_hours_ramping_10pct', 0), x.get('ely_starts', 0), f['tariff'], f['tariff'] - f_lp['tariff']))


t0 = time.time()
for kappa in (0.0, 0.5, 0.8, 1.0):
    print('--- clock reserve, kappa %.1f; turbine last; H2 reserve inviolable' % kappa)
    for m in (0, 100, 200, 400, 600, 800, 1000, 1200):
        s, o = run(float(m), kappa=kappa)
        show('k%.1f margin %4d' % (kappa, m), s)
print('--- constant reserve')
for m in (0, 500, 1000, 1500, 2000, 2400, 2673):
    s, o = run(float(m), clock=False)
    show('const %4d' % m, s)
for kappa in (0.0, 1.0):
    print('--- clock reserve kappa %.1f; turbine assist (gt_margin 0); H2 reserve usable' % kappa)
    for m in (0, 200, 400, 600, 800, 1000, 1200):
        s, o = run(float(m), kappa=kappa, gt_mode='assist', reserve_usable=True)
        show('margin %4d assist usable' % m, s)
    print('--- same; unlimited H2 (diagnostic)')
    for m in (0, 200, 400, 600, 800, 1000, 1200):
        s, o = run(float(m), kappa=kappa, gt_mode='assist', unlimited_h2=True)
        show('margin %4d assist unlim' % m, s)
        print('      min H2 inventory %.1f t (store %.1f)' % (o['hs'].min(), P.h2_store_t))
print('time', round(time.time() - t0, 1))
