"""Independent re-run of the redteam debt-vs-hydrogen evidence (no import of run_study; reads results/cases)."""
import sys, json, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
from dataclasses import replace
import numpy as np
import model as M, finance as F
from optimize import Design
from params import BASE

ROOT = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
def load(name):
    j = json.load(open(ROOT + name + '.json'))
    A = BASE.with_(**j.get('over', {}))
    s = M.streams(A, Design(**j['design']), j['ops'])
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    return A, s, fin, j

def size_gearing(s, fin, hair, target=1.30, gmax=None):
    """Reviewer's method: largest gearing <= gmax such that min DSCR >= target when only `hair` of H2 revenue is credited,
    at the tariff that gives the sponsor (full H2) the equity hurdle at that gearing."""
    gmax = fin.gearing if gmax is None else gmax
    def ok(g):
        fg = replace(fin, gearing=g); tg = F.tariff_for_equity_irr(s, fg)
        return F.evaluate(replace(s, h2_t=s.h2_t * hair), fg, tg)['min_dscr'] >= target
    if ok(gmax):
        return gmax
    lo, hi = 0.0, gmax
    for _ in range(40):
        g = 0.5 * (lo + hi)
        if ok(g): lo = g
        else: hi = g
    return lo

out = {}
names = ['F_recommended', 'C_pv_battery_h2_free', 'S_store_500', 'B_pv_battery', 'F_no_h2_sales', 'S_diesel_0.37',
         'S_h2cap_2500', 'S_h2cap_5000', 'S_h2cap_10000', 'S_store_cavern', 'L_lean_cavern_robust', 'A_pv_h2_no_battery']
for name in names:
    if not os.path.exists(ROOT + name + '.json'): continue
    A, s, fin, j = load(name)
    if 'design' not in j: continue
    t = F.tariff_for_equity_irr(s, fin)
    cf = F.cashflows(s, fin, t)
    e = F.evaluate(s, fin, t)
    s0 = replace(s, h2_t=0.0); e0 = F.evaluate(s0, fin, t); cf0 = F.cashflows(s0, fin, t)
    n = fin.debt_tenor
    r = dict(tariff70=t, capex=s.capex, h2_t=s.h2_t, h2_rev_y1=cf['rev_h2'][0], elec_rev_y1=cf['rev_elec'][0],
             h2_share_y1=cf['rev_h2'][0] / cf['revenue'][0], h2_share_y25=cf['rev_h2'][-1] / cf['revenue'][-1],
             h2_share_y18=cf['rev_h2'][17] / cf['revenue'][17],
             min_dscr=e['min_dscr'], min_dscr_year=int(np.nanargmin(cf['dscr'][:n])) + 1, avg_dscr=e['avg_dscr'],
             min_dscr_noH2=e0['min_dscr'], min_dscr_noH2_year=int(np.nanargmin(cf0['dscr'][:n])) + 1, avg_dscr_noH2=e0['avg_dscr'],
             eq_irr_noH2=e0['equity_irr'], debt=e['debt'], equity=e['equity'])
    print(f"\n{name}: capex {s.capex/1e6:.0f} M, H2 sold {s.h2_t:.0f} t, tariff@70% {t:.1f}; H2 share of revenue y1 {100*r['h2_share_y1']:.1f} %, "
          f"y18 {100*r['h2_share_y18']:.1f} %, y25 {100*r['h2_share_y25']:.1f} %")
    print(f"   min DSCR {e['min_dscr']:.3f} (yr {r['min_dscr_year']}), avg {e['avg_dscr']:.2f} | H2 revenue lost, same tariff+debt: min DSCR {e0['min_dscr']:.3f} "
          f"(yr {r['min_dscr_noH2_year']}), avg {e0['avg_dscr']:.2f}, equity IRR {100*e0['equity_irr']:.1f} %")
    print('   DSCR by year (with H2):', np.round(cf['dscr'][:n], 2).tolist())
    for hair in (1.0, 0.5, 0.0):
        g = size_gearing(s, fin, hair)
        tg = F.tariff_for_equity_irr(s, replace(fin, gearing=g))
        r[f'gearing_h{hair}'] = g; r[f'tariff_h{hair}'] = tg
        print(f"   DSCR>=1.30 with {int(100*hair):3d} % of H2 revenue credited: gearing {100*g:.1f} % -> tariff {tg:.1f} ({tg - t:+.1f}, {100*(tg/t-1):+.1f} %)")
    out[name] = r
json.dump(out, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_redteam_1/01_reproduce.json', 'w'), indent=1)
