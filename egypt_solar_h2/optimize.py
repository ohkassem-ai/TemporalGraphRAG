"""Hourly capacity-expansion + dispatch linear programme for the firm solar / hydrogen plant.

One LP over a full year of hourly data chooses the size of every component and its hour-by-hour operation so
that the firm load is met at the lowest net annual cost (annualised capex + O&M - hydrogen sales).

Energy carriers and components
    PV (MWac), wind (MW) -----------------------+
    Tower receiver (MWt) -> TES (MWh_t) -> PB --+--> AC bus --> firm load
    BESS (MW / MWh)  <--------------------------+     |
    LM6000 on H2 (MW) --------------------------+     +--> electrolyser (MW) -> H2 store (t) -> LM6000 / sale
    optional electric heater (MW) AC bus -> TES

All hourly variables are in MW (or MWt), stores in MWh / MWh_t / tonnes of H2.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import highspy


# ----------------------------------------------------------------------------------------------------------
# tiny sparse LP builder
# ----------------------------------------------------------------------------------------------------------
class LP:
    def __init__(self):
        self.n = 0
        self.lb, self.ub, self.c = [], [], []
        self.rows_i, self.rows_j, self.rows_v = [], [], []
        self.rlo, self.rhi = [], []
        self.m = 0
        self.names = {}

    def var(self, name, size=1, lb=0.0, ub=np.inf, cost=0.0):
        idx = np.arange(self.n, self.n + size)
        self.n += size
        self.lb.append(np.broadcast_to(np.asarray(lb, float), (size,)).copy())
        self.ub.append(np.broadcast_to(np.asarray(ub, float), (size,)).copy())
        self.c.append(np.broadcast_to(np.asarray(cost, float), (size,)).copy())
        self.names[name] = idx
        return idx

    def rows(self, terms, lo, hi, nrows):
        """terms: list of (col_index_array | scalar col, coef array | scalar). Adds `nrows` constraints."""
        r = np.arange(self.m, self.m + nrows)
        for cols, coef in terms:
            cols = np.broadcast_to(np.asarray(cols), (nrows,))
            coef = np.broadcast_to(np.asarray(coef, float), (nrows,))
            keep = coef != 0.0
            self.rows_i.append(r[keep]); self.rows_j.append(cols[keep]); self.rows_v.append(coef[keep])
        self.rlo.append(np.broadcast_to(np.asarray(lo, float), (nrows,)).copy())
        self.rhi.append(np.broadcast_to(np.asarray(hi, float), (nrows,)).copy())
        self.m += nrows
        return r

    def row_sum(self, terms, lo, hi):
        """One constraint: lo <= sum over terms of coef * x[cols] <= hi (cols may be arrays)."""
        r = self.m
        for cols, coef in terms:
            cols = np.atleast_1d(np.asarray(cols))
            coef = np.broadcast_to(np.asarray(coef, float), cols.shape)
            self.rows_i.append(np.full(cols.shape, r)); self.rows_j.append(cols); self.rows_v.append(coef.copy())
        self.rlo.append(np.array([float(lo)])); self.rhi.append(np.array([float(hi)]))
        self.m += 1
        return r

    def solve(self, time_limit=900.0, verbose=False, solver="ipm", crossover="off", obj_scale=1e-6):
        A = sp.csc_matrix((np.concatenate(self.rows_v), (np.concatenate(self.rows_i), np.concatenate(self.rows_j))),
                          shape=(self.m, self.n))
        h = highspy.Highs()
        h.setOptionValue("output_flag", bool(verbose))
        h.setOptionValue("solver", solver)
        h.setOptionValue("run_crossover", crossover)
        h.setOptionValue("time_limit", float(time_limit))
        h.setOptionValue("primal_feasibility_tolerance", 1e-6)
        h.setOptionValue("dual_feasibility_tolerance", 1e-6)
        h.setOptionValue("ipm_optimality_tolerance", 1e-7)
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = self.n, self.m
        lp.col_cost_ = np.concatenate(self.c) * obj_scale
        lp.col_lower_, lp.col_upper_ = np.concatenate(self.lb), np.concatenate(self.ub)
        lp.row_lower_, lp.row_upper_ = np.concatenate(self.rlo), np.concatenate(self.rhi)
        lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
        lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = A.indptr, A.indices, A.data
        h.passModel(lp)
        h.run()
        status = h.modelStatusToString(h.getModelStatus())
        info = h.getInfo()
        # HiGHS downgrades an interior-point solution to "Unknown" when the primal and dual objectives differ by
        # more than 1e-7 in relative terms, which happens when the objective is small. A point that is primal and
        # dual feasible with a gap below 0.01 % is optimal for every purpose here.
        if ("ptimal" not in status and info.primal_solution_status == 2 and info.dual_solution_status == 2
                and abs(info.primal_dual_objective_error) <= 1e-4):
            status = "Optimal (gap %.0e)" % abs(info.primal_dual_objective_error)
        sol = np.array(h.getSolution().col_value)
        return status, sol, info.objective_function_value / obj_scale


# ----------------------------------------------------------------------------------------------------------
# problem description
# ----------------------------------------------------------------------------------------------------------
@dataclass
class Profiles:
    pv_cf: np.ndarray          # per MWac
    csp_q: np.ndarray          # per MWt receiver design
    t_amb: np.ndarray
    load: np.ndarray           # MW firm demand each hour
    gt_avail: np.ndarray       # LM6000 output available per MW ISO rating (ambient derate)
    pb_eff: np.ndarray         # net electricity per MWt into the power block, each hour
    wind_cf: np.ndarray | None = None   # per MW of wind capacity; None = no wind at this site
    export_ok: np.ndarray | None = None  # 1 in hours when power may be sold to the grid above the firm load


@dataclass
class Design:
    """Capacities chosen by the optimiser (or fixed by the user)."""
    pv_mwac: float = 0.0
    csp_field_mwt: float = 0.0
    tes_mwht: float = 0.0
    pb_mwt: float = 0.0          # thermal input capacity of the steam cycle
    heater_mw: float = 0.0
    bess_mw: float = 0.0
    bess_mwh: float = 0.0
    ely_mw: float = 0.0
    h2_store_t: float = 0.0
    gt_mw_iso: float = 0.0
    wind_mw: float = 0.0
    h2_sale_tpd: float = 0.0     # hydrogen sale contract: tonnes delivered every day (0 = no daily contract)
    grid_x_mw: float = 0.0       # export connection above the firm load (peak-hour sales to the grid)
    fuel_tank_t: float = 0.0     # separate diesel tank, tonnes of hydrogen-equivalent (hybrid plants only)

    def as_dict(self):
        return dict(self.__dict__)


CAP_KEYS = ["pv_mwac", "csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw", "bess_mw", "bess_mwh", "ely_mw",
            "h2_store_t", "gt_mw_iso", "wind_mw", "h2_sale_tpd", "grid_x_mw", "fuel_tank_t"]


@dataclass
class Tech:
    """Physical parameters used by the dispatch (see params.py for sources)."""
    ely_kwh_per_kg: float = 49.0
    h2_comp_kwh_per_kg: float = 2.0
    gt_kg_h2_per_mwh: float = 73.2
    bess_eta_c: float = 0.94
    bess_eta_d: float = 0.94
    bess_self_discharge_per_h: float = 0.00002
    bess_min_hours: float = 1.0
    bess_max_hours: float = 12.0
    tes_loss_per_h: float = 0.0004
    heater_eff: float = 0.98
    pb_gross_eff_design: float = 0.412
    h2_reserve_hours: float = 0.0      # inventory always held back, in hours of full turbine output
    fuel_buy_max_t_per_h: float | None = None   # delivery limit on bought fuel, tonnes of hydrogen-equivalent per hour
    ely_pv_only: bool = False          # electrolyser may run on concurrent PV surplus only (never from the battery)
    bess_avail: float = 1.0            # average share of battery power and energy in service
    ely_avail: float = 1.0             # average share of electrolyser capacity in service
    site_aux_mw_per_mw_load: float = 0.0
    fuel_tank_separate: bool = False   # bought fuel in its own tank (fuel_tank_t); the hydrogen store holds hydrogen only
    fuel_buy_max_t_per_yr: float | None = None  # most fuel bought in each weather year, t of hydrogen-equivalent
    h2_sell_as_made: bool = False      # hydrogen made is sold in the same hour: never stored or burned
    no_curtail: bool = False           # every MWh of PV and wind available is used (see params.Assumptions.no_curtail)
    h2_firm_tpd: float = 0.0           # firm hydrogen offtake every day, t/day (a freight train); 0 = none


@dataclass
class Costs:
    """Annual cost coefficients for the LP objective (USD per unit per year, and USD per MWh / per tonne)."""
    cap: dict = field(default_factory=dict)        # annualised capex + fixed O&M per unit of each CAP_KEY
    gt_vom: float = 0.0                            # $/MWh
    pb_vom: float = 0.0                            # $/MWh net
    ely_vom: float = 0.0                           # $/MWh of electrolyser input (stack wear, water)
    bess_vom: float = 0.0                          # $/MWh discharged
    h2_price_per_t: float = 0.0                    # $/tonne sold
    h2_firm_price_per_t: float = 0.0               # $/tonne delivered to the firm daily offtake
    export_price: float = 0.0                      # $/MWh sold to the grid above the firm load (peak window only)
    wind_vom: float = 0.0                          # $/MWh of wind used (grid charge when the wind farm is elsewhere)
    fuel_buy_per_t: float | None = None            # $/tonne of hydrogen-equivalent liquid fuel bought for a dual-fuel
                                                   # turbine; None = the turbine burns only hydrogen made on site
    voll: float = 10000.0                          # $/MWh unserved (only used when unserved energy is allowed)


def solve_design(prof: Profiles, tech: Tech, costs: Costs, *, fixed: dict | None = None,
                 upper: dict | None = None, lower: dict | None = None, max_unserved_frac: float = 0.0,
                 h2_sale_cap_t: float | None = None, h2_sale_flat: bool = False, h2_sale_daily: bool = False,
                 h2_sale_band: float = 0.0, h2_short_penalty: float | None = None, objective: str = "cost", weights: np.ndarray | None = None, verbose=False, time_limit=1200.0,
                 solver_opts: dict | None = None, tie_break: float | None = None, chain: bool = False):
    """Solve the joint sizing + dispatch LP.

    fixed / upper / lower: dicts keyed by CAP_KEYS to pin or bound capacities.
    max_unserved_frac: share of annual firm energy allowed to go unserved (0 = hard firm).
    h2_sale_flat: hydrogen offtake must be a constant rate all year (pipeline-style offtake).
    h2_sale_daily: hydrogen is sold under a daily contract: the same tonnage every day of every weather year in the
               horizon, h2_sale_tpd, sized with the plant (it has no capital cost). Within a day the hourly flow is
               free. h2_sale_band lets a day's sales range within +/- that share of the contract. A day the plant
               cannot meet is a shortfall, costed at h2_short_penalty per tonne (default ten times the sale price),
               so firm power comes first and the contract next.
    objective: "cost" (min net annual cost) or "reliability" (min unserved energy, then tiny cost weight) for
               re-dispatching a fixed design on another weather year.
    weights: per-hour probability weights for operating costs and hydrogen revenue. The horizon may hold several
             weather years back to back (each a scenario); weights must then sum to 8,760 so that the objective
             is annual capacity cost + expected annual operating cost. Default: one year, all ones.
    tie_break: token cost in USD per MWh discharged from the battery. Where surplus PV is free an interior-point
               solution can charge and discharge in the same hour, or cycle for nothing; a token cost removes that
               without moving the economics. Default 0.01 when re-dispatching a fixed design, else 0.
    chain: the years in the horizon follow one another as one continuous run: store and battery levels carry over
           from 31 December to 1 January, and only the end of the last year wraps to the start of the first.
           Default False: each year is a separate scenario that must balance on its own.
    Returns dict with design, hourly arrays and annual totals.
    """
    T = len(prof.load)
    fixed, upper, lower = fixed or {}, upper or {}, lower or {}
    lp = LP()
    k_h2 = 1.0 / tech.ely_kwh_per_kg                 # tonnes H2 per MWh of electrolyser input
    comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg  # compression MW per MW of electrolyser input

    cap = {}
    has_export = prof.export_ok is not None and costs.export_price > 0.0 and not (
        "grid_x_mw" in fixed and float(fixed["grid_x_mw"]) == 0.0)
    has_wind = prof.wind_cf is not None and not ("wind_mw" in fixed and float(fixed["wind_mw"]) == 0.0)
    if prof.wind_cf is None and (float(fixed.get("wind_mw", 0.0)) > 0.0 or float(lower.get("wind_mw", 0.0)) > 0.0):
        raise ValueError("a design with wind needs a wind profile (Profiles.wind_cf)")
    for key in CAP_KEYS:
        lo = lower.get(key, 0.0); hi = upper.get(key, np.inf)
        if key in fixed:
            lo = hi = float(fixed[key])
        if key == "wind_mw" and not has_wind:
            lo = hi = 0.0
        if key == "h2_sale_tpd" and not h2_sale_daily:
            lo = hi = 0.0
        if key == "grid_x_mw" and not has_export:
            lo = hi = 0.0
        if key == "fuel_tank_t" and not (tech.fuel_tank_separate and costs.fuel_buy_per_t is not None):
            lo = hi = 0.0
        cost = costs.cap.get(key, 0.0) if objective == "cost" else 0.0
        cap[key] = lp.var(key, 1, lo, hi, cost)[0]

    rel = objective == "reliability"
    w = np.ones(T) if weights is None else np.asarray(weights, float)
    sc = w                            # in reliability mode unserved energy costs 10,000 USD/MWh: load is served first
    # no-curtailment rule: strict in sizing; in a reliability re-dispatch each MWh left unused costs 1,000 USD
    # (after unserved load at 10,000), so a fixed design uses all it physically can and stays feasible
    cu_pen = -1000.0 * w if (tech.no_curtail and rel) else 0.0
    pv = lp.var("pv", T, cost=cu_pen)
    wd = lp.var("wd", T, cost=sc * costs.wind_vom + cu_pen) if has_wind else None
    qf = lp.var("qf", T)
    qpb = lp.var("qpb", T, cost=sc * costs.pb_vom * prof.pb_eff)
    tes = lp.var("tes", T)
    qh = lp.var("qh", T)
    # With no curtailment and the PV and wind sizes fixed, the renewable surplus of each hour is known. The battery
    # may then only charge in surplus hours and only discharge in deficit hours, so that it cannot "use" surplus by
    # charging and discharging at once and losing the round-trip losses (curtailment in disguise).
    bc_hi, bd_hi = np.inf, np.inf

    def pinned(key):                   # a size held fixed, either directly or by equal bounds (the polish pass)
        if key in fixed:
            return float(fixed[key])
        lo_, hi_ = lower.get(key), upper.get(key)
        if lo_ is not None and hi_ is not None and hi_ - lo_ <= 1e-6 * max(1.0, abs(lo_)) + 1e-9:
            return float(lo_)
        return None
    pv_fix, wd_fix = pinned("pv_mwac"), (pinned("wind_mw") if has_wind else 0.0)
    if tech.no_curtail and pv_fix is not None and wd_fix is not None:
        gen = pv_fix * prof.pv_cf + (wd_fix * prof.wind_cf if has_wind else 0.0)
        sur = gen - prof.load * (1.0 + tech.site_aux_mw_per_mw_load)
        bc_hi = np.where(sur < -1e-6, 0.0, np.inf)
        bd_hi = np.where(sur > 1e-6, 0.0, np.inf)
    bc = lp.var("bc", T, 0.0, bc_hi)
    if tie_break is None:
        tie_break = 0.01 if rel else 0.0
    bd = lp.var("bd", T, 0.0, bd_hi, cost=sc * (costs.bess_vom + tie_break))
    be = lp.var("be", T)
    el = lp.var("el", T, cost=sc * costs.ely_vom)
    hs = lp.var("hs", T)
    gt = lp.var("gt", T, cost=sc * costs.gt_vom)
    hx = lp.var("hx", T, cost=-sc * costs.h2_price_per_t)
    firm_h2 = tech.h2_firm_tpd > 0.0
    if firm_h2 and T % 24:
        raise ValueError("a firm daily hydrogen offtake needs whole days in the horizon")
    hf = lp.var("hf", T, cost=-sc * costs.h2_firm_price_per_t) if firm_h2 else None   # to the train, hourly
    hf_out = [(hf, 1.0)] if firm_h2 else []
    buy = costs.fuel_buy_per_t is not None
    # bought fuel goes into the tank at no more than the delivery rate, so long turbine runs draw the tank down
    hb_max = (np.inf if tech.fuel_buy_max_t_per_h is None else tech.fuel_buy_max_t_per_h) if buy else 0.0
    hb = lp.var("hb", T, 0.0, hb_max, cost=sc * (costs.fuel_buy_per_t if buy else 0.0))
    # power sold above the firm load, only in the peak window and up to the export connection
    gx = lp.var("gx", T, 0.0, np.where(prof.export_ok > 0, np.inf, 0.0), cost=-sc * costs.export_price) if has_export else None
    allow_ue = max_unserved_frac > 0.0 or rel
    ue = lp.var("ue", T, 0.0, prof.load if allow_ue else 0.0, cost=(1e4 * w if rel else 0.0))

    t = np.arange(T)
    # Stores are cyclic within each weather year: when several years are stacked as scenarios, every one of them
    # must balance on its own, so no year can lean on fuel or charge carried over from another.
    blk = T if chain else (8760 if T % 8760 == 0 else T)
    nxt = np.where((t + 1) % blk == 0, t + 1 - blk, t + 1)
    # --- electricity balance -------------------------------------------------------------------------
    aux = tech.site_aux_mw_per_mw_load * prof.load
    lp.rows([(pv, 1.0), (qpb, prof.pb_eff), (bd, 1.0), (gt, 1.0), (ue, 1.0),
             (bc, -1.0), (el, -(1.0 + comp)), (qh, -1.0)] + ([(wd, 1.0)] if has_wind else [])
            + ([(gx, -1.0)] if has_export else []),
            prof.load + aux, prof.load + aux, T)
    # --- stores (cyclic over the year) -----------------------------------------------------------------
    lp.rows([(tes[nxt], 1.0), (tes, -(1.0 - tech.tes_loss_per_h)), (qf, -1.0), (qh, -tech.heater_eff), (qpb, 1.0)],
            0.0, 0.0, T)
    lp.rows([(be[nxt], 1.0), (be, -(1.0 - tech.bess_self_discharge_per_h)), (bc, -tech.bess_eta_c),
             (bd, 1.0 / tech.bess_eta_d)], 0.0, 0.0, T)
    f_gt = tech.gt_kg_h2_per_mwh / 1000.0             # tonnes of hydrogen-equivalent fuel per MWh from the turbine
    sep = tech.fuel_tank_separate and buy
    if sep:
        # hybrid: hydrogen store (electrolysis in; turbine on hydrogen and sales out) and a separate diesel tank
        # (bought fuel in; turbine on diesel out); gd is the turbine's output on diesel
        ds = lp.var("ds", T)
        gd = lp.var("gd", T)
        lp.rows([(hs[nxt], 1.0), (hs, -1.0), (el, -k_h2), (gt, f_gt), (gd, -f_gt), (hx, 1.0)] + hf_out, 0.0, 0.0, T)
        lp.rows([(ds[nxt], 1.0), (ds, -1.0), (hb, -1.0), (gd, f_gt)], 0.0, 0.0, T)
        lp.rows([(gd, 1.0), (gt, -1.0)], -np.inf, 0.0, T)
        lp.rows([(ds, 1.0), (cap["fuel_tank_t"], -1.0)], -np.inf, 0.0, T)
    else:
        # one fuel inventory in tonnes of hydrogen-equivalent: electrolysis and (if allowed) bought fuel in, turbine
        # and sales out
        lp.rows([(hs[nxt], 1.0), (hs, -1.0), (el, -k_h2), (hb, -1.0), (gt, f_gt), (hx, 1.0)] + hf_out, 0.0, 0.0, T)
    if tech.h2_sell_as_made:
        lp.rows([(hx, 1.0), (el, -k_h2)], 0.0, 0.0, T)
    # --- capacity limits ---------------------------------------------------------------------------
    strict = tech.no_curtail and not rel
    lp.rows([(pv, 1.0), (cap["pv_mwac"], -prof.pv_cf)], 0.0 if strict else -np.inf, 0.0, T)
    if has_wind:
        lp.rows([(wd, 1.0), (cap["wind_mw"], -prof.wind_cf)], 0.0 if strict else -np.inf, 0.0, T)
    lp.rows([(qf, 1.0), (cap["csp_field_mwt"], -prof.csp_q)], -np.inf, 0.0, T)
    lp.rows([(qpb, 1.0), (cap["pb_mwt"], -1.0)], -np.inf, 0.0, T)
    lp.rows([(tes, 1.0), (cap["tes_mwht"], -1.0)], -np.inf, 0.0, T)
    lp.rows([(qh, 1.0), (cap["heater_mw"], -1.0)], -np.inf, 0.0, T)
    lp.rows([(bc, 1.0), (bd, 1.0), (cap["bess_mw"], -tech.bess_avail)], -np.inf, 0.0, T)   # charge+discharge share the PCS
    # bess_mwh is AC energy deliverable from full to empty (how batteries are bought and quoted), so the cells may
    # hold bess_mwh / eta_d
    lp.rows([(be, 1.0), (cap["bess_mwh"], -tech.bess_avail / tech.bess_eta_d)], -np.inf, 0.0, T)
    lp.rows([(el, 1.0), (cap["ely_mw"], -tech.ely_avail)], -np.inf, 0.0, T)
    lp.rows([(hs, 1.0), (cap["h2_store_t"], -1.0)], -np.inf, 0.0, T)
    lp.rows([(gt, 1.0), (cap["gt_mw_iso"], -prof.gt_avail)], -np.inf, 0.0, T)
    if has_export:
        lp.rows([(gx, 1.0), (cap["grid_x_mw"], -1.0)], -np.inf, 0.0, T)
    if tech.ely_pv_only:              # an operating rule that needs no weather forecast
        lp.rows([(el, 1.0 + comp), (bc, 1.0), (pv, -1.0)] + ([(wd, -1.0)] if has_wind else []), -np.inf, 0.0, T)
    if tech.h2_reserve_hours > 0.0:   # strategic reserve so that peak capacity is available on demand (either fuel)
        lp.rows([(hs, 1.0)] + ([(ds, 1.0)] if sep else []) +
                [(cap["gt_mw_iso"], -tech.h2_reserve_hours * tech.gt_kg_h2_per_mwh / 1000.0)], 0.0, np.inf, T)
    # battery duration window
    lp.rows([(cap["bess_mwh"], 1.0), (cap["bess_mw"], -tech.bess_min_hours)], 0.0, np.inf, 1)
    lp.rows([(cap["bess_mwh"], 1.0), (cap["bess_mw"], -tech.bess_max_hours)], -np.inf, 0.0, 1)
    # --- reliability / offtake -----------------------------------------------------------------------
    if allow_ue and not rel:
        for a in range(0, T, 8760):      # each weather year separately
            lp.row_sum([(ue[a:a + 8760], 1.0)], 0.0, max_unserved_frac * prof.load[a:a + 8760].sum())
    if buy and tech.fuel_buy_max_t_per_yr is not None:
        for a in range(0, T, 8760):
            lp.row_sum([(hb[a:a + 8760], 1.0)], 0.0, float(tech.fuel_buy_max_t_per_yr) * min(8760, T - a) / 8760.0)
    if h2_sale_cap_t is not None:
        for a in range(0, T, 8760):
            lp.row_sum([(hx[a:a + 8760], 1.0)], 0.0, float(h2_sale_cap_t))
    if h2_sale_flat:
        lp.rows([(hx, 1.0), (hx[nxt], -1.0)], 0.0, 0.0, T)
    hsh = None
    if h2_sale_daily:
        if T % 24:
            raise ValueError("a daily sale contract needs whole days in the horizon")
        nd = T // 24
        pen = 10.0 * costs.h2_price_per_t if h2_short_penalty is None else h2_short_penalty
        hsh = lp.var("hsh", nd, cost=w[::24] * pen)
        day = [(hx[k::24], 1.0) for k in range(24)]
        b = max(0.0, float(h2_sale_band))
        # (1 - b) x contract <= sales + shortfall,  sales <= (1 + b) x contract
        lp.rows(day + [(hsh, 1.0), (cap["h2_sale_tpd"], -(1.0 - b))], 0.0, np.inf, nd)
        lp.rows(day + [(cap["h2_sale_tpd"], -(1.0 + b))], -np.inf, 0.0, nd)
    hfs = None
    if firm_h2:
        # the train's tonnes every day: met in full when sizing; in a re-dispatch a missed tonne costs ten times the
        # sale price (far below unserved power, so the firm 100 MW still comes first)
        nd = T // 24
        pen_f = 10.0 * max(costs.h2_firm_price_per_t, costs.h2_price_per_t, 1.0)
        hfs = lp.var("hfs", nd, 0.0, np.inf if rel else 0.0, cost=w[::24] * pen_f)
        lp.rows([(hf[k::24], 1.0) for k in range(24)] + [(hfs, 1.0)], tech.h2_firm_tpd, tech.h2_firm_tpd, nd)

    so = dict(solver_opts or {})
    if rel:
        so.setdefault("obj_scale", 1e-3)   # no capacity costs in a re-dispatch: keep hourly prices well above tolerances
    # The interior-point method without crossover occasionally stops short of its tolerances ("Unknown"), mostly
    # on degenerate re-dispatch problems. Retry with a different objective scaling, then with crossover.
    base_scale = so.get("obj_scale", 1e-6)
    for attempt in (so, {**so, "obj_scale": base_scale * 10.0}, {**so, "obj_scale": base_scale * 0.1},
                    {**so, "crossover": "on"}):
        status, x, obj = lp.solve(time_limit=time_limit, verbose=verbose, **attempt)
        if "ptimal" in status:
            break
    if "ptimal" not in status:
        return dict(status=status)
    g = lambda idx: np.maximum(x[idx], 0.0)
    design = Design(**{k: float(max(x[cap[k]], 0.0)) for k in CAP_KEYS})
    zero = np.zeros(T)
    hourly = dict(pv=g(pv), pv_avail=design.pv_mwac * prof.pv_cf,
                  wind=g(wd) if has_wind else zero, wind_avail=design.wind_mw * prof.wind_cf if has_wind else zero,
                  qf=g(qf), qf_avail=design.csp_field_mwt * prof.csp_q,
                  qpb=g(qpb), csp_e=g(qpb) * prof.pb_eff, tes=g(tes), qh=g(qh), bc=g(bc), bd=g(bd), be=g(be),
                  el=g(el), hs=g(hs), gt=g(gt), hx=g(hx), hb=g(hb), ue=g(ue), load=prof.load,
                  h2_short=(np.repeat(g(hsh) / 24.0, 24) if hsh is not None else zero)
                  + (np.repeat(g(hfs) / 24.0, 24) if hfs is not None else zero),
                  hf=g(hf) if firm_h2 else zero,
                  gx=g(gx) if has_export else zero,
                  gd=g(gd) if sep else zero, ds=g(ds) if sep else zero)
    per_year = [annual_summary(design, {k: v[a:a + 8760] for k, v in hourly.items()}, tech)
                for a in range(0, T, 8760)]
    return dict(status=status, objective=obj, design=design, hourly=hourly, annual=per_year[-1], per_year=per_year)


def annual_summary(design: Design, h: dict, tech: Tech) -> dict:
    T = len(h["load"])
    scale = 8760.0 / T
    comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg
    s = lambda a: float(np.sum(a)) * scale
    gt_on = max(0.05 * design.gt_mw_iso, 1e-3)
    out = dict(
        load_mwh=s(h["load"]), unserved_mwh=s(h["ue"]),
        pv_avail_mwh=s(h["pv_avail"]), pv_used_mwh=s(h["pv"]),
        wind_avail_mwh=s(h["wind_avail"]) if "wind_avail" in h else 0.0, wind_used_mwh=s(h["wind"]) if "wind" in h else 0.0,
        csp_heat_avail_mwht=s(h["qf_avail"]), csp_heat_used_mwht=s(h["qf"]), csp_e_mwh=s(h["csp_e"]),
        heater_mwh=s(h["qh"]),
        bess_charge_mwh=s(h["bc"]), bess_discharge_mwh=s(h["bd"]),
        ely_mwh=s(h["el"]), comp_mwh=s(h["el"]) * comp,
        h2_prod_t=s(h["el"]) / tech.ely_kwh_per_kg,
        # fuel to the turbine in tonnes of hydrogen-equivalent; a hybrid's diesel is counted apart (in one shared
        # store, bought fuel and hydrogen cannot be told apart and both count here)
        h2_to_gt_t=(s(h["gt"]) - (s(h["gd"]) if "gd" in h else 0.0)) * tech.gt_kg_h2_per_mwh / 1000.0,
        diesel_to_gt_t=(s(h["gd"]) if "gd" in h else 0.0) * tech.gt_kg_h2_per_mwh / 1000.0, h2_sold_t=s(h["hx"]),
        gt_mwh=s(h["gt"]), fuel_bought_t=s(h["hb"]) if "hb" in h else 0.0,
        gt_diesel_mwh=s(h["gd"]) if "gd" in h else 0.0,       # hybrid only: turbine output on diesel
        # an interior-point solution spreads slivers of turbine output over many hours: count an hour as running
        # only above 5 % of rating, and report full-load-equivalent hours alongside
        gt_hours=float(np.sum(h["gt"] > gt_on)) * scale,
        gt_starts=float(np.sum((h["gt"][1:] > gt_on) & (h["gt"][:-1] <= gt_on))) * scale,
        gt_flh=s(h["gt"]) / design.gt_mw_iso if design.gt_mw_iso > 1e-6 else 0.0,
        ely_hours_fl=s(h["el"]) / design.ely_mw if design.ely_mw > 1e-6 else 0.0,
        bess_cycles=s(h["bd"]) / design.bess_mwh if design.bess_mwh > 1e-6 else 0.0,
        h2_short_t=s(h["h2_short"]) if "h2_short" in h else 0.0,
        h2_short_days=float(np.sum(h["h2_short"][::24] * 24.0 > 0.01)) * scale if "h2_short" in h else 0.0,
        export_mwh=s(h["gx"]) if "gx" in h else 0.0,
        h2_train_t=s(h["hf"]) if "hf" in h else 0.0,
    )
    out["pv_curtailed_mwh"] = out["pv_avail_mwh"] - out["pv_used_mwh"]
    out["wind_curtailed_mwh"] = out["wind_avail_mwh"] - out["wind_used_mwh"]
    out["served_frac"] = 1.0 - out["unserved_mwh"] / out["load_mwh"]
    out["hours_short"] = float(np.sum(h["ue"] > 0.05)) * scale
    return out
