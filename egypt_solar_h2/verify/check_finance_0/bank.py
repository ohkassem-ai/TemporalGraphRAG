"""Independent re-build of the lender-sizing test (verifier of finding finance_0).

Uses the model's own finance.py / model.py / params.py read-only for the inputs and for a regression check, but the
debt-sizing logic here is written from scratch (it does not import the reviewer's verify/finance/cf.py).
"""
from __future__ import annotations
import json, sys
from dataclasses import replace
import numpy as np

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2'
sys.path.insert(0, ROOT)
import finance as FN            # noqa: E402
import model as M               # noqa: E402
from params import BASE         # noqa: E402
from optimize import Design     # noqa: E402


def load(name, over_eval=None):
    """Streams of a stored design. over_eval: evaluate the stored design under other assumptions (e.g. base H2 price)."""
    d = json.load(open(f'{ROOT}/results/cases/{name}.json'))
    over = dict(d['over'])
    if over_eval is not None:
        over.update(over_eval)
    A = BASE.with_(**over)
    des = Design(**d['design'])
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    return A, des, M.streams(A, des, d['ops']), fin, d


def funding(s, fin, g):
    C = len(fin.constr_split); rd = fin.debt_rate
    spend = np.array(fin.constr_split, float) * s.capex
    bal = 0.0; eq = np.zeros(C); idc = 0.0
    for j in range(C):
        fee = fin.upfront_fee * g * spend[j]
        need = (spend[j] + fee + rd * bal) / (1.0 - 0.5 * rd * g) if g > 0 else spend[j]
        idc += need - spend[j]; eq[j] = (1.0 - g) * need; bal += g * need
    return bal, eq, idc


def operating(s, fin, p, h2_mult=1.0, sustaining=None, drop_var=False):
    N = fin.life; y = np.arange(1, N + 1); infl = (1.0 + fin.inflation) ** (y - 1)
    hesc = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    rev_e = p * (1.0 - fin.elec_revenue_levy) * s.energy_mwh * (1.0 + fin.tariff_escalation) ** (y - 1)
    rev_h = h2_mult * s.h2_t * s.h2_price * (1.0 + hesc) ** (y - 1)
    opex = (s.fixed_opex + (0.0 if drop_var else s.var_opex)) * infl
    sust = np.zeros(N)
    for yr, amt in (s.sustaining if sustaining is None else sustaining).items():
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    return rev_e, rev_h, rev_e + rev_h + s.other_revenue - opex - sust


def tax_of(fin, ebitda, dep_base, interest):
    N = fin.life; y = np.arange(1, N + 1)
    dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0)
    taxable = ebitda - dep - interest
    tax = np.zeros(N); pool = 0.0
    for i in range(N):
        if taxable[i] < 0:
            pool += -taxable[i]
        else:
            use = min(pool, taxable[i]); pool -= use; tax[i] = fin.tax * (taxable[i] - use)
    return tax


def amortise(fin, debt0, ds):
    N = fin.life; n = min(fin.debt_tenor, N); rd = fin.debt_rate
    interest = np.zeros(N); b = debt0
    for i in range(n):
        interest[i] = rd * b; b = b + interest[i] - ds[i]
    return interest, b


def annuity_ds(fin, debt0):
    N = fin.life; n = min(fin.debt_tenor, N); rd = fin.debt_rate
    ds = np.zeros(N); ds[:n] = debt0 * rd / (1.0 - (1.0 + rd) ** (-n))
    return ds


def case(s, fin, p, g, ds=None, h2_mult=1.0, sustaining=None, drop_var=False):
    """Cash flows for gearing g and (optionally) an imposed debt-service schedule ds."""
    debt0, eq, idc = funding(s, fin, g)
    rev_e, rev_h, ebitda = operating(s, fin, p, h2_mult, sustaining, drop_var)
    if ds is None:
        ds = annuity_ds(fin, debt0)
    interest, resid = amortise(fin, debt0, ds)
    tax = tax_of(fin, ebitda, s.capex + idc, interest)
    cfads = ebitda - tax
    n = min(fin.debt_tenor, fin.life)
    dscr = cfads[:n] / ds[:n]
    return dict(debt0=debt0, equity=eq.sum(), idc=idc, rev_e=rev_e, rev_h=rev_h, ebitda=ebitda, tax=tax, cfads=cfads,
                ds=ds, dscr=dscr, eq_cf=np.concatenate([-eq, cfads - ds]), resid=resid, interest=interest)


