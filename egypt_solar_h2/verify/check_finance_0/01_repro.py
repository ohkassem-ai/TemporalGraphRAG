"""Step 1: regression of my re-build against finance.py, then the reviewer's DSCR / debt-capacity / tariff claims."""
import sys
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_0')
import bank as B
from bank import FN, M
from dataclasses import replace
np.set_printoptions(linewidth=220, precision=2, suppress=True)

A, des, s, fin, raw = B.load('F_recommended')
f = M.financials(A, des, raw['ops'])
p0 = f['tariff_for_equity_hurdle']
ah = f['at_hurdle']
print('model.financials: tariff %.3f  capex %.1f M  debt %.1f M  equity %.1f M  min DSCR %.3f  avg %.3f  eq IRR %.4f  proj IRR %.4f' % (
    p0, f['capex_total'] / 1e6, ah['debt'] / 1e6, ah['equity'] / 1e6, ah['min_dscr'], ah['avg_dscr'], ah['equity_irr'], ah['project_irr']))

# regression: my cash flows == finance.cashflows
ref = FN.cashflows(s, fin, p0)
mine = B.case(s, fin, p0, fin.gearing)
print('regression  max |equity_cf diff| = %.6f USD ; debt diff %.6f ; my fixed-gearing tariff %.4f' % (
    np.max(np.abs(ref['equity_cf'] - mine['eq_cf'])), ref['debt0'] - mine['debt0'], B.tariff_fixed(s, fin)))

n = fin.debt_tenor
re, rh = mine['rev_e'], mine['rev_h']
disc = 1.075 ** (-np.arange(1, n + 1))
print('H2 share of revenue: y1 %.1f %%  y18 %.1f %%  y25 %.1f %%  PV over tenor at 7.5 %% %.1f %%' % (
    100 * rh[0] / (rh[0] + re[0]), 100 * rh[17] / (rh[17] + re[17]), 100 * rh[24] / (rh[24] + re[24]),
    100 * np.sum(rh[:n] * disc) / np.sum((rh + re)[:n] * disc)))
print('sponsor DSCR', mine['dscr'])

# lender case with finance.py itself: h2_t = 0, same tariff, same gearing
s0 = replace(s, h2_t=0.0)
L = FN.cashflows(s0, fin, p0)
d = L['dscr'][:n]
short = np.maximum(L['debt_service'][:n] - (L['ebitda'] - L['tax'])[:n], 0).sum() / 1e6
print('lender DSCR (finance.py, h2_t=0):', d)
print('   y1 %.2f  min %.2f (yr %d)  avg %.2f  years <1.0x: %d  cumulative shortfall to 1.0x %.1f M' % (d[0], d.min(), d.argmin() + 1, d.mean(), (d < 1).sum(), short))
L2 = B.case(s, fin, p0, fin.gearing, h2_mult=0.0, drop_var=True)
print('   same with electrolyser variable cost removed: min %.2f avg %.2f years<1.0x %d' % (L2['dscr'].min(), L2['dscr'].mean(), (L2['dscr'] < 1).sum()))
L3 = B.case(s, fin, p0, fin.gearing, h2_mult=0.5)
print('   50 %% credit: min %.2f avg %.2f' % (L3['dscr'].min(), L3['dscr'].mean()))

sus_m = B.mra(s, A, des, fin)
print('\nDebt capacity at the base tariff, 1.30x on electricity-only CFADS')
for lab, sus in (('annuity', None), ('annuity + MRA', sus_m)):
    g = B.size_annuity(s, fin, p0, sustaining=sus, cap=0.95)
    print('  %-16s gearing %.1f %%  debt %.0f M' % (lab, 100 * g, B.funding(s, fin, g)[0] / 1e6))
for lab, sus in (('sculpted', None), ('sculpted + MRA', sus_m)):
    g, ds = B.size_sculpt(s, fin, p0, sustaining=sus, cap=0.95)
    r = B.case(s, fin, p0, g, ds=ds, h2_mult=0.0, sustaining=sus)
    print('  %-16s gearing %.1f %%  debt %.0f M  (check: lender DSCR min %.3f max %.3f, residual balance %.1f)' % (
        lab, 100 * g, B.funding(s, fin, g)[0] / 1e6, r['dscr'].min(), r['dscr'].max(), r['resid']))

print('\nGearing slope with finance.py (fixed gearing, no sizing):')
for g in (0.60, 0.65, 0.69, 0.70, 0.71):
    print('  g %.2f  tariff %.2f' % (g, FN.tariff_for_equity_irr(s, replace(fin, gearing=g))))

print('\nTariff for 14 %% equity IRR with lender sizing (cap = none, i.e. 95 %%, as the reviewer; and cap 70 %%)')
rows = [('annuity, 0 % credit, 1.30x', 'annuity', None, 0.0, 1.30),
        ('annuity + MRA, 0 % credit, 1.30x', 'annuity', sus_m, 0.0, 1.30),
        ('sculpted, 0 % credit, 1.30x', 'sculpt', None, 0.0, 1.30),
        ('sculpted + MRA, 0 % credit, 1.30x', 'sculpt', sus_m, 0.0, 1.30),
        ('sculpted + MRA, 0 % credit, 1.20x', 'sculpt', sus_m, 0.0, 1.20),
        ('sculpted + MRA, 0 % credit, 1.45x', 'sculpt', sus_m, 0.0, 1.45),
        ('annuity + MRA, 50 % credit, 1.30x', 'annuity', sus_m, 0.5, 1.30),
        ('sculpted + MRA, 50 % credit, 1.30x', 'sculpt', sus_m, 0.5, 1.30),
        ('sculpted + MRA, 65 % credit (=2.0x on H2)', 'sculpt', sus_m, 0.65, 1.30),
        ('sculpted + MRA, 100 % credit, 1.30x', 'sculpt', sus_m, 1.0, 1.30)]
for lab, st, sus, cr, tg in rows:
    out = []
    for cap in (0.95, 0.70):
        p, g, r = B.tariff_bank(s, fin, st, target=tg, credit=cr, cap=cap, sustaining=sus)
        out.append('cap %.0f %%: %7.2f (%+5.1f %%) g %.1f %% debt %4.0f M' % (100 * cap, p, 100 * (p / p0 - 1), 100 * g, r['debt0'] / 1e6))
    print('  %-44s %s' % (lab, ' | '.join(out)))
