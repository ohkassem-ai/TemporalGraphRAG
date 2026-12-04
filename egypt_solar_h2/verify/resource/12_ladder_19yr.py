"""Firmness-ladder designs (PV + battery only, each sized on 2009 with an unserved allowance) simulated on all 19 years.
Chronological greedy dispatch = exact for PV + one battery (reproduces results/validation.json for case B)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, solar_resource as R
from params import BASE
from optimize import Design
tech, costs = M.lp_inputs(BASE)
w, pv, cs = M._series("pvgis", BASE.pv_dc_ac)
YEARS = list(range(2005, 2024)); CF = {y: R.year_slice(pv, y) for y in YEARS}
ec, ed, sd = tech.bess_eta_c, tech.bess_eta_d, tech.bess_self_discharge_per_h
def sim(p, k, e, y):
    cf = CF[y]; soc = e
    for rep in range(2):
        u = 0.0; n = 0
        for h in range(8760):
            net = p * cf[h] - 100.0; s = soc * (1 - sd)
            if net >= 0: soc = s + min(net, k, (e - s) / ec) * ec
            else:
                dis = min(-net, k, s * ed); soc = s - dis / ed; u += -net - dis; n += (-net - dis) > 0.05
    return u, n
C = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
for name in ("B_pv_battery", "R_pv_battery_unserved_0.001", "R_pv_battery_unserved_0.005", "R_pv_battery_unserved_0.010", "R_pv_battery_unserved_0.030"):
    j = json.load(open(C + name + ".json")); d = j["design"]; ops = j["ops"]
    f = M.financials(BASE, Design(**d), ops)
    res = {y: sim(d["pv_mwac"], d["bess_mw"], d["bess_mwh"], y) for y in YEARS}
    u = np.array([res[y][0] for y in YEARS]); n = np.array([res[y][1] for y in YEARS])
    print("%-30s PV %4.0f, %3.0f MW / %4.0f MWh, tariff %.1f | 2009 served %.3f %% (LP %.3f %%) | 19-yr: mean served %.3f %%, worst year %.3f %% (%d), best %.3f %% ; hours short per year mean %.0f max %.0f ; years with any shortfall %d" % (
        name, d["pv_mwac"], d["bess_mw"], d["bess_mwh"], f["tariff_for_equity_hurdle"], 100 * (1 - res[2009][0] / 876000), 100 * ops["served_frac"], 100 * (1 - u.mean() / 876000), 100 * (1 - u.max() / 876000), YEARS[int(u.argmax())],
        100 * (1 - u.min() / 876000), n.mean(), n.max(), (u > 1).sum()))
