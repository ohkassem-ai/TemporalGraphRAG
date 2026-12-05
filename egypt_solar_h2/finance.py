"""Project-finance cash-flow model: LCOE, required tariff, project IRR and equity IRR.

Annual, nominal USD. Construction years precede COD; operation years 1..life. Revenues are an electricity tariff
on firm energy (indexed to inflation or flat) plus hydrogen sales; costs are fixed and variable O&M, sustaining
capex (augmentation, stack and battery replacements), insurance, land and decommissioning; corporate tax with
straight-line depreciation and loss carry-forward; annuity-style senior debt with capitalised interest, upfront
and commitment fees during construction, a debt-service reserve held as a letter of credit, and receivables
carried on a revolving facility.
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
    loss_cf_years: int | None = None       # tax losses expire after this many years (oldest used first); None: never
    elec_revenue_levy: float = 0.0         # share of electricity revenue paid away (NREA land usufruct)
    revenue_levy_nondeductible: float = 0.0   # share of all revenue, modelled as not tax-deductible (health-insurance contribution; deductible since Law 155 of 2026, about -0.1% on the tariff)
    receivable_days: float = 0.0           # revenue outstanding, carried on a revolving facility at the debt rate
    commitment_fee: float = 0.0            # per year on undrawn senior debt during construction
    dsra_months: float = 0.0               # debt-service reserve, covered by a letter of credit
    dsra_lc_fee: float = 0.0175            # per year on the reserve amount
    decommissioning_frac: float = 0.0      # of overnight capex, spent in the last year (year-1 dollars, escalates)
    linear_tax: bool = False               # True: tax = rate x taxable income even when negative (for LP coefficients)
    # ---- refinancing and lives past the first loan and PPA (set with a review panel, from memory) --------
    # Contracts: the first PPA runs to ppa1_end. A longer life needs a second one, signed in ppa2_sign and running to
    # ppa2_end (or to the end of life if that comes first), and past ppa2_end a third, signed in ppa3_sign. Every
    # loan after COD ends refi_tail years before the contract in force when it is signed ends, and is sized on
    # contracted electricity cash flow only (hydrogen sales are not contracted).
    ppa1_end: int = 25
    ppa2_sign: int = 23
    ppa2_end: int = 40
    ppa3_sign: int = 38
    ppa2_share: float | None = None        # price of the later contracts as a share of the first (indexed alike); None:
                                           # the same price. The LCOE always uses one price for the whole life
    dep_years_capital: int = 6             # capitalised refurbishments written off straight line over min(this, years
                                           # left): Egypt's 25 % declining balance + 30 % first-year allowance in PV terms
    refi_capex_share: float = 0.70         # share of each refurbishment, and of each one-off replacement from ppa2_sign
                                           # on, funded by a new amortising loan
    refi_tenor: int = 10                   # years at most, level annuity from the year after the spend
    refi_tail: int = 2
    refi_rate: float = 0.085               # commercial lenders on an ageing asset, swapped to fixed (re-levering too)
    refi_fee: float = 0.0175               # upfront, plus refi_fixed_usd (year-1 USD) of legal and adviser costs
    refi_fixed_usd: float = 0.75e6
    refi_min_usd: float = 20e6             # smaller or shorter refurbishment loans are not worth arranging: equity pays
    refi_min_tenor: int = 5
    relever_year: int | None = None        # operation year in which the plant is re-levered (proceeds paid to equity)
    relever_dscr: float = 1.40             # all debt service covered this many times by contracted cash flow
    relever_tenor: int = 10
    relever_fee: float = 0.02
    relever_fixed_usd: float = 1.0e6
    early_refi_year: int | None = None     # the first loan refinanced at the end of this operating year ...
    early_refi_end: int = 21               # ... into a loan ending 4 years before the first PPA does
    early_refi_dscr: float = 1.35
    early_refi_rate: float = 0.080
    early_refi_fee: float = 0.0175
    early_refi_fixed_usd: float = 1.0e6
    mra_years: int = 0                     # with a sculpted loan after COD: one-off replacements and the equity's share
                                           # of refurbishments are pre-funded over this many years from cash flow
    wacc_ext: float = 0.0925               # cost of capital for the extension as its own decision at about year 23
    wacc_late: float | None = None         # LCOE discount rate for years after ppa1_end (None: the WACC throughout)

    def contract_end(self, year: int) -> int:
        """Last year of the contract in force for a loan signed in operating year `year`."""
        N = self.life
        if year < self.ppa2_sign or N <= self.ppa1_end:
            return min(self.ppa1_end, N)
        if year < self.ppa3_sign or N <= self.ppa2_end:
            return min(self.ppa2_end, N) if N > self.ppa2_end else N
        return N

    def revenue_shares(self) -> tuple:
        """Share of gross (electricity, hydrogen) revenue that never reaches equity, as a pre-tax equivalent."""
        wc = self.debt_rate * self.receivable_days / 365.0
        nd = self.revenue_levy_nondeductible / (1.0 - self.tax)
        return self.elec_revenue_levy + wc + nd, wc + nd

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
    export_mwh: float = 0.0                 # electricity sold above the firm energy at its own price
    export_price: float = 0.0               # USD/MWh in year-1 terms, indexed like the tariff
    capital: dict = field(default_factory=dict)      # {operation_year: USD in year-1 dollars} refurbishments and
                                                     # repowering: capitalised, depreciated, refinanceable
    lumpy: dict = field(default_factory=dict)        # {operation_year: USD}: the part of `sustaining` that is one-off
                                                     # replacements (expensed; pre-funded by a maintenance reserve,
                                                     # Fin.mra_years, and refinanceable from Fin.ppa2_sign)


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


def _annuity(amount: float, rate: float, n: int, start: int, N: int):
    """Interest and principal of a level-annuity loan drawn at the end of operation year `start` (0 = COD)."""
    interest, principal = np.zeros(N), np.zeros(N)
    if amount <= 0.0 or n < 1:
        return interest, principal
    pay = amount * rate / (1.0 - (1.0 + rate) ** (-n)) if rate > 0 else amount / n
    b = amount
    for i in range(start, min(start + n, N)):
        interest[i] = rate * b
        principal[i] = pay - interest[i]
        b -= principal[i]
    return interest, principal


def cashflows(s: Streams, fin: Fin, tariff: float, tariff2: float | None = None) -> dict:
    """Build annual cash flows for a given electricity tariff (USD/MWh in year-1 terms).

    After fin.ppa1_end the price is tariff2 if given (the price the later contracts must pay for the extension
    years), else fin.ppa2_share of the tariff if set; both are indexed from year 1 like the tariff.
    """
    C, N = len(fin.constr_split), fin.life
    g, rd = fin.gearing, fin.debt_rate
    h2_esc = fin.inflation if fin.h2_escalation is None else fin.h2_escalation
    # ---- construction: funding need incl. capitalised interest and fees --------------------------------
    spend = np.array(fin.constr_split, float) * s.capex

    def construction(extra):
        bal, idc = 0.0, 0.0
        debt_draw, eq_draw = np.zeros(C), np.zeros(C)
        for j in range(C):
            fee = fin.upfront_fee * g * spend[j] + extra[j]
            need = (spend[j] + fee + rd * bal) / (1.0 - 0.5 * rd * g) if g > 0 else spend[j]
            idc += need - spend[j]
            debt_draw[j], eq_draw[j] = g * need, (1.0 - g) * need
            bal += debt_draw[j]
        return debt_draw, eq_draw, idc, bal

    debt_draw, eq_draw, idc, debt0 = construction(np.zeros(C))
    if fin.commitment_fee > 0 and g > 0:     # fee on the undrawn commitment (mid-year draws); one refinement pass
        undrawn = debt0 - (np.cumsum(debt_draw) - 0.5 * debt_draw)
        debt_draw, eq_draw, idc, debt0 = construction(fin.commitment_fee * undrawn)
    dep_base_lev = s.capex + idc
    # ---- operation -----------------------------------------------------------------------------------
    y = np.arange(1, N + 1)
    infl = (1.0 + fin.inflation) ** (y - 1)
    price = np.full(N, float(tariff))
    if tariff2 is None and fin.ppa2_share is not None:
        tariff2 = tariff * fin.ppa2_share
    if tariff2 is not None:
        price[y > fin.ppa1_end] = tariff2
    gross_e = (price * s.energy_mwh + s.export_price * s.export_mwh) * (1.0 + fin.tariff_escalation) ** (y - 1)
    rev_e = gross_e * (1.0 - fin.elec_revenue_levy)
    rev_h = s.h2_t * s.h2_price * (1.0 + h2_esc) ** (y - 1)
    rev = rev_e + rev_h + s.other_revenue
    gross = gross_e + rev_h + s.other_revenue
    opex = (s.fixed_opex + s.var_opex) * infl
    sust = np.zeros(N)
    for yr, amt in s.sustaining.items():
        if 1 <= yr <= N:
            sust[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    sust[N - 1] += fin.decommissioning_frac * s.capex * (1.0 + fin.inflation) ** (N - 1)
    # life-extension refurbishment: cash out in its year, depreciated straight line over min(dep_years, years left)
    cap, dep_cap = np.zeros(N), np.zeros(N)
    for yr, amt in s.capital.items():
        if 1 <= yr <= N and amt:
            v = amt * (1.0 + fin.inflation) ** (yr - 1)
            cap[yr - 1] += v
            k = min(fin.dep_years_capital, N - yr + 1)
            dep_cap[yr - 1: yr - 1 + k] += v / k
    levy_nd = fin.revenue_levy_nondeductible * gross        # paid in cash, modelled as not deductible
    ebitda = rev - opex - sust
    wc_bal = fin.receivable_days / 365.0 * gross            # receivables, drawn on a revolver
    wc_int = rd * wc_bal

    def tax_series(dep_base, interest):
        dep = np.where(y <= fin.dep_years, dep_base / fin.dep_years, 0.0) + dep_cap
        taxable = ebitda - dep - interest
        if fin.linear_tax:
            return fin.tax * taxable
        tax, pool = np.zeros(N), []                         # pool: [year incurred, loss left], oldest first
        for i in range(N):
            ti = taxable[i]
            if fin.loss_cf_years is not None:
                pool = [p for p in pool if i - p[0] <= fin.loss_cf_years]
            if ti < 0:
                if fin.loss_carry_forward:
                    pool.append([i, -ti])
            else:
                left = ti
                for p in pool:
                    use = min(p[1], left)
                    p[1] -= use
                    left -= use
                pool = [p for p in pool if p[1] > 0]
                tax[i] = fin.tax * left
        return tax

    # senior debt (level annuity) from COD
    interest, principal = _annuity(debt0, rd, min(fin.debt_tenor, N), 0, N)
    first_i, first_p = interest.copy(), principal.copy()
    draw, fee, refinanced = np.zeros(N), np.zeros(N), np.zeros(N)   # refinanced: old balance repaid from a new loan
    # one-off replacements (expensed, inside `sust`)
    one_l = np.zeros(N)
    for yr, amt in s.lumpy.items():
        if 1 <= yr <= N:
            one_l[yr - 1] += amt * (1.0 + fin.inflation) ** (yr - 1)
    one = cap + one_l
    share_l = np.divide(one_l, one, out=np.zeros(N), where=one > 0)     # expensed share of each year's one-off spend
    # refurbishment loans: a share of each refurbishment, and of each one-off replacement once the second contract is
    # signed, drawn when it is spent and repaid within the contract then in force
    ref_i, ref_p, ref_d = np.zeros(N), np.zeros(N), np.zeros(N)
    if fin.refi_capex_share > 0:
        for i in np.nonzero(one > 0)[0]:
            yd = i + 1
            n = min(fin.refi_tenor, fin.contract_end(yd) - fin.refi_tail - yd)
            amt = fin.refi_capex_share * (cap[i] if yd < fin.ppa2_sign else one[i])
            if n < fin.refi_min_tenor or amt / infl[i] < fin.refi_min_usd:
                continue
            ref_d[i] += amt
            fee[i] += fin.refi_fee * amt + fin.refi_fixed_usd * infl[i]
            a, b = _annuity(amt, fin.refi_rate, n, i + 1, N)
            ref_i += a
            ref_p += b

    def settle(intr, prin):
        ds_ = intr + prin
        fc = wc_int + fin.dsra_lc_fee * fin.dsra_months / 12.0 * (ds_ - refinanced) + fee
        tx = tax_series(dep_base_lev, intr + fc)
        return ds_, fc, tx, ebitda - levy_nd - tx - fc

    draw = draw + ref_d
    ds, fin_cost, tax_lev, cfads = settle(first_i + ref_i, first_p + ref_p)
    # loans after COD are sized on contracted cash flow: hydrogen sales, after their tax, are left out
    contracted = lambda cf: cf - rev_h * (1.0 - fin.tax)
    lc_rate = fin.dsra_lc_fee * fin.dsra_months / 12.0
    base = (first_i.copy(), first_p.copy(), draw.copy(), fee.copy(), refinanced.copy())

    def loans_after_cod(use_early, use_relever):
        """The early refinancing and the re-levering, with the maintenance reserve that runs only while one of them is
        outstanding. Called again with a window switched off when its loan turns out not to be drawn, so the reserve
        never traps cash for a loan that does not exist."""
        for arr, saved in zip((first_i, first_p, draw, fee, refinanced), base):   # in place: settle() reads fee
            arr[:] = saved                                                      # and refinanced from this scope
        ds, fin_cost, tax_lev, cfads = settle(first_i + ref_i, first_p + ref_p)
        # maintenance reserve: with a sculpted loan, one-off replacements and the equity's share of refurbishments are
        # pre-funded in equal parts over the mra_years before them (cash trapped, not deductible) and released to pay them
        mra, rel_l = np.zeros(N), np.zeros(N)   # mra: + release, - funding; rel_l: the release paying expensed replacements
        rel = np.zeros(N)                       # releases alone
        covered = np.zeros(N, bool)             # years in which a sculpted loan after COD is outstanding
        if use_early and fin.early_refi_year is not None and 1 <= fin.early_refi_year < min(fin.debt_tenor, N):
            covered[fin.early_refi_year: min(fin.early_refi_end, N - fin.refi_tail)] = True
        R = fin.relever_year
        n_r = 0
        if use_relever and R is not None and 1 <= R < N:
            n_r = max(min(fin.relever_tenor, fin.contract_end(R) - fin.refi_tail - R), 0)
            covered[R: R + n_r] = True
        if fin.mra_years > 0 and covered.any():
            need = np.maximum(one - ref_d, 0.0) * covered
            for i in np.nonzero(need > 0)[0]:
                k = min(fin.mra_years, i)
                if k == 0:
                    continue
                mra[i - k: i] -= need[i] / k
                mra[i] += need[i]
                rel[i] += need[i]
                rel_l[i] += need[i] * share_l[i]

        def sculpt(start, n, dscr, rate, other_ds):
            """Debt service and size of a loan drawn at the end of operating year `start` and repaid over the next n
            years. Two limits: contracted cash flow, after the equity's share of capital spend and with the reserve's
            releases, covers all debt service dscr times (the reserve fee on its own debt service included); and all
            cash flow after the reserve is funded pays all debt service, so the reserve is funded from cash flow and
            never from shareholders. Sized before its own interest lowers tax, so the cover achieved is a little
            higher."""
            sl = slice(start, start + n)
            avail = contracted(cfads) + rel - (cap - draw)
            after = cfads + mra - (cap - draw)
            dsr = np.maximum(np.minimum((avail[sl] - dscr * other_ds[sl]) / (dscr + lc_rate),
                                        (after[sl] - other_ds[sl]) / (1.0 + lc_rate)), 0.0)
            size = float(np.sum(dsr / (1.0 + rate) ** np.arange(1, n + 1)))
            li, lp, b = np.zeros(N), np.zeros(N), size
            for j, i in enumerate(range(start, start + n)):
                li[i] = rate * b
                lp[i] = dsr[j] - li[i]
                b -= lp[i]
            return size, li, lp

        # early refinancing: the first loan repaid at the end of year E from a larger, longer loan to early_refi_end
        E, early, early_net, e_i, e_p = fin.early_refi_year, 0.0, 0.0, np.zeros(N), np.zeros(N)
        if use_early and E is not None and 1 <= E < min(fin.debt_tenor, N):
            n = min(fin.early_refi_end, N - fin.refi_tail) - E
            old = debt0 - float(first_p[:E].sum())                       # first-loan balance at the end of year E
            if n >= 1:
                size, li, lp = sculpt(E, n, fin.early_refi_dscr, fin.early_refi_rate, ref_i + ref_p)
                if size > old:
                    early, early_net, e_i, e_p = size, size - old, li, lp
                    first_i[E:], first_p[E:] = 0.0, 0.0
                    first_p[E - 1] += old
                    refinanced[E - 1] += old
                    draw[E - 1] += size
                    fee[E - 1] += fin.early_refi_fee * size + fin.early_refi_fixed_usd * infl[E - 1]
                    ds, fin_cost, tax_lev, cfads = settle(first_i + ref_i + e_i, first_p + ref_p + e_p)
        # re-levering when the second contract is signed: proceeds paid to equity
        relever, r_int, r_pri = 0.0, np.zeros(N), np.zeros(N)
        if n_r >= 1:
            relever, r_int, r_pri = sculpt(R, n_r, fin.relever_dscr, fin.refi_rate, ds - refinanced)
            if relever > 0:
                fee[R - 1] += fin.relever_fee * relever + fin.relever_fixed_usd * infl[R - 1]
                draw[R - 1] += relever
                ds, fin_cost, tax_lev, cfads = settle(first_i + ref_i + e_i + r_int, first_p + ref_p + e_p + r_pri)
            else:
                relever, r_int, r_pri = 0.0, np.zeros(N), np.zeros(N)
        return (first_i, first_p, draw, fee, refinanced, ds, fin_cost, tax_lev, cfads, mra, rel_l,
                E, early, early_net, e_i, e_p, R, relever, r_int, r_pri)

    use_e, use_r = True, True
    for _ in range(3):
        out = loans_after_cod(use_e, use_r)
        got_e, got_r = out[12] > 0, out[17] > 0
        if (got_e or not use_e) and (got_r or not use_r):
            break
        use_e, use_r = use_e and got_e, use_r and got_r
    (first_i, first_p, draw, fee, refinanced, ds, fin_cost, tax_lev, cfads, mra, rel_l,
     E, early, early_net, e_i, e_p, R, relever, r_int, r_pri) = out
    interest = first_i + ref_i + e_i + r_int
    principal = first_p + ref_p + e_p + r_pri
    tax_unl = tax_series(s.capex, np.zeros(N))
    eq_cf = np.concatenate([-eq_draw, cfads - ds - cap + draw + mra])
    # unlevered view: receivables are an investment that comes back at the end
    dwc = np.diff(np.concatenate([[0.0], wc_bal]))
    op_unl = ebitda - levy_nd - tax_unl - dwc - cap
    op_unl[N - 1] += wc_bal[N - 1]
    pr_cf = np.concatenate([-spend, op_unl])
    serv = ds - refinanced                                    # debt service paid from the year's cash flow
    # cover on cash flow before reserve funding (which sits below debt service in the waterfall); upfront fees of loans
    # after COD, and replacements paid from the reserve or from a loan, do not count against it
    dscr = np.where(serv > 0, (cfads + fee + rel_l + ref_d * share_l) / np.where(serv > 0, serv, 1.0), np.nan)
    bal = debt0 + np.cumsum(draw - principal)
    e_draw = np.zeros(N)
    if early:
        e_draw[E - 1] = early
    r_draw = np.zeros(N)
    if relever:
        r_draw[R - 1] = relever
    tranches = dict(first=debt0 - np.cumsum(first_p), refurb=np.cumsum(ref_d - ref_p),
                    early=np.cumsum(e_draw - e_p), relever=np.cumsum(r_draw - r_pri))
    return dict(equity_cf=eq_cf, project_cf=pr_cf, ebitda=ebitda, revenue=rev, rev_elec=rev_e, rev_h2=rev_h,
                opex=opex, sustaining=sust, capital=cap, tax=tax_lev, debt_service=ds, debt0=debt0, idc=idc,
                equity_invested=float(eq_draw.sum()), dscr=dscr, cfads=cfads, debt_draw=draw, debt_balance=bal,
                relever=relever, early_refi=early, early_refi_net=early_net, interest=interest, principal=principal, tranches=tranches,
                refurb_draw=ref_d)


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


def tariff_for_min_dscr(s: Streams, fin: Fin, target: float, last_year: int) -> float:
    """Lowest tariff at which debt service in operating years 1..last_year is covered at least `target` times."""
    def f(p):
        d = cashflows(s, fin, p)["dscr"][:last_year]
        d = d[np.isfinite(d)]
        return float(d.min()) - target if len(d) else 1.0
    return _solve_tariff(s, fin, f)


def tariff_for_project_irr(s: Streams, fin: Fin, target: float) -> float:
    """Flat tariff at which the unlevered, after-tax project IRR equals the target."""
    return _solve_tariff(s, fin, lambda p: npv(cashflows(s, fin, p)["project_cf"], target))


def _discount(n: int, fin: Fin) -> np.ndarray:
    """Discount factors for the n periods of a project cash flow (construction first): the WACC to the end of the
    first contract, fin.wacc_late after it."""
    t = np.arange(n, dtype=float)
    w = fin.wacc
    wl = w if fin.wacc_late is None else fin.wacc_late
    k = len(fin.constr_split) - 1 + fin.ppa1_end
    return np.where(t <= k, (1.0 + w) ** -t, (1.0 + w) ** -k * (1.0 + wl) ** -(t - k))


def lcoe(s: Streams, fin: Fin) -> float:
    """Levelised cost of the firm electricity: the year-1 tariff (escalating as fin.tariff_escalation says, one price
    for the whole life) that gives zero NPV of unlevered after-tax flows at WACC, and at fin.wacc_late after the first
    contract when that is set.

    Hydrogen sales are credited as a by-product, so this is a net LCOE.
    """
    f = replace(fin, ppa2_share=None)
    df = _discount(len(fin.constr_split) + fin.life, fin)
    return _solve_tariff(s, f, lambda p: float(np.sum(cashflows(s, f, p)["project_cf"] * df)))


def lcoe_expected(s_long: Streams, fin_long: Fin, s_short: Streams, fin_short: Fin, p: float) -> float:
    """LCOE of a plant built for fin_long.life that gets its extension with probability p and otherwise closes at
    fin_short.life: the short plant's cash flows plus p times those the extension adds, one price throughout,
    discounted as in lcoe()."""
    fl, fs = replace(fin_long, ppa2_share=None), replace(fin_short, ppa2_share=None)
    df = _discount(len(fin_long.constr_split) + fin_long.life, fin_long)

    def f(t):
        a = cashflows(s_long, fl, t)["project_cf"]
        b = cashflows(s_short, fs, t)["project_cf"]
        b = np.concatenate([b, np.zeros(len(a) - len(b))])
        return float(np.sum((b + p * (a - b)) * df))
    return _solve_tariff(s_long, fl, f)


def extension_cf(s_long: Streams, fin_long: Fin, s_short: Streams, fin_short: Fin, first_tariff: float,
                 tariff2: float) -> np.ndarray:
    """Project cash flows that running to fin_long.life adds to a plant closed at fin_short.life, the first contract
    paying first_tariff to fin_short.life and a second one tariff2 (indexed from year 1, like the first) after it:
    later refurbishment and decommissioning, the extension years' operation, and the tax effects."""
    f = replace(fin_long, ppa1_end=fin_short.life)
    a = cashflows(s_long, f, first_tariff, tariff2=tariff2)["project_cf"]
    b = cashflows(s_short, fin_short, first_tariff)["project_cf"]
    return a - np.concatenate([b, np.zeros(len(a) - len(b))])


