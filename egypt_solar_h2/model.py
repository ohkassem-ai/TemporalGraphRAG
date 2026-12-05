"""Glue between weather profiles, the sizing LP and the finance model."""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

import finance as F
import optimize as O
import solar_resource as R
import wind_resource as W
from params import Assumptions, BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L

ARCHITECTURES = {
    # name: capacities forced to zero
    "PV + H2 turbine (no battery)": ["csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw", "bess_mw", "bess_mwh"],
    "PV + battery (no H2)": ["csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw", "ely_mw", "h2_store_t", "gt_mw_iso"],
    "PV + battery + H2 turbine": ["csp_field_mwt", "tes_mwht", "pb_mwt", "heater_mw"],
    "CSP tower + H2 turbine": ["pv_mwac", "heater_mw", "bess_mw", "bess_mwh"],
    "CSP tower + PV + battery + H2 turbine": ["heater_mw"],
}


# ----------------------------------------------------------------------------------------------------------
# profiles
# ----------------------------------------------------------------------------------------------------------
def load_profile(A: Assumptions, n: int = 8760) -> np.ndarray:
    hours = np.arange(n)
    hod = hours % 24
    doy = hours // 24
    month = np.searchsorted(np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]), doy, side="right") + 1
    peak = (hod >= A.peak_start_h) & (hod < A.peak_end_h) & np.isin(month, A.peak_months)
    return A.firm_mw + A.peak_mw * peak


def export_window(A: Assumptions, n: int = 8760) -> np.ndarray | None:
    """1 in the hours when power may be sold to the grid above the firm load (every day, local clock)."""
    if A.export_mw_max <= 0.0:
        return None
    hod = np.arange(n) % 24
    return ((hod >= A.export_start_h) & (hod < A.export_end_h)).astype(float)


_PROFILE_CACHE: dict = {}


def _series(source: str, dc_ac: float, site: str = "benban"):
    key = (source, round(dc_ac, 4), site)
    if key not in _PROFILE_CACHE:
        w = R.load_weather(source, True, site)
        _PROFILE_CACHE[key] = (w, R.pv_profile(w, dc_ac_ratio=dc_ac), R.csp_profile(w))
    return _PROFILE_CACHE[key]


def _wind(A: Assumptions):
    site = A.wind_site or A.site
    key = ("wind", site, A.wind_speed_scale, A.wind_specific_power, A.wind_grid_loss, A.wind_source)
    if key not in _PROFILE_CACHE:
        _PROFILE_CACHE[key] = (W.wind_profile(site, A.wind_speed_scale, A.wind_specific_power, source=A.wind_source)
                               * (1.0 - A.wind_grid_loss))
    return _PROFILE_CACHE[key]


def profiles(A: Assumptions, year, source: str = "pvgis") -> O.Profiles:
    """Profiles for one weather year, or several years back to back when `year` is a list/tuple."""
    if isinstance(year, (list, tuple)):
        parts = [profiles(A, y, source) for y in year]
        cat = lambda f: np.concatenate([getattr(p, f) for p in parts])
        p = O.Profiles(**{f: cat(f) for f in ("pv_cf", "csp_q", "t_amb", "load", "gt_avail", "pb_eff")})
        if A.allow_wind:
            p.wind_cf = cat("wind_cf")
        if A.export_mw_max > 0.0:
            p.export_ok = cat("export_ok")
        return p
    w, pv, cs = _series(source, A.pv_dc_ac, A.site)
    ta = R.year_slice(w["t2m"], year)
    tt, ee = zip(*A.csp_pb_eff_curve)
    pb_eff = np.interp(ta, tt, ee) * A.csp_net_to_gross
    return O.Profiles(pv_cf=R.year_slice(pv, year) * A.pv_yield_factor, csp_q=R.year_slice(cs, year) * A.csp_yield_factor, t_amb=ta,
                      load=load_profile(A), pb_eff=pb_eff,
                      gt_avail=R.gt_derate(np.minimum(ta, 0.45 * ta + 3.3) if A.gt_evap_cooling else ta,
                                           slope_per_c=A.gt_derate_per_c, inlet_cooling_to=A.gt_inlet_chill_to),
                      wind_cf=R.year_slice(_wind(A), year) if A.allow_wind else None,
                      export_ok=export_window(A))


def scenario_weights(years, probs=None) -> np.ndarray | None:
    """Hourly weights for a multi-year (multi-scenario) design problem; they sum to 8,760."""
    if not isinstance(years, (list, tuple)):
        return None
    p = np.full(len(years), 1.0 / len(years)) if probs is None else np.asarray(probs, float) / np.sum(probs)
    return np.repeat(p, 8760)


# ----------------------------------------------------------------------------------------------------------
# costs
# ----------------------------------------------------------------------------------------------------------
def _years(first: int, every: int | None, N: int, min_left: int) -> list:
    """Event years first, first + every, ... that leave at least min_left operating years after them."""
    out, yr = [], first
    while yr <= N - min_left:
        out.append(yr)
        if not every:
            break
        yr += every
    return out


