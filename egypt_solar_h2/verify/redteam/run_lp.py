"""Red-team full-year solves (one LP each: turbine count is fixed so optimise() does not re-solve for rounding)."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M
from params import BASE
RUNS = {
    # (2) does a Chinese-cost tower enter once surplus PV cannot be sold as hydrogen?
    'RT1_csp_china_no_h2_sales': dict(arch='CSP tower + PV + battery + H2 turbine', year=2009,
                                      over=dict(gt_units=1, h2_reserve_hours=8.0, csp_cost_mult=0.58, h2_sale_cap_t=0.0)),
    # (4) lower bound on a multi-year-firm no-hydrogen-buyer plant: same case as F_no_h2_sales, weather year 2005
    'RT2_no_h2_sales_2005': dict(arch='PV + battery + H2 turbine', year=2005,
                                 over=dict(gt_units=1, h2_reserve_hours=8.0, h2_sale_cap_t=0.0)),
    'RT3_csp_china_bess_high': dict(arch='CSP tower + PV + battery + H2 turbine', year=2009,
                                    over=dict(gt_units=1, h2_reserve_hours=8.0, csp_cost_mult=0.58, bess_energy_per_kwh=140.0,
                                              bess_power_per_kw=230.0, bess_owner_adder=0.15)),
}
for name in sys.argv[1:]:
    spec = RUNS[name]
    t0 = time.time()
    A = BASE.with_(**spec['over'])
    r = M.optimise(A, spec['arch'], spec['year'])
    out = dict(name=name, arch=spec['arch'], year=spec['year'], over=spec['over'], status=r.get('status'), seconds=round(time.time() - t0, 1))
    if 'design' in r:
        f = M.financials(A, r['design'], r['annual'])
        out.update(design=r['design'].as_dict(), ops=r['annual'], lp_objective=r['objective'],
                   tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'], capex=f['capex_total'], capex_parts=f['capex'])
        np.savez_compressed(name + '_hourly.npz', **{k: v.astype(np.float32) for k, v in r['hourly'].items()})
    json.dump(out, open(name + '.json', 'w'), indent=1, default=float)
    print(name, out.get('status'), out.get('seconds'), 's', {k: round(v, 1) for k, v in out.get('design', {}).items()}, 'tariff', out.get('tariff'), flush=True)
