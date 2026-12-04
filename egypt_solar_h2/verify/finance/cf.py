"""Independent year-by-year project-finance model (does NOT import finance.py).

Timeline (base convention = what I understand the main model intends):
  construction years 1..C, cash at index t = 0..C-1; operating years 1..N at index t = C..C+N-1.
Everything is nominal USD.  All options default to the main model's conventions so the base run is a like-for-like
rebuild; each option switches one convention so its value can be isolated.
"""
from __future__ import annotations
import numpy as np
from scipy.optimize import brentq


def xirr(cf, t=None):
    cf = np.asarray(cf, float)
    t = np.arange(len(cf), dtype=float) if t is None else np.asarray(t, float)
    f = lambda r: float(np.sum(cf / (1.0 + r) ** t))
    try:
        return brentq(f, -0.9, 3.0, xtol=1e-12)
    except ValueError:
        return float('nan')


def build(S: dict, F: dict, tariff: float, *, levy=0.02,
          # ---- conventions (defaults = main model) ----
          gearing=None,                # override F['gearing']
          debt_on='funded',            # 'funded' (g x (capex+IDC+fees)) | 'overnight' (g x capex, equity funds IDC+fees)
          idc_mode='annual_mid',       # 'annual_mid' (main model) | 'monthly'
          commitment_fee=0.0,          # p.a. on undrawn debt during construction
          fee_upfront=False,           # True: whole fee on total debt at financial close (start of construction)
          debt_profile='annuity',      # 'annuity' | 'equal_principal' | 'sculpt'
          sculpt_dscr=None,            # with 'sculpt': target DSCR; debt amount then set by gearing (ds scaled) or by dscr
          sculpt_on_elec_only=False,
          dep='sl',                    # 'sl' | 'db25' | 'db25_30'
          dep_years=None,
          loss_expiry=None,            # None = unlimited carry-forward, else years
          capitalise_sustaining=False, # True: sustaining capex depreciated (same method) instead of expensed
          sust_dep_years=10,
          tariff_esc=None, h2_esc=None, h2_price_mult=1.0, h2_volume_mult=1.0,
          health_levy=0.0,             # non-deductible share of gross revenue
          dsra_months=0.0, dsra_interest=0.0,
          wc_days=0.0,
          decom_frac=0.0,              # of overnight capex, in year-1 dollars, escalated, paid in year N, deductible
          capex_mult=1.0,
          div_wht=0.0,                 # on positive equity distributions (sponsor-level view)
          op_shift=0.0,                # extra years between construction-period flows and operating flows (0.5 = year-end ops vs mid-year draws)
          linear_tax=False,
          tax_rate=None, debt_rate=None, tenor=None,
          lender_h2_credit=1.0,        # share of H2 revenue counted in lender-case CFADS (reporting only)
          extra_cost=None,             # extra deductible cash cost, nominal USD by operating year (array length N)
          ds_given=None,               # externally fixed debt-service schedule (array, length N); PV at rd must equal debt0
          dsra_geared=False,           # True: DSRA is part of funded cost (g by debt, 1-g by equity) instead of all-equity
          dsra_lc_fee=0.0,             # alternative: DSRA covered by a letter of credit at this p.a. fee (deductible), no cash
          ) -> dict:
    C = len(F['constr_split']); N = int(F['life'])
    g = F['gearing'] if gearing is None else gearing
    rd = F['debt_rate'] if debt_rate is None else debt_rate
    tau = F['tax'] if tax_rate is None else tax_rate
    infl = F['inflation']
    tesc = F['tariff_escalation'] if tariff_esc is None else tariff_esc
    hesc = (infl if F.get('h2_escalation') is None else F['h2_escalation']) if h2_esc is None else h2_esc
    n = min(int(F['debt_tenor'] if tenor is None else tenor), N)
    capex = S['capex'] * capex_mult
    spend = np.array(F['constr_split'], float) * capex
    fee_rate = F['upfront_fee']

    y = np.arange(1, N + 1)
    esc = (1 + infl) ** (y - 1)
    rev_e_gross = tariff * S['energy_mwh'] * (1 + tesc) ** (y - 1)
    levy_paid = levy * rev_e_gross
    rev_h = S['h2_t'] * h2_volume_mult * S['h2_price'] * h2_price_mult * (1 + hesc) ** (y - 1)
    other = np.full(N, S.get('other_revenue', 0.0))
    opex = (S['fixed_opex'] + S['var_opex']) * esc
    sust = np.zeros(N)
    for yr, amt in S['sustaining'].items():
        yr = int(yr)
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1 + infl) ** (yr - 1)
    decom = np.zeros(N)
    if decom_frac:
        decom[-1] = decom_frac * S['capex'] * (1 + infl) ** (N - 1)
    health = health_levy * (rev_e_gross + rev_h + other)
    sust_cash = sust.copy()
    sust_exp = np.zeros(N) if capitalise_sustaining else sust
    xc = np.zeros(N) if extra_cost is None else np.asarray(extra_cost, float)
    ebitda_tax = rev_e_gross - levy_paid + rev_h + other - opex - sust_exp - decom - xc  # taxable operating result before D&A
    cash_pre_tax = rev_e_gross - levy_paid + rev_h + other - opex - sust_cash - decom - health - xc

    # ---- construction funding -------------------------------------------------------------------------
    if idc_mode == 'annual_mid':
        bal = 0.0; debt_draw = np.zeros(C); eq_draw = np.zeros(C); idc = 0.0; fees = 0.0
        for j in range(C):
            fee = fee_rate * g * spend[j]
            if debt_on == 'funded':
                need = (spend[j] + fee + rd * bal) / (1 - 0.5 * rd * g) if g > 0 else spend[j]
                dd = g * need
            else:   # debt = g x overnight spend only; equity pays fees and all interest in cash
                dd = g * spend[j]
                need = spend[j] + fee + rd * bal + 0.5 * rd * dd
            debt_draw[j] = dd; eq_draw[j] = need - dd
            idc += need - spend[j] - fee; fees += fee
            bal += dd
        debt0 = bal
        t_con = np.arange(C, dtype=float)
        eq_con = -eq_draw
    else:
        # monthly: uniform spend within each construction year, pro-rata funding, interest accrues monthly and is
        # capitalised (funded g by debt, 1-g by equity), fee on each draw or upfront, commitment fee on undrawn.
        M = 12 * C
        rm = (1 + rd) ** (1 / 12) - 1
        sp = np.repeat(spend / 12.0, 12)
        # two-pass: need total debt for upfront fee / commitment fee -> iterate
        debt_total = g * capex * 1.1
        for _ in range(60):
            bal = 0.0; eq_m = np.zeros(M); idc = 0.0; fees = 0.0
            for m in range(M):
                intr = rm * bal
                cf_ = commitment_fee / 12.0 * max(debt_total - bal, 0.0)
                fee = (fee_rate * debt_total if (fee_upfront and m == 0) else (0.0 if fee_upfront else fee_rate * g * sp[m]))
                need = sp[m] + intr + cf_ + fee
                if debt_on == 'funded':
                    dd = g * need
                else:
                    dd = g * sp[m]
                eq_m[m] = need - dd
                bal += dd
                idc += intr + cf_; fees += fee
            if abs(bal - debt_total) < 1.0:
                break
            debt_total = bal
        debt0 = bal
        # monthly equity draws at month ends, months counted from start of construction; COD at month M.
        # Put them on the annual index so that COD sits at t = C - 0.5 (i.e. main-model mid-year reading: draws of
        # year j centred on j, first operating flow at C  -> COD half a year before it).
        t_con = (np.arange(1, M + 1) / 12.0) - 0.5
        eq_con = -eq_m
        eq_draw = eq_m.reshape(C, 12).sum(1)
    funded = capex + idc + fees

    # ---- DSRA / working capital (funded at COD pro rata debt/equity? -> conservatively by equity+debt at g) ----
    # handled after debt schedule (needs DS); sized on first-year DS.

    # ---- depreciation ---------------------------------------------------------------------------------
    def dep_schedule(base, start=1, method=dep, years=None):
        d = np.zeros(N)
        yrs = (F['dep_years'] if dep_years is None else dep_years) if years is None else years
        if method == 'sl':
            for k in range(start, min(start + yrs, N + 1)):
                d[k - 1] = base / yrs
        else:
            b = base
            for k in range(start, N + 1):
                if method == 'db25_30' and k == start:
                    a = 0.30 * b; b -= a
                    x = 0.25 * b; b -= x; d[k - 1] = a + x
                else:
                    x = 0.25 * b; b -= x; d[k - 1] = x
            # residual written off in final year (asset retired)
            d[N - 1] += b
        return d

    def dep_total(base):
        d = dep_schedule(base)
        if capitalise_sustaining:
            for k in range(1, N + 1):
                if sust[k - 1] > 0:
                    if dep == 'sl':
                        yrs = min(sust_dep_years, N - k + 1)
                        d += dep_schedule(sust[k - 1], start=k, method='sl', years=yrs)
                    else:
                        d += dep_schedule(sust[k - 1], start=k, method='db25')
        return d

    def tax_calc(taxable):
        if linear_tax:
            return tau * taxable, np.zeros(N), 0.0
        tax = np.zeros(N); pool_hist = np.zeros(N); expired = 0.0
        losses = []      # list of [year_created, amount]
        for i in range(N):
            ti = taxable[i]
            if loss_expiry is not None:
                keep = []
                for yc, a in losses:
                    if i - yc > loss_expiry:
                        expired += a
                    else:
                        keep.append([yc, a])
                losses = keep
            if ti < 0:
                losses.append([i, -ti])
            else:
                rem = ti
                for L in losses:
                    u = min(L[1], rem); L[1] -= u; rem -= u
                    if rem <= 0: break
                losses = [L for L in losses if L[1] > 1e-9]
                tax[i] = tau * rem
            pool_hist[i] = sum(a for _, a in losses)
        return tax, pool_hist, expired

    # ---- unlevered ------------------------------------------------------------------------------------
    dep_u = dep_total(capex)
    tax_u, _, _ = tax_calc(ebitda_tax - dep_u)
    proj_op = cash_pre_tax - tax_u
    pr_cf = np.concatenate([-spend, proj_op])
    pr_t = np.concatenate([np.arange(C, dtype=float), C + op_shift + np.arange(N)])

    # ---- debt ----------------------------------------------------------------------------------------
    dep_l = dep_total(funded)
    dsra_debt = 0.0
    if dsra_geared and dsra_months > 0 and debt_profile == 'annuity' and debt0 > 0:
        a_ = rd / (1 - (1 + rd) ** (-n)); m_ = dsra_months / 12.0
        dsra_amt = m_ * a_ * debt0 / (1 - m_ * a_ * g)       # DSRA = m x DS, DS = a x (debt0 + g x DSRA)
        dsra_debt = g * dsra_amt
        debt0 = debt0 + dsra_debt
    interest = np.zeros(N); principal = np.zeros(N)
    if debt_profile == 'annuity':
        ds_level = debt0 * rd / (1 - (1 + rd) ** (-n)) if debt0 > 0 else 0.0
        b = debt0
        for i in range(n):
            interest[i] = rd * b; principal[i] = ds_level - interest[i]; b -= principal[i]
        tax_l, pool, expired = tax_calc(ebitda_tax - dep_l - interest)
    elif debt_profile == 'equal_principal':
        b = debt0
        for i in range(n):
            interest[i] = rd * b; principal[i] = debt0 / n; b -= principal[i]
        tax_l, pool, expired = tax_calc(ebitda_tax - dep_l - interest)
    elif debt_profile == 'given':
        b = debt0
        for i in range(n):
            interest[i] = rd * b; principal[i] = ds_given[i] - interest[i]; b -= principal[i]
        assert abs(b) < 1e-3 * max(debt0, 1.0), ('ds_given inconsistent with debt0', b, debt0)
        tax_l, pool, expired = tax_calc(ebitda_tax - dep_l - interest)
    elif debt_profile == 'sculpt':
        # DS_t proportional to CFADS_t (lender case), scaled so PV at rd equals debt0. Tax depends on interest -> iterate.
        tax_l = np.zeros(N)
        for _ in range(200):
            cf_l = cash_pre_tax - tax_l - (1 - lender_h2_credit) * rev_h if sculpt_on_elec_only else cash_pre_tax - tax_l
            shape = np.maximum(cf_l[:n], 1e-9)
            k = debt0 / np.sum(shape / (1 + rd) ** np.arange(1, n + 1))
            ds_ = k * shape
            b = debt0; i_new = np.zeros(N); p_new = np.zeros(N)
            for i in range(n):
                i_new[i] = rd * b; p_new[i] = ds_[i] - i_new[i]; b -= p_new[i]
            tax_new, pool, expired = tax_calc(ebitda_tax - dep_l - i_new)
            done = np.max(np.abs(tax_new - tax_l)) < 1e-3 and np.max(np.abs(i_new - interest)) < 1e-3
            tax_l, interest, principal = tax_new, i_new, p_new
            if done: break
    ds = interest + principal
    cfads = cash_pre_tax - tax_l
    cfads_lender = cfads - (1 - lender_h2_credit) * rev_h
    with np.errstate(divide='ignore', invalid='ignore'):
        dscr = np.where(ds > 0, cfads / ds, np.nan)
        dscr_l = np.where(ds > 0, cfads_lender / ds, np.nan)

    eq_op = cfads - ds
    # DSRA: funded at COD (cash, by equity -- lenders do not gear the reserve in this simple treatment unless noted),
    # earns dsra_interest, released at end of debt tenor.
    extra_t = []; extra_cf = []
    dsra = dsra_months / 12.0 * (ds[0] if n > 0 else 0.0)
    if dsra > 0:
        # funded at COD; COD sits half a year after the last construction-year index in the mid-year reading
        extra_t += [C - 0.5]; extra_cf += [-(dsra - dsra_debt)]
        eq_op = eq_op.copy()
        eq_op[:n] += dsra * dsra_interest * (1 - tau)
        eq_op[n - 1] += dsra
    wc = wc_days / 365.0 * (rev_e_gross + rev_h + other)
    if wc_days > 0:
        dwc = np.diff(np.concatenate([[0.0], wc]))
        eq_op = eq_op - dwc
        eq_op[-1] += wc[-1]
        proj_op2 = proj_op - dwc; proj_op2[-1] += wc[-1]
        pr_cf = np.concatenate([-spend, proj_op2])
    if div_wht > 0:
        eq_op = np.where(eq_op > 0, eq_op * (1 - div_wht), eq_op)
    eq_cf = np.concatenate([eq_con, extra_cf, eq_op])
    eq_t = np.concatenate([t_con, extra_t, C + op_shift + np.arange(N)])

    return dict(y=y, rev_e_gross=rev_e_gross, levy=levy_paid, rev_h=rev_h, opex=opex, sust=sust_cash, decom=decom,
                health=health, ebitda=cash_pre_tax, dep_l=dep_l, interest=interest, principal=principal, ds=ds,
                tax_l=tax_l, tax_u=tax_u, cfads=cfads, cfads_lender=cfads_lender, dscr=dscr, dscr_lender=dscr_l,
                eq_op=eq_op, eq_cf=eq_cf, eq_t=eq_t, pr_cf=pr_cf, pr_t=pr_t, debt0=debt0, idc=idc, fees=fees,
                funded=funded, eq_draw=eq_draw, spend=spend, n=n, C=C, N=N, loss_pool=pool, loss_expired=expired,
                dsra=dsra, wc0=float(wc[0]) if wc_days > 0 else 0.0,
                wacc=g * rd * (1 - tau) + (1 - g) * F['target_equity_irr'])