def store_kind(A: Assumptions) -> str:
    """What the fuel store is: a diesel tank, a salt cavern, a lined rock cavern or steel tubes."""
    if (A.gt_fuel_buy_diesel_per_l is not None and not A.fuel_tank_separate) or A.h2_store_per_kg <= 10.0:
        return "diesel"
    if A.h2_cushion_kg_per_kg > 0.0:
        return "salt"
    return "rock" if A.h2_store_per_kg <= 300.0 else "tubes"


def component_costs(A: Assumptions) -> dict:
    """Per unit of each LP capacity variable: overnight capex, fixed O&M (USD/yr), sustaining capex by year
    (expensed), capitalised events by year, and the list of events (year, label, USD, capitalised or not)."""
    N = A.fin.life
    m2 = R.csp_design_factors()["mirror_m2_per_mwt"]
    ind = (1.0 + A.csp_indirect) * A.csp_cost_mult
    adder = 1.0 + A.integration_adder
    own_r = 1.0 + A.refurb_owner_frac + A.refurb_contingency
    late = lambda y: y > A.capital_after_year
    # real price of kit bought in operating year y, against 2026
    pv_real = lambda y: max(A.pv_real_floor, (1.0 - A.pv_real_decline) ** (y + A.cod_year_offset)) if late(y) else 1.0
    wind_real = lambda y: max(A.wind_real_floor, (1.0 - A.wind_real_decline) ** (y + A.cod_year_offset))
    rep = lambda first, every=None: _years(first, every, N, A.repl_min_left)       # periodic replacement
    ext = lambda first: _years(first, None, N, A.ext_min_left)                      # life-extension package
    rpw = lambda first: _years(first, None, N, A.repower_min_left)                  # full repowering
    c = {}

    def add(key, capex, fom, sustaining=None, insured=False, events=(), age=None, mw_scaled=True):
        """events: (year, label, USD per unit before owner's costs, kind); kind "replace" is a periodic replacement,
        expensed (as in the 25-year model), "refurb" a refurbishment or repowering, capitalised. Events after
        capital_after_year carry owner's costs and contingency. age: fixed O&M uplift schedule ((from_year, extra
        share), ...). mw_scaled: the common facilities' refurbishment is charged on this capex."""
        capex *= adder
        sus, capital, evs = dict(sustaining or {}), {}, []
        for yr, lab, usd, kind in events:
            if usd <= 0.0 or yr > N:
                continue
            usd = usd * (own_r if kind == "refurb" or late(yr) else 1.0)
            if kind == "replace":
                sus[yr] = sus.get(yr, 0.0) + usd
            else:
                capital[yr] = capital.get(yr, 0.0) + usd
            evs.append(dict(year=yr, event=lab, usd=usd, capital=kind != "replace"))
        bop = [(y, A.bop_refurb_frac) for y in ext(A.bop_refurb_year)] + [(y, A.bop_refurb2_frac) for y in ext(A.bop_refurb2_year)]
        if not ext(A.bop_refurb_year):                     # 5-9 years left: protection and controls only
            bop += [(y, A.bop_controls_frac) for y in rep(A.bop_refurb_year)]
        for y, frac in (bop if mw_scaled else ()):       # common facilities: substation, SCADA, buildings, HV transformer
            capital[y] = capital.get(y, 0.0) + frac * capex * own_r
            evs.append(dict(year=y, event="bop", usd=frac * capex * own_r, capital=True))
        for y in (rep(A.capital_after_year + 1) if mw_scaled else ()):   # the grid code in force when the second
            # contract starts (plant controller, reactive power, protection): on MW-scaled kit, not cells or fuel store
            capital[y] = capital.get(y, 0.0) + A.ext_gridcode_frac * capex * own_r
            evs.append(dict(year=y, event="gridcode", usd=A.ext_gridcode_frac * capex * own_r, capital=True))
        sched = sorted(age if age is not None else ((A.fom_age_year, A.fom_age_uplift),))
        for yr in range(sched[0][0], N + 1):              # older plant needs more corrective maintenance
            up = [u for y0, u in sched if y0 <= yr][-1]
            sus[yr] = sus.get(yr, 0.0) + up * fom
        c[key] = dict(capex=capex, fom=fom + (0.0 if insured else A.insurance_pct * capex), sustaining=sus,
                      capital=capital, events=evs)

    # wind: life-extension packages, or a repowering when enough years follow it
    wind = A.wind_capex_per_kw * 1000.0
    w_rp = rpw(A.wind_repower_year)
    w_ev = [(y, "Wind farm repowered: new turbines, towers, foundations", A.wind_repower_frac * wind * wind_real(y), "refurb")
            for y in w_rp]
    if N > A.wind_ext_year:
        long_ = not w_rp and N > A.wind_ext_year + 5
        w_ev += [(y, "Wind turbines life-extension package", 1000.0 * (A.wind_ext_long_per_kw if long_ else A.wind_ext_short_per_kw),
                  "refurb") for y in rep(A.wind_ext_year)]
    if not w_rp:
        w_ev += [(y, "Wind turbines second life-extension package", 1000.0 * A.wind_ext2_per_kw, "refurb")
                 for y in rep(A.wind_ext2_year)]
    add("wind_mw", wind, A.wind_fom_per_kw * 1000.0, events=w_ev,
        age=A.fom_age_wind_repowered if w_rp else A.fom_age_wind)

    # PV: augmentation holds output at nameplate. The modules run on with faster fade and a rising rate of failed modules
    # swapped (a new, higher-power module adds DC, so augmentation is credited); trackers, cabling and transformers are
    # renewed. A full repowering only in the stress case (A.pv_repower)
    pv_capex = A.pv_capex_per_kwdc * A.pv_dc_ac * 1000.0
    dc = A.pv_dc_ac * 1000.0
    p_rp = rpw(A.pv_repower_year) if A.pv_repower else []
    ry = p_rp[0] if p_rp else None
    def _fade(y):
        if ry is not None and y >= ry:
            return 0.0
        return A.pv_degradation if y <= 25 else A.pv_degradation_26 if y <= 35 else A.pv_degradation_36
    def _swap(y):
        if ry is not None and y >= ry or not late(y):
            return 0.0
        return ([0.0] + [r for y0, r in sorted(A.pv_swap_rates) if y0 <= y])[-1]
    pv_sus = {}
    for y in range(2, N + 1):
        sw = _swap(y)
        aug = max(_fade(y) - A.pv_swap_aug_credit * sw, 0.0)
        pv_sus[y] = aug * A.pv_augment_cost_frac * pv_capex
        if sw > 0:                              # swaps, with owner's costs, at the real price of kit then
            pv_sus[y] += sw * A.pv_swap_per_kwdc * dc * own_r * pv_real(y)
    inv = rep(A.pv_inverter_repl_year, A.pv_inverter_repl_year)
    if ry is not None:          # the replacement due just before a repowering moves to it; the next follows 14 years on
        inv = [y for y in inv if y < ry - 2] + [ry] + _years(ry + A.pv_inverter_repl_year, A.pv_inverter_repl_year, N, A.repl_min_left)
    inv_usd = A.pv_inverter_repl_per_kwac * 1000.0
    p_ev = [(y, "PV inverters replaced", inv_usd * (1.0 + (A.grid_code_uplift if late(y) else 0.0)) * pv_real(y), "replace")
            for y in inv]
    p_ev += [(y, "PV repowered: new modules, cabling, MV transformers", A.pv_repower_per_kwdc * dc * pv_real(y), "refurb") for y in p_rp]
    p_ev += [(y, "PV tracker drives and controllers refurbished", A.pv_tracker_refurb_per_kwdc * dc, "refurb")
             for y in ([ry] if ry is not None else _years(A.pv_tracker_refurb_year, None, N, A.pv_tracker_min_left))]
    pile = A.pv_structure_coast_per_kwdc if A.site == "ras_ghareb" else A.pv_structure_per_kwdc
    p_ev += [(y, "PV piles and torque tubes remediated", pile * dc, "refurb") for y in ext(A.bop_refurb_year)]
    if ry is None:              # renewed inside a repowering otherwise
        p_ev += [(y, "PV transformer oil regenerated", A.pv_trafo_oil_per_kwac * 1000.0, "replace")
                 for y in rep(A.capital_after_year)]
        p_ev += [(y, "PV string cables and connectors renewed", A.pv_cable_per_kwdc * dc, "refurb") for y in ext(A.pv_cable_year)]
        p_ev += [(y, "PV MV transformers and ring-main units replaced", A.pv_mv_trafo_per_kwac * 1000.0, "refurb")
                 for y in ext(A.pv_mv_trafo_year)]
        p_ev += [(y, "PV tracker drives and controllers renewed again", A.pv_tracker2_per_kwdc * dc, "refurb")
                 for y in _years(A.pv_tracker2_year, None, N, A.pv_tracker_min_left)]
    add("pv_mwac", pv_capex, A.pv_fom_per_kwac * 1000.0, pv_sus, insured=True, events=p_ev,
        age=A.fom_age_pv_repowered if p_rp else A.fom_age_pv)
    c["pv_mwac"]["swaps"] = {y: _swap(y) * A.pv_swap_per_kwdc * dc * own_r * pv_real(y)
                             for y in range(2, N + 1) if _swap(y) > 0}

    csp_c = 1.0 + A.csp_constr_adder    # third construction year, expressed as a cost uplift
    csp_ev = lambda base: [(y, "CSP refurbishment", A.csp_refurb_frac * base, "refurb") for y in ext(A.bop_refurb_year)]
    field = ((A.csp_heliostat_per_m2 + A.csp_site_per_m2) * m2 + A.csp_rec_tower_per_kwt * 1000.0) * ind
    add("csp_field_mwt", field * csp_c, A.csp_fom_pct * field, events=csp_ev(field))
    tes = A.csp_tes_per_kwht * 1000.0 * ind
    add("tes_mwht", tes * csp_c, A.csp_fom_pct * tes, events=csp_ev(tes), mw_scaled=False)
    pb = A.csp_pb_per_kwe * 1000.0 * A.csp_pb_gross_eff * ind
    add("pb_mwt", pb * csp_c, A.csp_fom_pct * pb, events=csp_ev(pb))
    heater = A.heater_per_kw * 1000.0 * ind
    add("heater_mw", heater, 0.01 * heater, events=csp_ev(heater))

    own = 1.0 + A.bess_owner_adder
    bp = A.bess_power_per_kw * 1000.0 * own
    pcs = A.bess_pcs_repl_per_kw * 1000.0
    # after year 25 blocks and PCS are replaced only if bess_late_min_left years follow
    late_ok = lambda y: y <= A.capital_after_year or N - y >= A.bess_late_min_left
    pcs_y = rep(A.bess_pcs_repl_year, A.bess_pcs_repl_year)
    b_ev = [(y, "Battery inverters (PCS) replaced", pcs * (1.0 + (A.grid_code_uplift if y > A.capital_after_year else 0.0)), "replace")
            for y in pcs_y if late_ok(y)]
    b_ev += [(y, "Battery inverters (PCS) refreshed: fans, capacitors", A.bess_pcs_refresh_per_kw * 1000.0, "replace")
             for y in pcs_y if not late_ok(y)]
    b_ev += [(y, "Battery MV transformers replaced", A.bess_trafo_per_kw * 1000.0, "refurb") for y in ext(A.bess_trafo_year)]
    add("bess_mw", bp, A.bess_fom_pct * bp, insured=True, events=b_ev, age=A.fom_age_bess)
    be = A.bess_energy_per_kwh * 1000.0 * own
    # capacity is held at nameplate by yearly augmentation; the DC blocks are replaced every bess_repl_year years
    # while enough life remains, and new cells carry five years of fade margin before augmentation starts again
    sched = rep(A.bess_repl_year, A.bess_repl_year)
    repl = [r for r in sched if late_ok(r)]
    kept = [r for r in sched if not late_ok(r)]              # blocks kept past 20 years: heavier augmentation to the end
    quiet = {y for r in repl for y in range(r, r + 6)}
    aug = lambda y: (A.bess_augment_old_per_kwh_yr if kept and y >= kept[0] else
                     A.bess_augment_per_kwh_yr if not repl or y < repl[0] else A.bess_augment_late_per_kwh_yr)
    be_sus = {y: aug(y) * 1000.0 for y in range(2, N + 1) if y not in quiet}
    e_ev = [(r, "Battery DC blocks replaced", 1000.0 * (A.bess_repl_per_kwh if i == 0 else A.bess_repl2_per_kwh), "replace")
            for i, r in enumerate(repl)]
    add("bess_mwh", be, A.bess_fom_pct * be, be_sus, insured=True, events=e_ev, age=A.fom_age_bess, mw_scaled=False)

    ely = (A.ely_capex_per_kw + A.h2_comp_capex_per_kw_ely) * 1000.0
    y_ev = [(y, "Electrolyser balance of plant and compressors refurbished",
             1000.0 * (A.ely_bop_refurb_frac * A.ely_capex_per_kw + A.h2_comp_refurb_frac * A.h2_comp_capex_per_kw_ely), "refurb")
            for y in ext(A.ely_bop_refurb_year)]
    y_ev += [(y, "Electrolyser transformers replaced", 1000.0 * A.ely_trafo_frac * A.ely_capex_per_kw, "refurb")
             for y in ext(A.ely_trafo_year)]
    y_ev += [(y, "Electrolyser controls and instruments renewed", 1000.0 * A.ely_controls_frac * A.ely_capex_per_kw, "replace")
             for y in rep(A.ely_controls_year) if y > A.capital_after_year]
    add("ely_mw", ely, A.ely_fom_pct * ely, events=y_ev, age=A.fom_age_ely)
    st = A.h2_store_per_kg * 1000.0
    # a tank for bought diesel is filled once at the start; that first fill is part of the capital cost
    diesel_fill = 0.0 if A.gt_fuel_buy_diesel_per_l is None else variable_costs(A)["fuel_buy_per_t"]
    fill = 0.0 if A.fuel_tank_separate else diesel_fill
    # a salt cavern keeps cushion gas that never comes out: bought once at the hydrogen sale price
    fill += A.h2_cushion_kg_per_kg * A.h2_price_per_kg * 1000.0
    kind = store_kind(A)
    yr0, frac = getattr(A, f"store_refurb_{kind}")
    s_ev = [(y, "Fuel store refurbished", frac * st, "refurb") for y in ext(yr0)]
    if kind == "tubes":
        s_ev += [(y, "Hydrogen tube valves and seals replaced", A.store_tube_valves[1] * st, "replace")
                 for y in rep(A.store_tube_valves[0])]
    add("h2_store_t", st + fill, A.h2_store_fom_pct * st, events=s_ev, mw_scaled=False)
    # a hybrid's separate diesel tank, filled once at the start
    tk = A.diesel_tank_per_kg * 1000.0
    yr0, frac = A.store_refurb_diesel
    add("fuel_tank_t", tk + diesel_fill, A.diesel_tank_fom_pct * tk,
        events=[(y, "Diesel tank refurbished", frac * tk, "refurb") for y in ext(yr0)], mw_scaled=False)
    gt = A.gt_capex_per_kw * 1000.0
    g_ext = ext(A.gt_life_ext_year)
    g_ev = [(y, "LM6000 life-extension package", A.gt_life_ext_frac * gt, "refurb") for y in g_ext]
    g_ev += [(y, "LM6000 controls, protection and inspection", A.gt_keepalive_frac * gt, "refurb")
             for y in rep(A.gt_life_ext_year) if not g_ext]
    add("gt_mw_iso", gt, A.gt_fom_per_kw * 1000.0, events=g_ev, age=A.fom_age_gt)
    gx = A.grid_export_capex_per_kw * 1000.0
    add("grid_x_mw", gx, A.grid_export_fom_pct * gx,
        events=[(y, "Export connection refurbished", A.grid_x_refurb_frac * gx, "refurb") for y in ext(A.bop_refurb_year)])
    return c


