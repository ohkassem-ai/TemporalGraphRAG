"""Project-finance cash-flow model: LCOE, required tariff, project IRR and equity IRR.

Annual, nominal USD. Construction years precede COD; operation years 1..life. Revenues are a flat (optionally
escalating) electricity tariff on firm energy plus hydrogen sales; costs are fixed and variable O&M, sustaining
capex (augmentation, stack and battery replacements), insurance and land; corporate tax with straight-line
depreciation and loss carry-forward; annuity-style senior debt with capitalised interest during construction.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np


@dataclass
class Fin:
    life: int = 25
    constr_split: tuple = (0.4, 0.6)       # share of overnight capex spent in each construction year
    inflation: float = 0.023               # escalation of O&M and (by default) of the hydrogen price
    tax: float = 0.225
    dep_years: int = 20
    gearing: float = 0.70
    debt_rate: float = 0.075
    debt_tenor: int = 18
    upfront_fee: float = 0.02              # of debt, capitalised
    target_equity_irr: float = 0.13
    tariff_escalation: float = 0.0         # flat nominal USD PPA by default
    h2_escalation: float | None = None     # None -> inflation
    loss_carry_forward: bool = True
    elec_revenue_levy: float = 0.0         # share of electricity revenue paid away (NREA land usufruct)
    linear_tax: bool = False               # True: tax = rate x taxable income even when negative (for LP coefficients)

    @property
    def wacc(self) -> float:
        """Nominal after-tax weighted average cost of capital implied by the capital structure."""
        return self.gearing * self.debt_rate * (1.0 - self.tax) + (1.0 - self.gearing) * self.target_equity_irr


@dataclass
class Streams:
    """Year-1-dollar annual quantities; escalation is applied inside the model."""
    capex: float = 0.0                      # overnight, USD
    fixed_opex: float = 0.0                 # USD/yr (year-1 dollars), escalates with inflation
    var_opex: float = 0.0                   # USD/yr (year-1 dollars), escalates with inflation
    sustaining: dict = field(default_factory=dict)   # {operation_year: USD in year-1 dollars}, escalates
    energy_mwh: float = 0.0                 # firm energy sold per year
    h2_t: float = 0.0                       # hydrogen sold per year
    h2_price: float = 0.0                   # USD/t in year-1 dollars
    other_revenue: float = 0.0              # USD/yr flat nominal (e.g. capacity payment)


def irr(cf: np.ndarray, lo=-0.99, hi=1.0) -> float:
    """Internal rate of return by bisection on NPV (robust for conventional flows)."""
    cf = np.asarray(cf, float)
    t = np.arange(len(cf))
    f = lambda r: float(np.sum(cf / (1.0 + r) ** t))
    flo, fhi = f(lo), f(hi)
    if np.isnan(flo) or np.isnan(fhi) or flo * fhi > 0:
        return float("nan")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
        if hi - lo < 1e-9:
            break
    return 0.5 * (lo + hi)


def cashflows(s: Streams, fin: Fin, tariff: float) -> dict:
    """Build annual cash flows for a given electricity tariff (USD/MWh in year-1 terms)."""
    C, N = len(fin.constr_split), fin.life
    g, rd = fin.gearing, fin.debt_rate
    h2_esc = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    # ---- construction: funding need incl. capitalised interest and fees --------------------------------
    spend = np.array(fin.constr_split, float) * s.capex
    bal = 0.0
    debt_draw, eq_draw, idc = np.zeros(C), np.zeros(C), 0.0
    for j in range(C):
        fee = fin.upfront_fee * g * spend[j]
        need = (spend[j] + fee + rd * bal) / (1.0 - 0.5 * rd * g) if g > 0 else spend[j]
        idc += need - spend[j]
        debt_draw[j], eq_draw[j] = g * need, (1.0 - g) * need
        bal += debt_draw[j]
    debt0 = bal
    dep_base_lev = s.capex + idc
    # ---- operation -----------------------------------------------------------------------------------
    y = np.arange(1, N + 1)
    infl = (1.0 + fin.inflation) ** (y - 1)
    rev_e = tariff * (1.0 - fin.elec_revenue_levy) * s.energy_mwh * (1.0 + fin.tariff_escalation) ** (y - 1)
    rev_h = s.h2_t * s.h2_price * (1.0 + h2_esc) ** (y - 1)
    rev = rev_e + rev_h + s.other_revenue
    opex = (s.fixed_opex + s.var_opex) * infl
    sust = np.zeros(N)
    for yr, amt in s.sustaining.items():
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    ebitda = rev - opex - sust

    def tax_series(dep_base, interest):
        dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0)
        taxable = ebitda - dep - interest
        if fin.linear_tax:
            return fin.tax * taxable
        tax, pool = np.zeros(N), 0.0
        for i in range(N):
            ti = taxable[i]
            if ti < 0:
                pool += -ti if fin.loss_carry_forward else 0.0
            else:
                use = min(pool, ti)
                pool -= use
                tax[i] = fin.tax * (ti - use)
        return tax

    # debt service (level annuity)
    n = min(fin.debt_tenor, N)
    if debt0 > 0:
        ds_level = debt0 * rd / (1.0 - (1.0 + rd) ** (-n))
    else:
        ds_level = 0.0
    interest, principal, b = np.zeros(N), np.zeros(N), debt0
    for i in range(N):
        if i < n and b > 1e-9:
            interest[i] = rd * b
            principal[i] = ds_level - interest[i]
            b -= principal[i]
    ds = interest + principal
    tax_lev = tax_series(dep_base_lev, interest)
    tax_unl = tax_series(s.capex, np.zeros(N))
    eq_cf = np.concatenate([-eq_draw, ebitda - tax_lev - ds])
    pr_cf = np.concatenate([-spend, ebitda - tax_unl])
    cfads = ebitda - tax_lev
    dscr = np.where(ds > 0, cfads / np.where(ds > 0, ds, 1.0), np.nan)
    return dict(equity_cf=eq_cf, project_cf=pr_cf, ebitda=ebitda, revenue=rev, rev_elec=rev_e, rev_h2=rev_h,
                opex=opex, sustaining=sust, tax=tax_lev, debt_service=ds, debt0=debt0, idc=idc,
                equity_invested=float(eq_draw.sum()), dscr=dscr)


def npv(cf: np.ndarray, rate: float, first_period: int = 0) -> float:
    t = np.arange(len(cf)) + first_period
    return float(np.sum(np.asarray(cf, float) / (1.0 + rate) ** t))


def _solve_tariff(s: Streams, fin: Fin, f) -> float:
    """Root of the (monotonically increasing) NPV-versus-tariff function by bracketing + bisection."""
    lo, hi = 0.0, 100.0
    flo, fhi = f(lo), f(hi)
    for _ in range(60):                      # expand until the root is bracketed
        if flo > 0:
            hi, fhi = lo, flo
            lo = lo - max(100.0, 2.0 * abs(lo))
            flo = f(lo)
        elif fhi < 0:
            lo, flo = hi, fhi
            hi = hi + max(100.0, 2.0 * abs(hi))
            fhi = f(hi)
        else:
            break
    if not (flo <= 0 <= fhi):
        return float("nan")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f(mid) <= 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-7 * max(1.0, abs(hi)):
            break
    return 0.5 * (lo + hi)


def tariff_for_equity_irr(s: Streams, fin: Fin, target: float | None = None) -> float:
    """Flat tariff (USD/MWh) at which the levered, after-tax equity IRR equals the target."""
    k = fin.target_equity_irr if target is None else target
    return _solve_tariff(s, fin, lambda p: npv(cashflows(s, fin, p)["equity_cf"], k))


def tariff_for_project_irr(s: Streams, fin: Fin, target: float) -> float:
    """Flat tariff at which the unlevered, after-tax project IRR equals the target."""
    return _solve_tariff(s, fin, lambda p: npv(cashflows(s, fin, p)["project_cf"], target))


def lcoe(s: Streams, fin: Fin) -> float:
    """Levelised cost of the firm electricity: flat tariff giving zero NPV of unlevered after-tax flows at WACC.

    Hydrogen sales are credited as a by-product, so this is a net LCOE.
    """
    return tariff_for_project_irr(s, fin, fin.wacc)


def evaluate(s: Streams, fin: Fin, tariff: float) -> dict:
    cf = cashflows(s, fin, tariff)
    C = len(fin.constr_split)
    d = cf["dscr"][: min(fin.debt_tenor, fin.life)]
    return dict(tariff=tariff, equity_irr=irr(cf["equity_cf"]), project_irr=irr(cf["project_cf"]),
                npv_project_at_wacc=npv(cf["project_cf"], fin.wacc, -(C - 1)),
                min_dscr=float(np.nanmin(d)) if np.isfinite(d).any() else float("nan"),
                avg_dscr=float(np.nanmean(d)) if np.isfinite(d).any() else float("nan"),
                revenue_y1=float(cf["revenue"][0]), rev_elec_y1=float(cf["rev_elec"][0]), rev_h2_y1=float(cf["rev_h2"][0]),
                ebitda_y1=float(cf["ebitda"][0]), debt=cf["debt0"], idc=cf["idc"], equity=cf["equity_invested"],
                payback_years=_payback(cf["project_cf"], C))


def _payback(cf: np.ndarray, C: int) -> float:
    cum = np.cumsum(cf)
    pos = np.where(cum >= 0)[0]
    return float(pos[0] - (C - 1)) if len(pos) else float("nan")


def unit_annual_cost(capex: float, fixed_opex: float, sustaining: dict, fin: Fin) -> float:
    """Flat annual revenue (USD/yr) that one unit of a component must earn to hit the target equity IRR.

    Linear-tax version of the model, so that the plant-level requirement is the sum over components. Used as
    the capacity cost coefficient in the optimisation.
    """
    lin = replace(fin, linear_tax=True)
    s = Streams(capex=capex, fixed_opex=fixed_opex, sustaining=sustaining, energy_mwh=1.0)
    return tariff_for_equity_irr(s, lin)


def levelisation_factor(fin: Fin, escalation: float | None = None) -> float:
    """Flat-nominal equivalent of 1 USD/yr (year-1 dollars) that escalates each year, at the equity hurdle."""
    e = fin.inflation if escalation is None else escalation
    y = np.arange(1, fin.life + 1)
    d = (1.0 + fin.target_equity_irr) ** (-y)
    return float(np.sum((1.0 + e) ** (y - 1) * d) / np.sum(d))


if __name__ == "__main__":
    f = Fin()
    print("WACC %.3f" % f.wacc)
    s = Streams(capex=1000e6, fixed_opex=20e6, energy_mwh=876000.0)
    p = tariff_for_equity_irr(s, f)
    print("tariff for target equity IRR: %.2f $/MWh" % p, " LCOE@WACC: %.2f" % lcoe(s, f))
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in evaluate(s, f, p).items()})
    print("unit cost of $1000 capex, $20 opex:", round(unit_annual_cost(1000.0, 20.0, {}, f), 2),
          " levelisation factor:", round(levelisation_factor(f), 4))
