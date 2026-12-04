"""Independent project-finance cash-flow model (review lens: finance).

Written from scratch; does NOT import finance.py. Reads plant-level inputs from fin_inputs.json (dumped by
a0_dump_inputs.py through model.streams) and builds an explicit year-by-year table.

Time axis: tau = 0 is the start of construction. Construction year j (1..C) is [j-1, j]; COD at tau = C;
operating year y (1..N) is [C+y-1, C+y]. Base convention = every flow of a year sits at the END of that year
(this is what finance.py does: index 0,1 = construction years, 2..26 = operating years).

Every convention that finance.py hard-codes is an option here so that its value can be measured.
"""
from __future__ import annotations

import json
import numpy as np
from scipy.optimize import brentq

HERE = '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance'

BASE_OPT = dict(
    # horizon / macro
    life=25, constr_split=(0.4, 0.6), inflation=0.023, tariff_esc=0.0, h2_esc=None,
    # tax
    tax=0.225, dep='sl', dep_years=20, db_rate=0.25, db_first_year=0.0, civil_share=0.0, civil_years=20,
    loss_expiry=None, capitalise_sustaining=False,
    # debt
    gearing=0.70, debt_rate=0.075, tenor=18, fee=0.02, fee_base='spend', commitment_fee=0.0,
    funding='prorata',            # prorata | equity_first | equity_last | debt_on_overnight
    repay='annuity',              # annuity | sculpt | equal_principal
    sculpt_h2_credit=1.0,         # share of H2 revenue that counts in the sculpting / lender CFADS
    # levies and missing items
    levy=0.02, health_levy=0.0, dsra_months=0.0, dsra_yield=0.0, wc_days=0.0, decom_frac=0.0,
    div_wht=0.0, wht_mode='all', capex_mult=1.0,
    # returns / timing
    equity_irr=0.14, constr_shift=0.0, op_shift=0.0,   # shifts (years) relative to year-end; -0.5 = mid-year
    h2_volume_mult=1.0, h2_price_mult=1.0,
)


def load(case='F_recommended'):
    return json.load(open(f'{HERE}/fin_inputs.json'))[case]


def opts_from(inp, **kw):
    f = inp['fin']
    o = dict(BASE_OPT)
    o.update(life=f['life'], constr_split=tuple(f['constr_split']), inflation=f['inflation'], tax=f['tax'],
             dep_years=f['dep_years'], gearing=f['gearing'], debt_rate=f['debt_rate'], tenor=f['debt_tenor'],
             fee=f['upfront_fee'], equity_irr=f['target_equity_irr'], tariff_esc=f['tariff_escalation'],
             h2_esc=f['h2_escalation'], levy=inp['land_levy'])
    o.update(kw)
    return o


# ---------------------------------------------------------------------------------------------------------------
def xnpv(cf, times, r):
    return float(np.sum(np.asarray(cf, float) / (1.0 + r) ** np.asarray(times, float)))


def xirr(cf, times):
    f = lambda r: xnpv(cf, times, r)
    lo, hi = -0.95, 3.0
    try:
        if f(lo) * f(hi) > 0:
            return float('nan')
        return brentq(f, lo, hi, xtol=1e-12, rtol=1e-12, maxiter=500)
    except Exception:
        return float('nan')


