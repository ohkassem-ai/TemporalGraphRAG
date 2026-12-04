"""Exact feasibility check of PV + battery firmness by greedy dispatch (charge on surplus, discharge on deficit),
per year (cyclic start state = end state, like the LP) and as one continuous 19-year run.
Then: least-cost PV + battery that is firm in all 19 years, costed with the LP's own coefficients and model.financials."""
import sys, json, math, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from optimize import Design
from params import BASE
A = BASE
tech, costs = M.lp_inputs(A)
YEARS = list(range(2005, 2024))
src = sys.argv[1] if len(sys.argv) > 1 else 'pvgis'
cf = {y: M.profiles(A, y, src).pv_cf for y in YEARS}
cf_all = np.concatenate([cf[y] for y in YEARS])
ec, ed, sd = tech.bess_eta_c, tech.bess_eta_d, tech.bess_self_discharge_per_h

def run(pvcf, PV, P, E, load=100.0, soc0=None, passes=1):
    """Vectorised over arrays PV, P, E (same shape). Returns unserved MWh per design, and hours short."""
    PV, P, E = np.broadcast_arrays(np.asarray(PV, float), np.asarray(P, float), np.asarray(E, float))
    soc = (0.5 * E).copy() if soc0 is None else soc0.copy()
    for _ in range(passes):
        ue = np.zeros(PV.shape); hrs = np.zeros(PV.shape)
        for t in range(len(pvcf)):
            soc = soc * (1 - sd)
            net = PV * pvcf[t] - load
            c = np.minimum(np.minimum(np.maximum(net, 0), P), (E - soc) / ec)
            dch = np.minimum(np.minimum(np.maximum(-net, 0), P), soc * ed)
            soc = soc + c * ec - dch / ed
            short = np.maximum(-net, 0) - dch
            ue += short; hrs += short > 0.05
    return ue, hrs, soc

# 1) reproduce the LP validation of B and C (per-year, cyclic)
for name in ('B_pv_battery', 'C_pv_battery_h2_free', 'F_recommended'):
    d = json.load(open('snapshot_cases/' + name + '.json'))['design']
    row = []
    for y in YEARS:
        ue, hrs, _ = run(cf[y], d['pv_mwac'], d['bess_mw'], d['bess_mwh'], passes=2)
        row.append((y, float(ue), int(hrs)))
    uec, hrsc, _ = run(cf_all, d['pv_mwac'], d['bess_mw'], d['bess_mwh'])
    print(f"{name} [{src}] PV+battery alone (electrolyser off, no turbine): per-year unserved MWh:", {y: round(u) for y, u, h in row if u > 0.5},
          '| years short', sum(u > 0.5 for _, u, _ in row), '| continuous 19-yr run: unserved %.0f MWh, %d h' % (float(uec), int(hrsc)))

# 2) least-cost PV + battery firm over the continuous 19-year record
t0 = time.time()
best = None
pv_grid = np.arange(560.0, 1001.0, 20.0)
p_grid = np.array([300.0, 350.0, 400.0, 450.0, 500.0, 550.0, 600.0, 700.0])
e_grid = np.arange(1500.0, 3601.0, 25.0)
PVg, Pg, Eg = np.meshgrid(pv_grid, p_grid, e_grid, indexing='ij')
ok = (Eg >= tech.bess_min_hours * Pg) & (Eg <= tech.bess_max_hours * Pg)
ue, hrs, _ = run(cf_all, PVg, Pg, Eg)
cost = costs.cap['pv_mwac'] * PVg + costs.cap['bess_mw'] * Pg + costs.cap['bess_mwh'] * Eg
feas = ok & (ue < 1.0)
i = np.argmin(np.where(feas, cost, np.inf))
PVb, Pb, Eb = PVg.flat[i], Pg.flat[i], Eg.flat[i]
print('grid search %.0f s: least-cost 19-year-firm PV+battery [%s]: PV %.0f MWac, battery %.0f MW / %.0f MWh, LP-cost %.1f USD/MWh' % (time.time() - t0, src, PVb, Pb, Eb, cost.flat[i] / 876000))
# refine P and E around the optimum
pv2 = np.arange(PVb - 20, PVb + 21, 5.0); p2 = np.arange(max(Pb - 50, 250), Pb + 51, 10.0); e2 = np.arange(Eb - 50, Eb + 51, 5.0)
PVg, Pg, Eg = np.meshgrid(pv2, p2, e2, indexing='ij')
ue, hrs, _ = run(cf_all, PVg, Pg, Eg)
cost = costs.cap['pv_mwac'] * PVg + costs.cap['bess_mw'] * Pg + costs.cap['bess_mwh'] * Eg
i = np.argmin(np.where(ue < 1.0, cost, np.inf)); PVb, Pb, Eb = PVg.flat[i], Pg.flat[i], Eg.flat[i]
d = Design(pv_mwac=float(PVb), bess_mw=float(Pb), bess_mwh=float(Eb))
ops = dict(load_mwh=876000.0, unserved_mwh=0.0, gt_mwh=0.0, csp_e_mwh=0.0, ely_mwh=0.0, h2_sold_t=0.0)
f = M.financials(A, d, ops)
dB = json.load(open('snapshot_cases/B_pv_battery.json'))['design']
print('refined: PV %.0f MWac, battery %.0f MW / %.0f MWh -> tariff %.1f USD/MWh, capex %.0f M  (2009-only design B: PV %.0f, %.0f MW / %.0f MWh, 142.7)' % (
    PVb, Pb, Eb, f['tariff_for_equity_hurdle'], f['capex_total'] / 1e6, dB['pv_mwac'], dB['bess_mw'], dB['bess_mwh']))
json.dump(dict(source=src, pv_mwac=float(PVb), bess_mw=float(Pb), bess_mwh=float(Eb), tariff=f['tariff_for_equity_hurdle'], capex=f['capex_total']), open(f'greedy_pvb_{src}.json', 'w'))

# 3) how much extra battery makes design C (PV 665) firm in all 19 years without any turbine?
dC = json.load(open('snapshot_cases/C_pv_battery_h2_free.json'))['design']
e3 = np.arange(dC['bess_mwh'], dC['bess_mwh'] + 801, 10.0)
ue, hrs, _ = run(cf_all, dC['pv_mwac'], dC['bess_mw'], e3)
k = int(np.argmax(ue < 1.0)) if (ue < 1.0).any() else None
if k is not None:
    extra = e3[k] - dC['bess_mwh']
    print('design C made 19-year firm [%s] by adding %.0f MWh of battery (%.1f %%): +%.2f M USD/yr = +%.1f USD/MWh (before the 2 %% levy), +%.0f M USD capex' % (
        src, extra, 100 * extra / dC['bess_mwh'], extra * costs.cap['bess_mwh'] / 1e6, extra * costs.cap['bess_mwh'] / 876000, extra * 124630 / 1e6))
else:
    print('design C: not firm even with +800 MWh [%s]; unserved at +800: %.0f' % (src, ue[-1]))