def variable_costs(A: Assumptions) -> dict:
    """Year-1 USD per MWh (or per tonne)."""
    stack = A.ely_stack_repl_frac * A.ely_capex_per_kw * 1000.0 / A.ely_stack_life_h      # per MWh of input
    water = A.water_cost_per_kg_h2 * 1000.0 / A.ely_kwh_per_kg
    buy = None if A.gt_fuel_buy_diesel_per_l is None else A.gt_fuel_buy_diesel_per_l * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L * 1000.0
    return dict(gt=A.gt_vom_per_mwh, pb=A.csp_vom_per_mwh, ely=stack + water, h2_price_per_t=A.h2_price_per_kg * 1000.0,
                h2_train_price_per_t=A.h2_train_price * 1000.0,
                wind=A.wind_grid_charge_per_mwh,
                fuel_buy_per_t=buy)        # bought diesel, per tonne of hydrogen with the same energy


def lp_inputs(A: Assumptions):
    fin = A.fin
    cc = component_costs(A)
    cap = {k: F.unit_annual_cost(v["capex"], v["fom"], v["sustaining"], fin, v["capital"]) for k, v in cc.items()}
    # the objective is year-1 electricity revenue net of revenue-proportional charges, escalating like the tariff
    lev_t = F.levelisation_factor(fin, fin.tariff_escalation)
    lev = F.levelisation_factor(fin) / lev_t
    lev_h2 = F.levelisation_factor(fin, fin.inflation if fin.h2_escalation is None else fin.h2_escalation) / lev_t
    vc = variable_costs(A)
    # an exported MWh earns its price, indexed like the tariff, less the charges taken from electricity revenue
    x_net = 1.0 - replace(fin, elec_revenue_levy=A.land_levy).revenue_shares()[0]
    costs = O.Costs(cap=cap, gt_vom=vc["gt"] * lev, pb_vom=vc["pb"] * lev, ely_vom=vc["ely"] * lev,
                    export_price=A.export_price_lp * x_net, wind_vom=vc["wind"] * lev,
                    h2_price_per_t=vc["h2_price_per_t"] * lev_h2 * (1.0 - fin.revenue_shares()[1]),
                    h2_firm_price_per_t=vc["h2_train_price_per_t"] * lev_h2 * (1.0 - fin.revenue_shares()[1]),
                    fuel_buy_per_t=None if vc["fuel_buy_per_t"] is None else vc["fuel_buy_per_t"] * lev)
    eta = math.sqrt(A.bess_rte)
    tech = O.Tech(ely_kwh_per_kg=A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac), h2_comp_kwh_per_kg=A.h2_comp_kwh_per_kg,
                  tes_loss_per_h=A.tes_loss_per_day / 24.0,
                  gt_kg_h2_per_mwh=A.gt_kg_h2_per_mwh, bess_eta_c=eta, bess_eta_d=eta,
                  bess_min_hours=A.bess_min_hours, bess_max_hours=A.bess_max_hours, heater_eff=A.heater_eff,
                  pb_gross_eff_design=A.csp_pb_gross_eff, h2_reserve_hours=A.h2_reserve_hours,
                  ely_pv_only=A.ely_pv_only, bess_avail=A.bess_availability, ely_avail=A.ely_availability,
                  site_aux_mw_per_mw_load=A.site_aux_frac, h2_firm_tpd=A.h2_train_tpd,
                  fuel_tank_separate=A.fuel_tank_separate, h2_sell_as_made=A.h2_sell_as_made, no_curtail=A.no_curtail,
                  fuel_buy_max_t_per_yr=A.gt_fuel_buy_max_t_per_yr,
                  fuel_buy_max_t_per_h=None if A.gt_fuel_delivery_m3_per_day is None else
                  A.gt_fuel_delivery_m3_per_day * DIESEL_LHV_KWH_PER_L / H2_LHV_KWH_PER_KG / 24.0)   # m3/day -> t H2-eq/h
    return tech, costs


