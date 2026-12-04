"""Shared loaders for the dispatch review (profiles cache, designs, economics, financials)."""
import json, sys, math
import numpy as np
ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2'
HERE = ROOT + '/verify/dispatch'
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L      # noqa: E402
import finance as FIN                                                   # noqa: E402  (does not import optimize)
import nofs_sim as S                                                    # noqa: E402

YEARS = list(range(2005, 2024))
_C = None


def cache():
    global _C
    if _C is None:
        _C = dict(np.load(HERE + '/profiles_cache.npz'))
    return _C


def prof(year, src='pvgis'):
    c = cache()
    if isinstance(year, (list, tuple)):
        return (np.concatenate([c[f'{src}_pv_{y}'] for y in year]), np.tile(c['load'], len(year)),
                np.concatenate([c[f'{src}_gt_{y}'] for y in year]))
    return c[f'{src}_pv_{year}'], c['load'].copy(), c[f'{src}_gt_{year}']


def envelope(src='pvgis'):
    """Clear-sky envelope of pv_cf by hour of year: 19-year maximum, then a +-3-day running maximum at the
    same clock hour. Climatology only - contains no information about any particular day's weather."""
    c = cache()
    a = np.max(np.stack([c[f'{src}_pv_{y}'] for y in YEARS]), axis=0).reshape(365, 24)
    out = a.copy()
    for k in range(-3, 4):
        out = np.maximum(out, np.roll(a, k, axis=0))
    return out.reshape(-1)


def case(name):
    j = json.load(open(f'{ROOT}/results/cases/{name}.json'))
    A = BASE.with_(**j['over'])
    return j, A, S.plant_from_params(A, j['design'])


def econ(A):
    """Dispatch economics, re-derived from params (levelised the same way as the sizing LP)."""
    fin = A.fin
    lev = FIN.levelisation_factor(fin)
    lev_h2 = FIN.levelisation_factor(fin, fin.inflation if fin.h2_escalation is None else fin.h2_escalation)
    ely_mwh_per_t = A.ely_kwh_per_kg / (1.0 - A.h2_loss_frac)
    comp = A.h2_comp_kwh_per_kg / ely_mwh_per_t
    stack = A.ely_stack_repl_frac * A.ely_capex_per_kw * 1000.0 / A.ely_stack_life_h
    water = A.water_cost_per_kg_h2 * 1000.0 / A.ely_kwh_per_kg
    h2_price = A.diesel_price_per_l * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L * 1000.0 * lev_h2
    ely_vom = (stack + water) * lev
    eta = math.sqrt(A.bess_rte)
    h2_net_per_mwh_ac = (h2_price / ely_mwh_per_t - ely_vom) / (1.0 + comp)
    return dict(voll=1e4, gt_vom=A.gt_vom_per_mwh * lev, ely_vom=ely_vom, h2_price=h2_price,
                v_be_hi=0.95 * eta * h2_net_per_mwh_ac, v_be_res=200.0, h2_res_mult=2.5, h2_net_per_mwh_ac=h2_net_per_mwh_ac,
                lev=lev, lev_h2=lev_h2)


def financials(A, design: dict, ops: dict) -> dict:
    """model.financials with the simulated ops (model imports optimize only for the Design container)."""
    import model as M
    d = M.O.Design(**design)
    f = M.financials(A, d, {k: v for k, v in ops.items() if k != 'x'})
    return dict(tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'], tariff_no_h2=f['tariff_for_equity_hurdle_no_h2'],
                capex=f['capex_total'], h2_rev_y1=f['h2_revenue_y1'], var_opex_y1=f['var_opex_y1'],
                fixed_opex_y1=f['fixed_opex_y1'], energy_mwh=f['energy_mwh'], at_hurdle=f['at_hurdle'])


def irr_at_tariff(A, design: dict, ops: dict, tariff: float) -> dict:
    import model as M
    from dataclasses import replace
    d = M.O.Design(**design)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, {k: v for k, v in ops.items() if k != 'x'})
    e = FIN.evaluate(s, fin, tariff)
    return dict(equity_irr=e['equity_irr'], project_irr=e['project_irr'], min_dscr=e['min_dscr'])
