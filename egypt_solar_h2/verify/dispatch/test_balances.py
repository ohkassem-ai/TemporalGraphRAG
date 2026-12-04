"""Unit tests: every simulator output must close the AC, battery and hydrogen balances and respect all limits.
Also two synthetic 240-hour cases with a known answer."""
import numpy as np
from common import *
from dataclasses import replace


def check(P, o, tag, floor=None, sl=None, tol=1e-6):
    g = (lambda k: o[k]) if sl is None else (lambda k: o[k][sl])
    pv, bc, bd, el, gt, hx, ue, be, hs, load, pva = (g(k) for k in ('pv', 'bc', 'bd', 'el', 'gt', 'hx', 'ue', 'be', 'hs', 'load', 'pv_avail'))
    bal = pv + bd + gt + ue - bc - el * (1 + P.comp) - load
    be_next = be[:-1] * (1 - P.self_dis) + P.eta_c * bc[:-1] - bd[:-1] / P.eta_d
    hs_next = hs[:-1] + el[:-1] / P.ely_mwh_per_t - gt[:-1] * P.gt_t_per_mwh - hx[:-1]
    r = dict(ac=np.abs(bal).max(), batt=np.abs(be_next - be[1:]).max(), h2=np.abs(hs_next - hs[1:]).max(),
             pv=(pv - pva).max(), pcs=(bc + bd).max() - P.bess_mw, soc_hi=be.max() - P.bess_mwh, soc_lo=-be.min(),
             ely=el.max() - P.ely_mw, store=hs.max() - P.h2_store_t, neg=-min(v.min() for v in (pv, bc, bd, el, gt, hx, ue)))
    if floor is not None:
        r['h2_floor'] = floor - hs.min()
    bad = {k: float(v) for k, v in r.items() if v > tol * 1e3}
    print('%-46s max residuals: ac %.1e batt %.1e h2 %.1e  ->  %s' % (tag, r['ac'], r['batt'], r['h2'], 'OK' if not bad else 'VIOLATION ' + str(bad)))
    return not bad


ok = True
j, A, P = case('F_recommended')
E = econ(A)
env = envelope()
pv, load, gt = prof(2009)
N = S.night_need(P.pv_mwac * env, load); C = S.clear_sky_credit(P, P.pv_mwac * env, load); Nrem = np.where(load - P.pv_mwac * env > 0, N, 0.0)
for kw, tag in ((dict(), 'rules margin 0'), (dict(gt_mode='assist', reserve_usable=True), 'rules assist usable')):
    for m, k in ((0.0, 0.0), (400.0, 0.5), (1000.0, 0.0)):
        o = S.simulate_rules(P, pv, load, gt, S.reserve_level(P, N, m, True, k, C), Nrem, **kw)
        ok &= check(P, o, '%s m%g k%g' % (tag, m, k), floor=0.0 if kw.get('reserve_usable') else P.h2_reserve_t)
o = S.simulate_rules(P, pv, load, gt, S.reserve_level(P, N, 500.0, False), Nrem)
ok &= check(P, o, 'rules constant reserve 500', floor=P.h2_reserve_t)
for usable in (False, True):
    o = S.simulate_rolling(P, pv, load, gt, N, E, horizon=36, step=12, soc_margin=1000.0, reserve_usable=usable)
    ok &= check(P, o, 'rolling 36 h usable=%s' % usable, floor=0.0 if usable else P.h2_reserve_t, tol=1e-5)
    o = S.simulate_forecast(P, pv, 0.6 * pv + 0.4 * env, load, gt, N, Nrem, E, soc_margin=1000.0, reserve_usable=usable)
    ok &= check(P, o, 'forecast skill 0.6 usable=%s' % usable, floor=0.0 if usable else P.h2_reserve_t, tol=1e-5)
r = S.perfect_foresight(P, pv, load, gt, E)
ok &= check(P, r, 'full-year cyclic LP', floor=P.h2_reserve_t, tol=1e-4)

