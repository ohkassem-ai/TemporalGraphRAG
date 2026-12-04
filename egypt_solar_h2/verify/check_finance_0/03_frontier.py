"""Step 3: bank-case frontier over hydrogen volume at the base storage cost (750 USD/kg), using every stored design
that is physically valid under BASE assumptions (designs from finance-only or price-only sensitivities, evaluated with
BASE finance terms and the BASE hydrogen price). Sensitivity of the best points to the lender's DSCR target and credit."""
import sys
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_0')
import bank as B
from bank import FN

BASE_FIN = dict(fin_target_equity_irr=0.14, fin_debt_rate=0.075, fin_gearing=0.70)
cands = [('F_recommended', None), ('S_debt_9', BASE_FIN), ('S_equity_17', BASE_FIN), ('S_debt_6', BASE_FIN), ('S_equity_11', BASE_FIN),
         ('S_h2cap_10000', None), ('S_diesel_0.60', dict(diesel_price_per_l=0.80)), ('S_h2cap_5000', None),
         ('S_h2cap_2500', None), ('F_no_h2_sales', None)]
print('%-16s %6s %8s | %8s | bank (0 %% credit): %8s %8s %8s | 50 %% credit %8s' % ('design', 'H2 kt', 'capex M', 'reported', '1.20x', '1.30x', '1.45x', '1.30x'))
for name, ov in cands:
    A, des, s, fin, raw = B.load(name, ov)
    assert abs(fin.target_equity_irr - 0.14) < 1e-12 and abs(fin.debt_rate - 0.075) < 1e-12 and abs(fin.gearing - 0.70) < 1e-12
    assert abs(A.h2_price_per_kg - 2.6744) < 1e-3
    p0 = FN.tariff_for_equity_irr(s, fin)
    sus_m = B.mra(s, A, des, fin)

    def best(target, credit):
        return min(B.tariff_bank(s, fin, 'sculpt', target=target, credit=credit)[0],
                   B.tariff_bank(s, fin, 'annuity', target=target, credit=credit, sustaining=sus_m)[0])
    print('%-16s %6.1f %8.0f | %8.2f |                     %8.2f %8.2f %8.2f |             %8.2f' % (
        name, s.h2_t / 1e3, s.capex / 1e6, p0, best(1.20, 0.0), best(1.30, 0.0), best(1.45, 0.0), best(1.30, 0.5)))
