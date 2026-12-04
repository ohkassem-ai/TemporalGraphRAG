"""Independent project-finance engine for the verifier (does not call finance.cashflows).

Conventions copied from the model on purpose (so differences are attributable to the debt-sizing rule only):
2 construction years (40/60), gearing = debt share of every construction-period funding need incl. fee and IDC,
20-yr straight-line depreciation on capex+IDC, unlimited loss carry-forward, sustaining capex expensed, flat tariff,
hydrogen price and opex escalate at inflation, 2 % levy on electricity revenue.
"""
import numpy as np


def irr(cf):
    lo, hi = -0.9, 1.0
    t = np.arange(len(cf))
    f = lambda r: float(np.sum(cf / (1 + r) ** t))
    for _ in range(200):
        m = 0.5 * (lo + hi)
        if f(m) > 0:
            lo = m
        else:
            hi = m
    return 0.5 * (lo + hi)


def npv(cf, r):
    return float(np.sum(np.asarray(cf) / (1 + r) ** np.arange(len(cf))))


def construction(capex, fin, g):
    spend = np.array(fin['constr_split']) * capex
    bal, idc, eq = 0.0, 0.0, []
    for sp in spend:
        fee = fin['upfront_fee'] * g * sp
        need = (sp + fee + fin['debt_rate'] * bal) / (1 - 0.5 * fin['debt_rate'] * g)
        idc += need - sp
        bal += g * need
        eq.append((1 - g) * need)
    return bal, idc, np.array(eq)


def mra_smooth(sust_nominal, years=5):
    """Maintenance reserve: pre-fund any lump (> 1.5 x median year) in equal nominal instalments over `years`."""
    s = sust_nominal.copy()
    base = np.median(s[s > 0]) if (s > 0).any() else 0.0
    for i in range(len(s)):
        if base > 0 and sust_nominal[i] > 1.5 * base:
            lump = sust_nominal[i] - base
            s[i] -= lump
            j0 = max(0, i - years + 1)
            s[j0:i + 1] += lump / (i + 1 - j0)
    return s


def operate(S, fin, tariff, h2_credit=1.0, mra=False, drop_ely_var=0.0):
    N = fin['life']
    y = np.arange(1, N + 1)
    infl = (1 + fin['inflation']) ** (y - 1)
    rev_e = np.full(N, tariff * (1 - fin['levy']) * S['energy_mwh'])
    rev_h = S['h2_t'] * S['h2_price'] * infl * h2_credit
    opex = (S['fixed_opex'] + S['var_opex'] - drop_ely_var) * infl
    sust = np.zeros(N)
    for k, v in S['sustaining'].items():
        k = int(k)
        if 1 <= k <= N:
            sust[k - 1] += v * (1 + fin['inflation']) ** (k - 1)
    if mra:
        sust = mra_smooth(sust)
    return dict(rev_e=rev_e, rev_h=rev_h, ebitda=rev_e + rev_h - opex - sust, sust=sust)


def tax_series(ebitda, dep_base, interest, fin):
    N = fin['life']
    y = np.arange(1, N + 1)
    dep = np.where(y <= fin['dep_years'], dep_base / fin['dep_years'], 0.0)
    ti = ebitda - dep - interest
    tax, pool = np.zeros(N), 0.0
    for i in range(N):
        if ti[i] < 0:
            pool -= ti[i]
        else:
            use = min(pool, ti[i])
            pool -= use
            tax[i] = fin['tax'] * (ti[i] - use)
    return tax


def schedule(debt0, ds, fin):
    """Interest / balance given a debt-service vector."""
    N = fin['life']
    interest, b = np.zeros(N), debt0
    for i in range(N):
        interest[i] = fin['debt_rate'] * b if b > 1e-6 else 0.0
        b = b + interest[i] - ds[i]
    return interest, b


def annuity(debt0, fin):
    N, n, r = fin['life'], fin['debt_tenor'], fin['debt_rate']
    ds = np.zeros(N)
    ds[:n] = debt0 * r / (1 - (1 + r) ** -n)
    return ds


