"""Input-fidelity lens: first-order effect of parameter changes on the stored F_recommended design.

Read-only use of the model: nothing under egypt_solar_h2 is modified. All numbers are model.financials() on the
stored design + stored annual operations (no re-optimisation), so they are first-order (fixed-design) effects.
"""
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import finance as F
import model as M
from optimize import Design
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
REC = dict(gt_units=1, h2_reserve_hours=8.0)


def load(name):
    j = json.load(open(os.path.join(CASES, name + '.json')))
    return j, Design(**j['design']), j['ops']


def fin(A, d, ops):
    f = M.financials(A, d, ops)
    return f


def tariff(A, d, ops):
    return M.financials(A, d, ops)['tariff_for_equity_hurdle']


out = {}
j, d, ops = load('F_recommended')
A0 = BASE.with_(**REC)
f0 = fin(A0, d, ops)
t0 = f0['tariff_for_equity_hurdle']
print('F_recommended baseline: tariff %.2f  LCOE %.2f  tariff no-H2 %.2f  capex %.1f M  fixed opex %.2f M  var opex %.2f M  H2 rev y1 %.2f M'
      % (t0, f0['lcoe'], f0['tariff_for_equity_hurdle_no_h2'], f0['capex_total'] / 1e6, f0['fixed_opex_y1'] / 1e6,
         f0['var_opex_y1'] / 1e6, f0['h2_revenue_y1'] / 1e6))
print(' capex split:', {k: round(v / 1e6, 1) for k, v in f0['capex'].items() if v > 0})
ah = f0['at_hurdle']
print(' at hurdle: equity IRR %.4f project IRR %.4f min DSCR %.2f debt %.0f M idc %.1f M equity %.0f M rev_e %.1f M rev_h2 %.1f M'
      % (ah['equity_irr'], ah['project_irr'], ah['min_dscr'], ah['debt'] / 1e6, ah['idc'] / 1e6, ah['equity'] / 1e6,
         ah['rev_elec_y1'] / 1e6, ah['rev_h2_y1'] / 1e6))
out['baseline'] = dict(tariff=t0, lcoe=f0['lcoe'], tariff_no_h2=f0['tariff_for_equity_hurdle_no_h2'],
                       capex=f0['capex_total'], capex_split=f0['capex'], h2_rev_y1=f0['h2_revenue_y1'],
                       idc=ah['idc'], debt=ah['debt'], equity=ah['equity'])
cc = M.component_costs(A0)
print(' unit capex (USD per MW / MWh / t):', {k: round(v['capex']) for k, v in cc.items()})
print(' unit FOM   :', {k: round(v['fom']) for k, v in cc.items()})
print(' var costs  :', M.variable_costs(A0), ' h2 price/kg', A0.h2_price_per_kg, ' gt kg/MWh', A0.gt_kg_h2_per_mwh)
print(' lev factor infl %.4f' % F.levelisation_factor(A0.fin))

rows = []


def test(label, A=None, d_=None, ops_=None, note=''):
    A = A or A0
    f = fin(A, d_ or d, ops_ or ops)
    t = f['tariff_for_equity_hurdle']
    rows.append(dict(label=label, tariff=t, delta=t - t0, pct=100 * (t / t0 - 1), capex=f['capex_total'],
                     dcapex=f['capex_total'] - f0['capex_total'], lcoe=f['lcoe'], note=note))
    print('%-62s tariff %7.2f  d %+6.2f (%+5.1f %%)  capex %7.1f M (%+6.1f)  LCOE %6.2f' %
          (label, t, t - t0, 100 * (t / t0 - 1), f['capex_total'] / 1e6, (f['capex_total'] - f0['capex_total']) / 1e6, f['lcoe']))
    return t


print('\n--- single-parameter changes on the stored F_recommended design (fixed design + ops) ---')
# electrolyser capex
test('ely capex 1200 -> 1500 (floor of IEA range, Chinese abroad)', A0.with_(ely_capex_per_kw=1500.0))
test('ely capex 1200 -> 1800', A0.with_(ely_capex_per_kw=1800.0))
# compressor capex consistent with 1.4 kWh/kg (2500 $/kW shaft)
test('compressor capex 60 -> 71 (2500 $/kW shaft at 1.4 kWh/kg)', A0.with_(h2_comp_capex_per_kw_ely=71.0))
# storage per usable kg
test('H2 store 750 -> 833 (600 gross / 0.72 usable)', A0.with_(h2_store_per_kg=833.0))
# hydrogen price
for dp, lab in ((0.65, 'import parity delivered'), (0.61, 'wholesale gasoil'), (0.41, 'Egyptian pump EGP20.5/50'), (0.37, 'pump at README FX')):
    test('diesel 0.80 -> %.2f (%s), same volumes' % (dp, lab), A0.with_(diesel_price_per_l=dp))
