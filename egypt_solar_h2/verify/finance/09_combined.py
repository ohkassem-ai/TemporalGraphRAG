"""Combined 'bank case': lender sizing at 1.30x on electricity-only CFADS (sculpted, maintenance reserve), plus the
missing items under the cheapest structures (DSRA by LC 2 %, WC revolver 7.5 %, decommissioning 2 %, health levy 0.25 %,
commitment fee approximated as +0.5 % of capex... see below) and distributions 0.25 yr later."""
import sys, json
import numpy as np
from scipy.optimize import brentq
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
def mra(S, F, years=5):
    sus = {int(k): v for k, v in S['sustaining'].items()}; base = np.median(list(sus.values())); new = {}; infl = F['inflation']
    for yv, a in sus.items():
        lump = a - base if a > 1.5 * base else 0.0
        new[yv] = new.get(yv, 0.0) + a - lump
        if lump > 0:
            for k in range(yv - years + 1, yv + 1):
                new[k] = new.get(k, 0.0) + lump * (1 + infl) ** (yv - 1) / years / (1 + infl) ** (k - 1)
    return dict(S, sustaining=new)
for name in ('F_recommended', 'S_store_500', 'F_no_h2_sales', 'C_pv_battery_h2_free', 'B_pv_battery'):
    S0, F, levy = I[name]['streams'], I[name]['fin'], I[name]['land_levy']
    S = mra(S0, F)
    p0 = X.tariff_for_equity(S0, F, levy=levy)
    b = X.build(S0, F, p0, levy=levy); n, N = b['n'], b['N']
    lc = np.where(np.arange(1, N + 1) <= n, 0.02 * 0.5 * b['ds'][0], 0.0)
    wcf = 0.075 * 45 / 365 * (b['rev_e_gross'] + b['rev_h'])
    extras = dict(extra_cost=lc + wcf, decom_frac=0.02, health_levy=0.0025, op_shift=0.25)
    def run(cap=0.70, target=1.30, **k2):
        def sized(p):
            f = lambda g: np.nanmin(X.build(S, F, p, levy=levy, gearing=g, h2_volume_mult=0.0, debt_profile='sculpt', **k2)['dscr'][:n]) - target
            g = cap if f(cap) >= 0 else brentq(f, 0.05, cap, xtol=1e-8)
            L = X.build(S, F, p, levy=levy, gearing=g, h2_volume_mult=0.0, debt_profile='sculpt', **k2)
            return g, X.build(S, F, p, levy=levy, gearing=g, debt_profile='given', ds_given=L['ds'], **k2)
        p = brentq(lambda p: (lambda r: X.npv_t(r['eq_cf'], r['eq_t'], F['target_equity_irr']))(sized(p)[1]), 90.0, 400.0, xtol=1e-6)
        return p, sized(p)[0]
    a, ga = run()
    c, gc = run(**extras)
    d = X.tariff_for_equity(S0, F, levy=levy, **extras)
    print(f'{name:22s} reported {p0:7.2f} | lender sizing only (cap 70 %): {a:7.2f} ({100*(a/p0-1):+5.1f} %, gearing {100*ga:.0f} %) | missing items + 0.25 yr only: {d:7.2f} ({100*(d/p0-1):+5.1f} %) | both: {c:7.2f} ({100*(c/p0-1):+5.1f} %, gearing {100*gc:.0f} %)')
