"""One re-optimisation (design year 2009) with the hydrogen-side inputs moved to the centre of the researched ranges:
electrolyser 1,500 USD/kW (floor of the recalled IEA range for Chinese units installed outside China) and hydrogen
priced against import-parity diesel 0.65 USD/L (2.17 USD/kg). Owner's 49 kWh/kg kept. Everything else = F_recommended."""
import json
import os
import sys
import time

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
over = dict(gt_units=1, h2_reserve_hours=8.0, ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)
if len(sys.argv) > 1:
    over.update(json.loads(sys.argv[1]))
tag = sys.argv[2] if len(sys.argv) > 2 else 'centred_h2'
A = BASE.with_(**over)
t0 = time.time()
r = M.optimise(A, 'PV + battery + H2 turbine', 2009)
out = dict(over=over, status=r.get('status'), seconds=round(time.time() - t0, 1))
if 'design' in r:
    f = M.financials(A, r['design'], r['annual'])
    out.update(design=r['design'].as_dict(), ops=r['annual'], lp_objective=r['objective'],
               tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'], capex=f['capex_total'], capex_split=f['capex'],
               tariff_no_h2=f['tariff_for_equity_hurdle_no_h2'])
json.dump(out, open(os.path.join(HERE, 'solve_%s.json' % tag), 'w'), indent=1, default=float)
print(json.dumps({k: v for k, v in out.items() if k not in ('ops',)}, indent=1, default=float))
if 'ops' in out:
    o = out['ops']
    print('H2 sold %.0f t  GT h %.0f  ely FLH %.0f  bess cycles %.0f  curtailed %.0f MWh' %
          (o['h2_sold_t'], o['gt_hours'], o['ely_hours_fl'], o['bess_cycles'], o['pv_curtailed_mwh']))
