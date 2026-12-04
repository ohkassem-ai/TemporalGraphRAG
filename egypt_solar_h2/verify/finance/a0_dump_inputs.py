"""Dump plant-level cash-flow inputs for F_recommended exactly as the task prescribes:
A = BASE.with_(gt_units=1, h2_reserve_hours=8.0); design/ops from results/cases/F_recommended.json;
streams from model.streams(A, Design(**design), ops). No finance.py routine is CALLED here (model imports it
only for the Streams container). Output: fin_inputs.json (my own file, read by the independent model)."""
import sys, json, dataclasses
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from optimize import Design
from params import BASE

HERE = '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance'
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
OVERS = {
    'F_recommended': dict(gt_units=1, h2_reserve_hours=8.0),
    'F_no_h2_sales': dict(gt_units=1, h2_reserve_hours=8.0, h2_sale_cap_t=0.0),
    'C_pv_battery_h2_free': {},
    'B_pv_battery': {},
    'A_pv_h2_no_battery': {},
    'D_csp_h2': {},
}
out = {}
for name, over in OVERS.items():
    j = json.load(open(f'{CASES}/{name}.json'))
    assert j['over'] == over, (name, j['over'], over)
    A = BASE.with_(**over)
    d = Design(**j['design'])
    s = M.streams(A, d, j['ops'])
    cc = M.component_costs(A)
    vc = M.variable_costs(A)
    out[name] = dict(
        capex=s.capex, fixed_opex=s.fixed_opex, var_opex=s.var_opex,
        sustaining={int(k): v for k, v in s.sustaining.items()},
        energy_mwh=s.energy_mwh, h2_t=s.h2_t, h2_price=s.h2_price, other_revenue=s.other_revenue,
        fin=dataclasses.asdict(A.fin), land_levy=A.land_levy,
        design=j['design'], ops=j['ops'], lp_objective=j['lp_objective'],
        component_costs={k: dict(capex=v['capex'], fom=v['fom'],
                                 sustaining={int(y): a for y, a in v['sustaining'].items()}) for k, v in cc.items()},
        variable_costs=vc, capex_breakdown=M.capex_breakdown(A, d),
    )
    print(name, 'capex %.2f M  fom %.3f M  var %.3f M  E %.0f MWh  H2 %.1f t @ %.2f USD/t' % (
        s.capex / 1e6, s.fixed_opex / 1e6, s.var_opex / 1e6, s.energy_mwh, s.h2_t, s.h2_price))
json.dump(out, open(f'{HERE}/fin_inputs.json', 'w'), indent=1)
