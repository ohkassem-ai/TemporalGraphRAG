"""Red-team: compute financials of every finished case with model.financials (read-only)."""
import sys, json, glob, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, run_study as RS
from optimize import Design
from params import BASE
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
allc = RS.cases()
rows = {}
for f in sorted(glob.glob(os.path.join(CASES, '*.json'))):
    j = json.load(open(f))
    if 'design' not in j: 
        print('NO DESIGN', f, j.get('status')); continue
    name = j['name']
    A = BASE.with_(**allc[name].get('over', {}))
    fin = M.financials(A, Design(**j['design']), j['ops'])
    d, o = j['design'], j['ops']
    rows[name] = dict(design=d, ops=o, tariff=fin['tariff_for_equity_hurdle'], tariff_no_h2=fin['tariff_for_equity_hurdle_no_h2'],
                      lcoe=fin['lcoe'], lcoe_no_h2=fin['lcoe_no_h2_credit'], capex=fin['capex_total'], capex_parts=fin['capex'],
                      h2_rev=fin['h2_revenue_y1'], fom=fin['fixed_opex_y1'], var=fin['var_opex_y1'],
                      at_tariff={k: dict(eq=v['equity_irr'], pr=v['project_irr'], dscr=v['min_dscr']) for k, v in fin['at_tariff'].items()},
                      at_hurdle=dict(pr=fin['at_hurdle']['project_irr'], dscr=fin['at_hurdle']['min_dscr']),
                      lp_obj_per_mwh=j['lp_objective'] / o['load_mwh'], over=j['over'], arch=j['arch'])
    print(f"{name:30s} PV {d['pv_mwac']:6.0f} B {d['bess_mw']:5.0f}/{d['bess_mwh']:6.0f} ELY {d['ely_mw']:5.0f} ST {d['h2_store_t']:6.1f} GT {d['gt_mw_iso']:4.0f} "
          f"CSP {d['csp_field_mwt']:5.0f}/{d['tes_mwht']:6.0f}/{d['pb_mwt']:4.0f} | tariff {fin['tariff_for_equity_hurdle']:6.1f} noH2 {fin['tariff_for_equity_hurdle_no_h2']:6.1f} "
          f"lcoe {fin['lcoe']:6.1f} capex {fin['capex_total']/1e6:6.0f} | H2 sold {o['h2_sold_t']:6.0f} GT {o['gt_mwh']:7.0f} MWh {o['gt_hours']:5.0f}h ELYh {o['ely_hours_fl']:5.0f} cyc {o['bess_cycles']:4.0f} curt {o['pv_curtailed_mwh']/max(o['pv_avail_mwh'],1):.3f} lpobj {j['lp_objective']/o['load_mwh']:6.1f}")
json.dump(rows, open('fin_all.json', 'w'), indent=1, default=float)
