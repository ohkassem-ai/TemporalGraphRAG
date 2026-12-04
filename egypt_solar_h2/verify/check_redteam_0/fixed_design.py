"""Independent rebuild of the fixed-design hydrogen-price sensitivities (no LP solves). Reads results/cases only."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L

CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
allc = RS.cases()
K = H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L
print('H2 kg per diesel L factor %.4f ; base H2 price %.4f USD/kg' % (K, BASE.h2_price_per_kg))
fin0 = BASE.fin
print('levelisation factor at inflation %.4f (h2 escalating) ; flat 1.0' % F.levelisation_factor(fin0))

def load(name):
    j = json.load(open(CASES + name + '.json'))
    A = BASE.with_(**allc[name].get('over', {}))
    return j, A

def tariff(name, *, h2_esc=None, h2_price_kg=None, deduct=0.0, tar_esc=None, cap_t=None):
    """Fixed design, stored ops. h2_price_kg overrides the year-1 price; deduct is a per-kg netback deduction."""
    j, A = load(name)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    if h2_esc is not None:
        fin = replace(fin, h2_escalation=h2_esc)
    if tar_esc is not None:
        fin = replace(fin, tariff_escalation=tar_esc)
    s = M.streams(A, Design(**j['design']), j['ops'])
    p = (A.h2_price_per_kg if h2_price_kg is None else h2_price_kg) - deduct
    s = replace(s, h2_price=p * 1000.0)
    if cap_t is not None:
        s = replace(s, h2_t=min(s.h2_t, cap_t))
    return F.tariff_for_equity_irr(s, fin), s

print('\n== stored-case base tariffs via model.financials (the model as it is) ==')
base = {}
for n in ['A_pv_h2_no_battery', 'B_pv_battery', 'C_pv_battery_h2_free', 'D_csp_h2', 'F_recommended', 'F_no_h2_sales',
          'S_diesel_0.37', 'S_diesel_0.37_free', 'S_diesel_0.60', 'S_diesel_0.60_free', 'S_diesel_1.00', 'S_diesel_1.00_free',
          'S_diesel_1.20', 'S_diesel_1.20_free', 'S_h2cap_10000', 'S_h2cap_5000', 'S_h2cap_2500', 'S_store_500', 'S_store_cavern']:
    try:
        j, A = load(n)
    except FileNotFoundError:
        print(n, 'missing'); continue
    f = M.financials(A, Design(**j['design']), j['ops'])
    d = j['design']
    base[n] = f['tariff_for_equity_hurdle']
    print(f"{n:24s} tariff {f['tariff_for_equity_hurdle']:6.1f} no-H2-credit {f['tariff_for_equity_hurdle_no_h2']:6.1f} lcoe {f['lcoe']:6.1f} capex {f['capex_total']/1e6:6.0f}M "
          f"H2 {A.h2_price_per_kg:4.2f}$/kg sold {j['ops']['h2_sold_t']:7.0f} t  PV {d['pv_mwac']:5.0f} BESS {d['bess_mwh']:5.0f} ELY {d['ely_mw']:5.1f} store {d['h2_store_t']:6.1f} GT {d['gt_mw_iso']:3.0f} gt_h {j['ops']['gt_hours']:5.0f}")

B = base['B_pv_battery']
print('\n== fixed-design sensitivities ==')
for n in ('F_recommended', 'C_pv_battery_h2_free', 'S_store_500'):
    t0, s0 = tariff(n)
    print(f'{n}: base {t0:.1f}  (H2 rev y1 {s0.h2_t*s0.h2_price/1e6:.1f} M USD, elec rev at tariff {t0*s0.energy_mwh/1e6:.1f} M)')
    t, _ = tariff(n, h2_esc=0.0); print(f'   H2 price flat nominal: {t:.1f} ({t-t0:+.1f}, {100*(t/t0-1):+.1f} %)')
    t, _ = tariff(n, tar_esc=0.023); print(f'   [ref] tariff AND H2 both indexed 2.3 %/yr, year-1 tariff: {t:.1f}')
    for dd in (0.5, 1.0):
        t, _ = tariff(n, deduct=dd); print(f'   {dd} USD/kg logistics deduction (escalating H2): {t:.1f} ({t-t0:+.1f})')
    t, _ = tariff(n, h2_esc=0.0, deduct=0.5); print(f'   flat H2 + 0.5 USD/kg logistics: {t:.1f} ({t-t0:+.1f}) vs B {B:.1f}')
    t, _ = tariff(n, h2_price_kg=1.24); print(f'   H2 at 1.24 USD/kg: {t:.1f} ({t-t0:+.1f})')
    t, _ = tariff(n, h2_price_kg=0.0); print(f'   no H2 revenue: {t:.1f} ({t-t0:+.1f})')
    # break-even H2 price (escalating) at which the fixed design equals B
    for target in (B, 146.4):
        lo, hi = 0.0, 4.0
        for _ in range(60):
            m = 0.5 * (lo + hi)
            if tariff(n, h2_price_kg=m)[0] > target: lo = m
            else: hi = m
        print(f'   fixed-design break-even vs {target:.1f}: H2 {lo:.2f} USD/kg escalating = diesel {lo/K:.2f} USD/L')
    # same, with H2 flat
    lo, hi = 0.0, 6.0
    for _ in range(60):
        m = 0.5 * (lo + hi)
        if tariff(n, h2_price_kg=m, h2_esc=0.0)[0] > B: lo = m
        else: hi = m
    print(f'   fixed-design break-even vs B with FLAT H2 price: {lo:.2f} USD/kg = diesel {lo/K:.2f} USD/L')

print('\n== re-optimised stored cases: tariff vs diesel price ==')
dz = [0.37, 0.60, 0.80, 1.00, 1.20]
tF = [base.get('S_diesel_0.37'), base.get('S_diesel_0.60'), base.get('F_recommended'), base.get('S_diesel_1.00'), base.get('S_diesel_1.20')]
tC = [base.get('S_diesel_0.37_free'), base.get('S_diesel_0.60_free'), base.get('C_pv_battery_h2_free'), base.get('S_diesel_1.00_free'), base.get('S_diesel_1.20_free')]
print('diesel USD/L', dz); print('H2 USD/kg  ', [round(d*K, 2) for d in dz])
print('turbine forced', [None if x is None else round(x, 1) for x in tF])
print('optimiser free', [None if x is None else round(x, 1) for x in tC])
print('B (PV+battery) %.1f' % B)
