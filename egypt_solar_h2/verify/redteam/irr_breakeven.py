"""IRR at benchmark tariffs, break-even diesel price per benchmark, and fixed-design finance sensitivities."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L
R = json.load(open('fin_all.json'))
print('--- equity IRR / project IRR / min DSCR at the benchmark tariffs')
for n in ('B_pv_battery', 'C_pv_battery_h2_free', 'F_recommended', 'F_no_h2_sales', 'S_diesel_0.37_free', 'S_store_500', 'S_store_cavern', 'F_peak_block', 'S_store_liquid_fuel_proxy'):
    r = R[n]
    print(f"{n:28s} tariff@14% {r['tariff']:6.1f} lcoe {r['lcoe']:6.1f} capex {r['capex']/1e6:5.0f} | " + ' | '.join(
        f"{k.split(',')[0][:22]}: eq {100*v['eq']:5.1f}% pr {100*v['pr']:4.1f}% dscr {v['dscr']:.2f}" for k, v in r['at_tariff'].items()))
print('\n--- tariff vs diesel price (re-optimised cases)')
dz = [0.37, 0.60, 0.80, 1.00, 1.20]
tF = [R['S_diesel_0.37']['tariff'], R['S_diesel_0.60']['tariff'], R['F_recommended']['tariff'], R['S_diesel_1.00']['tariff'], R['S_diesel_1.20']['tariff']]
tC = [R['S_diesel_0.37_free']['tariff'], R['S_diesel_0.60_free']['tariff'], R['C_pv_battery_h2_free']['tariff'], R['S_diesel_1.00_free']['tariff'], R['S_diesel_1.20_free']['tariff']]
print('diesel USD/L   ', dz); print('H2 USD/kg      ', [round(d * H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L, 2) for d in dz])
print('with turbine   ', [round(x, 1) for x in tF]); print('optimiser free ', [round(x, 1) for x in tC])
def breakeven(ts, target):
    for i in range(len(dz) - 1):
        if (ts[i] - target) * (ts[i + 1] - target) <= 0 and ts[i] != ts[i + 1]:
            return dz[i] + (target - ts[i]) * (dz[i + 1] - dz[i]) / (ts[i + 1] - ts[i])
    return None
for name, b in BASE.benchmark_tariffs.items():
    print(f'  break-even diesel price for {name:38s} {b:5.0f}: with turbine {breakeven(tF, b)} ; free {breakeven(tC, b)}')
# consistent pairing: the same diesel price sets the hydrogen value and the diesel-genset alternative
print('\n--- consistent pairing: genset cost at the same diesel price (38 % efficiency, 40 USD/MWh non-fuel assumed here)')
for d, a, b in zip(dz, tF, tC):
    gen = d / DIESEL_LHV_KWH_PER_L / 0.38 * 1000 + 40
    print(f'  diesel {d:.2f}: genset {gen:5.0f} | plant with turbine {a:6.1f} | optimiser free {b:6.1f}')

print('\n--- fixed-design finance sensitivities (design not re-optimised: upper bound on the tariff change)')
allc = RS.cases()
def tariff(name, A=None, extra_sus=None, h2_scale=1.0, ops_patch=None):
    j = json.load(open('snapshot_cases/' + name + '.json'))
    A = A or BASE.with_(**allc[name].get('over', {}))
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    ops = dict(j['ops']); ops.update(ops_patch or {})
    s = M.streams(A, Design(**j['design']), ops)
    if extra_sus:
        sus = dict(s.sustaining)
        for y, amt in extra_sus(j['design']).items():
            sus[y] = sus.get(y, 0.0) + amt
        s = replace(s, sustaining=sus)
    s = replace(s, h2_price=s.h2_price * h2_scale)
    return F.tariff_for_equity_irr(s, fin), s
for name in ('F_recommended', 'C_pv_battery_h2_free', 'S_store_500', 'B_pv_battery'):
    A0 = BASE.with_(**allc[name].get('over', {}))
    t0, s0 = tariff(name)
    print(f'{name}: base {t0:.1f}')
    t, _ = tariff(name, A0.with_(fin_h2_escalation=0.0)); print(f'   hydrogen price flat nominal like the tariff (no 2.3 %/yr escalation): {t:.1f} ({t - t0:+.1f})')
    t, _ = tariff(name, A0.with_(fin_tariff_escalation=0.023)); print(f'   [for reference] tariff indexed at 2.3 %/yr, year-1 value: {t:.1f}')
    for net in (0.5, 1.0):
        sc = (A0.h2_price_per_kg - net) / A0.h2_price_per_kg
        t, _ = tariff(name, h2_scale=sc); print(f'   hydrogen netback after {net:.1f} USD/kg delivery/dispensing: {t:.1f} ({t - t0:+.1f})')
    t, _ = tariff(name, h2_scale=1.24 / A0.h2_price_per_kg); print(f'   same design, hydrogen at 1.24 USD/kg (pump-price parity): {t:.1f} ({t - t0:+.1f})')
    t, _ = tariff(name, h2_scale=0.0); print(f'   same design, no hydrogen revenue: {t:.1f} ({t - t0:+.1f})')
    # battery cell repower in year 15 at 60 USD/kWh (real), PCS replacement 40 USD/kW in year 13
    t, _ = tariff(name, extra_sus=lambda d: {15: 60e3 * d['bess_mwh'], 13: 40e3 * d['bess_mw']}); print(f'   battery repower yr 15 at 60 USD/kWh + PCS yr 13 at 40 USD/kW: {t:.1f} ({t - t0:+.1f})')
    t, _ = tariff(name, extra_sus=lambda d: {y: 1.2e3 * d['bess_mwh'] for y in range(2, 26)}); print(f'   battery augmentation doubled (3 %/yr fade): {t:.1f} ({t - t0:+.1f})')
    # stacks
    lo = A0.with_(bess_energy_per_kwh=85.0, bess_power_per_kw=80.0, bess_owner_adder=0.06, pv_capex_per_kwdc=380.0, fin_target_equity_irr=0.11, fin_debt_rate=0.06)
    hi = A0.with_(bess_energy_per_kwh=140.0, bess_power_per_kw=230.0, bess_owner_adder=0.15, pv_capex_per_kwdc=560.0, fin_target_equity_irr=0.17, fin_debt_rate=0.09)
    tl, _ = tariff(name, lo); th, _ = tariff(name, hi)
    print(f'   all-favourable stack (battery low, PV low, equity 11 %, debt 6 %): {tl:.1f} ; all-adverse stack: {th:.1f}')
