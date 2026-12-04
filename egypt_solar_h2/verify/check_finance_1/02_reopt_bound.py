"""Bracket the flat-hydrogen-price tariff if the LP were re-optimised (no LP solve).

The LP sees hydrogen at year-1 price x levelisation factor (1.1606 at 14 %). A flat hydrogen price at diesel 0.80 is
therefore the same LP as an escalating price at diesel 0.80/1.1606 = 0.689 USD/L. The LP optimum is concave and
decreasing in the hydrogen price, so
  upper bound = min over stored feasible designs of the finance tariff evaluated at flat 2.674 USD/kg,
  lower bound = chord between the stored optima at diesel 0.60 and 0.80 (both with escalation).
"""
import sys, json
from dataclasses import replace
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import finance as F
import model as M
from params import BASE
from optimize import Design
from run_study import cases
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
lev = F.levelisation_factor(BASE.fin)
A0 = BASE.with_(gt_units=1, h2_reserve_hours=8.0)
fin_flat = replace(A0.fin, elec_revenue_levy=A0.land_levy, h2_escalation=0.0)
fin_mix = replace(A0.fin, elec_revenue_levy=A0.land_levy)
print(f'levelisation factor {lev:.4f}; flat H2 at diesel 0.80 == escalating H2 at diesel {0.80/lev:.3f} USD/L in the LP')
own = {}
print(f"{'stored design':28s} {'own-case tariff':>15s} {'LP obj/0.98/E':>14s} {'H2 sold t':>10s} {'PV':>6s} {'BESS MWh':>9s} {'ELY':>5s} {'tariff @ flat 2.674':>20s}")
for name in ('F_recommended', 'S_diesel_0.60', 'S_diesel_0.37', 'F_no_h2_sales', 'S_h2cap_10000', 'S_h2cap_5000', 'S_h2cap_2500', 'S_diesel_1.00'):
    j = json.load(open(CASES + name + '.json'))
    A = BASE.with_(**cases()[name].get('over', {}))
    d = Design(**j['design']); ops = j['ops']
    s_own = M.streams(A, d, ops)
    t_own = F.tariff_for_equity_irr(s_own, replace(A.fin, elec_revenue_levy=A.land_levy))
    s = M.streams(A0, d, ops)              # same design and dispatch, hydrogen valued at the base 2.674 USD/kg
    t_flat = F.tariff_for_equity_irr(s, fin_flat)
    own[name] = t_own
    print(f"{name:28s} {t_own:15.2f} {j['lp_objective']/0.98/876000:14.2f} {ops['h2_sold_t']:10.0f} {d.pv_mwac:6.0f} {d.bess_mwh:9.0f} {d.ely_mw:5.0f} {t_flat:20.2f}")
p60, p80, pf = 0.60 * lev, 0.80 * lev, 0.80
chord = own['S_diesel_0.60'] + (own['F_recommended'] - own['S_diesel_0.60']) * (pf - p60) / (p80 - p60)
print(f"chord lower bound for the re-optimised flat-H2 tariff: {chord:.2f}  (S_diesel_0.60 {own['S_diesel_0.60']:.2f} at LP-equivalent diesel {p60:.3f}; F_recommended {own['F_recommended']:.2f} at {p80:.3f}; target {pf:.3f})")