# ---------------------------------------------------------------------------------------------------------------
def construction(capex, o, dsra_target=0.0):
    """Sources and uses during construction. Returns per-year arrays and totals.

    Interest accrues on the opening balance for the full year and on the year's draw for half a year
    (draws spread evenly through the year); all interest and fees are capitalised (funded like any other use).
    Solved by fixed-point iteration, not by the closed form used in finance.py.
    """
    C = len(o['constr_split'])
    g, rd = o['gearing'], o['debt_rate']
    spend = np.array(o['constr_split'], float) * capex
    mode = o['funding']
    debt_draw, eq_draw = np.zeros(C), np.zeros(C)
    interest, fees, cfee = np.zeros(C), np.zeros(C), np.zeros(C)
    dsra = np.zeros(C)
    dsra[-1] = dsra_target
    # iterate on total funded cost TF (needed for fee on commitment, equity-first / equity-last)
    TF = capex * 1.07 + dsra_target
    for _ in range(300):
        D_total = g * TF if mode != 'debt_on_overnight' else g * capex
        E_total = TF - D_total
        if o['fee_base'] == 'spend':
            fees = o['fee'] * g * spend                      # finance.py convention
        else:                                                # paid at financial close on the commitment
            fees = np.zeros(C); fees[0] = o['fee'] * D_total
        bal = 0.0
        e_left, d_left = E_total, D_total
        for j in range(C):
            # fixed point for this year's interest
            intr = rd * bal
            for _k in range(200):
                undrawn_open = max(D_total - bal, 0.0)
                uses = spend[j] + fees[j] + dsra[j] + intr + cfee[j]
                if mode == 'prorata':
                    dd = g * uses
                elif mode == 'equity_first':
                    ee = min(e_left, uses); dd = uses - ee
                elif mode == 'equity_last':
                    dd = min(d_left, uses)
                elif mode == 'debt_on_overnight':
                    dd = g * spend[j]
                cf_new = o['commitment_fee'] * max(undrawn_open - 0.5 * dd, 0.0)
                intr_new = rd * (bal + 0.5 * dd)
                if abs(intr_new - intr) < 1e-6 and abs(cf_new - cfee[j]) < 1e-6:
                    intr, cfee[j] = intr_new, cf_new
                    break
                intr, cfee[j] = intr_new, cf_new
            uses = spend[j] + fees[j] + dsra[j] + intr + cfee[j]
            if mode == 'prorata':
                dd = g * uses
            elif mode == 'equity_first':
                ee = min(e_left, uses); dd = uses - ee
            elif mode == 'equity_last':
                dd = min(d_left, uses)
            elif mode == 'debt_on_overnight':
                dd = g * spend[j]
            debt_draw[j], eq_draw[j], interest[j] = dd, uses - dd, intr
            bal += dd
            e_left -= eq_draw[j]; d_left -= dd
        TF_new = float(spend.sum() + fees.sum() + dsra.sum() + interest.sum() + cfee.sum())
        if abs(TF_new - TF) < 1e-3:
            TF = TF_new
            break
        TF = TF_new
    return dict(spend=spend, fees=fees, idc=interest, cfee=cfee, dsra=dsra, debt_draw=debt_draw, eq_draw=eq_draw,
                debt0=float(debt_draw.sum()), equity=float(eq_draw.sum()), funded=TF,
                fin_cost=float(fees.sum() + interest.sum() + cfee.sum()))


def dep_schedule(base, additions, o, N):
    """Tax depreciation per operating year for an initial base (in service at COD) plus yearly additions."""
    dep = np.zeros(N)
    if o['dep'] == 'sl':
        n = o['dep_years']
        dep[:min(n, N)] += base / n
        for i, a in enumerate(additions):
            if a > 0:
                yrs = min(n, N - i)                     # write off over n years or the remaining life
                dep[i:i + yrs] += a / yrs
        return dep
    # Egyptian statutory: machinery pool on declining balance (+ optional first-year allowance), civil works SL
    cs = o['civil_share']
    civ = base * cs
    dep[:min(o['civil_years'], N)] += civ / o['civil_years']
    pool = 0.0
    r, a1 = o['db_rate'], o['db_first_year']
    for i in range(N):
        add = (base * (1 - cs) if i == 0 else 0.0) + additions[i]
        d = a1 * add
        pool += add - d
        d2 = r * pool
        pool -= d2
        dep[i] = dep[i] + d + d2
    return dep


def tax_with_losses(taxable, rate, expiry):
    """Tax with loss carry-forward; expiry=None -> unlimited, else losses of year i usable in i+1..i+expiry."""
    N = len(taxable)
    tax = np.zeros(N)
    vint = []                                           # [year_index, remaining]
    expired = 0.0
    for i in range(N):
        if expiry is not None:
            keep = []
            for v in vint:
                if i - v[0] > expiry:
                    expired += v[1]
                else:
                    keep.append(v)
            vint = keep
        ti = taxable[i]
        if ti < 0:
            vint.append([i, -ti])
        else:
            for v in vint:                              # oldest first
                use = min(v[1], ti)
                v[1] -= use; ti -= use
            vint = [v for v in vint if v[1] > 1e-9]
            tax[i] = rate * ti
    return tax, expired + sum(v[1] for v in vint)


