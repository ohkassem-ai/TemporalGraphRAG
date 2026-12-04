"""Value of each finance convention on the F_recommended tariff (USD/MWh for a 14 % equity IRR). Uses cf.py only."""
import sys, json
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
S, F, levy = I[name]['streams'], I[name]['fin'], I[name]['land_levy']
base_kw = dict(levy=levy)
p0 = X.tariff_for_equity(S, F, **base_kw)
wacc = F['gearing'] * F['debt_rate'] * (1 - F['tax']) + (1 - F['gearing']) * F['target_equity_irr']
l0 = X.tariff_for_project(S, F, wacc, **base_kw)
out = {}
print(f'{name}: base tariff {p0:.3f}  LCOE {l0:.3f}')
print(f'{"convention":78s} {"tariff":>8s} {"d":>7s} {"d %":>7s} {"LCOE":>8s} {"dLCOE":>7s}  notes')

def run(label, lcoe=True, note='', **kw):
    k = dict(base_kw, **kw)
    p = X.tariff_for_equity(S, F, **k)
    try:
        l = X.tariff_for_project(S, F, wacc, **k) if lcoe else float('nan')
    except Exception:
        l = float('nan')
    s = X.summary(S, F, p, **k)
    extra = f'debt {s["debt"]/1e6:.0f} idc {s["idc"]/1e6:.1f} fees {s["fees"]/1e6:.1f} eq {s["equity"]/1e6:.0f} minDSCR {s["min_dscr"]:.2f} projIRR {s["project_irr"]*100:.2f}%'
    print(f'{label:78s} {p:8.2f} {p - p0:+7.2f} {100 * (p / p0 - 1):+7.2f} {l:8.2f} {l - l0:+7.2f}  {extra} {note}')
    out[label] = dict({k_: float(v) for k_, v in s.items()}, tariff=p, d=p - p0, pct=100 * (p / p0 - 1), lcoe=l, dlcoe=l - l0)
    return p

print('-- 1 construction timing and IDC')
run('base (annual, draws mid-year, COD at year end, ops flows 1 yr after last draw)')
run('monthly draws + monthly compounding, same 40/60 split', idc_mode='monthly')
run('monthly + 0.75 % p.a. commitment fee on undrawn debt', idc_mode='monthly', commitment_fee=0.0075)
run('monthly + commitment fee + whole 2 % fee on total debt at financial close', idc_mode='monthly', commitment_fee=0.0075, fee_upfront=True)
run('operating flows a further 0.25 yr later (semi-annual distributions)', op_shift=0.25)
run('operating flows a further 0.5 yr later (true year-end ops vs mid-year draws)', op_shift=0.5)
Fs = dict(F, constr_split=(0.25, 0.45, 0.30))
p = X.tariff_for_equity(S, Fs, **base_kw); print(f'{"3-year construction 25/45/30 (CSP-style, for reference)":78s} {p:8.2f} {p-p0:+7.2f} {100*(p/p0-1):+7.2f}')
out['3-year construction'] = dict(tariff=p, d=p - p0)
Fs = dict(F, constr_split=(1.0,))
p = X.tariff_for_equity(S, Fs, **base_kw); print(f'{"1-year construction":78s} {p:8.2f} {p-p0:+7.2f} {100*(p/p0-1):+7.2f}')
print('-- 2 debt sizing')
run('debt = 70 % of overnight capex only (equity funds IDC and fees)', debt_on='overnight')
Fs = dict(F, upfront_fee=0.0)
p = X.tariff_for_equity(S, Fs, **base_kw); print(f'{"no upfront fee (value of the 2 % fee)":78s} {p:8.2f} {p-p0:+7.2f} {100*(p/p0-1):+7.2f}')
out['no upfront fee'] = dict(tariff=p, d=p - p0)
print('-- 3 debt profile (same debt amount)')
run('equal principal instalments', debt_profile='equal_principal')
run('sculpted to CFADS (constant DSCR)', debt_profile='sculpt')
print('-- 4 tax depreciation')
run('SL 20 yr, losses expire after 5 yr', loss_expiry=5)
run('25 % declining balance, unlimited loss carry-forward', dep='db25')
run('25 % declining balance, losses expire after 5 yr (Egypt statutory)', dep='db25', loss_expiry=5)
run('30 % first-year + 25 % DB, losses expire after 5 yr', dep='db25_30', loss_expiry=5)
run('SL 10 yr', dep_years=10)
run('SL 25 yr', dep_years=25)
run('no tax at all (bound)', tax_rate=0.0)
print('-- 5 sustaining capex')
run('sustaining capex capitalised, SL 10 yr', capitalise_sustaining=True)
run('sustaining capex capitalised, 25 % DB (with DB on initial capex, 5 yr expiry)', capitalise_sustaining=True, dep='db25', loss_expiry=5)
print('-- 6 escalation conventions')
run('tariff indexed at 2.3 %/yr (year-1 tariff shown)', tariff_esc=F['inflation'])
run('hydrogen price flat nominal', h2_esc=0.0)
run('tariff AND hydrogen both flat, costs escalate', h2_esc=0.0)
print('-- 8 missing items')
run('6-month DSRA, cash funded by equity at COD, earns 3.5 %, released yr 18', dsra_months=6, dsra_interest=0.035, lcoe=False)
run('6-month DSRA, cash funded by equity, earns 0 %', dsra_months=6, lcoe=False)
run('working capital 45 days of revenue', wc_days=45)
run('decommissioning 2 % of capex (escalated) in year 25', decom_frac=0.02)
run('health-insurance levy 0.25 % of gross revenue, not deductible', health_levy=0.0025)
run('dividend withholding tax 10 % on all positive distributions', div_wht=0.10, lcoe=False)
run('dividend withholding tax 5 %', div_wht=0.05, lcoe=False)
run('VAT 5 % + customs 2 % on all capex (x1.055)', capex_mult=1.055)
run('VAT + customs on non-PV capex only (x1.035 overall)', capex_mult=1 + 0.055 * (1 - 378.7 / 1024.0))
run('ALL of: DSRA(3.5 %), WC 45 d, decom 2 %, health levy, commitment fee (monthly IDC)', dsra_months=6, dsra_interest=0.035, wc_days=45, decom_frac=0.02,
    health_levy=0.0025, idc_mode='monthly', commitment_fee=0.0075, lcoe=False)
