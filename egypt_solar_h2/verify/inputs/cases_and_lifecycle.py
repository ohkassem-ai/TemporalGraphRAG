"""Input-fidelity lens, part 2: stored cases re-priced with their own assumptions, battery end-of-life,
funding items the finance model leaves out, break-even values of the hydrogen-side inputs, CSP cost basis."""
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import finance as F
import model as M
import run_study as RS
from optimize import Design
from params import BASE

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
REC = dict(gt_units=1, h2_reserve_hours=8.0)
allc = RS.cases()
res = {}


def load(name):
    j = json.load(open(os.path.join(CASES, name + '.json')))
    return j, Design(**j['design']), j['ops']


print('--- stored cases at their own assumptions ---')
names = ['A_pv_h2_no_battery', 'B_pv_battery', 'C_pv_battery_h2_free', 'D_csp_h2', 'F_recommended', 'F_no_h2_sales',
         'S_diesel_0.37', 'S_diesel_0.60', 'S_diesel_1.00', 'S_diesel_0.60_free', 'S_diesel_0.37_free', 'S_ely_low', 'S_ely_high', 'S_ely_53p5',
         'S_store_500', 'S_store_300', 'S_store_cavern', 'S_store_high', 'S_bess_low', 'S_bess_high', 'S_pv_low', 'S_pv_high',
         'S_h2cap_2500', 'S_h2cap_5000', 'S_h2cap_10000', 'E_csp_china_cost', 'E_csp_cost_x0.45', 'E_one_tower_forced', 'S_gt_combined_cycle']
for n in names:
    p = os.path.join(CASES, n + '.json')
    if not os.path.exists(p):
        print(n, 'missing'); continue
    j, d, ops = load(n)
    if 'design' not in j:
        print(n, 'no design'); continue
    A = BASE.with_(**allc[n].get('over', {}))
    f = M.financials(A, d, ops)
    res[n] = dict(tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'], capex=f['capex_total'], design=j['design'],
                  h2_sold=ops['h2_sold_t'], gt_hours=ops['gt_hours'], ely_flh=ops['ely_hours_fl'], no_h2=f['tariff_for_equity_hurdle_no_h2'])
    dd = j['design']
    print('%-24s tariff %6.1f LCOE %6.1f capex %7.1f M | PV %5.0f CSP %5.0f TES %6.0f PB %4.0f BESS %4.0f/%5.0f ELY %4.0f STORE %4.0f GT %3.0f | H2 sold %6.0f t, GT h %5.0f, ely FLH %5.0f'
          % (n, f['tariff_for_equity_hurdle'], f['lcoe'], f['capex_total'] / 1e6, dd['pv_mwac'], dd['csp_field_mwt'], dd['tes_mwht'], dd['pb_mwt'],
             dd['bess_mw'], dd['bess_mwh'], dd['ely_mw'], dd['h2_store_t'], dd['gt_mw_iso'], ops['h2_sold_t'], ops['gt_hours'], ops['ely_hours_fl']))

# ------------------------------------------------------------------------------------------------------
j, d, ops = load('F_recommended')
A0 = BASE.with_(**REC)
fin = replace(A0.fin, elec_revenue_levy=A0.land_levy)
s = M.streams(A0, d, ops)
t0 = F.tariff_for_equity_irr(s, fin)
print('\nF_recommended baseline tariff %.2f' % t0)
jn, dn, opsn = load('F_no_h2_sales')
An = BASE.with_(**allc['F_no_h2_sales']['over'])
tn = M.financials(An, dn, opsn)['tariff_for_equity_hurdle']
print('F_no_h2_sales tariff %.2f  -> hydrogen export is worth %.2f USD/MWh' % (tn, tn - t0))

print('\n--- break-even of each hydrogen-side input (F_recommended fixed design = F_no_h2_sales tariff) ---')


def bis(fn, lo, hi, target):
    flo = fn(lo) - target
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        fm = fn(mid) - target
        if (fm > 0) == (flo > 0):
            lo, flo = mid, fm
        else:
            hi = mid
    return 0.5 * (lo + hi)


T = lambda A, o=None: M.financials(A, d, o or ops)['tariff_for_equity_hurdle']
be_capex = bis(lambda x: T(A0.with_(ely_capex_per_kw=x)), 1200, 3000, tn)
be_diesel = bis(lambda x: T(A0.with_(diesel_price_per_l=x)), 0.3, 0.8, tn)