# ----------------------------------------------------------------------------------------------------------
# optimise / simulate
# ----------------------------------------------------------------------------------------------------------
def sale_kw(A: Assumptions) -> dict:
    """How hydrogen may be sold: annual cap, constant hourly rate, or a daily contract."""
    return dict(h2_sale_cap_t=A.h2_sale_cap_t, h2_sale_flat=A.h2_sale_flat, h2_sale_daily=A.h2_sale_daily,
                h2_sale_band=A.h2_sale_band)


def optimise(A: Assumptions, arch: str, year, source: str = "pvgis", fixed: dict | None = None,
             lower: dict | None = None, upper: dict | None = None, round_gt: bool = True, probs=None,
             polish: bool = True) -> dict:
    """Size the plant. `year` may be one weather year or a list of years (scenarios) with probabilities
    `probs`; capacities must then keep the load served in every listed year while operating economics are
    probability-weighted. The last listed year is reported as res["annual"]."""
    prof = profiles(A, year, source)
    tech, costs = lp_inputs(A)
    fx = {k: 0.0 for k in ARCHITECTURES[arch]}
    if A.allow_heater and "tes_mwht" not in fx:
        fx.pop("heater_mw", None)            # electric salt heater only where there is a salt store to heat
    else:
        fx["heater_mw"] = 0.0
    if not A.allow_wind:
        fx["wind_mw"] = 0.0
    fx.update(fixed or {})
    up = {"pv_mwac": A.pv_max_mwac, "wind_mw": A.wind_max_mw, "grid_x_mw": A.export_mw_max, **(upper or {})}
    # a sizing LP over several weather years can take more than an hour when the machine is shared
    kw = dict(upper=up, lower=lower or {}, max_unserved_frac=A.max_unserved_frac, weights=scenario_weights(year, probs),
              time_limit=5400.0, **sale_kw(A))
    if A.gt_units is not None and "gt_mw_iso" not in fx:
        fx["gt_mw_iso"] = A.gt_units * A.gt_unit_mw_iso
    res = O.solve_design(prof, tech, costs, fixed=fx, **kw)
    if "design" not in res:
        return res
    res["relaxed_gt_mw"] = res["design"].gt_mw_iso
    if round_gt and "gt_mw_iso" not in fx:
        x = res["design"].gt_mw_iso / A.gt_unit_mw_iso
        cands = sorted({math.floor(x + 1e-6), math.ceil(x - 1e-6)})
        best = None
        for n in cands:
            r = O.solve_design(prof, tech, costs, fixed={**fx, "gt_mw_iso": n * A.gt_unit_mw_iso}, **kw)
            if "design" in r and (best is None or r["objective"] < best["objective"]):
                best = r
                best["gt_units"] = n
        if best is not None:
            best["relaxed_gt_mw"] = res["relaxed_gt_mw"]
            best["relaxed_objective"] = res["objective"]
            res = best
    res.setdefault("gt_units", round(res["design"].gt_mw_iso / A.gt_unit_mw_iso, 3))
    res["arch"], res["year"], res["source"] = arch, year, source
    if polish:
        # Second pass on the chosen plant with a token cost on battery throughput. The interior-point optimum is
        # indifferent to charge-discharge loops while surplus PV is free; this pass removes them so that reported
        # battery cycling and PV curtailment are what a plant would actually do. Cost and capacities do not move.
        d = res["design"].as_dict()
        pol = O.solve_design(prof, tech, costs, lower=d, upper={k: v * (1.0 + 1e-6) + 1e-9 for k, v in d.items()},
                             max_unserved_frac=A.max_unserved_frac, **sale_kw(A), weights=kw["weights"], tie_break=0.01,
                             solver_opts=dict(obj_scale=1e-4))
        res["polished"] = "hourly" in pol and abs(pol["objective"] - res["objective"]) <= 5e-4 * abs(res["objective"])
        if res["polished"]:
            res["hourly"], res["annual"], res["per_year"] = pol["hourly"], pol["annual"], pol["per_year"]
        else:
            res["polish_note"] = "%s %s" % (pol.get("status"), pol.get("objective"))
    return res


