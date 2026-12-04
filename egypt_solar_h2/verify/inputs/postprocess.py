"""Input-fidelity lens, part 4: items that are not params (battery DC-block replacement, DSRA, receivables,
decommissioning, health levy) applied on top of a design; corrected combos; insurance double count combined.

usage: python postprocess.py            -> F_recommended (stored) and, if present, the two re-optimised designs
"""
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import finance as F
import model as M
from optimize import Design
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
REC = dict(gt_units=1, h2_reserve_hours=8.0)
res = {}


def full_tariff(A, d, ops, batt_repl_year=None, batt_repl_cost=55.0, dsra_months=0.0, wc_days=0.0, decom_frac=0.0,
                health=0.0, dsra_yield=0.035, dsra_mode='prorata', wc_mode='equity'):
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, ops)
    if batt_repl_year is not None:
        sus = dict(s.sustaining)
        for y in range(batt_repl_year + 1, fin.life + 1):
            sus[y] = sus.get(y, 0.0) - A.bess_augment_per_kwh_yr * 1000.0 * d.bess_mwh
        sus[batt_repl_year] = sus.get(batt_repl_year, 0.0) + batt_repl_cost * 1000.0 * d.bess_mwh
        s = replace(s, sustaining=sus)
    C, N = len(fin.constr_split), fin.life
    g, rd = fin.gearing, fin.debt_rate
    n = min(fin.debt_tenor, N)

    def npv_eq(p):
        cf = F.cashflows(s, fin, p)
        eq = cf['equity_cf'].copy()
        ds = cf['debt_service']
        if dsra_months:
            bal = dsra_months / 12.0 * ds[0]
            if dsra_mode == 'equity':                 # all cash from sponsors at COD
                eq[C - 1] -= bal
                eq[C:C + n] += dsra_yield * bal * (1 - fin.tax)
                eq[C + n - 1] += bal
            elif dsra_mode == 'prorata':              # funded 70/30 like the rest of the project, extra annuity debt
                eq[C - 1] -= (1 - g) * bal
                ann = g * bal * rd / (1 - (1 + rd) ** (-n))
                b = g * bal
                for i in range(n):
                    intr = rd * b
                    b -= ann - intr
                    eq[C + i] += -ann + fin.tax * intr + dsra_yield * bal * (1 - fin.tax)
                eq[C + n - 1] += bal
            elif dsra_mode == 'lc':                   # letter of credit at 1.75 %/yr
                eq[C:C + n] -= 0.0175 * bal * (1 - fin.tax)
        if wc_days:
            wc = wc_days / 365.0 * cf['revenue']
            dwc = np.diff(np.concatenate([[0.0], wc]))
            if wc_mode == 'equity':
                eq[C:] -= dwc
                eq[-1] += wc[-1]
            else:                                     # revolving facility at the debt rate
                eq[C:] -= rd * wc * (1 - fin.tax)
        if decom_frac:
            eq[-1] -= decom_frac * s.capex * (1 + fin.inflation) ** (N - 1) * (1 - fin.tax)
        if health:
            eq[C:] -= health * cf['revenue']
        return F.npv(eq, fin.target_equity_irr)

    return F._solve_tariff(s, fin, npv_eq)


def report(tag, A, d, ops):
    t0 = full_tariff(A, d, ops)
    r = dict(base=t0)
    print('\n=== %s: base tariff %.2f ===' % (tag, t0))
    for lab, kw in (
        ('battery DC blocks replaced yr 20 @55', dict(batt_repl_year=20)),
        ('DSRA 6 months, pro-rata funded', dict(dsra_months=6, dsra_mode='prorata')),
        ('DSRA 6 months, letter of credit 1.75 %', dict(dsra_months=6, dsra_mode='lc')),
        ('DSRA 6 months, all equity', dict(dsra_months=6, dsra_mode='equity')),
        ('receivables 45 d, equity funded', dict(wc_days=45)),
        ('receivables 45 d, revolver at 7.5 %', dict(wc_days=45, wc_mode='revolver')),
        ('decommissioning 2 %', dict(decom_frac=0.02)),
        ('health levy 0.25 % of revenue', dict(health=0.0025)),
        ('funding set central (DSRA pro-rata + WC revolver + decom + health)', dict(dsra_months=6, wc_days=45, wc_mode='revolver', decom_frac=0.02, health=0.0025)),
        ('funding set high (DSRA equity + WC equity + decom + health)', dict(dsra_months=6, dsra_mode='equity', wc_days=45, decom_frac=0.02, health=0.0025)),
        ('battery yr 20 + funding set central', dict(batt_repl_year=20, dsra_months=6, wc_days=45, wc_mode='revolver', decom_frac=0.02, health=0.0025)),
    ):
        t = full_tariff(A, d, ops, **kw)
        r[lab] = t
        print('%-68s %.2f (%+.2f, %+.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))
    res[tag] = r


j = json.load(open(os.path.join(CASES, 'F_recommended.json')))
d, ops = Design(**j['design']), j['ops']
A0 = BASE.with_(**REC)
report('F_recommended (stored)', A0, d, ops)

# corrected combos at the fixed stored design
t0 = M.financials(A0, d, ops)['tariff_for_equity_hurdle']
print('\n--- combos at fixed F_recommended design ---')
for lab, kw in (('ely 1500 + diesel 0.65', dict(ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)),
                ('PV FOM 5.68 + BESS FOM 0.8 % (insurance counted once)', dict(pv_fom_per_kwac=5.68, bess_fom_pct=0.008)),
                ('recommended param set (ely 1500, diesel 0.65, store 833, FOM fixes)',
                 dict(ely_capex_per_kw=1500.0, diesel_price_per_l=0.65, h2_store_per_kg=833.0, pv_fom_per_kwac=5.68, bess_fom_pct=0.008))):
    t = M.financials(A0.with_(**kw), d, ops)['tariff_for_equity_hurdle']
    res.setdefault('combos', {})[lab] = t
    print('%-70s %.2f (%+.2f, %+.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))

for tag in ('centred_h2', 'recommended_set'):
    p = os.path.join(HERE, 'solve_%s.json' % tag)
    if os.path.exists(p):
        jj = json.load(open(p))
        if 'design' in jj:
            A = BASE.with_(**jj['over'])
            report('re-optimised: ' + tag + ' ' + json.dumps(jj['over']), A, Design(**jj['design']), jj['ops'])

json.dump(res, open(os.path.join(HERE, 'postprocess.json'), 'w'), indent=1, default=float)