def build(inp, o, tariff, linear_tax=False, debt0_override=None):
    """Full year-by-year table for a given electricity tariff (USD/MWh, year-1 nominal)."""
    N, C = o['life'], len(o['constr_split'])
    y = np.arange(1, N + 1)
    infl = (1 + o['inflation']) ** (y - 1)
    h2e = o['inflation'] if o['h2_esc'] is None else o['h2_esc']
    capex = inp['capex'] * o['capex_mult']
    rd, n = o['debt_rate'], min(o['tenor'], N)

    # ---- operations before financing ------------------------------------------------------------------------
    rev_e = tariff * inp['energy_mwh'] * (1 + o['tariff_esc']) ** (y - 1)
    rev_h = inp['h2_t'] * o['h2_volume_mult'] * inp['h2_price'] * o['h2_price_mult'] * (1 + h2e) ** (y - 1)
    levy = o['levy'] * rev_e
    health = o['health_levy'] * (rev_e + rev_h)
    opex = (inp['fixed_opex'] * o['capex_mult'] ** 0 + inp['var_opex']) * infl
    sust = np.zeros(N)
    for yr, amt in inp['sustaining'].items():
        yr = int(yr)
        if 1 <= yr <= N:
            sust[yr - 1] += amt * o['capex_mult'] * (1 + o['inflation']) ** (yr - 1)
    decom = np.zeros(N)
    decom[-1] = o['decom_frac'] * capex * (1 + o['inflation']) ** (N - 1)
    sust_exp = np.zeros(N) if o['capitalise_sustaining'] else sust
    sust_cap = sust if o['capitalise_sustaining'] else np.zeros(N)
    ebitda = rev_e - levy + rev_h + inp.get('other_revenue', 0.0) - opex - sust_exp - decom   # tax-deductible items
    # working capital: receivables = wc_days of revenue, released at the end
    wc = o['wc_days'] / 365.0 * (rev_e + rev_h)
    dwc = np.diff(np.concatenate([[0.0], wc]))
    wc_release = np.zeros(N); wc_release[-1] = wc[-1]
    pre_tax_cash = ebitda - sust_cap - health - dwc + wc_release       # cash before tax and financing

    # ---- construction / debt (DSRA sizing needs debt service -> iterate) ---------------------------------------
    dsra_target = 0.0
    for _ in range(60):
        con = construction(capex, o, dsra_target)
        debt0 = con['debt0'] if debt0_override is None else debt0_override
        if debt0_override is not None:                   # re-split funding for an imposed debt amount
            con = dict(con)
            con['eq_draw'] = con['eq_draw'] + (con['debt_draw'].sum() - debt0) * con['debt_draw'] / max(con['debt_draw'].sum(), 1e-9)
            con['debt_draw'] = con['debt_draw'] * debt0 / max(con['debt_draw'].sum(), 1e-9)
            con['debt0'], con['equity'] = debt0, float(con['eq_draw'].sum())
        ds_level = debt0 * rd / (1 - (1 + rd) ** (-n)) if debt0 > 0 else 0.0
        new_target = o['dsra_months'] / 12.0 * ds_level
        if abs(new_target - dsra_target) < 1.0:
            break
        dsra_target = new_target
    dep_base_lev = capex + con['fin_cost']
    dep_lev = dep_schedule(dep_base_lev, sust_cap, o, N)
    dep_unl = dep_schedule(capex, sust_cap, o, N)

    def taxes(dep, interest, extra_income=0.0):
        taxable = ebitda - dep - interest + extra_income
        if linear_tax:
            return o['tax'] * taxable, taxable, 0.0
        t, lost = tax_with_losses(taxable, o['tax'], o['loss_expiry'])
        return t, taxable, lost

    # ---- debt service ----------------------------------------------------------------------------------------
    dsra_bal = np.zeros(N + 1); dsra_bal[0] = dsra_target
    dsra_int = np.zeros(N); dsra_rel = np.zeros(N)
    if dsra_target > 0:
        dsra_int[:n] = o['dsra_yield'] * dsra_target
        dsra_rel[n - 1] = dsra_target

    def amortise(ds_profile):
        interest, principal, bal = np.zeros(N), np.zeros(N), np.zeros(N + 1)
        bal[0] = debt0
        for i in range(N):
            if i < n and bal[i] > 1e-6:
                interest[i] = rd * bal[i]
                principal[i] = min(ds_profile[i] - interest[i], bal[i]) if i < n - 1 else bal[i]
                bal[i + 1] = bal[i] - principal[i]
        return interest, principal, bal

    if o['repay'] == 'annuity':
        prof = np.where(y <= n, ds_level, 0.0)
        interest, principal, bal = amortise(prof)
    elif o['repay'] == 'equal_principal':
        interest, principal, bal = np.zeros(N), np.zeros(N), np.zeros(N + 1)
        bal[0] = debt0
        for i in range(n):
            interest[i] = rd * bal[i]; principal[i] = debt0 / n; bal[i + 1] = bal[i] - principal[i]
    elif o['repay'] == 'sculpt':
        prof = np.where(y <= n, ds_level, 0.0)
        interest, principal, bal = amortise(prof)
        disc = (1 + rd) ** (-y[:n])
        for _ in range(200):
            t_lev, _, _ = taxes(dep_lev, interest, dsra_int)
            cf_l = (pre_tax_cash - (1 - o['sculpt_h2_credit']) * rev_h - t_lev)[:n]
            k = float(np.sum(cf_l * disc)) / debt0          # DSCR that exactly repays debt0
            new_prof = np.zeros(N); new_prof[:n] = cf_l / k
            i2, p2, b2 = amortise(new_prof)
            if np.max(np.abs(i2 - interest)) < 1e-3:
                interest, principal, bal = i2, p2, b2
                break
            interest, principal, bal = i2, p2, b2
    ds = interest + principal

    tax_lev, taxable_lev, lost_lev = taxes(dep_lev, interest, dsra_int)
    tax_unl, taxable_unl, lost_unl = taxes(dep_unl, np.zeros(N))
    cfads = pre_tax_cash - tax_lev + dsra_int
    eq_op = cfads - ds + dsra_rel
    # dividend withholding tax
    wht = np.zeros(N)
    if o['div_wht'] > 0:
        if o['wht_mode'] == 'all':
            wht = o['div_wht'] * np.maximum(eq_op, 0.0)
        else:                                            # only on distributions covered by accumulated book profit
            book_dep = (capex + con['fin_cost']) / N
            ni = ebitda - health - book_dep - interest - tax_lev + dsra_int
            re = 0.0
            for i in range(N):
                re += ni[i]
                div = min(max(eq_op[i], 0.0), max(re, 0.0))
                re -= div
                wht[i] = o['div_wht'] * div
    eq_op_net = eq_op - wht
    pr_op = pre_tax_cash - tax_unl

    t_con = np.arange(1, C + 1) + o['constr_shift']
    t_op = C + y + o['op_shift']
    times = np.concatenate([t_con, t_op])
    eq_cf = np.concatenate([-con['eq_draw'], eq_op_net])
    pr_cf = np.concatenate([-con['spend'], pr_op])
    dscr = np.where(ds > 0, cfads / np.where(ds > 0, ds, 1.0), np.nan)
    return dict(y=y, rev_e=rev_e, rev_h=rev_h, levy=levy, health=health, opex=opex, sust=sust, decom=decom,
                ebitda=ebitda, dwc=dwc - wc_release, dep_lev=dep_lev, dep_unl=dep_unl, interest=interest,
                principal=principal, ds=ds, bal_open=bal[:-1], bal_close=bal[1:], taxable_lev=taxable_lev,
                tax_lev=tax_lev, tax_unl=tax_unl, cfads=cfads, dscr=dscr, eq_op=eq_op_net, pr_op=pr_op, wht=wht,
                con=con, times=times, eq_cf=eq_cf, pr_cf=pr_cf, debt0=debt0, dsra=dsra_target,
                lost_losses_lev=lost_lev, lost_losses_unl=lost_unl, pre_tax_cash=pre_tax_cash)