def simulate(A: Assumptions, design: O.Design, year: int, source: str = "pvgis", keep_hourly: bool = False,
             keep_reserve: bool = False) -> dict:
    """Re-dispatch a fixed design on another weather year: serve the firm load first, then maximise value.
    keep_reserve=True holds the hydrogen reserve back (the test a design must pass on weather alone);
    False lets the plant burn it, as it would when weather, forecasts or equipment go against it."""
    prof = profiles(A, year, source)
    tech, costs = lp_inputs(A)
    if not keep_reserve:
        tech = replace(tech, h2_reserve_hours=0.0)
    r = O.solve_design(prof, tech, costs, fixed=design.as_dict(), objective="reliability", **sale_kw(A))
    if "annual" not in r:
        return dict(status=r["status"], year=year, source=source)
    out = dict(r["annual"], year=year, source=source, status=r["status"])
    if keep_hourly:
        out["hourly"] = r["hourly"]
    return out


def simulate_chain(A: Assumptions, design: O.Design, years, source: str = "pvgis", keep_reserve: bool = True,
                   time_limit: float = 5400.0) -> dict:
    """Re-dispatch a fixed design on several weather years as one continuous run: store and battery levels carry
    over from each 31 December to the next 1 January. simulate() instead closes every year on itself."""
    prof = profiles(A, list(years), source)
    tech, costs = lp_inputs(A)
    if not keep_reserve:
        tech = replace(tech, h2_reserve_hours=0.0)
    r = O.solve_design(prof, tech, costs, fixed=design.as_dict(), objective="reliability", chain=True,
                       **sale_kw(A), time_limit=time_limit)
    if "per_year" not in r:
        return dict(status=r["status"], years=list(years), source=source)
    hs = r["hourly"]["hs"]
    return dict(status=r["status"], source=source, years=[
        dict(a, year=y, store_start_t=float(hs[i * 8760]), store_min_t=float(hs[i * 8760:(i + 1) * 8760].min()),
             store_max_t=float(hs[i * 8760:(i + 1) * 8760].max())) for i, (y, a) in enumerate(zip(years, r["per_year"]))])


