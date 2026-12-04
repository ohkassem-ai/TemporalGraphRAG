"""Extras: DSRA funding structures, dividend trap, DSCR profile under statutory depreciation, IDC hand check."""
import sys, json
import numpy as np
from scipy.optimize import brentq
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
S, F, levy = I['F_recommended']['streams'], I['F_recommended']['fin'], I['F_recommended']['land_levy']
kw = dict(levy=levy)
p0 = X.tariff_for_equity(S, F, **kw)
np.set_printoptions(linewidth=220, precision=2, suppress=True)
b = X.build(S, F, p0, **kw); n = b['n']; N = b['N']

print('--- IDC hand check (annual formula in finance.py) ---')
g, rd, fee = F['gearing'], F['debt_rate'], F['upfront_fee']
sp = b['spend']
n1 = (sp[0] + fee * g * sp[0]) / (1 - 0.5 * rd * g); d1 = g * n1
n2 = (sp[1] + fee * g * sp[1] + rd * d1) / (1 - 0.5 * rd * g); d2 = g * n2
print('year 1: need %.2f M (spend %.2f + fee %.2f + interest %.2f), debt %.2f, equity %.2f' % (n1/1e6, sp[0]/1e6, fee*g*sp[0]/1e6, 0.5*rd*d1/1e6, d1/1e6, (n1-d1)/1e6))
print('year 2: need %.2f M (spend %.2f + fee %.2f + interest %.2f), debt %.2f, equity %.2f' % (n2/1e6, sp[1]/1e6, fee*g*sp[1]/1e6, (rd*d1 + 0.5*rd*d2)/1e6, d2/1e6, (n2-d2)/1e6))
print('debt at COD %.2f M = %.4f of funded cost %.2f M; interest %.2f M = %.2f %% of capex; fees %.2f M (2 %% of actual debt would be %.2f M)' % (
    (d1+d2)/1e6, (d1+d2)/(n1+n2), (n1+n2)/1e6, (0.5*rd*d1 + rd*d1 + 0.5*rd*d2)/1e6, 100*(0.5*rd*d1 + rd*d1 + 0.5*rd*d2)/S['capex'], fee*g*S['capex']/1e6, fee*(d1+d2)/1e6))

print('\n--- DSRA structures (6 months of debt service = %.1f M) ---' % (0.5 * b['ds'][0] / 1e6))
def T(**k): return X.tariff_for_equity(S, F, **dict(kw, **k))
for lab, k in (('all-equity cash DSRA, earns 3.5 %', dict(dsra_months=6, dsra_interest=0.035)),
               ('cash DSRA inside funded cost (70 % debt), earns 3.5 %', dict(dsra_months=6, dsra_interest=0.035, dsra_geared=True)),
               ('cash DSRA inside funded cost (70 % debt), earns 0 %', dict(dsra_months=6, dsra_interest=0.0, dsra_geared=True)),
               ('letter of credit at 2.0 % p.a. on 6 months DS', dict(extra_cost=np.where(np.arange(1, N + 1) <= n, 0.02 * 0.5 * b['ds'][0], 0.0))),
               ('letter of credit at 1.5 % p.a.', dict(extra_cost=np.where(np.arange(1, N + 1) <= n, 0.015 * 0.5 * b['ds'][0], 0.0)))):
    p = T(**k); print(f'  {lab:58s} tariff {p:7.2f}  {p - p0:+6.2f}  {100*(p/p0-1):+5.2f} %')
print('\n--- working capital structures ---')
wc0 = 45 / 365 * (b['rev_e_gross'][0] + b['rev_h'][0])
print('  45 days of revenue in year 1 = %.1f M' % (wc0 / 1e6))
p = T(wc_days=45); print(f'  equity-funded 45 days: {p:.2f} {p-p0:+.2f} ({100*(p/p0-1):+.2f} %)')
p = T(wc_days=30); print(f'  equity-funded 30 days: {p:.2f} {p-p0:+.2f} ({100*(p/p0-1):+.2f} %)')
p = T(extra_cost=0.075 * 45 / 365 * (b['rev_e_gross'] + b['rev_h'])); print(f'  revolving facility at 7.5 % on 45 days: {p:.2f} {p-p0:+.2f} ({100*(p/p0-1):+.2f} %)')

print('\n--- dividend trap (distributions limited to retained earnings; no shareholder-loan structure) ---')
def trap_irr(p, legal_reserve=True):
    r = X.build(S, F, p, **kw)
    ni = r['ebitda'] - r['dep_l'] - r['interest'] - r['tax_l']
    cash = 0.0; re = 0.0; dist = np.zeros(N)
    for i in range(N):
        cash += r['eq_op'][i]; re += ni[i]
        d = max(0.0, min(cash, re))
        dist[i] = d; cash -= d; re -= d
    dist[-1] += cash                      # liquidation: remaining cash (= share capital) returned at end
    cf_ = np.concatenate([-r['eq_draw'], dist]); 
    return X.xirr(cf_), dist, r
irr0, dist, r = trap_irr(p0)
print('  equity IRR at %.2f with distributions capped by retained earnings: %.2f %% (vs 14.00 %%); trapped cash peaks at %.0f M' % (p0, irr0 * 100, np.max(np.cumsum(r['eq_op'] - dist)) / 1e6))
pt = brentq(lambda p: trap_irr(p)[0] - 0.14, 100, 300)
print('  tariff for 14 %% under that restriction: %.2f (%+.2f, %+.1f %%)' % (pt, pt - p0, 100 * (pt / p0 - 1)))
print('  year-1 cash to equity %.1f M vs net income %.1f M' % (r['eq_op'][0] / 1e6, (r['ebitda'] - r['dep_l'] - r['interest'] - r['tax_l'])[0] / 1e6))

print('\n--- DSCR profile at the base tariff under Egyptian statutory tax depreciation ---')
for lab, k in (('SL 20 (model)', {}), ('25 % DB, 5-yr loss expiry', dict(dep='db25', loss_expiry=5)), ('30 % + 25 % DB, 5-yr expiry', dict(dep='db25_30', loss_expiry=5))):
    q = X.build(S, F, p0, **dict(kw, **k))
    print(f'  {lab:28s} tax by year (M):', np.round(q['tax_l'][:n] / 1e6, 1))
    print(f'  {"":28s} DSCR:', q['dscr'][:n], ' min %.2f avg %.2f  losses expired unused %.0f M  PV of tax @14 %% %.1f M  @8.27 %% %.1f M  equity IRR %.2f %%' % (
        np.nanmin(q['dscr'][:n]), np.nanmean(q['dscr'][:n]), q['loss_expired'] / 1e6, X.npv_t(q['tax_l'], np.arange(1, N + 1), 0.14) / 1e6,
        X.npv_t(q['tax_l'], np.arange(1, N + 1), 0.0827) / 1e6, X.xirr(q['eq_cf'], q['eq_t']) * 100))
# mixed asset classes: 80 % machinery DB25, 20 % civil SL 5 % (20 yr)
print('\n--- timing sensitivity table (tariff for 14 %) ---')
for sh in (0.0, 0.25, 0.5):
    p = T(op_shift=sh); l = X.tariff_for_project(S, F, b['wacc'], **dict(kw, op_shift=sh))
    print(f'  operating flows shifted +{sh:.2f} yr vs construction draws: tariff {p:.2f} ({100*(p/p0-1):+.2f} %), LCOE {l:.2f}')
