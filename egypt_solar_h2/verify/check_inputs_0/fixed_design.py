"""Independent rebuild of the fixed-design evidence for the 'hydrogen-side inputs' finding.
Read-only: loads stored designs/ops from results/cases and calls model.financials()."""
import json, os, sys
from dataclasses import replace
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
import finance as F
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L
from optimize import Design

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
HERE = os.path.dirname(os.path.abspath(__file__))
REC = dict(gt_units=1, h2_reserve_hours=8.0)
MULT = H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L

def load(name):
    d = json.load(open(os.path.join(ROOT, name + '.json')))
    return Design(**d['design']), d['ops'], d

def tar(A, d, ops):
    f = M.financials(A, d, ops)
    return f['tariff_for_equity_hurdle'], f

out = {}
A0 = BASE.with_(**REC)
d, ops, raw = load('F_recommended')
t0, f0 = tar(A0, d, ops)
print('multiplier L diesel per kg H2: %.4f ; h2 price at 0.80: %.4f USD/kg' % (MULT, A0.h2_price_per_kg))
lev = F.levelisation_factor(A0.fin); 
print('levelisation factor (2.3 %%/yr at 14 %% hurdle, 25 y): %.4f -> levelised H2 price %.3f USD/kg' % (lev, lev * A0.h2_price_per_kg))
ah = f0['at_hurdle']
print('F_recommended: tariff %.2f  LCOE %.2f  tariff no-H2-credit %.2f  capex %.1f M' % (t0, f0['lcoe'], f0['tariff_for_equity_hurdle_no_h2'], f0['capex_total']/1e6))
print('  H2 sold %.0f t (%.1f t/day)  H2 rev y1 %.2f M  elec rev y1 %.2f M  H2 share of y1 revenue %.1f %%' % (
    ops['h2_sold_t'], ops['h2_sold_t']/365, ah['rev_h2_y1']/1e6, ah['rev_elec_y1']/1e6, 100*ah['rev_h2_y1']/ah['revenue_y1']))
print('  LP objective / 876000 / (1-levy) = %.2f (consistency of LP objective with finance tariff)' % (raw['lp_objective']/876000/0.98))
out['base'] = dict(tariff=t0, lcoe=f0['lcoe'], tariff_no_h2=f0['tariff_for_equity_hurdle_no_h2'], capex=f0['capex_total'],
                   h2_rev_y1=ah['rev_h2_y1'], h2_share=ah['rev_h2_y1']/ah['revenue_y1'], lev=lev)

dn, opsn, _ = load('F_no_h2_sales')
An = BASE.with_(**REC, h2_sale_cap_t=0.0)
tn, fn = tar(An, dn, opsn)
print('F_no_h2_sales: tariff %.2f capex %.1f M' % (tn, fn['capex_total']/1e6))
out['no_sales'] = dict(tariff=tn, capex=fn['capex_total'])

print('\n--- fixed F_recommended design + stored ops, one input changed ---')
def case(label, **kw):
    A = BASE.with_(**REC, **kw)
    t, f = tar(A, d, ops)
    print('%-52s tariff %7.2f  d %+6.2f (%+5.1f %%)  capex %7.1f M  LCOE %6.2f' % (label, t, t - t0, 100*(t/t0-1), f['capex_total']/1e6, f['lcoe']))
    out[label] = dict(tariff=t, delta=t - t0, capex=f['capex_total'], lcoe=f['lcoe'])
    return t
case('ely 1500', ely_capex_per_kw=1500.0)
case('ely 1800', ely_capex_per_kw=1800.0)
case('ely 2000', ely_capex_per_kw=2000.0)
case('diesel 0.65 (H2 2.17)', diesel_price_per_l=0.65)
case('diesel 0.41 (H2 1.37)', diesel_price_per_l=0.41)
case('diesel 0.37 (H2 1.24)', diesel_price_per_l=0.37)
case('H2 price flat nominal (h2_escalation 0)', fin_h2_escalation=0.0)
case('ely 1500 + diesel 0.65', ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)
case('ely 1500 + diesel 0.65 + flat H2', ely_capex_per_kw=1500.0, diesel_price_per_l=0.65, fin_h2_escalation=0.0)
# netback via delivery cost: H2 price = 2.674 - x
for x in (0.5, 1.0):
    dl = (A0.h2_price_per_kg - x) / MULT
    case('H2 gate netback = parity - %.1f USD/kg' % x, diesel_price_per_l=dl)

print('\n--- break-evens of fixed F_recommended against F_no_h2_sales (%.2f) ---' % tn)
def bisect(fun, lo, hi):
    flo = fun(lo) - tn
    for _ in range(60):
        mid = 0.5*(lo+hi)
        fm = fun(mid) - tn
        if flo * fm <= 0: hi = mid
        else: lo, flo = mid, fm
    return 0.5*(lo+hi)
