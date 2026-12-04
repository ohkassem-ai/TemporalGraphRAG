"""Step 2: bank-case tariff of every relevant stored design, taking the cheapest admissible debt structure for each
(the sponsor chooses the structure; the lender imposes min DSCR 1.30x on electricity-only CFADS and gearing <= 70 %).
Also: does a design picked with a haircut hydrogen price (S_diesel_0.60 = price x 0.75) or a sales cap do better in the
bank case than F_recommended?  All designs are evaluated at the BASE hydrogen price (diesel 0.80 USD/L)."""
import sys
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_0')
import bank as B
from bank import FN, M
from dataclasses import replace

BASE_PRICE = dict(diesel_price_per_l=0.80)
cases = [('F_recommended', None), ('C_pv_battery_h2_free', None), ('S_h2cap_10000', None), ('S_diesel_0.60', BASE_PRICE),
         ('S_h2cap_5000', None), ('S_h2cap_2500', None), ('F_no_h2_sales', None), ('B_pv_battery', None),
         ('S_store_500', None), ('S_store_300', None), ('S_store_cavern', None)]
print('%-24s %7s %6s %8s | %8s %6s %6s | %9s %9s %9s | %9s %6s %-9s' % (
    'design', 'H2 kt', 'H2 %y1', 'capex M', 'reported', 'DSCRmn', 'elecmn', 'annuity', 'ann+MRA', 'sculpt', 'bank best', 'delta%', 'structure'))
res = {}
for name, ov in cases:
    A, des, s, fin, raw = B.load(name, ov)
    p0 = FN.tariff_for_equity_irr(s, fin)
    b = B.case(s, fin, p0, fin.gearing)
    l = B.case(s, fin, p0, fin.gearing, h2_mult=0.0)
    sus_m = B.mra(s, A, des, fin)
    t = {}
    t['annuity'] = B.tariff_bank(s, fin, 'annuity')
    t['ann+MRA'] = B.tariff_bank(s, fin, 'annuity', sustaining=sus_m)
    t['sculpt'] = B.tariff_bank(s, fin, 'sculpt')
    best = min(t, key=lambda k: t[k][0])
    pb, gb, rb = t[best]
    res[name] = (p0, pb)
    print('%-24s %7.1f %6.1f %8.0f | %8.2f %6.2f %6.2f | %9.2f %9.2f %9.2f | %9.2f %+6.1f %-9s g %.0f %%' % (
        name, s.h2_t / 1e3, 100 * b['rev_h'][0] / (b['rev_h'][0] + b['rev_e'][0]), s.capex / 1e6, p0, b['dscr'].min(), l['dscr'].min(),
        t['annuity'][0], t['ann+MRA'][0], t['sculpt'][0], pb, 100 * (pb / p0 - 1), best, 100 * gb))

print()
r = res
print('reference advantage over no-H2-sales design: reported %.1f -> bank case %.1f USD/MWh' % (
    r['F_no_h2_sales'][0] - r['F_recommended'][0], r['F_no_h2_sales'][1] - r['F_recommended'][1]))
print('S_store_500 advantage over reference:       reported %.1f -> bank case %.1f USD/MWh' % (
    r['F_recommended'][0] - r['S_store_500'][0], r['F_recommended'][1] - r['S_store_500'][1]))
print('C vs B:                                      reported %.1f -> bank case %.1f USD/MWh' % (
    r['B_pv_battery'][0] - r['C_pv_battery_h2_free'][0], r['B_pv_battery'][1] - r['C_pv_battery_h2_free'][1]))
