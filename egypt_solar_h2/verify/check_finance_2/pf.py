"""Verifier's own cash-flow builder (check_finance_2). Written independently of verify/finance/cf.py.

Base options reproduce finance.cashflows() exactly (checked in 01_rebuild.py against finance.py itself).
Time axis in "index years": construction year j at index j-1, operating year y at index C+y-1 (as finance.py).
Because finance.py charges half a year of interest on each construction year's draw, the indices read as
mid-years: COD is at index C-0.5 and the end of operating year y at index C+y-0.5.

Extra items (all off by default):
  commitment_fee   p.a. on undrawn senior debt during construction, capitalised and funded pro rata
  dsra_months      months of debt service held in reserve from COD until the last debt-service date
  dsra_mode        'equity'  cash, paid in by equity at COD
                   'funded'  cash, part of funded cost: gearing x by term debt, rest equity; not depreciable
                   'lc'      letter of credit: fee dsra_lc_fee p.a. on the reserve amount, deductible
  dsra_yield       interest earned on a cash reserve (taxable)
  recv_days        receivables, days of gross revenue (electricity + hydrogen)
  pay_days         payables, days of opex + sustaining capex (offsets receivables)
  tax_lag          years between tax accrual (mid-year) and payment (source of working capital)
  wc_mode          'equity' (changes in net working capital come out of distributions),
                   'funded' (initial net working capital in funded cost at gearing, growth from distributions),
                   'revolver' (carried on a revolving facility at wc_rate, interest deductible)
  health_levy      share of gross revenue, NOT deductible
  decom_frac       share of overnight capex (year-1 dollars, escalated), paid in the last year, deductible
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq


def build(s, fin, tariff, *, commitment_fee=0.0, dsra_months=0.0, dsra_mode='equity', dsra_yield=0.0,
          dsra_lc_fee=0.02, dsra_t_in=None, recv_days=0.0, pay_days=0.0, tax_lag=0.0, wc_mode='equity',
          wc_rate=0.075, health_levy=0.0, decom_frac=0.0, capex_mult=1.0):
    C, N = len(fin.constr_split), fin.life
    g, rd, tau = fin.gearing, fin.debt_rate, fin.tax
    h2_esc = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    capex = s.capex * capex_mult
    spend = np.array(fin.constr_split, float) * capex
    n = min(fin.debt_tenor, N)
    ann = rd / (1.0 - (1.0 + rd) ** (-n))

    # ---- construction (same algebra as finance.py, plus commitment fee on the undrawn commitment) ----------
    D = g * capex * 1.07
    for _ in range(200):
        bal, idc, cfee_tot = 0.0, 0.0, 0.0
        debt_draw, eq_draw = np.zeros(C), np.zeros(C)
        for j in range(C):
            fee = fin.upfront_fee * g * spend[j]
            # undrawn average in the year = D - bal - 0.5 * draw ; draw = g * need  -> solve linear eq. for need
            # need = spend + fee + rd*bal + 0.5*rd*g*need + cf*(D - bal - 0.5*g*need)
            num = spend[j] + fee + rd * bal + commitment_fee * (D - bal)
            den = 1.0 - 0.5 * rd * g + 0.5 * commitment_fee * g
            need = num / den
            cfee_tot += commitment_fee * (D - bal - 0.5 * g * need)
            idc += need - spend[j]
            debt_draw[j], eq_draw[j] = g * need, (1.0 - g) * need
            bal += debt_draw[j]
        if abs(bal - D) < 1e-3:
            break
        D = bal
    debt0 = bal
    dep_base = capex + idc

    # ---- operations -------------------------------------------------------------------------------------
    y = np.arange(1, N + 1)
    infl = (1.0 + fin.inflation) ** (y - 1)
    rev_e_gross = tariff * s.energy_mwh * (1.0 + fin.tariff_escalation) ** (y - 1)
    rev_e = rev_e_gross * (1.0 - fin.elec_revenue_levy)
    rev_h = s.h2_t * s.h2_price * (1.0 + h2_esc) ** (y - 1)
    opex = (s.fixed_opex + s.var_opex) * infl
    sust = np.zeros(N)
    for yr, amt in s.sustaining.items():
        yr = int(yr)
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    decom = np.zeros(N)
    decom[-1] = decom_frac * s.capex * (1.0 + fin.inflation) ** (N - 1)
    ebitda = rev_e + rev_h + s.other_revenue - opex - sust - decom
    gross_rev = rev_e_gross + rev_h + s.other_revenue
    health = health_levy * gross_rev

    # ---- DSRA sizing and funding --------------------------------------------------------------------------
    m = dsra_months / 12.0
    dsra, dsra_debt = 0.0, 0.0
    if m > 0:
        if dsra_mode == 'funded':
            dsra = m * ann * debt0 / (1.0 - m * ann * g)      # reserve covers service on the debt that funds it too
            dsra_debt = g * dsra
        else:
            dsra = m * ann * debt0
    debt_cod = debt0 + dsra_debt

    # ---- working capital ------------------------------------------------------------------------------------
    nwc = recv_days / 365.0 * gross_rev - pay_days / 365.0 * (opex + sust)
    wc_debt = g * nwc[0] if (wc_mode == 'funded' and recv_days > 0) else 0.0
    debt_cod += wc_debt

    # ---- debt ---------------------------------------------------------------------------------------------
    ds_level = debt_cod * ann
    interest, principal, b = np.zeros(N), np.zeros(N), debt_cod
    for i in range(n):
        interest[i] = rd * b
        principal[i] = ds_level - interest[i]
        b -= principal[i]
    ds = interest + principal

    # ---- deductible financing extras ----------------------------------------------------------------------
    in_tenor = (y <= n).astype(float)
    lc_fee = dsra_lc_fee * dsra * in_tenor if (m > 0 and dsra_mode == 'lc') else np.zeros(N)
    dsra_income = dsra_yield * dsra * in_tenor if (m > 0 and dsra_mode != 'lc') else np.zeros(N)
    rev_int = wc_rate * np.maximum(nwc, 0.0) if wc_mode == 'revolver' else np.zeros(N)

    dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0)
    taxable = ebitda - dep - interest - lc_fee + dsra_income - rev_int
    tax, pool = np.zeros(N), 0.0
    for i in range(N):
        ti = taxable[i]
        if ti < 0:
            pool += -ti if fin.loss_carry_forward else 0.0
        else:
            use = min(pool, ti)
            pool -= use
            tax[i] = tau * (ti - use)

    # tax payment lag: payable = tax_lag x this year's tax (lag <= 1 yr)
    tax_pay = tax_lag * tax
    d_taxpay = np.diff(np.concatenate([[0.0], tax_pay]))
    tax_cash = tax - d_taxpay
    tax_cash[-1] += tax_pay[-1]                        # settled at the end (slightly generous on timing)

    eq_op = ebitda - tax_cash - ds - health - lc_fee + dsra_income - rev_int
    times = [np.arange(C, dtype=float)]
    flows = [-eq_draw]

    # working capital cash effect
    if recv_days > 0 or pay_days > 0:
        dn = np.diff(np.concatenate([[0.0], nwc]))
        if wc_mode == 'revolver':
            pass                                        # carried by the facility; only interest hits equity
        elif wc_mode == 'funded':
            # initial NWC paid in at COD (g debt, 1-g equity); later growth out of distributions
            times.append(np.array([C - 0.5])); flows.append(np.array([-(1.0 - g) * nwc[0]]))
            dn2 = dn.copy(); dn2[0] = 0.0
            eq_op = eq_op - dn2
            eq_op[-1] += nwc[-1]
        else:
            eq_op = eq_op - dn
            eq_op[-1] += nwc[-1]                        # collected at the end (generous: ~45 days later in reality)

    # DSRA cash
    if m > 0 and dsra_mode in ('equity', 'funded'):
        t_in = (C - 0.5) if dsra_t_in is None else dsra_t_in
        times.append(np.array([t_in])); flows.append(np.array([-(dsra - dsra_debt)]))
        times.append(np.array([C + n - 0.5])); flows.append(np.array([dsra]))      # released on the last service date

    times.append(C + np.arange(N, dtype=float)); flows.append(eq_op)
    t = np.concatenate(times); cf = np.concatenate(flows)
    cfads = ebitda - tax_cash - health - lc_fee + dsra_income - rev_int
    dscr = np.where(ds > 0, cfads / np.where(ds > 0, ds, 1.0), np.nan)
    return dict(t=t, cf=cf, eq_op=eq_op, eq_draw=eq_draw, debt0=debt0, debt_cod=debt_cod, idc=idc, cfee=cfee_tot,
                dsra=dsra, nwc=nwc, ds=ds, tax=tax, rev_e_gross=rev_e_gross, rev_h=rev_h, opex=opex, sust=sust,
                health=health, lc_fee=lc_fee, rev_int=rev_int, dscr=dscr, n=n, C=C, N=N, decom=decom,
                equity_in=float(eq_draw.sum()))


def npv(r, k):
    return float(np.sum(r['cf'] / (1.0 + k) ** r['t']))


def tariff(s, fin, k=None, **kw):
    k = fin.target_equity_irr if k is None else k
    return brentq(lambda p: npv(build(s, fin, p, **kw), k), -500.0, 5000.0, xtol=1e-9, rtol=1e-13)


def eq_irr(s, fin, p, **kw):
    r = build(s, fin, p, **kw)
    return brentq(lambda k: npv(r, k), -0.5, 2.0, xtol=1e-12)