# ----------------------------------------------------------------------------------------------------------
# finance
# ----------------------------------------------------------------------------------------------------------
def capex_breakdown(A: Assumptions, d: O.Design) -> dict:
    cc = component_costs(A)
    dd = d.as_dict()
    g = lambda *keys: sum(cc[k]["capex"] * dd[k] for k in keys)
    wind = {"Wind": g("wind_mw")} if dd.get("wind_mw", 0.0) > 0.0 else {}
    return {
        "PV": g("pv_mwac"),
        **wind,
        "CSP field + receiver": g("csp_field_mwt"),
        "Thermal storage": g("tes_mwht", "heater_mw"),
        "Steam power block": g("pb_mwt"),
        "Battery": g("bess_mw", "bess_mwh"),
        "Electrolyser + compression": g("ely_mw"),
        "H2 storage": g("h2_store_t"),
        **({"Diesel tank": g("fuel_tank_t")} if dd.get("fuel_tank_t", 0.0) > 0.0 else {}),
        "LM6000 turbines": g("gt_mw_iso"),
        **({"Grid export connection": g("grid_x_mw")} if dd.get("grid_x_mw", 0.0) > 0.0 else {}),
    }


def ext_dev_years(A: Assumptions) -> list:
    """Years in which a later contract is arranged (USD ext_dev_usd spread over the three years to its signing)."""
    f = A.fin
    ys = list(range(f.ppa2_sign - 2, f.ppa2_sign + 1)) if f.life > f.ppa1_end else []
    return ys + (list(range(f.ppa3_sign - 2, f.ppa3_sign + 1)) if f.life > f.ppa2_end else [])


