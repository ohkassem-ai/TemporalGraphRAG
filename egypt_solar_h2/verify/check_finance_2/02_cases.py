"""Missing-item packages on the other headline designs, the LCOE effect, and the VAT/customs side claim."""
import sys
from dataclasses import replace

import numpy as np
from scipy.optimize import brentq

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_2')
import finance as F
import model as M
import pf
from importlib import import_module
R1 = import_module('01_rebuild')

common = dict(health_levy=0.0025, decom_frac=0.02)
PACK = {
    'floor (fee 0.75 %, levy, LC 1.5 %; no WC, no decom)': dict(dsra_months=6, dsra_mode='lc', dsra_lc_fee=0.015,
                                                                 commitment_fee=0.0075, health_levy=0.0025),
    'cheap (LC 2 %, revolver on 45 d, fee 0.75 %, levy, decom)': dict(dsra_months=6, dsra_mode='lc', recv_days=45,
                                                                      wc_mode='revolver', commitment_fee=0.0075, **common),
    'central (DSRA + net WC in funded cost at 70 % debt, fee, levy, decom)': dict(
        dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45, pay_days=30, wc_mode='funded',
        commitment_fee=0.0075, **common),
    'central + tax paid 10 months in arrears': dict(
        dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45, pay_days=30, wc_mode='funded',
        tax_lag=10 / 12, commitment_fee=0.0075, **common),
    'reviewer middle (DSRA funded, equity WC 45 d, levy, decom, no fee)': dict(
        dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45, wc_mode='equity', **common),
    'cash (equity DSRA, equity WC 45 d, fee, levy, decom)': dict(
        dsra_months=6, dsra_mode='equity', dsra_yield=0.035, recv_days=45, wc_mode='equity', commitment_fee=0.0075, **common),
}


def lcoe_with(s, fin, recv_days=0.0, pay_days=0.0, health_levy=0.0, decom_frac=0.0):
    """Unlevered after-tax LCOE at WACC with the non-financing items only (WC, levy, decommissioning)."""
    C, N = len(fin.constr_split), fin.life

    def f(p):
        s2 = s
        if decom_frac:
            sus = dict(s.sustaining)
            sus[N] = sus.get(N, 0.0) + decom_frac * s.capex
            s2 = replace(s, sustaining=sus)
        cf = F.cashflows(s2, fin, p)
        pr = cf['project_cf'].copy()
        gross = cf['rev_elec'] / (1.0 - fin.elec_revenue_levy) + cf['rev_h2']
        pr[C:] -= health_levy * gross
        nwc = recv_days / 365.0 * gross - pay_days / 365.0 * (cf['opex'] + cf['sustaining'])
        dn = np.diff(np.concatenate([[0.0], nwc]))
        pr[C:] -= dn
        pr[-1] += nwc[-1]
        return F.npv(pr, fin.wacc)
    return brentq(f, -500, 5000, xtol=1e-9)


for name in ('F_recommended', 'C_pv_battery_h2_free', 'B_pv_battery', 'F_no_h2_sales', 'S_store_500', 'S_diesel_0.37'):
    try:
        A, des, d, s, fin = R1.load(name)
    except FileNotFoundError as e:
        print(name, 'missing', e); continue
    p0 = pf.tariff(s, fin)
    assert abs(p0 - F.tariff_for_equity_irr(s, fin)) < 1e-4
    l0 = F.lcoe(s, fin)
    print(f'=== {name}: capex {s.capex/1e6:.0f} M, tariff {p0:.2f}, LCOE {l0:.2f}')
    for lab, kw in PACK.items():
        p = pf.tariff(s, fin, **kw)
        print(f'   {lab:72s} {p:7.2f} {p-p0:+6.2f} {100*(p/p0-1):+5.2f} %   equity IRR at reported tariff {pf.eq_irr(s, fin, p0, **kw)*100:5.2f} %')
    l1 = lcoe_with(s, fin, recv_days=45, pay_days=30, health_levy=0.0025, decom_frac=0.02)
    l2 = lcoe_with(s, fin, recv_days=45, health_levy=0.0025, decom_frac=0.02)
    assert abs(lcoe_with(s, fin) - l0) < 1e-4
    print(f'   LCOE at WACC with net WC (45 d - 30 d), levy, decom: {l1:.2f} ({l1-l0:+.2f}, {100*(l1/l0-1):+.2f} %); '
          f'with gross 45 d receivables: {l2:.2f} ({l2-l0:+.2f}, {100*(l2/l0-1):+.2f} %)')

# ---- VAT / customs side claim on F_recommended --------------------------------------------------------------
A, des, d, s, fin = R1.load('F_recommended')
cb = M.capex_breakdown(A, des)
print('\ncapex breakdown (M):', {k: round(v / 1e6, 1) for k, v in cb.items() if v > 0})
pv = cb['PV']; tot = sum(cb.values()); batt = cb['Battery']
p0 = pf.tariff(s, fin)
for lab, extra in (('5.5 % on all non-PV capex', 0.055 * (tot - pv)), ('5.5 % on battery only', 0.055 * batt),
                   ('5.5 % on electrolyser, H2 store and turbine only', 0.055 * (tot - pv - batt)),
                   ('7 % on all non-PV capex', 0.07 * (tot - pv))):
    p = pf.tariff(s, fin, capex_mult=1 + extra / tot)
    print(f'   {lab:52s} +{extra/1e6:5.1f} M  tariff {p:7.2f} {p-p0:+5.2f} ({100*(p/p0-1):+.2f} %)')