def extension_price(s_long: Streams, fin_long: Fin, s_short: Streams, fin_short: Fin, first_tariff: float,
                    rate: float | None = None) -> float:
    """Year-1-indexed price the extension years must earn for the extension to pay its cost of capital (rate,
    default fin_long.wacc_ext): the extension valued as its own decision, refurbishment included."""
    r = fin_long.wacc_ext if rate is None else rate
    return _solve_tariff(s_long, fin_long,
                         lambda p: npv(extension_cf(s_long, fin_long, s_short, fin_short, first_tariff, p), r))


def lender_case(s: Streams, fin: Fin, tariff: float, contracted_exports: bool = False) -> dict:
    """Debt cover when lenders give hydrogen sales and uncontracted exports no credit: same plant, same debt, revenue
    from the firm power contract only."""
    cf = cashflows(replace(s, h2_t=0.0, export_mwh=s.export_mwh if contracted_exports else 0.0), fin, tariff)
    n = min(fin.debt_tenor, fin.life)
    d = cf["dscr"][:n]
    ok = np.isfinite(d).any()
    t = np.arange(1, n + 1)
    capacity = float(np.sum(cf["cfads"][:n] / (1.0 + fin.debt_rate) ** t))     # PV of electricity-only CFADS
    return dict(min_dscr=float(np.nanmin(d)) if ok else float("nan"), avg_dscr=float(np.nanmean(d)) if ok else float("nan"),
                debt=cf["debt0"], cfads_pv=capacity)