# hydrogen netback: delivered parity 0.80 minus trucking/dispensing
for cut in (0.5, 1.0):
    p = A0.h2_price_per_kg - cut
    test('H2 netback: 2.67 - %.1f USD/kg delivery = %.2f' % (cut, p), A0.with_(diesel_price_per_l=p * 9.97 / 33.33))
# electrolyser consumption at fixed electricity: less hydrogen sold
for kwh in (53.5, 55.0):
    o = dict(ops)
    prod = ops['ely_mwh'] / (kwh / (1 - A0.h2_loss_frac))
    o['h2_sold_t'] = prod - ops['h2_to_gt_t']
    test('ely %.1f kWh/kg (same MWh in, less H2 out: %.0f t sold)' % (kwh, o['h2_sold_t']), A0.with_(ely_kwh_per_kg=kwh), ops_=o)
# stack degradation only: 0.15 %/1000 h, 80,000 h life -> average +6 % consumption
o = dict(ops); o['h2_sold_t'] = ops['h2_prod_t'] / 1.06 - ops['h2_to_gt_t']
test('ely stack degradation avg +6 %% consumption (%.0f t sold)' % o['h2_sold_t'], ops_=o)
# insurance double count: PV FOM 8 and BESS FOM 1.2 % already include insurance per the research log
cc0 = M.component_costs(A0)
ins_pv = A0.insurance_pct * cc0['pv_mwac']['capex'] / 1000.0      # USD/kWac-yr
test('PV FOM 8 -> %.2f (net of insurance already added separately)' % (8 - ins_pv), A0.with_(pv_fom_per_kwac=8.0 - ins_pv))
test('BESS FOM 1.2 %% -> 0.8 %% (insurance separate)', A0.with_(bess_fom_pct=0.008))
test('insurance 0.4 % -> 0.0 on everything (bound)', A0.with_(insurance_pct=0.0))
# integration adder
test('integration adder 3 % -> 0 %', A0.with_(integration_adder=0.0))
test('integration adder 3 % -> 5 %', A0.with_(integration_adder=0.05))
# GT
test('GT capex 1515 -> 1575 (SCR)', A0.with_(gt_capex_per_kw=1575.0))
test('GT capex 1515 -> 2100 (high)', A0.with_(gt_capex_per_kw=2100.0))
# PV
test('PV 450 -> 500 USD/kWdc', A0.with_(pv_capex_per_kwdc=500.0))
# PV 5 % larger to offset 5 % lower yield (cost only)
d2 = replace(d, pv_mwac=d.pv_mwac * 1.05)
test('PV field +5 % (offsets 5 % lower specific yield)', d_=d2)
# aux load 1 % of firm output: approx +1 % PV, +1 % BESS energy and power
d3 = replace(d, pv_mwac=d.pv_mwac * (1 + 1.0 / 193 * 1.0), bess_mwh=d.bess_mwh + 1.0 * 13.5 / 0.927, bess_mw=d.bess_mw + 1.0)
o = dict(ops); o['h2_sold_t'] = ops['h2_sold_t'] - 1.0 * 8760 * 0.0 / 50.65
test('site aux 1 MW continuous: +14.6 MWh BESS, +1 MW PCS, PV pro rata', d_=d3)
o = dict(ops); o['h2_sold_t'] = ops['h2_sold_t'] - 1.0 * 8760 / (A0.ely_kwh_per_kg / 0.995 + A0.h2_comp_kwh_per_kg)
test('site aux 1 MW continuous taken from H2 production instead (%.0f t sold)' % o['h2_sold_t'], ops_=o)
# VAT/customs 5.5 % on blocks priced from international ex-tax benchmarks (ely, compressor, store, GT)
A = A0.with_(ely_capex_per_kw=1200 * 1.055, h2_comp_capex_per_kw_ely=60 * 1.055, h2_store_per_kg=750 * 1.055, gt_capex_per_kw=1515 * 1.055)
test('5 % VAT + 2 % customs (=5.5 %) on ely, compressor, store, GT', A)
# owner's/contingency on H2 storage + compressor (12 %)
test('12 % owner/contingency on H2 store and compressors', A0.with_(h2_store_per_kg=750 * 1.12, h2_comp_capex_per_kw_ely=60 * 1.12))
# inflation 2.3 -> 2.4
test('inflation 2.3 % -> 2.4 %', A0.with_(fin_inflation=0.024))
# H2 price flat nominal instead of escalating
test('H2 price flat nominal (no escalation)', A0.with_(fin_h2_escalation=0.0))

json.dump(dict(baseline=out['baseline'], rows=rows), open(os.path.join(HERE, 'base_and_deltas.json'), 'w'), indent=1, default=float)
