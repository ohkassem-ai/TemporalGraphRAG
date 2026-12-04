"""Independent chronological (no perfect foresight) dispatch simulator for a FIXED plant design.

Written for the review of the Benban firm-solar + hydrogen study. It deliberately does NOT import optimize.py:
the physics are re-derived here from params.py, so that it also serves as an independent check of the LP's
hourly energy and hydrogen balances.

Conventions (identical to the sizing LP so that results are comparable)
    be  battery stored energy at the START of the hour, MWh (0 .. bess_mwh)
        be[t+1] = be[t] (1 - sd) + eta_c bc[t] - bd[t] / eta_d ,   bc + bd <= bess_mw (shared PCS)
    hs  hydrogen inventory at the start of the hour, t   (h2_floor .. h2_store_t)
        hs[t+1] = hs[t] + el[t] / ely_mwh_per_t - gt[t] gt_t_per_mwh - hx[t]
    AC bus: pv + bd + gt + ue = load + bc + el (1 + comp)

Policies
    simulate_rules(...)     purely causal rules (clock + current state only)
    simulate_rolling(...)   rolling-horizon LP that knows PV perfectly for the next H hours only
    perfect_foresight(...)  one LP over the whole horizon (benchmark, cyclic) - same job as optimize.py with the
                            design fixed, but independently coded
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

H2_LHV_KWH_PER_KG = 33.33


# ----------------------------------------------------------------------------------------------------------
@dataclass
class Plant:
    pv_mwac: float
    bess_mw: float
    bess_mwh: float
    ely_mw: float
    h2_store_t: float
    gt_mw_iso: float
    eta_c: float
    eta_d: float
    self_dis: float            # per hour
    ely_mwh_per_t: float       # MWh of electrolyser input per tonne of H2 delivered to the store
    comp: float                # compression MW per MW of electrolyser input
    gt_t_per_mwh: float        # tonnes H2 burnt per MWh of turbine output
    h2_reserve_t: float        # strategic reserve (8 h of full turbine output for case F)

    @property
    def ely_ac(self) -> float:
        return self.ely_mw * (1.0 + self.comp)


def plant_from_params(A, design: dict, self_dis: float = 0.00002) -> Plant:
    """Re-derive the technical parameters from params.Assumptions (same mapping as model.lp_inputs)."""
    eta = math.sqrt(A.bess_rte)
    ely = A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac)            # kWh per kg == MWh per t
    gt_t = 1.0 / (H2_LHV_KWH_PER_KG * A.gt_eff_lhv)             # t per MWh
    return Plant(pv_mwac=design["pv_mwac"], bess_mw=design["bess_mw"], bess_mwh=design["bess_mwh"],
                 ely_mw=design["ely_mw"], h2_store_t=design["h2_store_t"], gt_mw_iso=design["gt_mw_iso"],
                 eta_c=eta, eta_d=eta, self_dis=self_dis, ely_mwh_per_t=ely, comp=A.h2_comp_kwh_per_kg / ely,
                 gt_t_per_mwh=gt_t, h2_reserve_t=A.h2_reserve_hours * design["gt_mw_iso"] * gt_t)


# ----------------------------------------------------------------------------------------------------------
# clock-only information: how much load the battery must carry through the coming / remaining night
# ----------------------------------------------------------------------------------------------------------
def night_need(pv_env_mw: np.ndarray, load: np.ndarray) -> np.ndarray:
    """N[t] = load energy (MWh AC) that cannot be met by PV under a CLEAR sky between hour t and the next
    sunrise. During the day it is the whole coming night; during the night the remaining part of it.
    pv_env_mw is a clear-sky envelope (climatology, known years ahead), not a forecast."""
    T = len(load)
    deficit = np.maximum(load - pv_env_mw, 0.0)
    night = deficit > 0.0
    N = np.zeros(T)
    # backward recursion, twice round so that the wrap-around is right
    nxt_val = 0.0
    for _ in range(2):
        for t in range(T - 1, -1, -1):
            t1 = (t + 1) % T
            if night[t]:
                N[t] = deficit[t] + (N[t1] if night[t1] else 0.0)
            else:
                N[t] = N[t1]
    return N


# ----------------------------------------------------------------------------------------------------------
# (a) causal rules
# ----------------------------------------------------------------------------------------------------------
def clear_sky_credit(P: Plant, pv_env_mw: np.ndarray, load: np.ndarray) -> np.ndarray:
    """C[t] = energy (MWh stored) the battery could still take in from PV AFTER hour t and before sunset if the
    sky stayed clear and the electrolyser ran at full load all the while. Climatology only, zero at night."""
    T = len(load)
    chg = np.minimum(P.bess_mw, np.maximum(pv_env_mw - load - P.ely_ac, 0.0)) * P.eta_c
    day = (load - pv_env_mw) <= 0.0
    C = np.zeros(T)
    for _ in range(2):
        for t in range(T - 1, -1, -1):
            t1 = (t + 1) % T
            C[t] = (chg[t1] + C[t1]) if (day[t] and day[t1]) else 0.0
    return C


def reserve_level(P: Plant, N: np.ndarray, soc_margin: float, clock_reserve: bool = True,
                  kappa: float = 0.0, C: np.ndarray | None = None) -> np.ndarray:
    """State of charge (MWh) below which the electrolyser may not take battery energy.
        clock_reserve=False : R = soc_margin (constant)
        clock_reserve=True  : R(t) = soc_margin + N(t)/eta_d - kappa C(t)
    N = load still to be carried to the next sunrise, C = clear-sky charging still to come today; kappa = 0
    assumes nothing about the rest of the day, kappa = 1 trusts a clear sky completely."""
    if not clock_reserve:
        return np.full(len(N), float(soc_margin))
    R = soc_margin + N / P.eta_d
    if kappa > 0.0 and C is not None:
        R = R - kappa * C
    return R


def simulate_rules(P: Plant, pv_cf, load, gt_avail, R, N_rem=None, *,
                   gt_mode: str = "last", gt_margin: float = 0.0, reserve_usable: bool = False,
                   unlimited_h2: bool = False, be0: float | None = None, hs0: float | None = None,
                   ely_first: bool = False):
    """Hour-by-hour dispatch using only the clock and the present state.

    Electricity:  PV -> load; shortfall <- battery, then turbine, then unserved.
    Surplus PV:   battery first up to the reserve level R(t), then electrolyser, then battery, then curtail.
    Electrolyser: may take battery energy only while the state of charge is above R(t) (see reserve_level).
    Turbine:      gt_mode "last"   only when PV + battery cannot serve the load (the literal rule)
                  gt_mode "assist" additionally runs (up to full output) in any shortfall hour in which the
                                   battery can deliver less than N_rem(t) + gt_margin, N_rem being the load
                                   still to carry through the rest of the current night (0 in daytime)
    Hydrogen:     the store is kept full; overflow is sold; the turbine may burn inventory above the strategic
                  reserve (or all of it when reserve_usable=True; refilling has priority over sales).
    unlimited_h2: diagnostic - the turbine is never fuel-limited and inventory may go negative (shows the need).
    """
    T = len(load)
    cap, pcs, ed, ec, sd = P.bess_mwh, P.bess_mw, P.eta_d, P.eta_c, P.self_dis
    Eac, comp1 = P.ely_ac, 1.0 + P.comp
    floor = 0.0 if reserve_usable else P.h2_reserve_t
    floor = min(floor, P.h2_store_t)
    be = cap * 0.5 if be0 is None else be0
    hs = P.h2_store_t if hs0 is None else hs0
    o = {k: np.zeros(T) for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue", "be", "hs", "cur")}
    pv_av_all = P.pv_mwac * np.asarray(pv_cf)
    gt_cap_all = P.gt_mw_iso * np.asarray(gt_avail)
    Rl = np.asarray(R, float)
    Na = np.zeros(T) if N_rem is None else np.asarray(N_rem, float)
    for t in range(T):
        pv_av, L = pv_av_all[t], load[t]
        b = be * (1.0 - sd)
        o["be"][t], o["hs"][t] = be, hs
        R = Rl[t]
        bc = bd = el_ac = gt = ue = 0.0
        dis_room = min(pcs, b * ed)                      # MW AC the battery can deliver this hour
        if pv_av >= L:
            s = pv_av - L
            chg_room = min(pcs, (cap - b) / ec)
            if ely_first:                                 # variant: electrolyser has first call on surplus
                el_ac = min(Eac, s); s -= el_ac
                bc = min(s, chg_room); s -= bc
            else:
                # 1. battery up to the reserve level
                bc = min(s, chg_room, max(0.0, (R - b) / ec)); s -= bc
                # 2. electrolyser from the remaining surplus, topped up from the battery above the reserve
                el_ac = min(Eac, s); s -= el_ac
                if el_ac < Eac and b > R and bc == 0.0:
                    bd = min(Eac - el_ac, dis_room, (b - R) * ed)
                    el_ac += bd
                # 3. battery above the reserve
                if bd == 0.0:
                    x = min(s, chg_room - bc); bc += x; s -= x
            pv_used = pv_av - s
        else:
            pv_used = pv_av
            need = L - pv_av
            g_cap = gt_cap_all[t]
            g_fuel = g_cap if unlimited_h2 else min(g_cap, max(0.0, hs - floor) / P.gt_t_per_mwh)
            if gt_mode == "assist" and b * ed < Na[t] + gt_margin:
                gt = min(need, g_fuel)
            bd = min(need - gt, dis_room)
            short = need - gt - bd
            if short > 1e-9:
                g2 = min(short, g_fuel - gt); gt += g2; short -= g2
            ue = max(short, 0.0)
            # electrolyser from the battery above the reserve
            if b - bd / ed > R:
                x = min(Eac, dis_room - bd, (b - bd / ed - R) * ed)
                if x > 0.0:
                    el_ac = x; bd += x
        el = el_ac / comp1
        prod = el / P.ely_mwh_per_t
        hs_new = hs + prod - gt * P.gt_t_per_mwh
        hx = max(0.0, hs_new - P.h2_store_t)
        hs_new -= hx
        be = b + ec * bc - bd / ed
        if be < 0.0:
            be = 0.0
        hs = hs_new
        o["pv"][t], o["bc"][t], o["bd"][t], o["el"][t], o["gt"][t], o["hx"][t], o["ue"][t] = pv_used, bc, bd, el, gt, hx, ue
        o["cur"][t] = pv_av - pv_used
    o["pv_avail"] = pv_av_all
    o["load"] = np.asarray(load, float)
    o["be_end"], o["hs_end"] = be, hs
    return o


# ----------------------------------------------------------------------------------------------------------
# (b) rolling-horizon LP with perfect knowledge of the next H hours only
# ----------------------------------------------------------------------------------------------------------
class WindowLP:
    """Dispatch LP for a window of H hours with fixed capacities. Built once, re-solved with new bounds."""

    def __init__(self, P: Plant, H: int, econ: dict, reserve_usable: bool = False, cyclic: bool = False,
                 solver: str = "simplex"):
        import highspy
        self.hp = highspy
        self.P, self.H, self.econ, self.cyclic = P, H, econ, cyclic
        n = 0
        ix = {}
        for name in ("pv", "bc", "bd", "el", "gt", "hx", "ue", "be", "hs"):
            ix[name] = np.arange(n, n + H); n += H
        ix["sres"] = np.array([n]); n += 1          # shortfall of the terminal battery energy below its target
        ix["shr"] = np.array([n]); n += 1           # shortfall of the terminal H2 inventory below the reserve
        self.ix, self.n = ix, n
        lb = np.zeros(n); ub = np.full(n, np.inf); c = np.zeros(n)
        ub[ix["el"]] = P.ely_mw
        ub[ix["be"]] = P.bess_mwh
        ub[ix["hs"]] = P.h2_store_t
        floor = 0.0 if reserve_usable else min(P.h2_reserve_t, P.h2_store_t)
        lb[ix["hs"]] = floor
        if P.h2_store_t <= 1e-9:
            ub[ix["gt"]] = 0.0
        if not reserve_usable:
            ub[ix["shr"]] = 0.0
        c[ix["ue"]] = econ["voll"]
        c[ix["gt"]] = econ["gt_vom"]
        c[ix["el"]] = econ["ely_vom"]
        c[ix["hx"]] = -econ["h2_price"]
        c[ix["bd"]] = econ.get("bd_eps", 0.01)       # discourages pointless cycling / simultaneous charge+discharge
        if not cyclic:
            c[ix["hs"]] = -econ["h2_price"] * econ.get("hs_hold_eps", 1e-4)   # keep the store full, sell the overflow
        if not cyclic:
            c[ix["be"][-1]] = -econ["v_be_hi"]
            c[ix["hs"][-1]] += -econ["h2_price"] * econ.get("hs_keep", 1.02)
            c[ix["sres"]] = econ["v_be_res"]
            c[ix["shr"]] = econ["h2_price"] * econ.get("h2_res_mult", 3.0)
        rows_i, rows_j, rows_v = [], [], []
        rlo, rhi = [], []
        m = 0

        def add(terms, lo, hi, nrows):
            nonlocal m
            r = np.arange(m, m + nrows)
            for cols, coef in terms:
                cols = np.broadcast_to(np.asarray(cols), (nrows,))
                coef = np.broadcast_to(np.asarray(coef, float), (nrows,))
                rows_i.append(r); rows_j.append(cols); rows_v.append(coef)
            rlo.append(np.broadcast_to(np.asarray(lo, float), (nrows,)).copy())
            rhi.append(np.broadcast_to(np.asarray(hi, float), (nrows,)).copy())
            m += nrows
            return r

        k = np.arange(H)
        self.r_bal = add([(ix["pv"], 1.0), (ix["bd"], 1.0), (ix["gt"], 1.0), (ix["ue"], 1.0), (ix["bc"], -1.0),
                          (ix["el"], -(1.0 + P.comp))], 0.0, 0.0, H)
        # state variables are END-of-hour values here; be_prev of hour 0 is the initial state (rhs) or, when
        # cyclic, the end state of the last hour
        if cyclic:
            prev = np.roll(k, 1)
            self.r_bat = add([(ix["be"], 1.0), (ix["be"][prev], -(1.0 - P.self_dis)), (ix["bc"], -P.eta_c),
                              (ix["bd"], 1.0 / P.eta_d)], 0.0, 0.0, H)
            self.r_h2 = add([(ix["hs"], 1.0), (ix["hs"][prev], -1.0), (ix["el"], -1.0 / P.ely_mwh_per_t),
                             (ix["gt"], P.gt_t_per_mwh), (ix["hx"], 1.0)], 0.0, 0.0, H)
        else:
            self.r_bat0 = add([(ix["be"][:1], 1.0), (ix["bc"][:1], -P.eta_c), (ix["bd"][:1], 1.0 / P.eta_d)], 0.0, 0.0, 1)
            if H > 1:
                add([(ix["be"][1:], 1.0), (ix["be"][:-1], -(1.0 - P.self_dis)), (ix["bc"][1:], -P.eta_c),
                     (ix["bd"][1:], 1.0 / P.eta_d)], 0.0, 0.0, H - 1)
            self.r_h20 = add([(ix["hs"][:1], 1.0), (ix["el"][:1], -1.0 / P.ely_mwh_per_t), (ix["gt"][:1], P.gt_t_per_mwh),
                              (ix["hx"][:1], 1.0)], 0.0, 0.0, 1)
            if H > 1:
                add([(ix["hs"][1:], 1.0), (ix["hs"][:-1], -1.0), (ix["el"][1:], -1.0 / P.ely_mwh_per_t),
                     (ix["gt"][1:], P.gt_t_per_mwh), (ix["hx"][1:], 1.0)], 0.0, 0.0, H - 1)
        add([(ix["bc"], 1.0), (ix["bd"], 1.0)], -np.inf, P.bess_mw, H)
        if not cyclic:
            self.r_term = add([(ix["be"][-1:], 1.0), (ix["sres"], 1.0)], 0.0, np.inf, 1)
            self.r_hterm = add([(ix["hs"][-1:], 1.0), (ix["shr"], 1.0)], min(P.h2_reserve_t, P.h2_store_t), np.inf, 1)
        import scipy.sparse as sp
        A = sp.csc_matrix((np.concatenate(rows_v), (np.concatenate(rows_i), np.concatenate(rows_j))), shape=(m, n))
        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        h.setOptionValue("solver", solver)
        if solver == "ipm":
            h.setOptionValue("run_crossover", "off")
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = n, m
        lp.col_cost_ = c * 1e-3
        lp.col_lower_, lp.col_upper_ = lb, ub
        lp.row_lower_, lp.row_upper_ = np.concatenate(rlo), np.concatenate(rhi)
        lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
        lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = A.indptr, A.indices, A.data
        h.passModel(lp)
        self.h, self.m = h, m
        self.zH = np.zeros(H)

    def solve(self, pv_av, load, gt_cap, be0=None, hs0=None, be_term=None):
        H, ix, h, P = self.H, self.ix, self.h, self.P
        h.changeColsBounds(H, ix["pv"].astype(np.int32), self.zH, np.ascontiguousarray(pv_av, dtype=float))
        if P.h2_store_t > 1e-9:
            h.changeColsBounds(H, ix["gt"].astype(np.int32), self.zH, np.ascontiguousarray(gt_cap, dtype=float))
        load = np.ascontiguousarray(load, dtype=float)
        h.changeRowsBounds(H, self.r_bal.astype(np.int32), load, load)
        if not self.cyclic:
            b0 = be0 * (1.0 - P.self_dis)
            h.changeRowBounds(int(self.r_bat0[0]), b0, b0)
            h.changeRowBounds(int(self.r_h20[0]), hs0, hs0)
            h.changeRowBounds(int(self.r_term[0]), float(min(be_term, P.bess_mwh)), np.inf)
        h.run()
        st = h.modelStatusToString(h.getModelStatus())
        if "ptimal" not in st:
            raise RuntimeError("window LP: " + st)
        x = np.array(h.getSolution().col_value)
        return {k: np.maximum(x[v], 0.0) for k, v in ix.items()}


def simulate_rolling(P: Plant, pv_cf, load, gt_avail, N, econ: dict, *, horizon: int = 36, step: int = 12,
                     first_solve_hour: int = 6, soc_margin: float = 0.0, reserve_usable: bool = False,
                     be0: float | None = None, hs0: float | None = None):
    """Chronological dispatch by a rolling LP: at each re-plan the operator knows PV (and turbine capability)
    exactly for the next `horizon` hours and nothing beyond. The first `step` hours of each plan are executed.

    Beyond the horizon the only guidance is a terminal battery target (clock-based, as in the causal rule):
        be(end of window) >= soc_margin + N(end)/eta_d      (soft; worth v_be_res per MWh of shortfall)
    """
    T = len(load)
    pv_av_all = P.pv_mwac * np.asarray(pv_cf, float)
    gt_cap_all = P.gt_mw_iso * np.asarray(gt_avail, float)
    load = np.asarray(load, float)
    o = {k: np.zeros(T) for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue", "be", "hs")}
    be = P.bess_mwh * 0.5 if be0 is None else be0
    hs = P.h2_store_t if hs0 is None else hs0
    lps = {}
    t = 0
    while t < T:
        # re-plans are aligned to the clock (e.g. 06:00 and 18:00)
        S = step - ((t - first_solve_hour) % step)
        S = min(S, T - t)
        Hh = min(horizon, T - t)
        if Hh not in lps:
            lps[Hh] = WindowLP(P, Hh, econ, reserve_usable=reserve_usable)
        sl = slice(t, t + Hh)
        be_term = soc_margin + N[(t + Hh) % T] / P.eta_d
        r = lps[Hh].solve(pv_av_all[sl], load[sl], gt_cap_all[sl], be, hs, be_term)
        S = min(S, Hh)
        for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue"):
            o[k][t:t + S] = r[k][:S]
        o["be"][t] = be
        o["hs"][t] = hs
        if S > 1:
            o["be"][t + 1:t + S] = r["be"][:S - 1]
            o["hs"][t + 1:t + S] = r["hs"][:S - 1]
        be, hs = float(r["be"][S - 1]), float(r["hs"][S - 1])
        t += S
    o["pv_avail"] = pv_av_all
    o["cur"] = pv_av_all - o["pv"]
    o["load"] = load
    o["be_end"], o["hs_end"] = be, hs
    return o


def simulate_forecast(P: Plant, pv_cf, pv_cf_forecast, load, gt_avail, N, N_rem, econ: dict, *, horizon: int = 36,
                      step: int = 12, first_solve_hour: int = 6, soc_margin: float = 0.0,
                      reserve_usable: bool = False, be0: float | None = None, hs0: float | None = None):
    """Plan with an IMPERFECT forecast, execute against the actual weather.

    Every `step` hours a window LP is solved on the forecast PV for the next `horizon` hours. Only its
    electrolyser and turbine schedules are kept; hour by hour the plant then runs on the actual PV:
      * a PV shortfall against the forecast is taken out of the electrolyser first, a surplus goes to the battery
        first (then electrolyser, then curtailment);
      * the battery balances the bus; the electrolyser may not pull the battery below the energy still needed to
        carry the load to sunrise (clock rule, zero margin);
      * if the battery cannot cover the load the electrolyser is cut, then the turbine runs, then load is shed.
    With pv_cf_forecast == pv_cf this is the perfect-36-h-forecast policy executed through the same rules."""
    T = len(load)
    cap, pcs, ed, ec, sd = P.bess_mwh, P.bess_mw, P.eta_d, P.eta_c, P.self_dis
    Eac, comp1 = P.ely_ac, 1.0 + P.comp
    pv_act = P.pv_mwac * np.asarray(pv_cf, float)
    pv_fc = P.pv_mwac * np.asarray(pv_cf_forecast, float)
    gt_cap_all = P.gt_mw_iso * np.asarray(gt_avail, float)
    load = np.asarray(load, float)
    floor = 0.0 if reserve_usable else min(P.h2_reserve_t, P.h2_store_t)
    o = {k: np.zeros(T) for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue", "be", "hs", "cur")}
    be = cap * 0.5 if be0 is None else be0
    hs = P.h2_store_t if hs0 is None else hs0
    lps = {}
    t = 0
    while t < T:
        S = min(step - ((t - first_solve_hour) % step), T - t)
        Hh = min(horizon, T - t)
        if Hh not in lps:
            lps[Hh] = WindowLP(P, Hh, econ, reserve_usable=reserve_usable)
        sl = slice(t, t + Hh)
        r = lps[Hh].solve(pv_fc[sl], load[sl], gt_cap_all[sl], be, max(hs, floor), soc_margin + N[(t + Hh) % T] / ed)
        for k in range(min(S, Hh)):
            tt = t + k
            pv_av, L = pv_act[tt], load[tt]
            o["be"][tt], o["hs"][tt] = be, hs
            b = be * (1.0 - sd)
            dis_room = min(pcs, b * ed)
            chg_room = min(pcs, (cap - b) / ec)
            el_ac = max(0.0, r["el"][k] * comp1 + min(pv_av - pv_fc[tt], 0.0))
            g_fuel = min(gt_cap_all[tt], max(0.0, hs - floor) / P.gt_t_per_mwh)
            gt = min(r["gt"][k], g_fuel)
            bc = bd = ue = 0.0
            cur = 0.0
            if pv_av + gt >= L:
                s = pv_av + gt - L                       # surplus before electrolyser
                if s >= el_ac:
                    s -= el_ac
                    bc = min(s, chg_room); s -= bc
                    x = min(s, Eac - el_ac); el_ac += x; s -= x
                    cur = s
                else:                                    # electrolyser partly from the battery, above the guard level
                    x = min(el_ac - s, dis_room, max(0.0, (b - N_rem[tt] / ed) * ed))
                    bd = x
                    el_ac = s + x
            else:
                need = L - pv_av - gt
                bd = min(need, dis_room)
                short = need - bd
                if short > 1e-9:
                    g2 = min(short, g_fuel - gt); gt += g2; short -= g2
                    ue = max(short, 0.0)
                    el_ac = 0.0
                else:
                    x = min(el_ac, dis_room - bd, max(0.0, (b - bd / ed - N_rem[tt] / ed) * ed))
                    el_ac = x; bd += x
            el = el_ac / comp1
            hs_new = hs + el / P.ely_mwh_per_t - gt * P.gt_t_per_mwh
            hx = max(0.0, hs_new - P.h2_store_t)
            hs = hs_new - hx
            be = max(b + ec * bc - bd / ed, 0.0)
            o["pv"][tt], o["bc"][tt], o["bd"][tt], o["el"][tt], o["gt"][tt], o["hx"][tt], o["ue"][tt] = pv_av - cur, bc, bd, el, gt, hx, ue
            o["cur"][tt] = cur
        t += min(S, Hh)
    o["pv_avail"] = pv_act
    o["load"] = load
    o["be_end"], o["hs_end"] = be, hs
    return o


def perfect_foresight(P: Plant, pv_cf, load, gt_avail, econ: dict, solver: str = "ipm"):
    """Whole-horizon cyclic LP for the fixed design (independent re-implementation of the study's dispatch)."""
    T = len(load)
    w = WindowLP(P, T, econ, cyclic=True, solver=solver)
    pv_av = P.pv_mwac * np.asarray(pv_cf, float)
    r = w.solve(pv_av, np.asarray(load, float), P.gt_mw_iso * np.asarray(gt_avail, float))
    # convert end-of-hour states to start-of-hour convention
    o = {k: r[k] for k in ("pv", "bc", "bd", "el", "gt", "hx", "ue")}
    o["be"] = np.roll(r["be"], 1)
    o["hs"] = np.roll(r["hs"], 1)
    o["pv_avail"] = pv_av
    o["cur"] = pv_av - o["pv"]
    o["load"] = np.asarray(load, float)
    return o


# ----------------------------------------------------------------------------------------------------------
# metrics
# ----------------------------------------------------------------------------------------------------------
def summarise(P: Plant, o: dict, sl: slice | None = None) -> dict:
    """Annual operating summary with the same keys as the study's case JSON "ops", plus realism metrics."""
    g = (lambda k: o[k]) if sl is None else (lambda k: o[k][sl])
    T = len(g("load"))
    scale = 8760.0 / T
    s = lambda a: float(np.sum(a)) * scale
    el, gt, bc, bd, be, ue = g("el"), g("gt"), g("bc"), g("bd"), g("be"), g("ue")
    E = P.ely_mw
    net_bd = np.maximum(bd - bc, 0.0)
    out = dict(
        load_mwh=s(g("load")), unserved_mwh=s(ue),
        pv_avail_mwh=s(g("pv_avail")), pv_used_mwh=s(g("pv")),
        csp_heat_avail_mwht=0.0, csp_heat_used_mwht=0.0, csp_e_mwh=0.0, heater_mwh=0.0,
        bess_charge_mwh=s(bc), bess_discharge_mwh=s(bd),
        ely_mwh=s(el), comp_mwh=s(el) * P.comp,
        h2_prod_t=s(el) / P.ely_mwh_per_t, h2_to_gt_t=s(gt) * P.gt_t_per_mwh, h2_sold_t=s(g("hx")),
        gt_mwh=s(gt), gt_hours=float(np.sum(gt > 1e-3)) * scale,
        gt_starts=float(np.sum((gt[1:] > 1e-3) & (gt[:-1] <= 1e-3))) * scale,
        ely_hours_fl=s(el) / E if E > 1e-6 else 0.0,
        bess_cycles=s(bd) / P.bess_mwh if P.bess_mwh > 1e-6 else 0.0,
    )
    out["pv_curtailed_mwh"] = out["pv_avail_mwh"] - out["pv_used_mwh"]
    out["served_frac"] = 1.0 - out["unserved_mwh"] / out["load_mwh"]
    out["hours_short"] = float(np.sum(ue > 0.05)) * scale
    # realism metrics (not in the study's ops)
    x = dict(
        bess_cycles_net=s(net_bd) / P.bess_mwh if P.bess_mwh > 1e-6 else 0.0,
        simultaneous_chg_dis_mwh=s(np.minimum(bc, bd)),
        soc_min_mwh=float(be.min()), soc_min_frac=float(be.min() / P.bess_mwh) if P.bess_mwh else 0.0,
        hours_soc_below_5pct=float(np.sum(be < 0.05 * P.bess_mwh)) * scale,
        hours_soc_below_1pct=float(np.sum(be < 0.01 * P.bess_mwh)) * scale,
        max_unserved_mw=float(ue.max()),
        hs_min_t=float(g("hs").min()),
    )
    if E > 1e-6:
        d = np.abs(np.diff(el))
        on = el > 0.01 * E
        x.update(
            ely_hours_idle=float(np.sum(~on)) * scale,
            ely_hours_full=float(np.sum(el > 0.99 * E)) * scale,
            ely_hours_part=float(np.sum(on & (el <= 0.99 * E))) * scale,
            ely_hours_below_20pct=float(np.sum(on & (el < 0.20 * E))) * scale,
            ely_hours_ramping_10pct=float(np.sum(d > 0.10 * E)) * scale,
            ely_starts=float(np.sum(on[1:] & ~on[:-1])) * scale,
            ely_energy_night_frac=float(el[g("pv_avail") < 1.0].sum() / max(el.sum(), 1e-9)),
        )
    out["x"] = x
    return out