def npv_t(cf, t, r):
    return float(np.sum(np.asarray(cf) / (1 + r) ** np.asarray(t)))


def tariff_for_equity(S, F, target=None, **kw):
    k = F['target_equity_irr'] if target is None else target
    f = lambda p: (lambda r: npv_t(r['eq_cf'], r['eq_t'], k))(build(S, F, p, **kw))
    return brentq(f, -1e6, 1e9, xtol=1e-9, rtol=1e-14, maxiter=500)


def tariff_for_project(S, F, rate, **kw):
    f = lambda p: (lambda r: npv_t(r['pr_cf'], r['pr_t'], rate))(build(S, F, p, **kw))
    return brentq(f, -1e6, 1e9, xtol=1e-9, rtol=1e-14, maxiter=500)


def summary(S, F, tariff, **kw):
    r = build(S, F, tariff, **kw)
    n = r['n']
    return dict(tariff=tariff, equity_irr=xirr(r['eq_cf'], r['eq_t']), project_irr=xirr(r['pr_cf'], r['pr_t']),
                min_dscr=float(np.nanmin(r['dscr'][:n])), avg_dscr=float(np.nanmean(r['dscr'][:n])),
                min_dscr_lender=float(np.nanmin(r['dscr_lender'][:n])), avg_dscr_lender=float(np.nanmean(r['dscr_lender'][:n])),
                debt=r['debt0'], idc=r['idc'], fees=r['fees'], idc_plus_fees=r['idc'] + r['fees'], funded=r['funded'],
                equity=float(np.sum(r['eq_draw'])), wacc=r['wacc'])
