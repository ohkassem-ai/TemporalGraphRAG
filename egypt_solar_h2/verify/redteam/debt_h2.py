"""How much of the debt service leans on uncontracted hydrogen revenue? And the peak-block arithmetic."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE
allc = RS.cases()
def S(name):
    j = json.load(open('snapshot_cases/' + name + '.json'))
    A = BASE.with_(**allc[name].get('over', {}))
    return A, M.streams(A, Design(**j['design']), j['ops']), j
for name in ('F_recommended', 'C_pv_battery_h2_free', 'S_store_500'):
    A, s, j = S(name)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    t = F.tariff_for_equity_irr(s, fin)
    e = F.evaluate(s, fin, t); s0 = replace(s, h2_t=0.0); e0 = F.evaluate(s0, fin, t)
    cf = F.cashflows(s, fin, t)
    print(f'{name}: tariff {t:.1f}; H2 share of revenue year 1 {100*cf["rev_h2"][0]/cf["revenue"][0]:.0f} %, year 25 {100*cf["rev_h2"][-1]/cf["revenue"][-1]:.0f} %; min DSCR with H2 {e["min_dscr"]:.2f}; '
          f'same tariff and debt, hydrogen revenue lost: min DSCR {e0["min_dscr"]:.2f}, avg {e0["avg_dscr"]:.2f}, equity IRR {100*e0["equity_irr"]:.1f} %')
    for hair in (0.5, 0.0):                      # lenders credit only part of the hydrogen revenue
        lo, hi = 0.0, fin.gearing
        for _ in range(40):
            g = 0.5 * (lo + hi)
            fg = replace(fin, gearing=g)
            tg = F.tariff_for_equity_irr(s, fg)
            d = F.evaluate(replace(s, h2_t=s.h2_t * hair), fg, tg)['min_dscr']
            if d >= 1.30: lo = g
            else: hi = g
        fg = replace(fin, gearing=lo); tg = F.tariff_for_equity_irr(s, fg)
        print(f'   debt sized for min DSCR 1.30 with {int(100*hair)} % of hydrogen revenue credited: gearing {100*lo:.0f} % -> tariff for 14 % equity IRR {tg:.1f} ({tg - t:+.1f})')
# peak block arithmetic
for a, b in (('F_recommended', 'F_peak_block'), ('S_store_500', 'S_store_500_peak_block'), ('S_store_cavern', 'S_store_cavern_peak_block')):
    Aa, sa, ja = S(a); Ab, sb, jb = S(b)
    ta = F.tariff_for_equity_irr(sa, replace(Aa.fin, elec_revenue_levy=Aa.land_levy)); tb = F.tariff_for_equity_irr(sb, replace(Ab.fin, elec_revenue_levy=Ab.land_levy))
    de = sb.energy_mwh - sa.energy_mwh
    print(f'{b}: +{de/1e3:.1f} GWh/yr of 18-22h energy; capex +{(sb.capex - sa.capex)/1e6:.0f} M; average tariff {ta:.1f} -> {tb:.1f}; incremental cost of the peak block {(tb*sb.energy_mwh - ta*sa.energy_mwh)/de:.0f} USD/MWh = {(tb*sb.energy_mwh - ta*sa.energy_mwh)/40e3:.0f} USD/kW-yr; H2 sold {sa.h2_t:.0f} -> {sb.h2_t:.0f} t')
