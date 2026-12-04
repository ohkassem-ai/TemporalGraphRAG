"""Input-fidelity lens, part 5: is 70 % gearing consistent with the research condition it came with
(sizing DSCR 1.30x on contracted cash flow; merchant hydrogen sales get little or no credit)?"""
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
allc = RS.cases()
res = {}


def dscr_profile(s, fin, tariff, h2_credit=1.0):
    """DSCR by year in a lender sizing case that counts only a share `h2_credit` of the hydrogen revenue.
    Tax is recomputed for that case (finance.cashflows on the reduced hydrogen volume)."""
    cf = F.cashflows(replace(s, h2_t=s.h2_t * h2_credit), fin, tariff)
    n = min(fin.debt_tenor, fin.life)
    return cf['dscr'][:n]


def analyse(name, A, d, ops):
    fin = replace(A.fin, elec_revenue_levy=A.land_levy)
    s = M.streams(A, d, ops)
    t = F.tariff_for_equity_irr(s, fin)
    full = dscr_profile(s, fin, t, 1.0)
    half = dscr_profile(s, fin, t, 0.5)
    none = dscr_profile(s, fin, t, 0.0)
    cf = F.cashflows(s, fin, t)
    share = cf['rev_h2'][0] / cf['revenue'][0]
    print('\n%s: tariff %.2f at 70 %% gearing; H2 = %.0f %% of year-1 revenue (%.0f %% in year 18)' %
          (name, t, 100 * share, 100 * cf['rev_h2'][17] / cf['revenue'][17]))
    print('  DSCR with all revenue: min %.2f avg %.2f | H2 at 50 %% credit: min %.2f | electricity only: min %.2f avg %.2f (y1 %.2f, y18 %.2f, worst year %d)'
          % (full.min(), full.mean(), half.min(), none.min(), none.mean(), none[0], none[-1], int(np.argmin(none)) + 1))
    out = dict(tariff_70=t, h2_rev_share_y1=share, dscr_min_all=float(full.min()), dscr_min_h2_half=float(half.min()),
               dscr_min_elec_only=float(none.min()))
    # gearing at which min DSCR (given credit) = 1.30, with the tariff re-solved for the 14 % equity IRR
    for credit in (0.0, 0.5):
        lo, hi = 0.20, 0.70
        if dscr_profile(s, fin, t, credit).min() >= 1.30:
            print('  credit %.0f %%: 70 %% gearing already meets 1.30x' % (100 * credit))
            out['gearing_at_130_credit%d' % int(100 * credit)] = 0.70
            out['tariff_at_130_credit%d' % int(100 * credit)] = t
            continue
        for _ in range(40):
            g = 0.5 * (lo + hi)
            fg = replace(fin, gearing=g)
            tg = F.tariff_for_equity_irr(s, fg)
            if dscr_profile(s, fg, tg, credit).min() >= 1.30:
                lo = g
            else:
                hi = g
        g = lo
        fg = replace(fin, gearing=g)
        tg = F.tariff_for_equity_irr(s, fg)
        print('  credit %.0f %%: gearing that gives min DSCR 1.30x = %.1f %%  -> tariff %.2f (%+.2f, %+.1f %%), WACC %.2f %%'
              % (100 * credit, 100 * g, tg, tg - t, 100 * (tg / t - 1), 100 * fg.wacc))
        out['gearing_at_130_credit%d' % int(100 * credit)] = g
        out['tariff_at_130_credit%d' % int(100 * credit)] = tg
    res[name] = out


for n in ('F_recommended', 'C_pv_battery_h2_free', 'F_no_h2_sales', 'B_pv_battery', 'S_store_500'):
    j = json.load(open(os.path.join(CASES, n + '.json')))
    analyse(n, BASE.with_(**allc[n].get('over', {})), Design(**j['design']), j['ops'])
for tag in ('centred_h2', 'recommended_set'):
    p = os.path.join(HERE, 'solve_%s.json' % tag)
    if os.path.exists(p):
        jj = json.load(open(p))
        analyse('reopt_' + tag, BASE.with_(**jj['over']), Design(**jj['design']), jj['ops'])

# benchmark basis: flat-nominal equivalent of a cost that escalates with inflation
fin = BASE.fin
y = np.arange(1, fin.life + 1)
for r, lab in ((fin.wacc, 'WACC'), (fin.target_equity_irr, 'equity hurdle')):
    dsc = (1 + r) ** (-y)
    lev = float(np.sum((1 + fin.inflation) ** (y - 1) * dsc) / np.sum(dsc))
    print('\nlevelisation factor at %s %.2f %%: %.3f' % (lab, 100 * r, lev))
    res['lev_' + lab] = lev
json.dump(res, open(os.path.join(HERE, 'debt_sizing.json'), 'w'), indent=1, default=float)