def bank_case(s: Streams, fin: Fin, cover: float = 1.30) -> dict:
    """Tariff for the equity hurdle when senior debt is limited to what electricity revenue alone can carry.

    Debt capacity is the present value, at the debt rate, of electricity-only cash flow available for debt
    service over the tenor, divided by the cover ratio (a sculpted-repayment sizing with a maintenance reserve).
    Gearing is the lower of that and fin.gearing. Equity still receives the hydrogen revenue.
    """
    def test(g):
        f = replace(fin, gearing=g)
        p = tariff_for_equity_irr(s, f)
        lc = lender_case(s, f, p)
        return p, lc["cfads_pv"] / cover >= lc["debt"], lc
    p, ok, lc = test(fin.gearing)
    if ok or fin.gearing <= 0:
        return dict(gearing=fin.gearing, tariff=p, constrained=False, lender=lc)
    lo, hi = 0.0, fin.gearing
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if test(mid)[1]:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-4:
            break
    p, _, lc = test(lo)
    return dict(gearing=lo, tariff=p, constrained=True, lender=lc)


def evaluate(s: Streams, fin: Fin, tariff: float) -> dict:
    cf = cashflows(s, fin, tariff)
    C = len(fin.constr_split)
    d = cf["dscr"][cf["debt_service"] > 0]
    lc = lender_case(s, fin, tariff)
    return dict(tariff=tariff, equity_irr=irr(cf["equity_cf"]), project_irr=irr(cf["project_cf"]),
                npv_project_at_wacc=npv(cf["project_cf"], fin.wacc, -(C - 1)),
                min_dscr=float(np.nanmin(d)) if np.isfinite(d).any() else float("nan"),
                avg_dscr=float(np.nanmean(d)) if np.isfinite(d).any() else float("nan"),
                min_dscr_elec_only=lc["min_dscr"], avg_dscr_elec_only=lc["avg_dscr"],
                revenue_y1=float(cf["revenue"][0]), rev_elec_y1=float(cf["rev_elec"][0]), rev_h2_y1=float(cf["rev_h2"][0]),
                ebitda_y1=float(cf["ebitda"][0]), debt=cf["debt0"], idc=cf["idc"], equity=cf["equity_invested"],
                payback_years=_payback(cf["project_cf"], C), refi_debt=float(cf["debt_draw"].sum()),
                relever=cf["relever"],
                # the same in year-1 dollars, deflated from the year each loan is drawn
                refi_debt_real=float(np.sum(cf["refurb_draw"] / (1.0 + fin.inflation) ** np.arange(fin.life))),
                relever_real=float(cf["relever"] / (1.0 + fin.inflation) ** (fin.relever_year - 1)) if cf["relever"] else 0.0,
                early_refi=cf["early_refi"],
                early_refi_net_real=float(cf["early_refi_net"] / (1.0 + fin.inflation) ** (fin.early_refi_year - 1)) if cf["early_refi"] else 0.0,
                early_refi_real=float(cf["early_refi"] / (1.0 + fin.inflation) ** (fin.early_refi_year - 1)) if cf["early_refi"] else 0.0)


