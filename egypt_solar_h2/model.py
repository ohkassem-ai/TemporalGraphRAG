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
    key = ("wind", site, A.wind_speed_scale, A.wind_specific_power, A.wind_grid_loss)
    if key not in _PROFILE_CACHE:
        _PROFILE_CACHE[key] = W.wind_profile(site, A.wind_speed_scale, A.wind_specific_power) * (1.0 - A.wind_grid_loss)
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


def component_costs(A: Assumptions) -> dict:
    """Per unit of each LP capacity variable: overnight capex, fixed O&M (USD/yr), sustaining capex by year
    (expensed) and life-extension refurbishment by year (capitalised)."""
    N = A.fin.life
    m2 = R.csp_design_factors()["mirror_m2_per_mwt"]
    ind = (1.0 + A.csp_indirect) * A.csp_cost_mult
    adder = 1.0 + A.integration_adder
    rep = lambda first, every=None: _years(first, every, N, A.repl_min_left)       # periodic replacement
    ext = lambda first: _years(first, None, N, A.ext_min_left)                      # life-extension refurbishment
    c = {}

    def add(key, capex, fom, sustaining=None, insured=False, refurb=None, refurb_base=None, replace_=None):
        """refurb: {year: share of refurb_base (default: this component's own capital cost before the adder)};
        replace_: {year: USD} periodic replacements, expensed within the base life and capitalised after it."""
        base = capex if refurb_base is None else refurb_base
        capex *= adder
        sus = dict(sustaining or {})
        late = {}
        for yr, amt in (replace_ or {}).items():
            tgt = late if yr > A.capital_after_year else sus
            tgt[yr] = tgt.get(yr, 0.0) + amt
        for yr in range(A.fom_age_year, N + 1):           # older plant needs more corrective maintenance
            sus[yr] = sus.get(yr, 0.0) + A.fom_age_uplift * fom
        capital = dict(late)
        for yr in ext(A.bop_refurb_year):                  # common facilities: substation, switchgear, SCADA, buildings
            capital[yr] = capital.get(yr, 0.0) + A.bop_refurb_frac * capex
        for yr, share in (refurb or {}).items():
            capital[yr] = capital.get(yr, 0.0) + share * base * adder
        c[key] = dict(capex=capex, fom=fom + (0.0 if insured else A.insurance_pct * capex), sustaining=sus,
                      capital=capital)

    wind = A.wind_capex_per_kw * 1000.0
    add("wind_mw", wind, A.wind_fom_per_kw * 1000.0, refurb={yr: A.wind_repower_frac for yr in ext(A.wind_repower_year)})

    pv_capex = A.pv_capex_per_kwdc * A.pv_dc_ac * 1000.0
    pv_sus = {y: A.pv_degradation * A.pv_augment_cost_frac * pv_capex for y in range(2, N + 1)}
    # inverters are replaced every pv_inverter_repl_year years while enough life remains
    pv_inv = {yr: A.pv_inverter_repl_per_kwac * 1000.0 for yr in rep(A.pv_inverter_repl_year, A.pv_inverter_repl_year)}
    pv_rp = A.pv_repower_per_kwdc * A.pv_dc_ac * 1000.0 / pv_capex      # repower as a share of the PV capex
    add("pv_mwac", pv_capex, A.pv_fom_per_kwac * 1000.0, pv_sus, insured=True,
        refurb={yr: pv_rp for yr in ext(A.pv_repower_year)}, replace_=pv_inv)

    csp_c = 1.0 + A.csp_constr_adder    # third construction year, expressed as a cost uplift
    csp_rf = {yr: A.csp_refurb_frac for yr in ext(A.bop_refurb_year)}
    field = ((A.csp_heliostat_per_m2 + A.csp_site_per_m2) * m2 + A.csp_rec_tower_per_kwt * 1000.0) * ind
    add("csp_field_mwt", field * csp_c, A.csp_fom_pct * field, refurb=csp_rf, refurb_base=field)
    tes = A.csp_tes_per_kwht * 1000.0 * ind
    add("tes_mwht", tes * csp_c, A.csp_fom_pct * tes, refurb=csp_rf, refurb_base=tes)
    pb = A.csp_pb_per_kwe * 1000.0 * A.csp_pb_gross_eff * ind
    add("pb_mwt", pb * csp_c, A.csp_fom_pct * pb, refurb=csp_rf, refurb_base=pb)
    heater = A.heater_per_kw * 1000.0 * ind
    add("heater_mw", heater, 0.01 * heater, refurb=csp_rf)

    own = 1.0 + A.bess_owner_adder
    bp = A.bess_power_per_kw * 1000.0 * own
    add("bess_mw", bp, A.bess_fom_pct * bp, insured=True,
        replace_={yr: A.bess_pcs_repl_per_kw * 1000.0 for yr in rep(A.bess_pcs_repl_year, A.bess_pcs_repl_year)})
    be = A.bess_energy_per_kwh * 1000.0 * own
    # capacity is held at nameplate by yearly augmentation; the DC blocks are replaced every bess_repl_year years
    # while enough life remains, and new cells carry five years of fade margin before augmentation starts again
    repl = rep(A.bess_repl_year, A.bess_repl_year)
    quiet = {y for r in repl for y in range(r, r + 6)}
    be_sus = {y: A.bess_augment_per_kwh_yr * 1000.0 for y in range(2, N + 1) if y not in quiet}
    add("bess_mwh", be, A.bess_fom_pct * be, be_sus, insured=True,
        replace_={r: A.bess_repl_per_kwh * 1000.0 for r in repl})

    ely = (A.ely_capex_per_kw + A.h2_comp_capex_per_kw_ely) * 1000.0
    add("ely_mw", ely, A.ely_fom_pct * ely, refurb={yr: A.ely_bop_refurb_frac for yr in ext(A.ely_bop_refurb_year)})
    st = A.h2_store_per_kg * 1000.0
    # a tank for bought diesel is filled once at the start; that first fill is part of the capital cost
    fill = 0.0 if A.gt_fuel_buy_diesel_per_l is None else variable_costs(A)["fuel_buy_per_t"]
    # a salt cavern keeps cushion gas that never comes out: bought once at the hydrogen sale price
    fill += A.h2_cushion_kg_per_kg * A.h2_price_per_kg * 1000.0
    add("h2_store_t", st + fill, A.h2_store_fom_pct * st, refurb={yr: A.h2_store_refurb_frac for yr in ext(A.h2_store_refurb_year)},
        refurb_base=st)
    gt = A.gt_capex_per_kw * 1000.0
    add("gt_mw_iso", gt, A.gt_fom_per_kw * 1000.0, refurb={yr: A.gt_life_ext_frac for yr in ext(A.gt_life_ext_year)})
    gx = A.grid_export_capex_per_kw * 1000.0
    add("grid_x_mw", gx, A.grid_export_fom_pct * gx, refurb={yr: A.grid_x_refurb_frac for yr in ext(A.bop_refurb_year)})
    return c


