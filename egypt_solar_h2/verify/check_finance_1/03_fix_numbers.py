"""Numbers for the recommended fix: benchmarks restated as 25-year flat-nominal equivalents with their fuel share escalated at
the same 2.3 %/yr as the plant's diesel-linked hydrogen price, and the flat-fuel-price sensitivity."""
import sys, json
from dataclasses import replace
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import finance as F
import model as M
from params import BASE
from optimize import Design
from run_study import cases
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
# fuel share of each benchmark from the research log arithmetic (CCGT fuel 78-81 of 93; fleet = fuel + ~15; genset 0.26 L/kWh)
FUEL = {'Grid cost of supply (subsidised gas)': 0.0, 'CCGT on imported LNG': 80.0 / 93.0, 'Thermal fleet at LNG parity': 105.0 / 120.0,
        'Diesel genset, Egyptian pump price': 0.75, 'Diesel genset, unsubsidised diesel': 0.26 * 0.80 * 1000 / 240.0}
lev = F.levelisation_factor(BASE.fin)
for name in ('F_recommended', 'C_pv_battery_h2_free', 'S_store_500'):
    j = json.load(open(CASES + name + '.json'))
    A = BASE.with_(**cases()[name].get('over', {}))
    d = Design(**j['design']); s = M.streams(A, d, j['ops'])
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    fi = replace(fin, tariff_escalation=fin.inflation); ff = replace(fin, h2_escalation=0.0)
    t = F.tariff_for_equity_irr(s, fin); tf = F.tariff_for_equity_irr(s, ff); ti = F.tariff_for_equity_irr(s, fi)
    print(f"\n{name}: flat tariff {t:.2f} (H2 +2.3 %/yr) | flat tariff {tf:.2f} (H2 flat) | indexed year-1 {ti:.2f}")
    print(f"  {'benchmark':40s} {'today':>6s} {'flat-eq':>8s} {'plant vs flat-eq':>17s} {'eqIRR @flat-eq':>15s} {'eqIRR indexed@today':>20s} | {'report eqIRR @today':>20s} | {'fuel flat: plant vs today':>26s} {'eqIRR':>7s}")
    for k, b in A.benchmark_tariffs.items():
        be = b * (FUEL[k] * lev + 1 - FUEL[k])
        a = F.evaluate(s, fin, be)['equity_irr']; i = F.evaluate(s, fi, b)['equity_irr']; r = F.evaluate(s, fin, b)['equity_irr']; f = F.evaluate(s, ff, b)['equity_irr']
        print(f"  {k:40s} {b:6.0f} {be:8.1f} {100*(t/be-1):+16.1f}% {100*a:14.2f}% {100*i:19.2f}% | {100*r:19.2f}% | {100*(tf/b-1):+25.1f}% {100*f:6.2f}%")
