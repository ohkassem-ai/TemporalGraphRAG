"""Chronological PV + battery simulation written from the equations in optimize.py (not copied from the first
reviewer). With one store and no fuel, 'charge on surplus, discharge on deficit' minimises unserved energy, so
this is the exact re-dispatch answer for any plant without a turbine (cases B, C and the R_pv_battery ladder).

    be[t+1] = be[t] (1 - sd) + eta_c bc[t] - bd[t] / eta_d ;  bc + bd <= MW ;  0 <= be <= MWh
    pv + bd + ue - bc = load ;  pv <= PV cf
"""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, solar_resource as R
from params import BASE

TECH, COSTS = M.lp_inputs(BASE)
EC, ED, SD = TECH.bess_eta_c, TECH.bess_eta_d, TECH.bess_self_discharge_per_h
YEARS = list(range(2005, 2024))
_w, _pv, _cs = M._series("pvgis", BASE.pv_dc_ac)
CF = {y: R.year_slice(_pv, y) for y in YEARS}
LOAD = BASE.firm_mw


def run_year(P, K, E, cf, passes=2, warm_hours=None):
    """Unserved MWh and short hours (>0.05 MW) for arrays of designs on one 8,760 h profile, cyclic state of
    charge. passes=2 runs the year twice and reports the second pass; warm_hours instead warms up on the last
    `warm_hours` of the same year (cyclic) before one reported pass."""
    P = np.atleast_1d(np.asarray(P, float)); K = np.atleast_1d(np.asarray(K, float)); E = np.atleast_1d(np.asarray(E, float))
    soc = E.copy()
    if warm_hours:
        seq = [(h, False) for h in range(8760 - warm_hours, 8760)] + [(h, True) for h in range(8760)]
    else:
        seq = [(h, p == passes - 1) for p in range(passes) for h in range(8760)]
    ue = np.zeros_like(P); nh = np.zeros_like(P)
    for h, count in seq:
        net = P * cf[h] - LOAD
        s = soc * (1.0 - SD)
        if cf[h] > 0.0:
            ch = np.minimum(np.minimum(net, K), (E - s) / EC)
            np.maximum(ch, 0.0, out=ch)
        else:
            ch = 0.0
        need = np.maximum(-net, 0.0)
        dis = np.minimum(np.minimum(need, K), s * ED)
        soc = s + ch * EC - dis / ED
        if count:
            sh = need - dis
            ue += sh; nh += sh > 0.05
    return ue, nh


def annual_cost(P, K, E):
    c = COSTS.cap
    return c["pv_mwac"] * P + c["bess_mw"] * K + c["bess_mwh"] * E