def variable_costs(A: Assumptions) -> dict:
    """Year-1 USD per MWh (or per tonne)."""
    stack = A.ely_stack_repl_frac * A.ely_capex_per_kw * 1000.0 / A.ely_stack_life_h      # per MWh of input
    water = A.water_cost_per_kg_h2 * 1000.0 / A.ely_kwh_per_kg
    buy = None if A.gt_fuel_buy_diesel_per_l is None else A.gt_fuel_buy_diesel_per_l * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L * 1000.0
    return dict(gt=A.gt_vom_per_mwh, pb=A.csp_vom_per_mwh, ely=stack + water, h2_price_per_t=A.h2_price_per_kg * 1000.0,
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
                    fuel_buy_per_t=None if vc["fuel_buy_per_t"] is None else vc["fuel_buy_per_t"] * lev)
    eta = math.sqrt(A.bess_rte)
    tech = O.Tech(ely_kwh_per_kg=A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac), h2_comp_kwh_per_kg=A.h2_comp_kwh_per_kg,
                  tes_loss_per_h=A.tes_loss_per_day / 24.0,
                  gt_kg_h2_per_mwh=A.gt_kg_h2_per_mwh, bess_eta_c=eta, bess_eta_d=eta,
                  bess_min_hours=A.bess_min_hours, bess_max_hours=A.bess_max_hours, heater_eff=A.heater_eff,
                  pb_gross_eff_design=A.csp_pb_gross_eff, h2_reserve_hours=A.h2_reserve_hours,
                  ely_pv_only=A.ely_pv_only, bess_avail=A.bess_availability, ely_avail=A.ely_availability,
                  site_aux_mw_per_mw_load=A.site_aux_frac,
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
    kw = dict(upper=up, lower=lower or {}, max_unserved_frac=A.max_unserved_frac, weights=scenario_weights(year, probs),
              **sale_kw(A))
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
        "LM6000 turbines": g("gt_mw_iso"),
        **({"Grid export connection": g("grid_x_mw")} if dd.get("grid_x_mw", 0.0) > 0.0 else {}),
    }


def streams(A: Assumptions, d: O.Design, ops: dict) -> F.Streams:
    """Plant-level cash-flow inputs from a design and its (average) annual operating results."""
    cc = component_costs(A)
    dd = d.as_dict()
    vc = variable_costs(A)
    capex = sum(cc[k]["capex"] * dd[k] for k in cc)
    fom = sum(cc[k]["fom"] * dd[k] for k in cc)
    sus: dict = {}
    capital: dict = {}
    for k in cc:
        for y, amt in cc[k]["sustaining"].items():
            sus[y] = sus.get(y, 0.0) + amt * dd[k]
        for y, amt in cc[k]["capital"].items():
            capital[y] = capital.get(y, 0.0) + amt * dd[k]
    var = vc["gt"] * ops["gt_mwh"] + vc["pb"] * ops["csp_e_mwh"] + vc["ely"] * ops["ely_mwh"]
    var += (vc["fuel_buy_per_t"] or 0.0) * ops.get("fuel_bought_t", 0.0)
    var += vc["wind"] * ops.get("wind_used_mwh", 0.0)
    firm = ops["load_mwh"] - ops["unserved_mwh"]
    xm = ops.get("export_mwh", 0.0) if dd.get("grid_x_mw", 0.0) > 0.0 else 0.0
    if A.export_price_per_mwh is None:
        # exports are paid the plant's own tariff: one price for every MWh, so the LCOE is over all of them
        return F.Streams(capex=capex, fixed_opex=fom, var_opex=var, sustaining=sus, capital=capital,
                         energy_mwh=firm + xm, h2_t=ops["h2_sold_t"], h2_price=vc["h2_price_per_t"])
    return F.Streams(capex=capex, fixed_opex=fom, var_opex=var, sustaining=sus, capital=capital, energy_mwh=firm,
                     h2_t=ops["h2_sold_t"], h2_price=vc["h2_price_per_t"], export_mwh=xm, export_price=A.export_price_per_mwh)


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