be_ely = bisect(lambda x: tar(BASE.with_(**REC, ely_capex_per_kw=x), d, ops)[0], 1200., 3000.)
be_dsl = bisect(lambda x: tar(BASE.with_(**REC, diesel_price_per_l=x), d, ops)[0], 0.2, 0.8)
def t_kwh(x):
    o = dict(ops)
    prod = ops['ely_mwh'] / (x / (1 - A0.h2_loss_frac))          # tonnes produced at same MWh in
    o['h2_sold_t'] = prod - ops['h2_to_gt_t']
    return tar(BASE.with_(**REC, ely_kwh_per_kg=x), d, o)[0]
be_kwh = bisect(t_kwh, 49., 90.)
print('electrolyser capex break-even %.0f USD/kW ; diesel %.3f USD/L = %.2f USD/kg ; consumption %.1f kWh/kg' % (be_ely, be_dsl, be_dsl*MULT, be_kwh))
out['breakeven'] = dict(ely=be_ely, diesel=be_dsl, h2=be_dsl*MULT, kwh=be_kwh)

print('\n--- F_recommended built, tariff fixed at base %.2f: equity IRR under other H2 outcomes ---' % t0)
fin = replace(A0.fin, elec_revenue_levy=A0.land_levy)
for label, kw, sold in (('H2 2.67 (base)', {}, None), ('H2 2.17 (diesel 0.65)', dict(diesel_price_per_l=0.65), None),
                        ('H2 1.37 (diesel 0.41)', dict(diesel_price_per_l=0.41), None), ('H2 1.24 (diesel 0.37)', dict(diesel_price_per_l=0.37), None),
                        ('H2 flat nominal 2.67', dict(fin_h2_escalation=0.0), None), ('no hydrogen buyer', {}, 0.0)):
    A = BASE.with_(**REC, **kw)
    s = M.streams(A, d, ops)
    if sold is not None:
        s = replace(s, h2_t=sold)
    e = F.evaluate(s, replace(A.fin, elec_revenue_levy=A.land_levy), t0)
    print('%-26s equity IRR %5.2f %%  project IRR %5.2f %%  min DSCR %.2f' % (label, 100*e['equity_irr'], 100*e['project_irr'], e['min_dscr']))
    out['irr ' + label] = dict(equity_irr=e['equity_irr'], project_irr=e['project_irr'], min_dscr=e['min_dscr'])

print('\n--- hourly store / sale pattern of F_recommended ---')
h = np.load(os.path.join(ROOT, 'F_recommended_hourly.npz'))
hs, hx, el = h['hs'], h['hx'], h['el']
print('store level min %.2f max %.2f t (capacity %.2f t, reserve %.2f t)' % (hs.min(), hs.max(), d.h2_store_t, 8*50*A0.gt_kg_h2_per_mwh/1000))
print('sale rate t/h: mean %.3f  max %.3f  hours with sale>0.01: %d  hours with el>0.1: %d' % (hx.mean(), hx.max(), int((hx > 0.01).sum()), int((el > 0.1).sum())))
daily = hx.reshape(365, 24).sum(1)
print('daily sales t/day: min %.1f  p5 %.1f  median %.1f  max %.1f' % (daily.min(), np.percentile(daily, 5), np.median(daily), daily.max()))
out['store'] = dict(hs_min=float(hs.min()), hs_max=float(hs.max()), daily_min=float(daily.min()), daily_max=float(daily.max()))

print('\n--- envelope of STORED designs priced under the centred inputs (feasible designs => upper bound on re-optimised tariff) ---')
names = ['F_recommended', 'F_no_h2_sales', 'S_diesel_0.60', 'S_ely_high', 'S_h2cap_2500', 'S_h2cap_5000', 'S_h2cap_10000', 'S_ely_53p5', 'S_diesel_0.37']
scen = {'base (1200, 0.80)': {}, 'ely 1500': dict(ely_capex_per_kw=1500.0), 'diesel 0.65': dict(diesel_price_per_l=0.65),
        'ely 1500 + diesel 0.65': dict(ely_capex_per_kw=1500.0, diesel_price_per_l=0.65), 'H2 flat': dict(fin_h2_escalation=0.0),
        'ely 1500 + H2 flat': dict(ely_capex_per_kw=1500.0, fin_h2_escalation=0.0)}
env = {}
print('%-16s' % 'design' + ''.join('%24s' % k for k in scen))
for n in names:
    try:
        dd, oo, rr = load(n)
    except Exception as e:
        continue
    row = []
    for k, kw in scen.items():
        A = BASE.with_(**REC, **kw)
        if n == 'S_ely_53p5':      # ops were produced at 53.5 kWh/kg: rescale H2 output to 49 at the same MWh in (GT fuel unchanged)
            o2 = dict(oo); prod = oo['ely_mwh'] / (49.0 / (1 - A.h2_loss_frac)); o2['h2_sold_t'] = prod - oo['h2_to_gt_t']
        else:
            o2 = oo
        t, f = tar(A, dd, o2)
        row.append(t)
        env.setdefault(k, {})[n] = t
    print('%-16s' % n + ''.join('%24.2f' % v for v in row))
print('%-16s' % 'min' + ''.join('%24.2f' % min(env[k].values()) for k in scen))
out['envelope'] = env
json.dump(out, open(os.path.join(HERE, 'fixed_design.json'), 'w'), indent=1, default=float)
