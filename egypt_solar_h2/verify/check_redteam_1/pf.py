"""Own cash-flow engine (mirrors finance.cashflows conventions) with: lender case separate from sponsor case,
optional maintenance-reserve smoothing of the one lumpy sustaining item, level-annuity or DSCR-sculpted debt service."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import finance as F


def construction(s, fin, g):
    rd = fin.debt_rate
    spend = np.array(fin.constr_split, float) * s.capex
    bal, idc = 0.0, 0.0
    dd, ed = np.zeros(len(spend)), np.zeros(len(spend))
    for j in range(len(spend)):
        fee = fin.upfront_fee * g * spend[j]
        need = (spend[j] + fee + rd * bal) / (1.0 - 0.5 * rd * g) if g > 0 else spend[j]
        idc += need - spend[j]
        dd[j], ed[j] = g * need, (1.0 - g) * need
        bal += dd[j]
    return bal, ed, idc


def tax_series(fin, ebitda, dep_base, interest):
    N = fin.life; y = np.arange(1, N + 1)
    dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0)
    taxable = ebitda - dep - interest
    tax, pool = np.zeros(N), 0.0
    for i in range(N):
        ti = taxable[i]
        if ti < 0: pool += -ti
        else:
            use = min(pool, ti); pool -= use; tax[i] = fin.tax * (ti - use)
    return tax


def ebitda_series(s, fin, tariff, h2_credit=1.0, mra=False, avoid_var=0.0):
    """avoid_var: year-1 USD/yr of variable cost not incurred when the uncredited hydrogen is not produced."""
    N = fin.life; y = np.arange(1, N + 1)
    infl = (1.0 + fin.inflation) ** (y - 1)
    h2e = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    rev = tariff * (1.0 - fin.elec_revenue_levy) * s.energy_mwh * (1.0 + fin.tariff_escalation) ** (y - 1) \
        + h2_credit * s.h2_t * s.h2_price * (1.0 + h2e) ** (y - 1) + s.other_revenue
    opex = (s.fixed_opex + s.var_opex - (1.0 - h2_credit) * avoid_var) * infl
    sust = np.zeros(N)
    for yr, amt in s.sustaining.items():
        if 1 <= yr <= N: sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    if mra:   # the single lump (inverter replacement) is pre-funded evenly over the years up to it
        base = np.median(sust[1:])
        k = int(np.argmax(sust)); lump = sust[k] - (sust[k - 1] + sust[k + 1]) / 2.0 if 0 < k < N - 1 else 0.0
        if lump > 2.0 * base * 0.0 + 1e-6 and lump > 0:
            sust[k] -= lump; sust[: k + 1] += lump / (k + 1)
    return rev - opex - sust


def run(s, fin, tariff, g, h2_credit=1.0, mode='annuity', mra=False, avoid_var=0.0):
    """Sponsor case always has 100 % of hydrogen revenue. Lender case credits `h2_credit`.
    mode 'annuity': level debt service; 'sculpt': debt service proportional to lender-case CFADS."""
    N, n, rd = fin.life, min(fin.debt_tenor, fin.life), fin.debt_rate
    debt0, eq_draw, idc = construction(s, fin, g)
    dep_base = s.capex + idc
    eb_S = ebitda_series(s, fin, tariff, 1.0, mra)
    eb_L = ebitda_series(s, fin, tariff, h2_credit, mra, avoid_var)
    disc = (1.0 + rd) ** (-np.arange(1, n + 1))
    if mode == 'annuity':
        ds = np.zeros(N); ds[:n] = debt0 * rd / (1.0 - (1.0 + rd) ** (-n)) if debt0 > 0 else 0.0
        its = 1
    else:
        ds = np.zeros(N); ds[:n] = debt0 * rd / (1.0 - (1.0 + rd) ** (-n)) if debt0 > 0 else 0.0
        its = 30
    for _ in range(its):
        interest, b = np.zeros(N), debt0
        for i in range(n):
            interest[i] = rd * b; b -= ds[i] - interest[i]
        if mode == 'annuity': break
        cfads_L = eb_L - tax_series(fin, eb_L, dep_base, interest)
        shape = np.maximum(cfads_L[:n], 1e-9)
        new = np.zeros(N); new[:n] = shape * debt0 / float(np.sum(shape * disc)) if debt0 > 0 else 0.0
        if np.max(np.abs(new - ds)) < 1.0: ds = new; break
        ds = new
    interest, b = np.zeros(N), debt0
    for i in range(n):
        interest[i] = rd * b; b -= ds[i] - interest[i]
    cfads_L = eb_L - tax_series(fin, eb_L, dep_base, interest)
    cfads_S = eb_S - tax_series(fin, eb_S, dep_base, interest)
    eq_cf = np.concatenate([-eq_draw, cfads_S - ds])
    with np.errstate(divide='ignore', invalid='ignore'):
        dscr_L = np.where(ds[:n] > 0, cfads_L[:n] / np.where(ds[:n] > 0, ds[:n], 1.0), np.inf)
        dscr_S = np.where(ds[:n] > 0, cfads_S[:n] / np.where(ds[:n] > 0, ds[:n], 1.0), np.inf)
    return dict(eq_cf=eq_cf, debt0=debt0, equity=float(eq_draw.sum()), dscr_L=dscr_L, dscr_S=dscr_S, ds=ds, resid=b,
                cfads_L=cfads_L, cfads_S=cfads_S)


def tariff_for(s, fin, g, **kw):
    k = fin.target_equity_irr
    f = lambda p: F.npv(run(s, fin, p, g, **kw)['eq_cf'], k)
    lo, hi = 0.0, 1000.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if f(mid) <= 0: lo = mid
        else: hi = mid
    return 0.5 * (lo + hi)


def size(s, fin, h2_credit, target=1.30, gmax=0.70, **kw):
    """Largest gearing <= gmax with lender-case min DSCR >= target at the tariff giving the sponsor the hurdle."""
    def ok(g):
        p = tariff_for(s, fin, g, h2_credit=h2_credit, **kw)
        return float(np.min(run(s, fin, p, g, h2_credit=h2_credit, **kw)['dscr_L'])) >= target - 1e-9
    if ok(gmax):
        g = gmax
    else:
        lo, hi = 0.0, gmax
        for _ in range(30):
            g = 0.5 * (lo + hi)
            if ok(g): lo = g
            else: hi = g
        g = lo
    p = tariff_for(s, fin, g, h2_credit=h2_credit, **kw)
    return g, p, run(s, fin, p, g, h2_credit=h2_credit, **kw)
