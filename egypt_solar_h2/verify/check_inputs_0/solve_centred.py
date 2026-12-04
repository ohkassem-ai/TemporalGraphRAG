"""One LP re-optimisation (design year 2009) to reproduce the reviewer's 'centred hydrogen inputs' case independently:
electrolyser 1,500 USD/kW and diesel 0.65 USD/L (H2 2.17 USD/kg); everything else = F_recommended."""
import json, os, sys, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
HERE = os.path.dirname(os.path.abspath(__file__))
over = dict(gt_units=1, h2_reserve_hours=8.0, ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)
A = BASE.with_(**over)
t0 = time.time()
r = M.optimise(A, 'PV + battery + H2 turbine', 2009)
out = dict(over=over, status=r.get('status'), seconds=round(time.time() - t0, 1))
if 'design' in r:
    f = M.financials(A, r['design'], r['annual'])
    out.update(design=r['design'].as_dict(), ops=r['annual'], lp_objective=r['objective'],
               tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'], capex=f['capex_total'], capex_split=f['capex'],
               tariff_no_h2=f['tariff_for_equity_hurdle_no_h2'])
    h = r['hourly']
    out['hs_min'] = float(h['hs'].min()); out['hs_max'] = float(h['hs'].max())
json.dump(out, open(os.path.join(HERE, 'solve_centred.json'), 'w'), indent=1, default=float)
print(json.dumps({k: v for k, v in out.items() if k != 'ops'}, indent=1, default=float))
if 'ops' in out:
    o = out['ops']
    print('H2 sold %.0f t  GT h %.0f  GT MWh %.0f  ely FLH %.0f  served %.5f' % (o['h2_sold_t'], o['gt_hours'], o['gt_mwh'], o['ely_hours_fl'], o['served_frac']))
