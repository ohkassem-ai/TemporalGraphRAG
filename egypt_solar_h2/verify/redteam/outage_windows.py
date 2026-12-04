"""Forced-outage stress on the recommended plant: small reliability LPs (same optimize.solve_design, fixed design)
on 14-day windows around the hardest weather events. Not full-year solves (336 h each, cyclic window)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, optimize as O, run_study as RS
from params import BASE
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
A = BASE.with_(**RS.cases()[name].get('over', {}))
d0 = json.load(open('snapshot_cases/' + name + '.json'))['design']
tech0, costs = M.lp_inputs(A)
WIN = {'2009 May (design event)': (2009, 118), '2019 Oct': (2019, 281), '2005 Jan': (2005, 13), '2013 Jan': (2013, 20), '2008 Jan': (2008, 13),
       '2016 Mar': (2016, 67), '2022 Jan': (2022, 1), '2009 Jul (ordinary fortnight)': (2009, 185)}
def window(year, doy0, days=14):
    p = M.profiles(A, year); sl = slice(doy0 * 24, (doy0 + days) * 24)
    return O.Profiles(**{f: getattr(p, f)[sl] for f in ('pv_cf', 'csp_q', 't_amb', 'load', 'gt_avail', 'pb_eff')})
def run(prof, scale=None, reserve=0.0):
    d = dict(d0)
    for k, v in (scale or {}).items():
        d[k] = d0[k] * v
    tech = replace(tech0, h2_reserve_hours=reserve)
    r = O.solve_design(prof, tech, costs, fixed=d, objective='reliability')
    if 'hourly' not in r:
        return None
    h = r['hourly']
    return dict(ue=float(h['ue'].sum()), hrs=int((h['ue'] > 0.05).sum()), maxue=float(h['ue'].max()), gt=float(h['gt'].sum()), h2=float(h['hx'].sum()))
SC = [('as validated (reserve usable)', {}, 0.0),
      ('8 h reserve kept untouched', {}, 8.0),
      ('turbine fails to start', {'gt_mw_iso': 0.0}, 0.0),
      ('battery energy -5 %', {'bess_mwh': 0.95}, 0.0),
      ('battery energy -10 %', {'bess_mwh': 0.90}, 0.0),
      ('battery energy -20 %', {'bess_mwh': 0.80}, 0.0),
      ('PV -5 % (inverters / soiling)', {'pv_mwac': 0.95}, 0.0),
      ('PV -10 %', {'pv_mwac': 0.90}, 0.0),
      ('PV -5 % and battery -5 %', {'pv_mwac': 0.95, 'bess_mwh': 0.95}, 0.0),
      ('battery -10 % and turbine out', {'bess_mwh': 0.90, 'gt_mw_iso': 0.0}, 0.0)]
out = {}
print(f'{name}: PV {d0["pv_mwac"]:.0f}, battery {d0["bess_mw"]:.0f} MW / {d0["bess_mwh"]:.0f} MWh, ely {d0["ely_mw"]:.0f}, store {d0["h2_store_t"]:.1f} t, GT {d0["gt_mw_iso"]:.0f}')
print('unserved MWh / hours short / max MW short / turbine MWh / H2 sold t  in each 14-day window')
for wn, (y, d) in WIN.items():
    prof = window(y, d)
    print('==', wn)
    base_h2 = None
    for lab, sc, res in SC:
        r = run(prof, sc, res)
        if r is None:
            print(f'   {lab:32s} LP failed'); continue
        if base_h2 is None: base_h2 = r['h2']
        out[f'{wn}|{lab}'] = r
        print(f"   {lab:32s} unserved {r['ue']:7.0f} MWh  {r['hrs']:3d} h  max {r['maxue']:5.1f} MW | GT {r['gt']:6.0f} MWh | H2 sold {r['h2']:6.0f} t ({r['h2'] - base_h2:+.0f})")
json.dump(out, open(f'outage_windows_{name}.json', 'w'), indent=1)
