"""Independent reproduction of the price-basis finding using the model's own finance.py / model.py (no reviewer code)."""
import sys, json
from dataclasses import replace
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import finance as F
import model as M
from params import BASE
from optimize import Design
from run_study import cases

CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'

def load(name):
    d = json.load(open(CASES + name + '.json'))
    A = BASE.with_(**cases()[name].get('over', {}))
    return A, Design(**d['design']), d['ops']

def bases(name):
    A, d, ops = load(name)
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, ops)
    fi = replace(fin, tariff_escalation=fin.inflation)      # tariff indexed like H2 and costs
    ff = replace(fin, h2_escalation=0.0)                     # tariff flat, H2 flat, costs escalate
    f0 = replace(fin, h2_escalation=0.0, inflation=0.0)      # nothing escalates
    return A, s, fin, fi, ff, f0

out = {}
for name in ('F_recommended', 'C_pv_battery_h2_free', 'S_store_500', 'F_no_h2_sales', 'B_pv_battery'):
    A, s, fin, fi, ff, f0 = bases(name)
    t = {k: F.tariff_for_equity_irr(s, f) for k, f in (('mixed', fin), ('indexed', fi), ('flat', ff), ('noinfl', f0))}
    l = {k: F.lcoe(s, f) for k, f in (('mixed', fin), ('indexed', fi), ('flat', ff))}
    print(f"\n{name}: capex {s.capex/1e6:.0f} M  H2 sold {s.h2_t:.0f} t  H2 rev y1 {s.h2_t*s.h2_price/1e6:.1f} M")
    print(f"  tariff for 14 %: mixed (report) {t['mixed']:.2f} | all indexed, year-1 {t['indexed']:.2f} ({100*(t['indexed']/t['mixed']-1):+.1f} %)"
          f" | tariff+H2 flat {t['flat']:.2f} ({t['flat']-t['mixed']:+.2f}, {100*(t['flat']/t['mixed']-1):+.1f} %) | zero inflation {t['noinfl']:.2f}")
    print(f"  LCOE at WACC:    mixed {l['mixed']:.2f} | indexed {l['indexed']:.2f} | flat {l['flat']:.2f}")
    print(f"  {'benchmark':>10s} {'mixed':>8s} {'indexed':>8s} {'flat':>8s}   (equity IRR %, project IRR in brackets)")
    rows = {}
    for p in (50.0, 93.0, 120.0, 138.0, 240.0):
        e = [F.evaluate(s, f, p) for f in (fin, fi, ff)]
        rows[p] = [x['equity_irr'] for x in e]
        print(f"  {p:10.0f} " + ' '.join(f"{100*x['equity_irr']:8.2f}" for x in e) + '   (' + ', '.join(f"{100*x['project_irr']:.2f}" for x in e) + ')')
    out[name] = dict(tariff=t, lcoe=l, irr=rows)

# levelisation factors
fin = BASE.fin
y = np.arange(1, fin.life + 1)
def lev(r, e=fin.inflation):
    d = (1 + r) ** (-y)
    return float(np.sum((1 + e) ** (y - 1) * d) / np.sum(d))
print(f"\nlevelisation factor of a 2.3 %/yr stream: at 14 % {lev(0.14):.4f} (finance.levelisation_factor {F.levelisation_factor(fin):.4f}); at WACC {fin.wacc*100:.2f} % {lev(fin.wacc):.4f}; at 10 % {lev(0.10):.4f}")
print(f"diesel price path at 2.3 %/yr: year 1 {BASE.diesel_price_per_l:.2f}, year 25 {BASE.diesel_price_per_l*1.023**24:.2f} USD/L ; H2 {BASE.h2_price_per_kg:.3f} -> {BASE.h2_price_per_kg*1.023**24:.3f} USD/kg")
print(f"LP coefficient for hydrogen: year-1 {BASE.h2_price_per_kg:.3f} x {F.levelisation_factor(fin):.4f} = {BASE.h2_price_per_kg*F.levelisation_factor(fin):.3f} USD/kg flat-equivalent")

# benchmarks converted to flat-nominal equivalents: (a) whole benchmark escalates, (b) only the fuel (and O&M) share escalates
# fuel shares from the research log: CCGT 93 -> fuel 78-81; fleet 120 = fuel + ~15 non-fuel; gensets: fuel about 75 % of cost
bm = {'CCGT on LNG': (93.0, 80.0 / 93.0), 'Fleet at LNG parity': (120.0, 105.0 / 120.0), 'Genset pump price': (138.0, 0.75), 'Genset unsubsidised': (240.0, 0.84)}
t_mixed = out['F_recommended']['tariff']['mixed']; t_idx = out['F_recommended']['tariff']['indexed']; t_flat = out['F_recommended']['tariff']['flat']
print(f"\nF_recommended against each benchmark (ratio plant/benchmark - 1):")
print(f"  {'benchmark':24s} {'as reported':>12s} {'indexed vs const':>17s} {'flat vs full-esc@14':>20s} {'flat vs fuel-esc@14':>20s} {'flat vs fuel-esc@WACC':>22s} {'all flat':>10s}")
for k, (b, fs) in bm.items():
    full14 = b * lev(0.14); fuel14 = b * (fs * lev(0.14) + 1 - fs); fuelw = b * (fs * lev(fin.wacc) + 1 - fs)
    print(f"  {k:24s} {100*(t_mixed/b-1):+11.1f}% {100*(t_idx/b-1):+16.1f}% {100*(t_mixed/full14-1):+12.1f}% ({full14:5.0f}) {100*(t_mixed/fuel14-1):+12.1f}% ({fuel14:5.0f}) {100*(t_mixed/fuelw-1):+14.1f}% ({fuelw:5.0f}) {100*(t_flat/b-1):+9.1f}%")
json.dump(out, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_finance_1/01_basis.json', 'w'), indent=1, default=float)
