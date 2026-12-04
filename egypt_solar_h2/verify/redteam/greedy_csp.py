"""Constructive upper bound: is there a PV + tower + battery plant (no hydrogen at all) that serves every hour of 2009
for less than PV + battery alone, when the tower costs 0.58 x the SAM default (Chinese level)?
Rule-based dispatch (not optimal), so any feasible design found is an upper bound on the LP optimum with CSP allowed.
Rule: PV serves load, surplus PV charges the battery; receiver heat goes to salt (defocus when full);
deficit hours: steam turbine from salt first (up to its rating), battery for the rest."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from optimize import Design
from params import BASE
mult = float(sys.argv[1]) if len(sys.argv) > 1 else 0.58
A = BASE.with_(csp_cost_mult=mult)
tech, costs = M.lp_inputs(A)
ec, ed, sd, tl = tech.bess_eta_c, tech.bess_eta_d, tech.bess_self_discharge_per_h, tech.tes_loss_per_h
def sim(prof, PV, P, E, FLD, TES, PB, passes=2, order='csp_first'):
    shp = np.broadcast(PV, P, E, FLD, TES, PB).shape
    PV, P, E, FLD, TES, PB = [np.broadcast_to(np.asarray(x, float), shp) for x in (PV, P, E, FLD, TES, PB)]
    soc = 0.5 * E.copy(); tes = 0.5 * TES.copy()
    for _ in range(passes):
        ue = np.zeros(shp); csp_e = np.zeros(shp)
        for t in range(len(prof.load)):
            soc = soc * (1 - sd); tes = tes * (1 - tl)
            tes = np.minimum(tes + FLD * prof.csp_q[t], TES)
            net = PV * prof.pv_cf[t] - prof.load[t]
            if net.max() > 0:
                c = np.minimum(np.minimum(np.maximum(net, 0), P), (E - soc) / ec); soc = soc + c * ec
            D = np.maximum(-net, 0)
            if D.max() > 0:
                eff = prof.pb_eff[t]
                if order == 'csp_first':
                    q = np.minimum(np.minimum(D / eff, PB), tes); tes = tes - q; D = D - q * eff; csp_e += q * eff
                    dch = np.minimum(np.minimum(D, P), soc * ed); soc = soc - dch / ed; D = D - dch
                else:
                    dch = np.minimum(np.minimum(D, P), soc * ed); soc = soc - dch / ed; D = D - dch
                    q = np.minimum(np.minimum(D / eff, PB), tes); tes = tes - q; D = D - q * eff; csp_e += q * eff
            ue += D
    return ue, csp_e
def cost(PV, P, E, FLD, TES, PB, csp_e):
    c = costs.cap
    return (c['pv_mwac'] * PV + c['bess_mw'] * P + c['bess_mwh'] * E + c['csp_field_mwt'] * FLD + c['tes_mwht'] * TES + c['pb_mwt'] * PB + costs.pb_vom * csp_e)
prof = M.profiles(A, 2009)
t0 = time.time()
pv = np.arange(150.0, 851.0, 50.0); e = np.array([0.0, 300, 600, 900, 1200, 1500, 1800]); ph = np.array([4.0, 8.0])
fld = np.array([0.0, 200, 350, 500, 650, 800, 1000]); tesh = np.array([8.0, 12.0, 16.0, 24.0]); pbe = np.array([0.0, 40, 60, 80, 100])
G = np.meshgrid(pv, e, ph, fld, tesh, pbe, indexing='ij')
PVg, Eg, PHg, Fg, THg, PBEg = [g.ravel() for g in G]
keep = ~(((Fg == 0) ^ (PBEg == 0))) & ~((PBEg == 0) & (THg != 8.0))      # tower present with all its parts, or absent
PVg, Eg, PHg, Fg, THg, PBEg = [g[keep] for g in (PVg, Eg, PHg, Fg, THg, PBEg)]
Pg = np.where(Eg > 0, np.maximum(Eg / PHg, 100.0 - PBEg + 1e-9), 0.0)
Pg = np.minimum(Pg, Eg / 2.0)                # battery duration window >= 2 h
PBt = PBEg / 0.375; TESg = THg * PBt
best = {}
for order in ('csp_first', 'batt_first'):
    ue, ce = sim(prof, PVg, Pg, Eg, Fg, TESg, PBt, order=order)
    c = cost(PVg, Pg, Eg, Fg, TESg, PBt, ce)
    feas = ue < 1.0
    for lab, m in (('with tower', feas & (Fg > 0)), ('PV + battery only', feas & (Fg == 0))):
        if m.any():
            i = np.argmin(np.where(m, c, np.inf))
            best[(order, lab)] = (c[i] / 876000, PVg[i], Pg[i], Eg[i], Fg[i], TESg[i], PBt[i], ce[i])
            print(f'[x{mult}] {order:10s} {lab:18s}: LP-cost {c[i]/876000:6.1f} USD/MWh  PV {PVg[i]:.0f}  batt {Pg[i]:.0f} MW/{Eg[i]:.0f} MWh  field {Fg[i]:.0f} MWt  TES {TESg[i]:.0f} MWht  PB {PBt[i]:.0f} MWt ({PBt[i]*0.375:.0f} MWe)  CSP energy {ce[i]/1e3:.0f} GWh')
print('grid %.0f s, %d designs' % (time.time() - t0, len(PVg)))
# refine around the best tower design
k = min((k for k in best if k[1] == 'with tower'), key=lambda k: best[k][0])
_, PV0, P0, E0, F0, T0, B0, _ = best[k]
G = np.meshgrid(PV0 + np.arange(-40, 41, 20.0), np.maximum(E0 + np.arange(-200, 201, 100.0), 0), F0 + np.arange(-100, 101, 50.0), T0 * np.array([0.8, 1.0, 1.25]), B0 + np.array([-25.0, 0, 25.0]), indexing='ij')
PVg, Eg, Fg, TESg, PBt = [g.ravel() for g in G]
Pg = np.minimum(np.maximum(P0, 100.0 - PBt * 0.375), np.maximum(Eg / 2.0, 0.0))
ue, ce = sim(prof, PVg, Pg, Eg, Fg, TESg, PBt, order=k[0]); c = cost(PVg, Pg, Eg, Fg, TESg, PBt, ce)
i = np.argmin(np.where(ue < 1.0, c, np.inf))
d = Design(pv_mwac=float(PVg[i]), bess_mw=float(Pg[i]), bess_mwh=float(Eg[i]), csp_field_mwt=float(Fg[i]), tes_mwht=float(TESg[i]), pb_mwt=float(PBt[i]))
ops = dict(load_mwh=876000.0, unserved_mwh=0.0, gt_mwh=0.0, csp_e_mwh=float(ce[i]), ely_mwh=0.0, h2_sold_t=0.0)
f = M.financials(A, d, ops)
print(f'refined [{k[0]}]: PV {PVg[i]:.0f}, battery {Pg[i]:.0f} MW / {Eg[i]:.0f} MWh, field {Fg[i]:.0f} MWt, TES {TESg[i]:.0f} MWht, PB {PBt[i]:.0f} MWt -> tariff {f["tariff_for_equity_hurdle"]:.1f} USD/MWh, capex {f["capex_total"]/1e6:.0f} M, CSP {ce[i]/1e3:.0f} GWh/yr')
json.dump(dict(mult=mult, design=d.as_dict(), tariff=f['tariff_for_equity_hurdle'], capex=f['capex_total'], csp_gwh=float(ce[i]) / 1e3, rule=k[0]), open(f'greedy_csp_x{mult}.json', 'w'), indent=1)
# is that design firm on the other weather years (per-year)?
short = {}
for y in range(2005, 2024):
    u, _ = sim(M.profiles(A, y), d.pv_mwac, d.bess_mw, d.bess_mwh, d.csp_field_mwt, d.tes_mwht, d.pb_mwt, order=k[0])
    if float(u) > 0.5: short[y] = round(float(u))
print('same design on 2005-2023, unserved MWh by year (rule-based):', short)
