"""Local search (coordinate moves) on the rule-based PV + tower + battery plant; feasibility = every hour of every one of the 19 years served."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from optimize import Design
from params import BASE
import importlib.util
mult = float(sys.argv[1]); sys.argv = [sys.argv[0]]
A = BASE.with_(csp_cost_mult=mult)
tech, costs = M.lp_inputs(A)
ec, ed, sd, tl = tech.bess_eta_c, tech.bess_eta_d, tech.bess_self_discharge_per_h, tech.tes_loss_per_h
YEARS = list(range(2005, 2024))
P = [M.profiles(A, y) for y in YEARS]
cf = np.concatenate([p.pv_cf for p in P]); cq = np.concatenate([p.csp_q for p in P]); pe = np.concatenate([p.pb_eff for p in P])
def sim(X, order):
    PV, Pw, E, FLD, TES, PB = [X[:, j] for j in range(6)]
    soc = 0.5 * E.copy(); tes = 0.5 * TES.copy(); ue = np.zeros(len(X)); ce = np.zeros(len(X))
    for t in range(len(cf)):
        soc *= (1 - sd); tes *= (1 - tl)
        tes = np.minimum(tes + FLD * cq[t], TES)
        net = PV * cf[t] - 100.0
        c = np.minimum(np.minimum(np.maximum(net, 0), Pw), (E - soc) / ec); soc += c * ec
        D = np.maximum(-net, 0)
        if order == 'batt_first':
            dch = np.minimum(np.minimum(D, Pw), soc * ed); soc -= dch / ed; D = D - dch
            q = np.minimum(np.minimum(D / pe[t], PB), tes); tes -= q; D = D - q * pe[t]; ce += q * pe[t]
        else:
            q = np.minimum(np.minimum(D / pe[t], PB), tes); tes -= q; D = D - q * pe[t]; ce += q * pe[t]
            dch = np.minimum(np.minimum(D, Pw), soc * ed); soc -= dch / ed; D = D - dch
        ue += D
    return ue, ce / len(YEARS)
def cost(X, ce):
    c = costs.cap
    return X[:, 0] * c['pv_mwac'] + X[:, 1] * c['bess_mw'] + X[:, 2] * c['bess_mwh'] + X[:, 3] * c['csp_field_mwt'] + X[:, 4] * c['tes_mwht'] + X[:, 5] * c['pb_mwt'] + costs.pb_vom * ce
x = np.array([480.0, 450.0, 1600.0, 100.0, 8000.0, 267.0]); order = 'batt_first'
steps = np.array([40.0, 50.0, 200.0, 50.0, 1000.0, 27.0])
ue, ce = sim(x[None, :], order); best = float(cost(x[None, :], ce)[0]) if ue[0] < 1 else np.inf
print('start', x, 'unserved over 19 years %.0f MWh' % ue[0], 'cost/MWh', best / 876000)
t0 = time.time()
for it in range(8):
    cand = [x]
    for j in range(6):
        for s in (-2, -1, 1, 2):
            y = x.copy(); y[j] = max(y[j] + s * steps[j], 0.0); cand.append(y)
    for j in range(6):
        for k in range(j + 1, 6):
            for sj, sk in ((1, -1), (-1, 1), (-1, -1)):
                y = x.copy(); y[j] = max(y[j] + sj * steps[j], 0); y[k] = max(y[k] + sk * steps[k], 0); cand.append(y)
    Xc = np.array(cand); Xc[:, 1] = np.minimum(Xc[:, 1], Xc[:, 2] / 2.0)
    ue, ce = sim(Xc, order); c = np.where(ue < 1.0, cost(Xc, ce), np.inf)
    i = int(np.argmin(c))
    if c[i] < best - 1e3:
        best, x = float(c[i]), Xc[i].copy()
    else:
        steps = steps / 2.0
    print(f'it {it}: cost {best/876000:.2f} USD/MWh  x = {np.round(x, 0)}  ({time.time()-t0:.0f} s)', flush=True)
d = Design(pv_mwac=x[0], bess_mw=x[1], bess_mwh=x[2], csp_field_mwt=x[3], tes_mwht=x[4], pb_mwt=x[5])
ue, ce = sim(x[None, :], order)
f = M.financials(A, d, dict(load_mwh=876000.0, unserved_mwh=0.0, gt_mwh=0.0, csp_e_mwh=float(ce[0]), ely_mwh=0.0, h2_sold_t=0.0))
print(f'[x{mult}] 19-year-firm PV + tower + battery (rule-based, no hydrogen): tariff {f["tariff_for_equity_hurdle"]:.1f} USD/MWh, capex {f["capex_total"]/1e6:.0f} M, CSP {ce[0]/1e3:.1f} GWh/yr; capex parts', {k: round(v/1e6) for k, v in f['capex'].items() if v > 0})
json.dump(dict(mult=mult, design=d.as_dict(), tariff=f['tariff_for_equity_hurdle'], capex=f['capex_total'], csp_gwh=float(ce[0]) / 1e3), open(f'greedy_csp_refined_x{mult}.json', 'w'), indent=1)
