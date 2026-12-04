"""Sceptical re-check of the 'missing funding items' finding (DSRA, receivables, decommissioning, health levy).

Independent re-implementation of finance.cashflows with the four items INSIDE the cash-flow / tax / debt logic
(the reviewer bolted them on after tax with instant tax shields). Read-only with respect to the model.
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


def cf_ext(s, fin, tariff, dsra_months=0.0, dsra_mode='prorata', dsra_yield=0.035, lc_fee=0.0175,
           rec_days=0.0, rec_mode='equity', rev_rate=None, pay_days=0.0, decom_frac=0.0, decom_deductible=True,
           health=0.0, health_deductible=False, health_on_h2=True):
    C, N = len(fin.constr_split), fin.life
    g, rd = fin.gearing, fin.debt_rate
    n = min(fin.debt_tenor, N)
    af = rd / (1.0 - (1.0 + rd) ** (-n)) if rd > 0 else 1.0 / n
    h2_esc = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    rev_rate = rd if rev_rate is None else rev_rate
    # ---- construction, identical to finance.cashflows ----
    spend = np.array(fin.constr_split, float) * s.capex
    bal, idc = 0.0, 0.0
    debt_draw, eq_draw = np.zeros(C), np.zeros(C)
    for j in range(C):
        fee = fin.upfront_fee * g * spend[j]
        need = (spend[j] + fee + rd * bal) / (1.0 - 0.5 * rd * g) if g > 0 else spend[j]
        idc += need - spend[j]
        debt_draw[j], eq_draw[j] = g * need, (1.0 - g) * need
        bal += debt_draw[j]
    debt0 = bal
    dep_base = s.capex + idc
    # ---- DSRA ----
    D = 0.0
    if dsra_months and g > 0:
        m = dsra_months / 12.0
        if dsra_mode == 'prorata':
            # reserve is a use of funds at COD, funded g : (1-g); the debt part carries the upfront fee;
            # the larger debt raises debt service and hence the reserve target (fixed point, closed form)
            k = g / (1.0 - fin.upfront_fee * g)
            D = m * af * debt0 / (1.0 - m * af * k)
            need = D / (1.0 - fin.upfront_fee * g)
            debt_draw[C - 1] += g * need
            eq_draw[C - 1] += (1.0 - g) * need
            dep_base += need - D                      # only the fee is depreciable, the cash reserve is not
            debt0 += g * need
        else:
            D = m * af * debt0
            if dsra_mode == 'equity':
                eq_draw[C - 1] += D
    # ---- operation ----
    y = np.arange(1, N + 1)
    infl = (1.0 + fin.inflation) ** (y - 1)
    gross_e = tariff * s.energy_mwh * (1.0 + fin.tariff_escalation) ** (y - 1)
    rev_e = gross_e * (1.0 - fin.elec_revenue_levy)
    rev_h = s.h2_t * s.h2_price * (1.0 + h2_esc) ** (y - 1)
    rev = rev_e + rev_h + s.other_revenue
    opex = (s.fixed_opex + s.var_opex) * infl
    sust = np.zeros(N)
    for yr, amt in s.sustaining.items():
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    ebitda = rev - opex - sust
    interest, principal, b = np.zeros(N), np.zeros(N), debt0
    ds_level = debt0 * af if debt0 > 0 else 0.0
    for i in range(N):
        if i < n and b > 1e-9:
            interest[i] = rd * b
            principal[i] = ds_level - interest[i]
            b -= principal[i]
    ds = interest + principal
    other_cash = np.zeros(N)          # pre-tax cash items that are also taxable / deductible
    nontax_cash = np.zeros(N)         # cash items with no tax effect
    in_tenor = (y <= n).astype(float)
    if D:
        if dsra_mode in ('prorata', 'equity'):
            other_cash += dsra_yield * D * in_tenor            # interest earned on the reserve
            nontax_cash[n - 1] += D                            # released when the debt is repaid
        elif dsra_mode == 'lc':
            other_cash -= lc_fee * D * in_tenor
    if rec_days or pay_days:
        nwc = rec_days / 365.0 * rev - pay_days / 365.0 * (opex + sust)
        if rec_mode == 'equity':
            nontax_cash -= np.diff(np.concatenate([[0.0], nwc]))
            nontax_cash[-1] += nwc[-1]
        else:
            other_cash -= rev_rate * nwc
    if decom_frac:
        dec = decom_frac * s.capex * (1.0 + fin.inflation) ** (N - 1)
        if decom_deductible:
            other_cash[-1] -= dec
        else:
            nontax_cash[-1] -= dec
    if health:
        hbase = gross_e + (rev_h if health_on_h2 else 0.0) + s.other_revenue
        if health_deductible:
            other_cash -= health * hbase
        else:
            nontax_cash -= health * hbase
    dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0)
    taxable = ebitda + other_cash - dep - interest
    tax, pool = np.zeros(N), 0.0
    for i in range(N):
        ti = taxable[i]
        if ti < 0:
            pool += -ti if fin.loss_carry_forward else 0.0
        else:
            use = min(pool, ti)
            pool -= use
            tax[i] = fin.tax * (ti - use)
    eq_cf = np.concatenate([-eq_draw, ebitda + other_cash + nontax_cash - tax - ds])
    return dict(equity_cf=eq_cf, dsra=D, debt0=debt0, ds=ds, rev=rev, tax=tax, equity=float(eq_draw.sum()),
                cfads=ebitda + other_cash - tax)


def tariff_ext(s, fin, **kw):
    return F._solve_tariff(s, fin, lambda p: F.npv(cf_ext(s, fin, p, **kw)['equity_cf'], fin.target_equity_irr))


SETS = [
    ('DSRA 6 mo, pro-rata funded (cash, 3.5 % yield)', dict(dsra_months=6, dsra_mode='prorata')),
    ('DSRA 6 mo, letter of credit 1.75 %/yr', dict(dsra_months=6, dsra_mode='lc')),
    ('DSRA 6 mo, all sponsor cash', dict(dsra_months=6, dsra_mode='equity')),
    ('receivables 45 d, equity funded', dict(rec_days=45)),
    ('receivables 45 d, revolver at 7.5 %', dict(rec_days=45, rec_mode='revolver')),
    ('receivables 45 d net of 30 d payables, equity', dict(rec_days=45, pay_days=30)),
    ('receivables 30 d, revolver at 7.5 %', dict(rec_days=30, rec_mode='revolver')),
    ('decommissioning 2 % of capex, yr 25', dict(decom_frac=0.02)),
    ('health levy 0.25 % of revenue, not deductible', dict(health=0.0025)),
    ('health levy 0.25 % on electricity revenue only', dict(health=0.0025, health_on_h2=False)),
    ('CENTRAL (reviewer): DSRA pro-rata + WC revolver + decom + health',
     dict(dsra_months=6, rec_days=45, rec_mode='revolver', decom_frac=0.02, health=0.0025)),
    ('LOW: DSRA on LC + WC revolver + decom + health',
     dict(dsra_months=6, dsra_mode='lc', rec_days=45, rec_mode='revolver', decom_frac=0.02, health=0.0025)),
    ('HIGH: DSRA sponsor cash + WC equity + decom + health',
     dict(dsra_months=6, dsra_mode='equity', rec_days=45, decom_frac=0.02, health=0.0025)),
    ('statutory-only: health levy alone', dict(health=0.0025)),
    ('lender-required only: DSRA on LC + health', dict(dsra_months=6, dsra_mode='lc', health=0.0025)),
]


def load(name):
    j = json.load(open(os.path.join(CASES, name + '.json')))
    A = BASE.with_(**j.get('over', {}))
    return A, Design(**j['design']), j['ops']


def run(name, verbose=True):
    A, d, ops = load(name)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, ops)
    t_model = F.tariff_for_equity_irr(s, fin)
    t0 = tariff_ext(s, fin)
    assert abs(t0 - t_model) < 1e-4, (t0, t_model)       # my rebuild reproduces the model exactly with all items off
    out = dict(model_tariff=t_model, capex=s.capex)
    c0 = cf_ext(s, fin, t0)
    if verbose:
        print('\n=== %s: model tariff %.2f (rebuild %.2f), capex %.0f M, debt %.0f M, debt service %.1f M/yr, revenue y1 %.1f M'
              % (name, t_model, t0, s.capex / 1e6, c0['debt0'] / 1e6, c0['ds'][0] / 1e6, c0['rev'][0] / 1e6))
        print('    6-month DSRA = %.1f M = %.2f %% of capex;  45 d of year-1 revenue = %.1f M = %.2f %% of capex'
              % (0.5 * c0['ds'][0] / 1e6, 50 * c0['ds'][0] / s.capex, 45 / 365 * c0['rev'][0] / 1e6,
                 100 * 45 / 365 * c0['rev'][0] / s.capex))
    for lab, kw in SETS:
        t = tariff_ext(s, fin, **kw)
        out[lab] = t
        if verbose:
            print('%-66s %7.2f  (%+5.2f, %+4.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))
    # equity IRR if the tariff stays at the model's value but the items are real
    for lab in ('CENTRAL (reviewer): DSRA pro-rata + WC revolver + decom + health',
                'LOW: DSRA on LC + WC revolver + decom + health',
                'HIGH: DSRA sponsor cash + WC equity + decom + health'):
        kw = dict(SETS)[lab]
        r = F.irr(cf_ext(s, fin, t_model, **kw)['equity_cf'])
        out['irr@model_tariff ' + lab.split(':')[0]] = r
        if verbose:
            print('   equity IRR at the model tariff with %-8s set: %.2f %% (target %.1f %%)'
                  % (lab.split(':')[0], 100 * r, 100 * fin.target_equity_irr))
    return out


if __name__ == '__main__':
    names = sys.argv[1:] or ['F_recommended']
    res = {nm: run(nm) for nm in names}
    json.dump(res, open(os.path.join(HERE, 'rebuild.json'), 'w'), indent=1, default=float)