def wacc(o):
    return o['gearing'] * o['debt_rate'] * (1 - o['tax']) + (1 - o['gearing']) * o['equity_irr']


def solve_tariff(fn, lo=-2000.0, hi=5000.0):
    return brentq(fn, lo, hi, xtol=1e-9, rtol=1e-12, maxiter=500)


def tariff_equity(inp, o, target=None, **kw):
    k = o['equity_irr'] if target is None else target
    def f(p):
        t = build(inp, o, p, **kw)
        return xnpv(t['eq_cf'], t['times'], k)
    return solve_tariff(f)


def tariff_project(inp, o, rate, **kw):
    def f(p):
        t = build(inp, o, p, **kw)
        return xnpv(t['pr_cf'], t['times'], rate)
    return solve_tariff(f)


def lcoe(inp, o, **kw):
    return tariff_project(inp, o, wacc(o), **kw)


def metrics(inp, o, tariff, **kw):
    t = build(inp, o, tariff, **kw)
    n = min(o['tenor'], o['life'])
    d = t['dscr'][:n]
    return dict(tariff=tariff, equity_irr=xirr(t['eq_cf'], t['times']), project_irr=xirr(t['pr_cf'], t['times']),
                min_dscr=float(np.nanmin(d)), avg_dscr=float(np.nanmean(d)), debt=t['debt0'],
                idc_incl_fees=t['con']['fin_cost'], idc_interest_only=float(t['con']['idc'].sum()),
                fees=float(t['con']['fees'].sum()), equity=t['con']['equity'], funded=t['con']['funded'],
                rev_e_y1=float(t['rev_e'][0]), rev_h_y1=float(t['rev_h'][0]), ebitda_y1=float(t['ebitda'][0]))
