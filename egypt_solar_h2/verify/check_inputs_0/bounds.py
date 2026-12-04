"""Cheap cross-checks that need no LP: own-assumption tariffs of stored sensitivity cases, concavity bounds, and the
flatness of the centred-input optimum (reviewer's two re-optimised designs priced under identical inputs)."""
import json, os, sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
from optimize import Design
ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
REC = dict(gt_units=1, h2_reserve_hours=8.0)
def own(name):
    d = json.load(open(os.path.join(ROOT, name + '.json')))
    A = BASE.with_(**d['over'])
    f = M.financials(A, Design(**d['design']), d['ops'])
    return f['tariff_for_equity_hurdle'], d['lp_objective'] / 876000 / 0.98, f['capex_total'] / 1e6, d
print('stored cases under their OWN assumptions: finance tariff | LP objective/(876000*0.98) | capex M | ely MW | H2 sold t | store t')
T = {}
for n in ['F_recommended', 'F_no_h2_sales', 'S_diesel_0.37', 'S_diesel_0.60', 'S_diesel_1.00', 'S_diesel_1.20', 'S_ely_low', 'S_ely_high', 'S_ely_53p5',
          'S_h2cap_2500', 'S_h2cap_5000', 'S_h2cap_10000', 'C_pv_battery_h2_free', 'S_diesel_0.60_free', 'S_diesel_0.37_free']:
    try:
        t, o, c, d = own(n)
    except Exception as e:
        print(n, 'ERR', e); continue
    T[n] = t
    print('%-22s %7.2f | %7.2f | %7.1f | %6.1f | %7.0f | %6.1f' % (n, t, o, c, d['design']['ely_mw'], d['ops']['h2_sold_t'], d['design']['h2_store_t']))
# concavity of the optimal tariff in (ely capex, diesel price): lower bounds by interpolation between solved points
lb_ely1500 = T['F_recommended'] + (T['S_ely_high'] - T['F_recommended']) * 300 / 800
lb_d065 = T['S_diesel_0.60'] + (T['F_recommended'] - T['S_diesel_0.60']) * 0.05 / 0.20
print('\nely 1500 alone (diesel 0.80): re-optimised tariff >= %.2f (concavity) and <= 137.38 (best stored design)' % lb_ely1500)
print('diesel 0.65 alone (ely 1200): re-optimised tariff >= %.2f (concavity) and <= 141.09 (best stored design)' % lb_d065)

# ely 1500 with FOM and stack cost held at the absolute values of the 1200 case (log: "keep the absolute value")
d = json.load(open(os.path.join(ROOT, 'F_recommended.json')))
des, ops = Design(**d['design']), d['ops']
t0 = M.financials(BASE.with_(**REC), des, ops)['tariff_for_equity_hurdle']
for lab, kw in (('ely 1500, FOM 2.5 %, stack 20 % (as reviewer)', dict(ely_capex_per_kw=1500.0)),
                ('ely 1500, FOM 2.0 % (=USD 30/kW-yr), stack 16 % (=USD 240/kW)', dict(ely_capex_per_kw=1500.0, ely_fom_pct=0.02 * 1560 / 1560, ely_stack_repl_frac=0.16)),
                ('ely 1800, FOM 2.5 %, stack 20 %', dict(ely_capex_per_kw=1800.0)),
                ('ely 1800, FOM 1.67 %, stack 13.3 %', dict(ely_capex_per_kw=1800.0, ely_fom_pct=0.0167, ely_stack_repl_frac=0.1333))):
    t = M.financials(BASE.with_(**REC, **kw), des, ops)['tariff_for_equity_hurdle']
    print('%-66s tariff %.2f (%+.2f, %+.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))

# flatness of the optimum under centred inputs: reviewer's two re-optimised designs under the SAME (1500, 0.65) inputs
A = BASE.with_(**REC, ely_capex_per_kw=1500.0, diesel_price_per_l=0.65)
print('\nunder ely 1500 + diesel 0.65 (all other inputs base):')
for fn in ('solve_centred_h2.json', 'solve_recommended_set.json'):
    p = os.path.join('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/inputs', fn)
    if not os.path.exists(p):
        continue
    s = json.load(open(p))
    f = M.financials(A, Design(**s['design']), s['ops'])
    print('  reviewer design %-28s ely %5.1f MW  H2 sold %6.0f t  store %5.1f t  capex %6.1f M  tariff %.2f' % (
        fn, s['design']['ely_mw'], s['ops']['h2_sold_t'], s['design']['h2_store_t'], f['capex_total'] / 1e6, f['tariff_for_equity_hurdle']))