run('ALL above + dividend WHT 10 %', dsra_months=6, dsra_interest=0.035, wc_days=45, decom_frac=0.02,
    health_levy=0.0025, idc_mode='monthly', commitment_fee=0.0075, div_wht=0.10, lcoe=False)
run('ALL above + WHT 10 % + VAT/customs on non-PV capex', dsra_months=6, dsra_interest=0.035, wc_days=45, decom_frac=0.02,
    health_levy=0.0025, idc_mode='monthly', commitment_fee=0.0075, div_wht=0.10, capex_mult=1 + 0.055 * (1 - 378.7 / 1024.0), lcoe=False)
json.dump(out, open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/conventions_{name}.json', 'w'), indent=1)

# real vs nominal
print('\n-- levelised cost definitions')
for lab, kw in (('flat nominal, H2 credited', {}), ('indexed 2.3 % (constant 2027 USD), H2 credited', dict(tariff_esc=F['inflation']))):
    print(f'  LCOE at WACC {wacc*100:.2f} %: {lab:50s} {X.tariff_for_project(S, F, wacc, **dict(base_kw, **kw)):.2f}')
S0 = dict(S, h2_t=0.0)
for lab, kw in (('flat nominal, no H2 credit', {}), ('indexed 2.3 %, no H2 credit', dict(tariff_esc=F['inflation']))):
    print(f'  LCOE at WACC {wacc*100:.2f} %: {lab:50s} {X.tariff_for_project(S0, F, wacc, **dict(base_kw, **kw)):.2f}')
    print(f'  tariff for 14 %: {lab:50s} {X.tariff_for_equity(S0, F, **dict(base_kw, **kw)):.2f}')
# LCOE at the project IRR actually needed
s = X.summary(S, F, p0, **base_kw)
print(f"  project IRR at the 14 pct tariff: {s['project_irr']*100:.3f} pct vs WACC {wacc*100:.3f} pct ; LCOE discounted at that project IRR = {X.tariff_for_project(S, F, s['project_irr'], **base_kw):.2f} ; equity IRR if tariff = LCOE(WACC) {l0:.2f}: {X.summary(S, F, l0, **base_kw)['equity_irr']*100:.2f} pct")
# like-for-like benchmark comparison: equity IRR at benchmark tariffs when the tariff is indexed like the H2 price
print('  equity IRR at benchmark tariffs:   flat nominal (report)   indexed 2.3 %/yr (same basis as the H2/diesel price)   flat tariff AND flat H2 price')
for p in (50.0, 93.0, 120.0, 138.0, 240.0):
    a = X.summary(S, F, p, **base_kw); b = X.summary(S, F, p, **dict(base_kw, tariff_esc=F['inflation'])); c = X.summary(S, F, p, **dict(base_kw, h2_esc=0.0))
    print(f"    {p:6.0f}: {a['equity_irr']*100:6.2f} % (proj {a['project_irr']*100:5.2f} %, minDSCR {a['min_dscr']:.2f})   {b['equity_irr']*100:6.2f} % (proj {b['project_irr']*100:5.2f} %, minDSCR {b['min_dscr']:.2f})   {c['equity_irr']*100:6.2f} % (proj {c['project_irr']*100:5.2f} %, minDSCR {c['min_dscr']:.2f})")
yy = np.arange(1, 26)
for r, lab in ((0.14, 'equity hurdle 14 %'), (wacc, 'WACC')):
    d = (1 + r) ** (-yy); lf = np.sum(1.023 ** (yy - 1) * d) / np.sum(d)
    print(f'  flat-nominal equivalents of benchmarks that escalate 2.3 %/yr, levelised at {lab}: factor {lf:.4f} -> ' + ', '.join(f'{b:.0f}->{b*lf:.0f}' for b in (50, 93, 120, 138, 240)))
# WHT: sponsor-level IRR at the base tariff
for w in (0.05, 0.10):
    print(f"  sponsor-level equity IRR at {p0:.2f} with {w*100:.0f} % dividend WHT on all distributions: {X.summary(S, F, p0, **dict(base_kw, div_wht=w))['equity_irr']*100:.2f} %")
# levelisation factors
y = np.arange(1, 26)
for r in (0.14, wacc):
    d = (1 + r) ** (-y); print('  levelisation factor of a 2.3 %%-escalating stream at %.2f %%: %.4f' % (r * 100, np.sum(1.023 ** (y - 1) * d) / np.sum(d)))