def sculpt(S, fin, tariff, g, target, h2_credit, mra=True, drop_ely_var=0.0):
    """Debt service = lender-case CFADS / target each year of the tenor; returns (debt capacity, ds vector)."""
    N, n, r = fin['life'], fin['debt_tenor'], fin['debt_rate']
    _, idc, _ = construction(S['capex'], fin, g)
    L = operate(S, fin, tariff, h2_credit, mra, drop_ely_var)
    disc = (1 + r) ** -np.arange(1, n + 1)
    ds = np.zeros(N)
    ds[:n] = L['ebitda'][:n] / target
    for _ in range(200):
        d0 = float(np.sum(ds[:n] * disc))
        interest, _ = schedule(d0, ds, fin)
        tax = tax_series(L['ebitda'], S['capex'] + idc, interest, fin)
        new = np.zeros(N)
        new[:n] = np.maximum((L['ebitda'] - tax)[:n], 0.0) / target
        if np.max(np.abs(new - ds)) < 1.0:
            ds = new
            break
        ds = 0.5 * (ds + new)
    return float(np.sum(ds[:n] * disc)), ds


def sponsor(S, fin, tariff, g, ds=None, mra=False):
    """Sponsor (all revenue) case. ds=None -> level annuity on the construction debt."""
    debt0, idc, eq = construction(S['capex'], fin, g)
    O = operate(S, fin, tariff, 1.0, mra)
    if ds is None:
        ds = annuity(debt0, fin)
    interest, _ = schedule(debt0, ds, fin)
    tax = tax_series(O['ebitda'], S['capex'] + idc, interest, fin)
    n = fin['debt_tenor']
    cfads = O['ebitda'] - tax
    return dict(eq_cf=np.concatenate([-eq, cfads - ds]), debt0=debt0, equity=float(eq.sum()), ds=ds,
                dscr=cfads[:n] / ds[:n], O=O, idc=idc)


def lender_dscr(S, fin, tariff, g, h2_credit, mra=False, drop_ely_var=0.0):
    """Lender case on a level annuity: DSCR by year with hydrogen revenue x credit, tax recomputed."""
    debt0, idc, _ = construction(S['capex'], fin, g)
    L = operate(S, fin, tariff, h2_credit, mra, drop_ely_var)
    ds = annuity(debt0, fin)
    interest, _ = schedule(debt0, ds, fin)
    tax = tax_series(L['ebitda'], S['capex'] + idc, interest, fin)
    n = fin['debt_tenor']
    return (L['ebitda'] - tax)[:n] / ds[:n]


def bisect(f, lo, hi, it=70):
    """Root of an increasing function."""
    for _ in range(it):
        m = 0.5 * (lo + hi)
        if f(m) <= 0:
            lo = m
        else:
            hi = m
    return 0.5 * (lo + hi)


def tariff_annuity(S, fin, g, mra=False):
    k = fin['target_equity_irr']
    return bisect(lambda p: npv(sponsor(S, fin, p, g, mra=mra)['eq_cf'], k), 0.0, 1000.0)


def size_annuity(S, fin, target, h2_credit, mra=False, stat='min', g_cap=0.70, drop_ely_var=0.0):
    """Largest gearing <= g_cap whose lender-case DSCR statistic meets `target`, tariff re-solved for the equity hurdle."""
    fn = np.min if stat == 'min' else np.mean
    ok = lambda g: fn(lender_dscr(S, fin, tariff_annuity(S, fin, g, mra), g, h2_credit, mra, drop_ely_var)) >= target
    if ok(g_cap):
        g = g_cap
    else:
        lo, hi = 0.05, g_cap
        for _ in range(40):
            m = 0.5 * (lo + hi)
            if ok(m):
                lo = m
            else:
                hi = m
        g = lo
    return g, tariff_annuity(S, fin, g, mra)


def size_sculpt(S, fin, target, h2_credit, g_cap=0.70, mra=True, drop_ely_var=0.0):
    """Sculpted debt at `target` on the lender case, gearing capped; tariff for the equity hurdle (equity keeps all H2)."""
    k = fin['target_equity_irr']

    def gearing_at(p):
        # debt capacity falls / construction debt rises with g -> unique crossing
        f = lambda g: construction(S['capex'], fin, g)[0] - sculpt(S, fin, p, g, target, h2_credit, mra, drop_ely_var)[0]
        if f(g_cap) <= 0:
            return g_cap, True
        return bisect(f, 0.02, g_cap, 45), False

    def eq_npv(p):
        g, capped = gearing_at(p)
        cap, ds = sculpt(S, fin, p, g, target, h2_credit, mra, drop_ely_var)
        d0 = construction(S['capex'], fin, g)[0]
        if capped:                      # capacity exceeds the cap: scale the sculpted profile down to the capped debt
            ds = ds * d0 / cap
        return npv(sponsor(S, fin, p, g, ds=ds, mra=mra)['eq_cf'], k)

    p = bisect(eq_npv, 20.0, 600.0, 45)
    g, capped = gearing_at(p)
    return g, p