def with_kwh(k):
    o = dict(ops)
    o['h2_sold_t'] = ops['ely_mwh'] / (k / (1 - A0.h2_loss_frac)) - ops['h2_to_gt_t']
    return T(A0.with_(ely_kwh_per_kg=k), o)


be_kwh = bis(with_kwh, 49, 80, tn)
print('break-even electrolyser capex %.0f USD/kW (base 1200; recalled IEA range for Chinese units abroad 1500-2400)' % be_capex)
print('break-even diesel price %.3f USD/L = H2 %.2f USD/kg (base 0.80 / 2.67)' % (be_diesel, be_diesel * 33.33 / 9.97))
print('break-even consumption %.1f kWh/kg (base 49)' % be_kwh)
res['breakeven'] = dict(ely_capex=be_capex, diesel=be_diesel, h2=be_diesel * 33.33 / 9.97, kwh=be_kwh, tariff_no_sales=tn)

print('\n--- combinations at fixed F_recommended design ---')


def combo(label, capex=1200.0, diesel=0.80, kwh=49.0, extra=None):
    o = dict(ops)
    o['h2_sold_t'] = ops['ely_mwh'] / (kwh / (1 - A0.h2_loss_frac)) - ops['h2_to_gt_t']
    A = A0.with_(ely_capex_per_kw=capex, diesel_price_per_l=diesel, ely_kwh_per_kg=kwh, **(extra or {}))
    t = T(A, o)
    print('%-70s tariff %7.2f (%+5.1f %%)' % (label, t, 100 * (t / t0 - 1)))
    res.setdefault('combos', {})[label] = t
    return t


combo('ely 1500 + diesel 0.65', 1500, 0.65)
combo('ely 1500 + diesel 0.65 + 53.5 kWh/kg', 1500, 0.65, 53.5)
combo('ely 1500 + 53.5 kWh/kg', 1500, 0.80, 53.5)
combo('ely 1800 + diesel 0.65 + 53.5 kWh/kg', 1800, 0.65, 53.5)
combo('ely 1500 + diesel 0.41 (Egyptian pump)', 1500, 0.41)

# ------------------------------------------------------------------------------------------------------
print('\n--- battery end of life (25-year model, research: 20-year / 7,300-cycle life, EOL 65 % SOH) ---')
cc = M.component_costs(A0)


def tariff_with_sustaining(extra: dict, drop_aug_after: int | None = None):
    sus = dict(s.sustaining)
    if drop_aug_after is not None:
        for y in range(drop_aug_after + 1, fin.life + 1):
            sus[y] = sus.get(y, 0.0) - A0.bess_augment_per_kwh_yr * 1000.0 * d.bess_mwh
    for y, amt in extra.items():
        sus[y] = sus.get(y, 0.0) + amt
    return F.tariff_for_equity_irr(replace(s, sustaining=sus), fin)


for yr in (15, 18, 20):
    for cost in (55.0, 85.0):
        t = tariff_with_sustaining({yr: cost * 1000.0 * d.bess_mwh}, drop_aug_after=yr)
        print('DC-block replacement in year %d at %3.0f USD/kWh (real 2026), augmentation stops after: tariff %.2f (%+.2f, %+.1f %%)'
              % (yr, cost, t, t - t0, 100 * (t / t0 - 1)))
        res.setdefault('bess_replacement', {})['y%d_%d' % (yr, cost)] = t
# sustaining already in the model
aug = A0.bess_augment_per_kwh_yr * 1000.0 * d.bess_mwh
print('modelled augmentation: %.2f M USD/yr real from year 2 = %.1f %% of nameplate energy over 24 years at 80 USD/kWh; cumulative %.0f M real'
      % (aug / 1e6, 100 * 24 * 0.015, aug * 24 / 1e6))
t_noaug = tariff_with_sustaining({}, drop_aug_after=1)
print('value of all battery augmentation in the tariff: %.2f USD/MWh' % (t0 - t_noaug))
# faster fade 2.5 %/yr (research high) -> 2.0 USD/kWh-yr
t = tariff_with_sustaining({y: (2.0 - 1.2) * 1000.0 * d.bess_mwh for y in range(2, 26)})
print('fade 2.5 %%/yr (augmentation 2.0 USD/kWh-yr): tariff %.2f (%+.2f)' % (t, t - t0))