def g_for_debt(s, fin, D):
    lo, hi = 0.0, 0.95
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if funding(s, fin, mid)[0] < D:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def mra(s, A, des, fin, years=5):
    """Maintenance reserve: the year-14 inverter replacement is pre-funded in equal nominal instalments over 5 years."""
    yr = A.pv_inverter_repl_year
    lump = A.pv_inverter_repl_per_kwac * 1000.0 * des.pv_mwac          # year-1 dollars
    if lump <= 0:
        return dict(s.sustaining)
    sus = dict(s.sustaining)
    sus[yr] = sus.get(yr, 0.0) - lump
    nominal = lump * (1.0 + fin.inflation) ** (yr - 1) / years
    for k in range(yr - years + 1, yr + 1):
        sus[k] = sus.get(k, 0.0) + nominal / (1.0 + fin.inflation) ** (k - 1)
    return sus


def size_annuity(s, fin, p, target=1.30, credit=0.0, cap=0.70, sustaining=None):
    """Largest gearing <= cap with min DSCR >= target on the lender case (H2 revenue x credit), annuity debt."""
    f = lambda g: np.min(case(s, fin, p, g, h2_mult=credit, sustaining=sustaining)['dscr']) - target
    if f(cap) >= 0:
        return cap
    lo, hi = 0.005, cap
    if f(lo) < 0:
        return lo
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if f(mid) >= 0:
            lo = mid
        else:
            hi = mid
    return lo


def size_sculpt(s, fin, p, target=1.30, credit=0.0, cap=0.70, sustaining=None):
    """Debt sculpted to lender-case CFADS / target (constant DSCR), gearing capped. Returns (g, ds)."""
    N = fin.life; n = min(fin.debt_tenor, N); rd = fin.debt_rate
    disc = (1.0 + rd) ** (-np.arange(1, n + 1))
    g = cap; ds = annuity_ds(fin, funding(s, fin, g)[0])
    for _ in range(300):
        L = case(s, fin, p, g, ds=ds, h2_mult=credit, sustaining=sustaining)
        shape = np.maximum(L['cfads'][:n], 1e-6)
        D = float(np.sum(shape / target * disc))
        Dcap = funding(s, fin, cap)[0]
        if D >= Dcap:
            g_new = cap; k = Dcap / float(np.sum(shape * disc))
        else:
            g_new = g_for_debt(s, fin, D); k = 1.0 / target
        ds_new = np.zeros(N); ds_new[:n] = k * shape
        done = abs(g_new - g) < 1e-9 and np.max(np.abs(ds_new - ds)) < 1.0
        g, ds = g_new, ds_new
        if done:
            break
    # make the schedule exactly consistent with the debt amount
    d0 = funding(s, fin, g)[0]
    ds[:n] *= d0 / float(np.sum(ds[:n] * disc))
    return g, ds


def tariff_bank(s, fin, structure, target=1.30, credit=0.0, cap=0.70, sustaining=None, hurdle=None):
    k = fin.target_equity_irr if hurdle is None else hurdle

    def run(p):
        if structure == 'annuity':
            g = size_annuity(s, fin, p, target, credit, cap, sustaining); ds = None
        else:
            g, ds = size_sculpt(s, fin, p, target, credit, cap, sustaining)
        r = case(s, fin, p, g, ds=ds, sustaining=sustaining)
        return FN.npv(r['eq_cf'], k), g, r
    lo, hi = 40.0, 400.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if run(mid)[0] <= 0:
            lo = mid
        else:
            hi = mid
    p = 0.5 * (lo + hi)
    _, g, r = run(p)
    return p, g, r


def tariff_fixed(s, fin, g=None, sustaining=None):
    g = fin.gearing if g is None else g
    lo, hi = 0.0, 500.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if FN.npv(case(s, fin, mid, g, sustaining=sustaining)['eq_cf'], fin.target_equity_irr) <= 0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
