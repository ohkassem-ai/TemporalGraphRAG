"""Lens 'resource': cheapest PV + battery-only plant that serves 100 MW in every hour of all 19 weather years.

No LP: with PV and one battery only, 'charge whenever there is surplus, discharge whenever there is a deficit'
minimises unserved energy, so a chronological simulation decides feasibility exactly (same battery equations,
efficiencies, self-discharge, shared PCS limit and yearly-cyclic state of charge as optimize.py). A grid of
designs is simulated at once; costs are the model's own annualised unit costs and tariffs come from
model.financials()."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, solar_resource as R
from params import BASE
from optimize import Design
tech, costs = M.lp_inputs(BASE)
w, pv, cs = M._series("pvgis", BASE.pv_dc_ac)
YEARS = list(range(2005, 2024))
CF = {y: R.year_slice(pv, y) for y in YEARS}
ec, ed, sd = tech.bess_eta_c, tech.bess_eta_d, tech.bess_self_discharge_per_h

PV = np.arange(480.0, 1301.0, 20.0)
MW = np.array([110, 150, 200, 250, 300, 350, 400, 450, 500, 550, 600, 700], float)
MWH = np.arange(1300.0, 4401.0, 50.0)
P, K, E = [a.ravel() for a in np.meshgrid(PV, MW, MWH, indexing="ij")]
ok = (E >= tech.bess_min_hours * K) & (E <= tech.bess_max_hours * K)
P, K, E = P[ok], K[ok], E[ok]
print("designs simulated:", len(P), flush=True)
ue = {}; hrs = {}
t0 = time.time()
for y in YEARS:
    cf = CF[y]
    soc = E.copy()
    for rep in range(2):
        u = np.zeros(len(P)); nh = np.zeros(len(P))
        for h in range(8760):
            net = P * cf[h] - 100.0
            s = soc * (1 - sd)
            if cf[h] > 0 and net.max() > 0:
                ch = np.minimum(np.minimum(np.maximum(net, 0.0), K), (E - s) / ec)
            else:
                ch = 0.0
            need = np.maximum(-net, 0.0)
            dis = np.minimum(np.minimum(need, K), s * ed)
            soc = s + ch * ec - dis / ed
            short = need - dis
            u += short; nh += short > 0.05
    ue[y] = u; hrs[y] = nh
    print(y, "done %.0f s" % (time.time() - t0), flush=True)
U = np.array([ue[y] for y in YEARS]); H = np.array([hrs[y] for y in YEARS])
ann = costs.cap["pv_mwac"] * P + costs.cap["bess_mw"] * K + costs.cap["bess_mwh"] * E
np.savez_compressed("/home/user/TemporalGraphRAG/egypt_solar_h2/verify/resource/09_grid.npz", P=P, K=K, E=E, U=U, H=H, ann=ann)

def tariff(i):
    d = Design(pv_mwac=float(P[i]), bess_mw=float(K[i]), bess_mwh=float(E[i]))
    ops = dict(load_mwh=876000.0, unserved_mwh=0.0, gt_mwh=0.0, csp_e_mwh=0.0, ely_mwh=0.0, h2_sold_t=0.0)
    f = M.financials(BASE, d, ops)
    return f["tariff_for_equity_hurdle"], f["capex_total"] / 1e6

def best(mask, label):
    idx = np.where(mask)[0]
    if not len(idx):
        print(label, ": no feasible design in grid"); return None
    i = idx[np.argmin(ann[idx])]
    t, c = tariff(i)
    worst = U[:, i].max(); wy = YEARS[int(U[:, i].argmax())]
    print(f"{label}: PV {P[i]:.0f} MWac, battery {K[i]:.0f} MW / {E[i]:.0f} MWh ({E[i]/K[i]:.1f} h); annual cost {ann[i]/1e6:.1f} M; tariff {t:.1f}; capex {c:.0f} M; "
          f"19-yr worst-year unserved {worst:.0f} MWh ({wy}), years short {(U[:, i] > 1).sum()}, min served {100*(1-worst/876000):.3f} %")
    return i

tol = 1.0     # MWh per year
iy = {y: k for k, y in enumerate(YEARS)}
i09 = best(U[iy[2009]] <= tol, "cheapest design firm in 2009 only (grid; LP gave 830 / 524 / 1791, tariff 142.7)")
i19 = best(U[iy[2019]] <= tol, "cheapest design firm in 2019 only (LP gave 563 / 259 / 3112, tariff 137.3)")
i05 = best(U[iy[2005]] <= tol, "cheapest design firm in 2005 only (LP gave 434 / 275 / 3295, tariff 128.6)")
iall = best((U <= tol).all(0), "cheapest design firm in ALL 19 years")
for y in YEARS:
    j = np.where(U[iy[y]] <= tol)[0]; k = j[np.argmin(ann[j])]
    print(f"   single-year optimum {y}: PV {P[k]:.0f}, {K[k]:.0f} MW / {E[k]:.0f} MWh, annual cost {ann[k]/1e6:6.1f} M, tariff {tariff(k)[0]:6.1f}")
# the stored 2009 LP design on all years (nearest: evaluate exactly)
b = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/B_pv_battery.json'))["design"]
def sim_one(p, k, e):
    res = {}
    for y in YEARS:
        cf = CF[y]; soc = e
        for rep in range(2):
            u = 0.0; n = 0
            for h in range(8760):
                net = p * cf[h] - 100.0; s = soc * (1 - sd)
                if net >= 0:
                    soc = s + min(net, k, (e - s) / ec) * ec
                else:
                    dis = min(-net, k, s * ed); soc = s - dis / ed
                    if -net - dis > 0.05: n += 1
                    u += -net - dis
        res[y] = (u, n)
    return res
r = sim_one(b["pv_mwac"], b["bess_mw"], b["bess_mwh"])
print("stored 2009 LP design (PV %.0f, %.0f MW / %.0f MWh) by chronological simulation: " % (b["pv_mwac"], b["bess_mw"], b["bess_mwh"]) + ", ".join(f"{y}: {u:.0f} MWh/{n} h" for y, (u, n) in r.items() if u > 1))
print("   (results/validation.json LP re-dispatch says: 2005 682 MWh/8 h, 2008 217/3, 2013 154/2, 2019 827/9, 2022 155/2)")
# firmness ladder over 19 years: cheapest design meeting a served-fraction target in EVERY year, and on 19-yr average
for tgt in (1.0, 0.9999, 0.999, 0.995):
    lim = (1 - tgt) * 876000.0 + (tol if tgt == 1.0 else 0)
    best((U <= lim).all(0), f"served >= {100*tgt:.2f} % in every year")