def streams(A: Assumptions, d: O.Design, ops: dict) -> F.Streams:
    """Plant-level cash-flow inputs from a design and its (average) annual operating results."""
    cc = component_costs(A)
    dd = d.as_dict()
    vc = variable_costs(A)
    capex = sum(cc[k]["capex"] * dd[k] for k in cc)
    fom = sum(cc[k]["fom"] * dd[k] for k in cc)
    sus: dict = {}
    capital: dict = {}
    lumpy: dict = {}
    for k in cc:
        for y, amt in cc[k]["sustaining"].items():
            sus[y] = sus.get(y, 0.0) + amt * dd[k]
        for e in cc[k]["events"]:
            if not e["capital"]:
                lumpy[e["year"]] = lumpy.get(e["year"], 0.0) + e["usd"] * dd[k]
        for y, amt in cc[k]["capital"].items():
            capital[y] = capital.get(y, 0.0) + amt * dd[k]
    for y in ext_dev_years(A):                     # arranging each later contract: contract, permits, due diligence
        sus[y] = sus.get(y, 0.0) + A.ext_dev_usd / 3.0
    # wind fade and lost availability, made up at the firm plant's cost; a repowering resets both and loses part of a
    # year's wind while it is staged
    wu = ops.get("wind_used_mwh", 0.0) if dd.get("wind_mw", 0.0) > 0.0 else 0.0
    if wu > 0.0:
        N = A.fin.life
        rp = _years(A.wind_repower_year, None, N, A.repower_min_left)
        for y in range(1, N + 1):
            age = y - rp[0] if rp and y > rp[0] else y
            lost = A.wind_fade * (age - 1) + ([0.0] + [u for y0, u in sorted(A.wind_avail_loss) if y0 <= age])[-1]
            sus[y] = sus.get(y, 0.0) + wu * lost * A.wind_fade_usd_mwh
        for y in rp:
            sus[y] = sus.get(y, 0.0) + wu * A.wind_repower_gap * A.wind_gap_usd_mwh
    var = vc["gt"] * ops["gt_mwh"] + vc["pb"] * ops["csp_e_mwh"] + vc["ely"] * ops["ely_mwh"]
    var += (vc["fuel_buy_per_t"] or 0.0) * ops.get("fuel_bought_t", 0.0)
    var += vc["wind"] * ops.get("wind_used_mwh", 0.0)
    firm = ops["load_mwh"] - ops["unserved_mwh"]
    xm = ops.get("export_mwh", 0.0) if dd.get("grid_x_mw", 0.0) > 0.0 else 0.0
    # hydrogen revenue: sales as available plus the train's daily tonnes, each at its own price (one blended price)
    h2s, h2tr = ops["h2_sold_t"], ops.get("h2_train_t", 0.0)
    h2_t = h2s + h2tr
    h2_p = (vc["h2_price_per_t"] * h2s + vc["h2_train_price_per_t"] * h2tr) / h2_t if h2tr > 0.0 else vc["h2_price_per_t"]
    if A.export_price_per_mwh is None:
        # exports are paid the plant's own tariff: one price for every MWh, so the LCOE is over all of them
        return F.Streams(capex=capex, fixed_opex=fom, var_opex=var, sustaining=sus, capital=capital, lumpy=lumpy,
                         energy_mwh=firm + xm, h2_t=h2_t, h2_price=h2_p)
    return F.Streams(capex=capex, fixed_opex=fom, var_opex=var, sustaining=sus, capital=capital, lumpy=lumpy, energy_mwh=firm,
                     h2_t=h2_t, h2_price=h2_p, export_mwh=xm, export_price=A.export_price_per_mwh)


