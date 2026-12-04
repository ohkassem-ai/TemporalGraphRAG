"""Dump plant-level cash-flow inputs for F_recommended (and a few other cases) via model.streams.
Only model.streams / component_costs are used; no finance.py cash-flow routine is called here."""
import sys, json, dataclasses
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
import run_study as RS
from optimize import Design
from params import BASE

CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
allc = RS.cases()
out = {}
for name in sys.argv[1:] or ['F_recommended']:
    j = json.load(open(f'{CASES}/{name}.json'))
    A = BASE.with_(**allc[name].get('over', {}))
    d = Design(**j['design'])
    s = M.streams(A, d, j['ops'])
    cc = M.component_costs(A)
    fin = dataclasses.asdict(A.fin)
    out[name] = dict(
        streams=dict(capex=s.capex, fixed_opex=s.fixed_opex, var_opex=s.var_opex,
                     sustaining={int(k): v for k, v in s.sustaining.items()},
                     energy_mwh=s.energy_mwh, h2_t=s.h2_t, h2_price=s.h2_price, other_revenue=s.other_revenue),
        fin=fin, land_levy=A.land_levy, design=j['design'], ops=j['ops'], lp_objective=j['lp_objective'],
        component_costs={k: dict(capex=v['capex'], fom=v['fom'], sustaining={int(y): a for y, a in v['sustaining'].items()}) for k, v in cc.items()},
        capex_breakdown=M.capex_breakdown(A, d), variable_costs=M.variable_costs(A),
        insurance_pct=A.insurance_pct, integration_adder=A.integration_adder,
    )
json.dump(out, open('inputs.json', 'w'), indent=1)
for name, o in out.items():
    s = o['streams']
    print(name, 'capex %.1f M  fom %.2f M  var %.2f M  energy %.0f MWh  h2 %.0f t @ %.1f USD/t  sust sum %.1f M' % (
        s['capex']/1e6, s['fixed_opex']/1e6, s['var_opex']/1e6, s['energy_mwh'], s['h2_t'], s['h2_price'], sum(s['sustaining'].values())/1e6))
    print('  fin', o['fin'], 'levy', o['land_levy'])
    print('  capex parts', {k: round(v/1e6, 1) for k, v in o['capex_breakdown'].items()})
