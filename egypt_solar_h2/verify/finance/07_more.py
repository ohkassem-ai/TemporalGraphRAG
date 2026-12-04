"""Escalation decomposition, combined missing items under cheap / expensive structures, CSP construction period,
battery replacement sensitivity."""
import sys, json
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
S, F, levy = I['F_recommended']['streams'], I['F_recommended']['fin'], I['F_recommended']['land_levy']
kw = dict(levy=levy)
p0 = X.tariff_for_equity(S, F, **kw)
b = X.build(S, F, p0, **kw); n, N = b['n'], b['N']
T = lambda Sx=S, Fx=F, **k: X.tariff_for_equity(Sx, Fx, **dict(kw, **k))
show = lambda lab, p: print(f'  {lab:86s} {p:7.2f}  {p - p0:+6.2f}  {100*(p/p0-1):+6.2f} %')
print(f'--- escalation decomposition (F_recommended, tariff for 14 pct; base {p0:.2f}) ---')
show('base: tariff flat, H2 price +2.3 %/yr, costs +2.3 %/yr', p0)
show('H2 price flat, costs +2.3 %/yr', T(h2_esc=0.0))
show('H2 price +2.3 %/yr, costs flat (inflation 0 on opex and sustaining)', T(Fx=dict(F, inflation=0.0), h2_esc=0.023))
show('nothing escalates (inflation 0, H2 flat): pure constant-price economics', T(Fx=dict(F, inflation=0.0), h2_esc=0.0))
show('everything indexed 2.3 % incl. tariff (year-1 tariff)', T(tariff_esc=0.023))
show('opex and H2 price both moved from 2027 to 2029 price level (x1.023^2) before escalation', T(Sx=dict(S, fixed_opex=S['fixed_opex']*1.023**2, var_opex=S['var_opex']*1.023**2, h2_price=S['h2_price']*1.023**2,
     sustaining={k: v*1.023**2 for k, v in S['sustaining'].items()})))

print('--- combined missing items ---')
lc = np.where(np.arange(1, N + 1) <= n, 0.02 * 0.5 * b['ds'][0], 0.0)
wcf = 0.075 * 45 / 365 * (b['rev_e_gross'] + b['rev_h'])
cheap = dict(extra_cost=lc + wcf, decom_frac=0.02, health_levy=0.0025, idc_mode='monthly', commitment_fee=0.0075)
show('cheap structures: DSRA by LC 2 %, WC revolver 7.5 %, decom 2 %, health levy, commitment fee', T(**cheap))
exp = dict(dsra_months=6, dsra_interest=0.035, wc_days=45, decom_frac=0.02, health_levy=0.0025, idc_mode='monthly', commitment_fee=0.0075)
show('cash structures: equity-funded DSRA (3.5 %), equity-funded WC 45 d, decom, health levy, commitment fee', T(**exp))
mid = dict(dsra_months=6, dsra_interest=0.035, dsra_geared=True, wc_days=45, decom_frac=0.02, health_levy=0.0025, commitment_fee=0.0)
show('middle: DSRA inside funded cost (70 % debt), equity WC, decom, health levy (annual IDC)', T(**mid))
show('cheap structures + operating flows 0.25 yr later', T(**dict(cheap, op_shift=0.25)))
show('cash structures + operating flows 0.25 yr later', T(**dict(exp, op_shift=0.25)))
show('cheap + 0.25 yr + VAT/customs 5.5 % on non-PV capex', T(**dict(cheap, op_shift=0.25, capex_mult=1 + 0.055 * (1 - 378.7 / 1024.0))))
for k_, lab in ((cheap, 'cheap'), (exp, 'cash')):
    s = X.summary(S, F, p0, **dict(kw, **k_)); print(f'    equity IRR at the reported tariff {p0:.2f} with {lab} structures: {s["equity_irr"]*100:.2f} %')
s = X.summary(S, F, p0, **dict(kw, op_shift=0.25)); print(f'    equity IRR at the reported tariff with flows 0.25 yr later: {s["equity_irr"]*100:.2f} % ; 0.5 yr: {X.summary(S, F, p0, **dict(kw, op_shift=0.5))["equity_irr"]*100:.2f} %')

print('--- battery cell replacement sensitivity (not in the sustaining schedule) ---')
mwh = I['F_recommended']['design']['bess_mwh']; mw = I['F_recommended']['design']['bess_mw']
for yr, usd in ((15, 60.0), (15, 80.0), (13, 60.0)):
    sus = dict(S['sustaining']); key = str(yr) if str(yr) in sus else yr
    sus[key] = sus.get(key, 0.0) + usd * 1000.0 * mwh
    show(f'cells replaced in year {yr} at {usd:.0f} USD/kWh (year-1 dollars) = {usd*mwh/1e3:.0f} M, augmentation kept', T(Sx=dict(S, sustaining=sus)))
sus = dict(S['sustaining']); key = '14' if '14' in sus else 14
sus[key] = sus.get(key, 0.0) + 40.0 * 1000.0 * mw
show('battery PCS replaced in year 14 at 40 USD/kW', T(Sx=dict(S, sustaining=sus)))
print('    sustaining schedule in the model (year-1 M USD): yr2 %.2f, yr14 %.2f, total %.1f = %.1f %% of capex; battery augmentation %.2f M/yr = %.2f %% of battery energy capex per year' % (
    S['sustaining'].get('2', S['sustaining'].get(2)) / 1e6, S['sustaining'].get('14', S['sustaining'].get(14)) / 1e6, sum(S['sustaining'].values()) / 1e6,
    100 * sum(S['sustaining'].values()) / S['capex'], 1.2 * mwh / 1e3, 100 * 1.2 / (110 * 1.1 * 1.03)))

print('--- CSP cases: 24-month (model) vs 36-month construction (research log: 25/45/30) ---')
for c in ('D_csp_h2', 'E_one_tower_forced', 'E_csp_cost_x0.45'):
    Sc, Fc = I[c]['streams'], I[c]['fin']
    a = X.tariff_for_equity(Sc, Fc, levy=levy); d = X.tariff_for_equity(Sc, dict(Fc, constr_split=(0.25, 0.45, 0.30)), levy=levy)
    print(f'  {c:22s} tariff {a:7.2f} -> {d:7.2f}  ({d-a:+.2f}, {100*(d/a-1):+.1f} %)')