# ---- synthetic case 1: 10 identical clear days, no hydrogen. Battery just big enough for the night:
# every policy must serve 100 % and the rule-based and LP answers must agree on curtailment.
T = 240
hod = np.arange(T) % 24
cf = np.where((hod >= 6) & (hod < 18), 1.0, 0.0)
ld = np.full(T, 100.0)
Ps = Plant = replace(P, pv_mwac=400.0, bess_mw=300.0, bess_mwh=1200.0 / P.eta_d + 1.0, ely_mw=0.0, h2_store_t=0.0, gt_mw_iso=0.0, h2_reserve_t=0.0, self_dis=0.0)
Ns = S.night_need(Ps.pv_mwac * cf, ld)
o = S.simulate_rules(Ps, cf, ld, np.ones(T), S.reserve_level(Ps, Ns, 0.0), np.where(cf == 0, Ns, 0.0), be0=Ps.bess_mwh)
s = S.summarise(Ps, o)
exp_charge = 1200.0 / (Ps.eta_c * Ps.eta_d)            # AC needed each day to refill the night's 1,200 MWh
print('synthetic 1: unserved %.3f (expect 0) ; daily charge %.2f (expect %.2f) ; daily curtailment %.2f (expect %.2f)' % (
    s['unserved_mwh'], o['bc'][24:48].sum(), exp_charge, o['cur'][24:48].sum(), 400 * 12 - 1200 - exp_charge))
ok &= abs(s['unserved_mwh']) < 1e-6 and abs(o['bc'][24:48].sum() - exp_charge) < 1e-6
# ---- synthetic case 2: same plant with a 50 MW electrolyser; day 5 has no sun at all.
# No-forecast rule with margin 0 keeps only the night's need -> must shed load on day 5; with the electrolyser
# barred from the battery (huge margin) the shortfall is smaller; a 36 h look-ahead LP does at least as well.
cf2 = cf.copy(); cf2[96:120] = 0.0
P2 = replace(Ps, ely_mw=50.0, bess_mwh=2000.0)
N2 = S.night_need(P2.pv_mwac * cf, ld); Nr2 = np.where(cf == 0, N2, 0.0)
res = {}
for m in (0.0, 1e6):
    o = S.simulate_rules(P2, cf2, ld, np.ones(T), S.reserve_level(P2, N2, m), Nr2, be0=P2.bess_mwh)
    ok &= check(P2, o, 'synthetic 2 rules margin %g' % m)
    res[m] = dict(unserved_mwh=float(o['ue'].sum()))          # raw sum over the 240 h (summarise() annualises)
E2 = dict(E)
o = S.simulate_rolling(P2, cf2, ld, np.ones(T), N2, E2, horizon=36, step=12, soc_margin=0.0, be0=P2.bess_mwh)
ok &= check(P2, o, 'synthetic 2 rolling 36 h', tol=1e-5)
rl = dict(unserved_mwh=float(o['ue'].sum()))
# analytic: battery 2000 MWh stored = 1854.7 MWh AC; the sunless day needs 18:00 day4 -> 06:00 day6 = 3600 MWh
print('synthetic 2: unserved rule(m=0) %.1f, rule(no battery->ely) %.1f, rolling 36 h %.1f ; analytic minimum %.1f MWh' % (
    res[0.0]['unserved_mwh'], res[1e6]['unserved_mwh'], rl['unserved_mwh'], 3600.0 - 2000.0 * P2.eta_d))
ok &= res[0.0]['unserved_mwh'] > res[1e6]['unserved_mwh'] - 1e-6 and abs(res[1e6]['unserved_mwh'] - (3600.0 - 2000.0 * P2.eta_d)) < 1.0
ok &= rl['unserved_mwh'] <= res[0.0]['unserved_mwh'] + 1e-6 and rl['unserved_mwh'] >= 3600.0 - 2000.0 * P2.eta_d - 1.0
print('ALL OK' if ok else 'SOME CHECK FAILED')
