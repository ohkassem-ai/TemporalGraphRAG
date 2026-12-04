"""Step 4: how much of the bank-case uplift survives if the equity hurdle is allowed to fall with the lower gearing."""
import sys
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_0')
import bank as B
from bank import FN
for name in ('F_recommended', 'S_h2cap_10000'):
    A, des, s, fin, raw = B.load(name)
    p0 = FN.tariff_for_equity_irr(s, fin)
    for h in (0.14, 0.135, 0.13):
        p, g, r = B.tariff_bank(s, fin, 'sculpt', hurdle=h)
        print('%-14s reported %.2f | sculpted 1.30x, 0 %% H2 credit, equity hurdle %.1f %%: tariff %.2f (%+.1f %% vs 130.75), gearing %.1f %%, debt %.0f M, equity %.0f M, project IRR %.2f %%' % (
            name, p0, 100 * h, p, 100 * (p / 130.747 - 1), 100 * g, r['debt0'] / 1e6, r['equity'] / 1e6,
            100 * FN.irr(FN.cashflows(s, fin, p)['project_cf'])))
