"""Condense results.json + lp_hourly_flags.json + compare_validation.json into summary.json (key numbers only)."""
import json
from common import HERE
r = json.load(open(HERE + '/results.json'))
flags = json.load(open(HERE + '/lp_hourly_flags.json'))
cmpv = json.load(open(HERE + '/compare_validation.json'))
out = {}
for nm in ('F_recommended', 'C_pv_battery_h2_free'):
    c = r[nm]
    rows = []
    for k, p in c['policies'].items():
        a, fa, m = p['y2009']['ops'], p['y2009']['fin'], p['avg_2005_2023']
        b, fb = m['ops'], m['fin']
        rows.append(dict(
            policy=k, label=p['label'],
            y2009=dict(served_frac=a['served_frac'], unserved_mwh=a['unserved_mwh'], hours_short=a['hours_short'], max_unserved_mw=a['max_unserved_mw'],
                       h2_prod_t=a['h2_prod_t'], h2_sold_t=a['h2_sold_t'], h2_sold_vs_lp=p['y2009']['h2_sold_vs_lp'],
                       gt_mwh=a['gt_mwh'], gt_hours=a['gt_hours'], gt_starts=a['gt_starts'], pv_curtailed_gwh=round(a['pv_curtailed_mwh'] / 1e3, 1),
                       bess_cycles_net=a['bess_cycles_net'], soc_min_frac=a['soc_min_frac'], hours_soc_below_5pct=a['hours_soc_below_5pct'],
                       ely_hours_idle=a.get('ely_hours_idle'), ely_hours_part_load=a.get('ely_hours_part'),
                       ely_hours_ramping_gt_10pct=a.get('ely_hours_ramping_10pct'), ely_starts=a.get('ely_starts'),
                       tariff=fa['tariff_for_14pct_equity'], delta_tariff_vs_lp=fa['delta_tariff_vs_lp'], lcoe=fa['lcoe_at_wacc'],
                       equity_irr_at_lp_tariff=fa['equity_irr_at_lp_tariff']),
            avg_2005_2023=dict(served_frac=b['served_frac'], unserved_mwh=b['unserved_mwh'], hours_short=b['hours_short'],
                               years_with_unserved=m['years_with_unserved'], worst_year=m['worst_year'], worst_year_unserved_mwh=m['worst_year_unserved_mwh'],
                               h2_sold_t=b['h2_sold_t'], gt_mwh=b['gt_mwh'], gt_hours=b['gt_hours'], gt_starts=b['gt_starts'],
                               max_gt_mwh_in_a_year=m['max_gt_mwh_in_a_year'], max_gt_hours_in_a_year=m['max_gt_hours_in_a_year'],
                               min_h2_inventory_t=m['min_h2_inventory_t'], ely_hours_idle=b.get('ely_hours_idle'),
                               ely_hours_ramping_gt_10pct=b.get('ely_hours_ramping_10pct'), hours_soc_below_5pct=b['hours_soc_below_5pct'],
                               bess_cycles_net=b['bess_cycles_net'], tariff=fb['tariff_for_14pct_equity'], equity_irr_at_lp_tariff=fb['equity_irr_at_lp_tariff'])))
    out[nm] = dict(design=c['design'], lp_2009=c['lp_2009'], policies=rows, causal_cheapest_fully_firm=c['causal_cheapest_fully_firm'],
                   lookahead_sweep_margin0=c['lookahead_sweep_margin0'], forecast_skill=c['forecast_skill_36h_plan_rule_execution'],
                   independent_full_year_lp=c['independent_full_year_lp'], causal_turbine_need=c.get('causal_turbine_need_unlimited_h2'),
                   study_validation_comparison={k: v for k, v in cmpv.get(nm, {}).items() if k != 'table'})
out['lp_hourly_flags'] = flags
json.dump(out, open(HERE + '/summary.json', 'w'), indent=1)
print('summary.json written;', sum(len(v['policies']) for k, v in out.items() if k != 'lp_hourly_flags'), 'policy rows')
