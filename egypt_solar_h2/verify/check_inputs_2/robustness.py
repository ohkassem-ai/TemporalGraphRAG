"""Robustness of the reproduced effect on F_recommended: input ranges from the research log, LCOE effect,
and a 'calibration-neutral' bound (DSRA carved out of the calibrated capex instead of added on top)."""
import json, os, sys
from dataclasses import replace
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import finance as F
import model as M
from rebuild import cf_ext, tariff_ext, load

A, d, ops = load('F_recommended')
fin = replace(A.fin, elec_revenue_levy=A.land_levy)
s = M.streams(A, d, ops)
t0 = F.tariff_for_equity_irr(s, fin)
CENT = dict(dsra_months=6, rec_days=45, rec_mode='revolver', decom_frac=0.02, health=0.0025)
LOW = dict(CENT, dsra_mode='lc')
out = {}


def show(lab, kw, ss=s):
    t = tariff_ext(ss, fin, **kw)
    out[lab] = t
    print('%-78s %7.2f (%+5.2f, %+4.1f %%)' % (lab, t, t - t0, 100 * (t / t0 - 1)))


print('F_recommended model tariff %.2f' % t0)
print('-- single-item ranges (research log ranges: DSRA 6..12 months, receivables 30..90 d, decommissioning 0..5 %)')
show('DSRA 6 mo pro-rata, reserve earns 0 %', dict(dsra_months=6, dsra_yield=0.0))
show('DSRA 6 mo pro-rata, reserve earns 5 %', dict(dsra_months=6, dsra_yield=0.05))
show('DSRA 12 mo pro-rata', dict(dsra_months=12))
show('DSRA 6 mo LC at 1.0 %', dict(dsra_months=6, dsra_mode='lc', lc_fee=0.01))
show('DSRA 6 mo LC at 2.5 %', dict(dsra_months=6, dsra_mode='lc', lc_fee=0.025))
show('DSRA 12 mo LC at 1.75 %', dict(dsra_months=12, dsra_mode='lc'))
show('receivables 30 d equity', dict(rec_days=30))
show('receivables 60 d equity', dict(rec_days=60))
show('receivables 90 d equity', dict(rec_days=90))
show('receivables 90 d revolver', dict(rec_days=90, rec_mode='revolver'))
show('decommissioning 5 %', dict(decom_frac=0.05))
show('decommissioning 0 % (salvage covers it)', dict(decom_frac=0.0))
print('-- sets')
show('LOW  set', LOW)
show('CENT set', CENT)
show('LOW  set without decommissioning (unsourced)', dict(LOW, decom_frac=0.0))
show('CENT set without decommissioning (unsourced)', dict(CENT, decom_frac=0.0))
show('floor: health levy + 30 d receivables on revolver + DSRA on LC at 1 %',
     dict(health=0.0025, rec_days=30, rec_mode='revolver', dsra_months=6, dsra_mode='lc', lc_fee=0.01))
# calibration-neutral bound: if the precedent deal totals that anchor the unit costs already contain a cash DSRA,
# the reserve is part of the modelled capex; carve it out (not depreciable, released at maturity) instead of adding
D = cf_ext(s, fin, t0, dsra_months=6)['dsra']
s_carved = replace(s, capex=s.capex - D)
show('bound: cash DSRA carved OUT of the calibrated capex (pro-rata), other 3 items added',
     CENT, s_carved)
show('bound: cash DSRA carved OUT of capex, nothing else', dict(dsra_months=6), s_carved)


# ---- LCOE (unlevered, WACC) with the three non-financing items: receivables, decommissioning, health levy -----
def proj_cf(tariff, rec_days=0.0, decom_frac=0.0, health=0.0):
    c = F.cashflows(s, fin, tariff)
    pc = c['project_cf'].copy()
    C, N = len(fin.constr_split), fin.life
    y = np.arange(1, N + 1)
    gross = tariff * s.energy_mwh * (1 + fin.tariff_escalation) ** (y - 1) + c['rev_h2']
    if rec_days:
        nwc = rec_days / 365.0 * c['revenue']
        pc[C:] -= np.diff(np.concatenate([[0.0], nwc]))
        pc[-1] += nwc[-1]
    if decom_frac:
        pc[-1] -= decom_frac * s.capex * (1 + fin.inflation) ** (N - 1) * (1 - fin.tax)
    if health:
        pc[C:] -= health * gross
    return pc


l0 = F.lcoe(s, fin)
l1 = F._solve_tariff(s, fin, lambda p: F.npv(proj_cf(p, 45, 0.02, 0.0025), fin.wacc))
out['lcoe_model'], out['lcoe_with_items'] = l0, l1
print('LCOE at WACC %.3f: model %.2f -> with receivables 45 d, decommissioning 2 %%, health levy: %.2f (%+.2f, %+.1f %%)'
      % (fin.wacc, l0, l1, l1 - l0, 100 * (l1 / l0 - 1)))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'robustness.json'), 'w'), indent=1, default=float)
