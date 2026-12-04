import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE
allc = RS.cases()
C = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
# marginal PV: share of an extra MW's energy that lands in hours already curtailing
for name in ('F_recommended', 'F_no_h2_sales'):
    h = {k: v.astype(float) for k, v in np.load(C + name + '_hourly.npz').items()}
    A = BASE.with_(**allc[name].get('over', {})); tech, costs = M.lp_inputs(A)
    cfh = M.profiles(A, 2009).pv_cf
    cur = (h['pv_avail'] - h['pv']) > 0.5
    print(f'{name}: average curtailment {100*(1-h["pv"].sum()/h["pv_avail"].sum()):.1f} %, marginal (share of an extra MW landing in curtailing hours) {100*cfh[cur].sum()/cfh.sum():.0f} %; '
          f'usable marginal MWh/MW-yr {cfh[~cur].sum():.0f} -> needs {costs.cap["pv_mwac"]/cfh[~cur].sum():.0f} USD per usable MWh to pay for the last MW')
def tariff(name, h2_scale=1.0, flat=False, credit=None):
    j = json.load(open('snapshot_cases/' + name + '.json')); A = BASE.with_(**allc[name].get('over', {}))
    if flat: A = A.with_(fin_h2_escalation=0.0)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, Design(**j['design']), j['ops']); s = replace(s, h2_price=s.h2_price * h2_scale)
    if credit is None:
        return F.tariff_for_equity_irr(s, fin)
    lo, hi = 0.0, fin.gearing
    for _ in range(40):
        g = 0.5 * (lo + hi); fg = replace(fin, gearing=g); tg = F.tariff_for_equity_irr(s, fg)
        if F.evaluate(replace(s, h2_t=s.h2_t * credit), fg, tg)['min_dscr'] >= 1.30: lo = g
        else: hi = g
    return F.tariff_for_equity_irr(s, replace(fin, gearing=lo))
p0 = BASE.h2_price_per_kg
print('\nfixed-design tariffs (USD/MWh); compare PV+battery 142.7 (2009 only) / 146.4 (19-year firm)')
for name in ('C_pv_battery_h2_free', 'F_recommended'):
    print(name)
    print('   base %.1f' % tariff(name))
    print('   H2 flat nominal + 0.5 USD/kg logistics: %.1f' % tariff(name, (p0 - 0.5) / p0, True))
    print('   H2 flat nominal + debt on electricity only: %.1f' % tariff(name, 1.0, True, 0.0))
    print('   H2 flat + 0.5 USD/kg logistics + debt on electricity only: %.1f' % tariff(name, (p0 - 0.5) / p0, True, 0.0))
    print('   H2 at 2.0 USD/kg (diesel 0.60), escalating, base debt: %.1f' % tariff(name, 2.0 / p0))
    for target in (142.7, 146.4):
        lo, hi = 0.0, 3.0
        for _ in range(40):
            m = 0.5 * (lo + hi)
            if tariff(name, m / p0) > target: lo = m
            else: hi = m
        print(f'   hydrogen price at which this design only matches {target}: {lo:.2f} USD/kg = diesel {lo/3.343:.2f} USD/L')
