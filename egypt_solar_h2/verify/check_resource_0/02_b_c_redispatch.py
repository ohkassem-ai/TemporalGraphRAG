"""Verifier check 2: re-dispatch the stored 2009 designs that have no turbine (B, C, firmness ladder) on all 19
years with my own chronological simulation and compare with results/validation.json."""
import json
import numpy as np
from simcore import *
from optimize import Design
S = '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_resource_0/snapshot/'
val = json.load(open(S + 'validation.json'))
V = {(r['case'], r['year']): r for r in val if r['source'] == 'pvgis'}
for name in ("B_pv_battery", "C_pv_battery_h2_free", "R_pv_battery_unserved_0.001", "R_pv_battery_unserved_0.005",
             "R_pv_battery_unserved_0.010", "R_pv_battery_unserved_0.030"):
    j = json.load(open(S + name + '.json')); d = j['design']
    A = BASE.with_(**j.get('over', {}))
    f = M.financials(A, Design(**d), j['ops'])
    res = {y: run_year(d['pv_mwac'], d['bess_mw'], d['bess_mwh'], CF[y]) for y in YEARS}
    u = np.array([res[y][0][0] for y in YEARS]); n = np.array([res[y][1][0] for y in YEARS])
    print(f"\n{name}: PV {d['pv_mwac']:.0f} MWac, battery {d['bess_mw']:.0f} MW / {d['bess_mwh']:.0f} MWh, ely {d['ely_mw']:.0f} MW, GT {d['gt_mw_iso']:.0f}; "
          f"tariff {f['tariff_for_equity_hurdle']:.1f}, capex {f['capex_total']/1e6:.0f} M; LP served in 2009 {100*j['ops']['served_frac']:.3f} %")
    print(f"   19-yr: years short {(u > 1).sum()}, total {u.sum():.0f} MWh / {n.sum():.0f} h, mean served {100*(1-u.mean()/876000):.3f} %, "
          f"worst year {YEARS[int(u.argmax())]} {100*(1-u.max()/876000):.3f} %, my 2009 unserved {u[YEARS.index(2009)]:.1f} MWh")
    for k, y in enumerate(YEARS):
        if u[k] > 1 and name[0] in "BC":
            v = V.get((name, y))
            print(f"     {y}: mine {u[k]:7.1f} MWh / {n[k]:3.0f} h   stored LP re-dispatch " + (f"{v['unserved_mwh']:7.1f} MWh / {v['hours_short']:3.0f} h" if v and 'unserved_mwh' in v else "n/a"))
    if name[0] in "BC":
        extra = [y for y in YEARS if V.get((name, y), {}).get('unserved_mwh', 0) > 1 and u[YEARS.index(y)] <= 1]
        print("     years short in stored validation but not in mine:", extra)
