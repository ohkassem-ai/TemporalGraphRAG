"""1. Parameters: my re-derivation vs model.lp_inputs.  2. Replay the LP's hourly decisions through my own
state equations and report any violation (independent audit of the LP energy / hydrogen balances)."""
import sys
import numpy as np
from common import *
import model as M

for name in ('F_recommended', 'F_no_h2_sales'):
    cname = name
    j, A, P = case(cname)
    tech, costs = M.lp_inputs(A)
    e = econ(A)
    print(name, 'param check: eta %.6f/%.6f  ely %.5f/%.5f  comp %.6f/%.6f  gt_t %.6f/%.6f  reserve %.3f  sd %g/%g' % (
        P.eta_c, tech.bess_eta_c, P.ely_mwh_per_t, tech.ely_kwh_per_kg, P.comp, tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg,
        P.gt_t_per_mwh, tech.gt_kg_h2_per_mwh / 1000, P.h2_reserve_t, P.self_dis, tech.bess_self_discharge_per_h))
    print('  econ: h2 %.1f/%.1f  ely_vom %.3f/%.3f gt_vom %.3f/%.3f lev %.4f lev_h2 %.4f  H2 net value %.1f $/MWh AC' % (
        e['h2_price'], costs.h2_price_per_t, e['ely_vom'], costs.ely_vom, e['gt_vom'], costs.gt_vom, e['lev'], e['lev_h2'], e['h2_net_per_mwh_ac']))
    h = {k: v.astype(float) for k, v in np.load(f'{ROOT}/results/cases/{name}_hourly.npz').items()}
    pv_cf, load, gt_av = prof(2009)
    T = 8760
    print('  pv_avail vs my profile: max abs diff %.4f MW' % np.abs(h['pv_avail'] - P.pv_mwac * pv_cf).max())
    # replay
    be = np.zeros(T + 1); hs = np.zeros(T + 1)
    be[0], hs[0] = h['be'][0], h['hs'][0]
    for t in range(T):
        be[t + 1] = be[t] * (1 - P.self_dis) + P.eta_c * h['bc'][t] - h['bd'][t] / P.eta_d
        hs[t + 1] = hs[t] + h['el'][t] / P.ely_mwh_per_t - h['gt'][t] * P.gt_t_per_mwh - h['hx'][t]
    print('  replayed battery state vs LP: max abs diff %.3f MWh; end-start (cyclic closure) %.3f MWh' % (np.abs(be[:T] - h['be']).max(), be[T] - be[0]))
    print('  replayed H2 inventory vs LP:  max abs diff %.4f t;  end-start %.4f t' % (np.abs(hs[:T] - h['hs']).max(), hs[T] - hs[0]))
    bal = h['pv'] + h['bd'] + h['gt'] + h['ue'] - h['bc'] - h['el'] * (1 + P.comp) - load
    print('  AC balance residual max %.4f MW ; pv<=avail viol %.4f ; PCS viol %.4f ; gt cap viol %.4f ; el cap viol %.4f ; hs floor viol %.4f' % (
        np.abs(bal).max(), (h['pv'] - h['pv_avail']).max(), (h['bc'] + h['bd']).max() - P.bess_mw,
        (h['gt'] - P.gt_mw_iso * gt_av).max(), h['el'].max() - P.ely_mw, P.h2_reserve_t - h['hs'].min()))
    o = dict(h); o['cur'] = h['pv_avail'] - h['pv']
    s = S.summarise(P, o)
    for k in ('h2_sold_t', 'gt_mwh', 'ely_mwh', 'bess_cycles', 'pv_curtailed_mwh'):
        print('   %-18s mine %.2f  json %.2f' % (k, s[k], j['ops'][k]))
    print('   extra:', {k: round(v, 3) for k, v in s['x'].items()})
    f = financials(A, j['design'], j['ops'])
    print('   tariff %.2f  lcoe %.2f  capex %.1f M  tariff_no_h2 %.2f  H2 rev y1 %.1f M' % (f['tariff'], f['lcoe'], f['capex'] / 1e6, f['tariff_no_h2'], f['h2_rev_y1'] / 1e6))