def _payback(cf: np.ndarray, C: int) -> float:
    cum = np.cumsum(cf)
    pos = np.where(cum >= 0)[0]
    return float(pos[0] - (C - 1)) if len(pos) else float("nan")


def unit_annual_cost(capex: float, fixed_opex: float, sustaining: dict, fin: Fin, capital: dict | None = None) -> float:
    """Year-1 annual revenue net of revenue-proportional charges (USD/yr, escalating like the tariff) that one
    unit of a component must earn to hit the target equity IRR.

    Linear-tax version of the model, so that the plant-level requirement is the sum over components. Used as
    the capacity cost coefficient in the optimisation.
    """
    # re-levering is sized on the whole plant's cash flow, so it is left out here: the coefficients stay linear
    lin = replace(fin, linear_tax=True, elec_revenue_levy=0.0, revenue_levy_nondeductible=0.0, receivable_days=0.0,
                  relever_year=None, early_refi_year=None, refi_min_usd=0.0, refi_fixed_usd=0.0, ppa2_share=None)
    s = Streams(capex=capex, fixed_opex=fixed_opex, sustaining=sustaining, capital=capital or {}, energy_mwh=1.0)
    return tariff_for_equity_irr(s, lin)


def levelisation_factor(fin: Fin, escalation: float | None = None) -> float:
    """Flat-nominal equivalent of 1 USD/yr (year-1 dollars) that escalates each year, at the equity hurdle.
    The ratio of two such factors converts between escalation bases (for example costs against the tariff)."""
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