# ------------------------------------------------------------------------------------------------------
print('\n--- funding items not in finance.py (research finance table: DSRA, receivables, decommissioning) ---')


def tariff_extra(dsra_months=0.0, wc_days=0.0, decom_frac=0.0, health=0.0, dsra_yield=0.035):
    C, N = len(fin.constr_split), fin.life

    def npv_eq(p):
        cf = F.cashflows(s, fin, p)
        eq = cf['equity_cf'].copy()
        ds = cf['debt_service']
        n = min(fin.debt_tenor, N)
        # DSRA: funded by equity at COD (last construction period), earns interest, released with the last debt service
        if dsra_months:
            bal = dsra_months / 12.0 * ds[0]
            eq[C - 1] -= bal
            for i in range(n):
                eq[C + i] += dsra_yield * bal * (1 - fin.tax)
            eq[C + n - 1] += bal
        if wc_days:
            wc = wc_days / 365.0 * cf['revenue']
            dwc = np.diff(np.concatenate([[0.0], wc]))
            eq[C:] -= dwc
            eq[-1] += wc[-1]
        if decom_frac:
            eq[-1] -= decom_frac * s.capex * (1 + fin.inflation) ** (N - 1) * (1 - fin.tax)
        if health:
            eq[C:] -= health * cf['revenue']
        return F.npv(eq, fin.target_equity_irr)

    return F._solve_tariff(s, fin, npv_eq)


for lab, kw in (('6-month DSRA (equity funded, 3.5 % yield)', dict(dsra_months=6)),
                ('45 days receivables', dict(wc_days=45)),
                ('2 % decommissioning at year 25', dict(decom_frac=0.02)),
                ('0.25 % of revenue health-insurance contribution', dict(health=0.0025)),
                ('all four', dict(dsra_months=6, wc_days=45, decom_frac=0.02, health=0.0025))):
    t = tariff_extra(**kw)
    print('%-52s tariff %.2f (%+.2f, %+.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))
    res.setdefault('funding', {})[lab] = t

# ------------------------------------------------------------------------------------------------------
print('\n--- CSP cost basis (SAM defaults are ~2020 USD; ATB 2024 = 1.14x in 2022 USD; research high = +25 %) ---')
jd, dd, opsd = load('D_csp_h2')
Ad = BASE.with_(**allc['D_csp_h2'].get('over', {}))
fd = M.financials(Ad, dd, opsd)
print('D_csp_h2 base tariff %.1f capex %.0f M split %s' % (fd['tariff_for_equity_hurdle'], fd['capex_total'] / 1e6,
                                                          {k: round(v / 1e6) for k, v in fd['capex'].items() if v > 0}))
for m in (1.14, 1.25):
    f = M.financials(Ad.with_(csp_cost_mult=m), dd, opsd)
    print(' csp_cost_mult %.2f at fixed design: tariff %.1f (%+.1f %%)' % (m, f['tariff_for_equity_hurdle'],
                                                                         100 * (f['tariff_for_equity_hurdle'] / fd['tariff_for_equity_hurdle'] - 1)))
    res.setdefault('csp', {})['mult_%.2f' % m] = f['tariff_for_equity_hurdle']
res['csp']['base'] = fd['tariff_for_equity_hurdle']
# CSP stand-alone cost check against the research SAM run: SM 2.4 / 10 h, 115 MWe gross
ccb = M.component_costs(BASE)
pb = 115.0 / BASE.csp_pb_gross_eff
cap = ccb['pb_mwt']['capex'] * pb + ccb['csp_field_mwt']['capex'] * 2.4 * pb + ccb['tes_mwht']['capex'] * 10 * pb
print('model cost of SAM reference tower (115 MWe gross, SM 2.4, 10 h): %.0f M incl. 3 %% adder = %.0f USD/kWe net(101.7); research SAM run 618 M excl. US land+tax (6,076/kWe)'
      % (cap / 1e6, cap / 101.7e3))
res['csp']['ref_tower_capex_musd'] = cap / 1e6

json.dump(res, open(os.path.join(HERE, 'cases_and_lifecycle.json'), 'w'), indent=1, default=float)
