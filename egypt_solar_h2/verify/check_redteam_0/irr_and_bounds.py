"""Equity IRR of the fixed reference design at its own tariff when the hydrogen assumption fails; flat/escalating
equivalence check; concavity bounds on re-optimised tariffs from stored cases (no LP)."""
import sys, json
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F, run_study as RS
from optimize import Design
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
allc = RS.cases(); K = H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L
lev = F.levelisation_factor(BASE.fin)

def S(name):
    j = json.load(open(CASES + name + '.json')); A = BASE.with_(**allc[name].get('over', {}))
    return M.streams(A, Design(**j['design']), j['ops']), replace(A.fin, elec_revenue_levy=A.land_levy), A, j

def T(name, p_kg, esc=None):
    s, fin, A, j = S(name)
    if esc is not None: fin = replace(fin, h2_escalation=esc)
    return F.tariff_for_equity_irr(replace(s, h2_price=p_kg * 1000.0), fin)

print('levelisation %.4f' % lev)
print('\n-- equity / project IRR and min DSCR of the fixed design at ITS OWN base tariff when the hydrogen assumption fails')
for n in ('F_recommended', 'C_pv_battery_h2_free'):
    s, fin, A, j = S(n)
    t0 = F.tariff_for_equity_irr(s, fin)
    def ev(label, p, esc=None):
        f2 = fin if esc is None else replace(fin, h2_escalation=esc)
        e = F.evaluate(replace(s, h2_price=p * 1000.0), f2, t0)
        print(f'   {label:55s} equity IRR {100*e["equity_irr"]:5.1f} %  project IRR {100*e["project_irr"]:4.1f} %  min DSCR {e["min_dscr"]:.2f}')
    print(f'{n} at tariff {t0:.1f}')
    p0 = A.h2_price_per_kg
    ev('base (2.67 escalating 2.3 %/yr)', p0)
    ev('2.67 flat nominal', p0, 0.0)
    ev('2.17 escalating (0.5 logistics)', p0 - 0.5)
    ev('2.17 flat (0.5 logistics + flat)', p0 - 0.5, 0.0)
    ev('1.67 escalating (1.0 logistics)', p0 - 1.0)
    ev('1.24 escalating (pump parity)', 1.24)
    ev('no hydrogen revenue', 0.0)

print('\n-- is "flat P" the same as "escalating P/lev" in the full finance model? (fixed designs)')
for n in ('F_recommended', 'C_pv_battery_h2_free'):
    for p in (2.6744, 2.1744):
        print(f'   {n:22s} flat {p:.3f}: {T(n, p, 0.0):.2f}  vs escalating {p/lev:.3f}: {T(n, p/lev):.2f}')

print('\n-- concavity bounds on the RE-OPTIMISED tariff at an escalating-equivalent diesel price d (stored cases only)')
fam = {'turbine+reserve': [(0.37, 'S_diesel_0.37'), (0.60, 'S_diesel_0.60'), (0.80, 'F_recommended'), (1.00, 'S_diesel_1.00')],
       'optimiser free': [(0.37, 'S_diesel_0.37_free'), (0.60, 'S_diesel_0.60_free'), (0.80, 'C_pv_battery_h2_free'), (1.00, 'S_diesel_1.00_free')]}
B = T('B_pv_battery', 0.0)
def bounds(family, d):
    pts = fam[family]
    own = [(dd, T(n, dd * K)) for dd, n in pts]
    # lower bound: chord between neighbours (re-optimised tariff is concave in price: min over designs of linear functions)
    lo = None
    for (d1, t1), (d2, t2) in zip(own[:-1], own[1:]):
        if d1 <= d <= d2: lo = t1 + (t2 - t1) * (d - d1) / (d2 - d1)
    # upper bound: best of the stored designs evaluated at this price
    up = min(T(n, d * K) for _, n in pts)
    return lo, up
scen = {'2.67 flat': 2.6744 / lev / K, '2.17 escalating (0.5 logistics)': 2.1744 / K, '2.17 flat (0.5 logistics + flat)': 2.1744 / lev / K,
        '1.67 escalating (1.0 logistics)': 1.6744 / K, '1.67 flat': 1.6744 / lev / K}
print('   PV+battery (B, 2009): %.1f' % B)
for fname in fam:
    base = T(fam[fname][2][1], 0.80 * K)
    for lab, d in scen.items():
        lo, up = bounds(fname, d)
        print(f'   {fname:16s} {lab:34s} equiv diesel {d:.3f} USD/L (H2 {d*K:.2f} esc): re-optimised tariff in [{lo:.1f}, {up:.1f}]  vs base {base:.1f}: +{lo-base:.1f}..+{up-base:.1f}; vs B {lo-B:+.1f}..{up-B:+.1f}')
# break-even on the re-optimised curves vs B
for fname in fam:
    pts = [(dd, T(n, dd * K)) for dd, n in fam[fname]]
    for (d1, t1), (d2, t2) in zip(pts[:-1], pts[1:]):
        if (t1 - B) * (t2 - B) <= 0:
            d = d1 + (B - t1) * (d2 - d1) / (t2 - t1)
            print(f'   {fname}: chord break-even vs B at diesel {d:.2f} USD/L = H2 {d*K:.2f} USD/kg escalating = {d*K*lev:.2f} flat')