def financials(A: Assumptions, d: O.Design, ops: dict, tariffs: dict | None = None) -> dict:
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    flat = replace(fin, tariff_escalation=0.0)
    s = streams(A, d, ops)
    s0 = replace(s, h2_t=0.0)
    out = dict(
        capex_total=s.capex, capex=capex_breakdown(A, d), fixed_opex_y1=s.fixed_opex, var_opex_y1=s.var_opex,
        energy_mwh=s.energy_mwh, h2_sold_t=s.h2_t, h2_price_per_kg=A.h2_price_per_kg,
        export_mwh=ops.get("export_mwh", 0.0) if d.as_dict().get("grid_x_mw", 0.0) > 0.0 else 0.0,
        export_revenue_y1=s.export_mwh * s.export_price,
        # every MWh sold (firm and export) at one price: the LCOE over all the electricity
        lcoe_all_mwh=F.lcoe(replace(s, energy_mwh=s.energy_mwh + s.export_mwh, export_mwh=0.0), fin),
        h2_revenue_y1=s.h2_t * s.h2_price,
        lcoe=F.lcoe(s, fin), lcoe_no_h2_credit=F.lcoe(s0, fin),
        tariff_for_equity_hurdle=F.tariff_for_equity_irr(s, fin),
        tariff_for_equity_hurdle_no_h2=F.tariff_for_equity_irr(s0, fin),
        wacc=fin.wacc, equity_hurdle=fin.target_equity_irr,
        # the same plant under a tariff fixed in nominal dollars for the whole term
        tariff_flat_for_equity_hurdle=F.tariff_for_equity_irr(s, flat), lcoe_flat=F.lcoe(s, flat),
        tariff_escalation=fin.tariff_escalation, net_revenue_share=1.0 - fin.revenue_shares()[0],
        bank_case=F.bank_case(s, fin),
    )
    out["at_hurdle"] = F.evaluate(s, fin, out["tariff_for_equity_hurdle"])
    out["at_tariff"] = {name: F.evaluate(s, fin, p) for name, p in (tariffs or A.benchmark_tariffs).items()}
    return out
