"""Reproduce the base tariff with finance.py and with my own builder, then price each missing item."""
import json
import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_2')
import finance as F
import model as M
import optimize as O
import run_study as RS
from params import BASE
import pf

CASES = RS.cases()


def load(name):
    d = json.load(open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/{name}.json'))
    A = BASE.with_(**CASES[name].get('over', {}))
    des = O.Design(**d['design'])
    s = M.streams(A, des, d['ops'])
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    return A, des, d, s, fin


def main(name):
    A, des, d, s, fin = load(name)
    p_code = F.tariff_for_equity_irr(s, fin)
    p_mine = pf.tariff(s, fin)
    stored = d.get('fin', {}).get('tariff_for_equity_hurdle') if isinstance(d.get('fin'), dict) else None
    b = pf.build(s, fin, p_mine)
    cfc = F.cashflows(s, fin, p_code)
    print(f'=== {name} ===')
    print(f'capex {s.capex/1e6:.1f} M  energy {s.energy_mwh:.0f} MWh  H2 sold {s.h2_t:.0f} t at {s.h2_price:.0f} USD/t  '
          f'fixed opex {s.fixed_opex/1e6:.2f} M  var opex {s.var_opex/1e6:.2f} M')
    print(f'tariff for 14 %: finance.py {p_code:.3f} | my builder {p_mine:.3f} | stored {stored}')
    print(f'max abs diff of equity cash flow vs finance.py at the same tariff: '
          f'{np.max(np.abs(pf.build(s, fin, p_code)["cf"] - cfc["equity_cf"])):.3e} USD')
    print(f'debt at COD {b["debt0"]/1e6:.1f} M, equity {b["equity_in"]/1e6:.1f} M, IDC+fees {b["idc"]/1e6:.1f} M, '
          f'debt service {b["ds"][0]/1e6:.2f} M/yr, 6 months = {0.5*b["ds"][0]/1e6:.2f} M')
    rev1 = b['rev_e_gross'][0] + b['rev_h'][0]
    print(f'year-1 gross revenue {rev1/1e6:.1f} M (elec {b["rev_e_gross"][0]/1e6:.1f}, H2 {b["rev_h"][0]/1e6:.1f}); '
          f'45 days = {45/365*rev1/1e6:.1f} M; tax yr1 {b["tax"][0]/1e6:.1f} M, yr10 {b["tax"][9]/1e6:.1f} M')
    out = {}

    def run(label, **kw):
        p = pf.tariff(s, fin, **kw)
        irr = pf.eq_irr(s, fin, p_mine, **kw)
        r = pf.build(s, fin, p, **kw)
        out[label] = dict(tariff=p, d=p - p_mine, pct=100 * (p / p_mine - 1), irr_at_reported=irr)
        print(f'  {label:86s} {p:7.2f} {p - p_mine:+6.2f} {100*(p/p_mine-1):+6.2f} %   IRR at reported tariff {irr*100:5.2f} %'
              f'   minDSCR {np.nanmin(r["dscr"][:r["n"]]):.2f}')
        return p

    print('-- single items')
    run('base')
    run('commitment fee 0.50 % on undrawn debt', commitment_fee=0.005)
    run('commitment fee 0.75 % on undrawn debt', commitment_fee=0.0075)
    run('commitment fee 1.00 % on undrawn debt', commitment_fee=0.01)
    run('DSRA 6 mo, letter of credit 1.5 %', dsra_months=6, dsra_mode='lc', dsra_lc_fee=0.015)
    run('DSRA 6 mo, letter of credit 2.0 %', dsra_months=6, dsra_mode='lc', dsra_lc_fee=0.02)
    run('DSRA 6 mo, cash in funded cost (70 % debt), yield 3.5 %', dsra_months=6, dsra_mode='funded', dsra_yield=0.035)
    run('DSRA 6 mo, cash in funded cost (70 % debt), yield 0 %', dsra_months=6, dsra_mode='funded', dsra_yield=0.0)
    run('DSRA 6 mo, all-equity cash at COD, yield 3.5 %', dsra_months=6, dsra_mode='equity', dsra_yield=0.035)
    run('DSRA 6 mo, all-equity cash, paid in with last construction draw (index C-1), 3.5 %', dsra_months=6,
        dsra_mode='equity', dsra_yield=0.035, dsra_t_in=len(fin.constr_split) - 1)
    run('receivables 45 d of revenue, revolver 7.5 %', recv_days=45, wc_mode='revolver')
    run('receivables 45 d, in funded cost (70 % debt)', recv_days=45, wc_mode='funded')
    run('receivables 45 d, equity', recv_days=45, wc_mode='equity')
    run('receivables 30 d, equity', recv_days=30, wc_mode='equity')
    run('receivables 45 d less payables 30 d of opex, equity', recv_days=45, pay_days=30, wc_mode='equity')
    run('receivables 45 d less payables 30 d of opex, revolver', recv_days=45, pay_days=30, wc_mode='revolver')
    run('tax paid 10 months after accrual (offset, alone)', tax_lag=10 / 12)
    run('receivables 45 d, payables 30 d, tax lag 10 mo, equity', recv_days=45, pay_days=30, tax_lag=10 / 12, wc_mode='equity')
    run('health levy 0.25 % of gross revenue, not deductible', health_levy=0.0025)
    run('decommissioning 2 % of capex in year 25', decom_frac=0.02)
    run('decommissioning 5 % of capex in year 25', decom_frac=0.05)
    print('-- combinations')
    common = dict(health_levy=0.0025, decom_frac=0.02)
    run('LOW: LC 2 %, revolver on net WC (45 d - 30 d payables), levy, decom, NO commitment fee', dsra_months=6, dsra_mode='lc',
        recv_days=45, pay_days=30, wc_mode='revolver', **common)
    run('reviewer "cheap" re-done: LC 2 %, revolver 45 d, levy, decom, commitment fee 0.75 %', dsra_months=6, dsra_mode='lc',
        recv_days=45, wc_mode='revolver', commitment_fee=0.0075, **common)
    run('same without commitment fee (what the reviewer\'s +3.5 actually contains net of the monthly-IDC switch)',
        dsra_months=6, dsra_mode='lc', recv_days=45, wc_mode='revolver', **common)
    run('reviewer "middle" re-done: DSRA in funded cost 3.5 %, equity WC 45 d, levy, decom, no commitment fee',
        dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45, wc_mode='equity', **common)
    run('same + commitment fee 0.75 %', dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45,
        wc_mode='equity', commitment_fee=0.0075, **common)
    run('reviewer "cash" re-done: equity DSRA 3.5 %, equity WC 45 d, levy, decom, commitment fee 0.75 %',
        dsra_months=6, dsra_mode='equity', dsra_yield=0.035, recv_days=45, wc_mode='equity', commitment_fee=0.0075, **common)
    run('CENTRAL (mine): DSRA and WC both in funded cost at 70 % debt, 3.5 % yield, fee 0.75 %, levy, decom',
        dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45, pay_days=30, wc_mode='funded',
        commitment_fee=0.0075, **common)
    run('CENTRAL + tax paid 10 months in arrears', dsra_months=6, dsra_mode='funded', dsra_yield=0.035, recv_days=45,
        pay_days=30, wc_mode='funded', tax_lag=10 / 12, commitment_fee=0.0075, **common)
    run('FLOOR: only items that are not structure-dependent: commitment fee 0.75 %, levy, LC 1.5 %', dsra_months=6,
        dsra_mode='lc', dsra_lc_fee=0.015, commitment_fee=0.0075, health_levy=0.0025)
    json.dump(out, open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_2/items_{name}.json', 'w'), indent=1)


if __name__ == '__main__':
    for nm in (sys.argv[1:] or ['F_recommended']):
        main(nm)
