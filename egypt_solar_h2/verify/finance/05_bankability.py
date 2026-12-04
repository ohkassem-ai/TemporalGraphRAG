"""Bankability of F_recommended: DSCR with merchant hydrogen given zero (or partial) credit, debt capacity at 1.30x on
electricity revenue alone, and the tariff that then gives equity 14 % (equity still receives the hydrogen revenue)."""
import sys, json
import numpy as np
from scipy.optimize import brentq
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
name = sys.argv[1] if len(sys.argv) > 1 else 'F_recommended'
S, F, levy = I[name]['streams'], I[name]['fin'], I[name]['land_levy']
kw = dict(levy=levy)
p0 = X.tariff_for_equity(S, F, **kw)
out = dict(case=name, p0=p0)
np.set_printoptions(linewidth=220, precision=2, suppress=True)

def mra(S, years=5):
    """Maintenance-reserve smoothing: spread the lumpy part of each year's sustaining capex over the preceding `years`."""
    sus = {int(k): v for k, v in S['sustaining'].items()}
    base = np.median(list(sus.values()))
    new = {}
    infl = F['inflation']
    for yv, a in sus.items():
        lump = a - base if a > 1.5 * base else 0.0
        new[yv] = new.get(yv, 0.0) + a - lump
        if lump > 0:
            for k in range(yv - years + 1, yv + 1):          # equal NOMINAL contributions: deflate to year-1 dollars
                new[k] = new.get(k, 0.0) + lump * (1 + infl) ** (yv - 1) / years / (1 + infl) ** (k - 1)
    return dict(S, sustaining=new)

def lender(Sx, p, g, credit=0.0, drop_var=False, **k2):
    """Lender case: same plant, tariff p, hydrogen revenue x credit (tax recomputed on that case)."""
    Sl = dict(Sx, var_opex=0.0) if drop_var else Sx
    return X.build(Sl, F, p, gearing=g, h2_volume_mult=credit, **dict(kw, **k2))

print(f'=== {name}: base tariff {p0:.2f}, gearing {F["gearing"]:.2f}, annuity {F["debt_tenor"]} yr at {F["debt_rate"]*100:.1f} % ===')
b = X.build(S, F, p0, **kw); n = b['n']
print('revenue share of hydrogen: year 1 %.1f %%, year 18 %.1f %%, year 25 %.1f %%, 25-yr nominal sum %.1f %%, PV at 7.5 %% over tenor %.1f %%' % (
    100 * b['rev_h'][0] / (b['rev_h'][0] + b['rev_e_gross'][0] - b['levy'][0]), 100 * b['rev_h'][17] / (b['rev_h'][17] + b['rev_e_gross'][17] - b['levy'][17]),
    100 * b['rev_h'][24] / (b['rev_h'][24] + b['rev_e_gross'][24] - b['levy'][24]), 100 * b['rev_h'].sum() / (b['rev_h'].sum() + (b['rev_e_gross'] - b['levy']).sum()),
    100 * X.npv_t(b['rev_h'][:n], np.arange(1, n + 1), 0.075) / X.npv_t((b['rev_h'] + b['rev_e_gross'] - b['levy'])[:n], np.arange(1, n + 1), 0.075)))
print('DSCR sponsor case (all revenue):          ', b['dscr'][:n], ' min %.2f avg %.2f' % (np.nanmin(b['dscr'][:n]), np.nanmean(b['dscr'][:n])))
for credit, dv, lab in ((0.0, False, 'zero H2 credit, all costs kept'), (0.0, True, 'zero H2 credit, electrolyser variable cost removed'), (0.5, False, '50 % H2 credit')):
    L = lender(S, p0, F['gearing'], credit, dv)
    d = L['dscr'][:n]
    print(f'DSCR lender case ({lab}):', d, ' min %.2f (yr %d) avg %.2f ; years below 1.30x: %d, below 1.00x: %d ; cumulative shortfall to 1.0x %.0f M' % (
        np.nanmin(d), int(np.nanargmin(d)) + 1, np.nanmean(d), int((d < 1.30).sum()), int((d < 1.0).sum()), float(np.maximum(L['ds'][:n] - L['cfads'][:n], 0).sum() / 1e6)))
    out[f'lender_{lab}'] = dict(min=float(np.nanmin(d)), avg=float(np.nanmean(d)), dscr=[float(v) for v in d])
Lm = lender(mra(S), p0, F['gearing'], 0.0)
print('  ... with a maintenance reserve smoothing year 14 (zero H2 credit): min %.2f avg %.2f' % (np.nanmin(Lm['dscr'][:n]), np.nanmean(Lm['dscr'][:n])))
# break-even H2 credit for 1.30x min at base gearing and tariff
for Sx, lab in ((S, 'no MRA'), (mra(S), 'MRA')):
    try:
        c = brentq(lambda c: np.nanmin(lender(Sx, p0, F['gearing'], c)['dscr'][:n]) - 1.30, 0.0, 1.5)
        print(f'  H2 revenue credit needed for min DSCR 1.30x at base gearing/tariff ({lab}): {100*c:.0f} %')
    except ValueError as e:
        print('  no solution', lab)

print('\n--- (b) debt capacity at the base tariff, min DSCR 1.30x on electricity-only CFADS ---')
def g_for(Sx, p, target=1.30, credit=0.0, profile='annuity', **k2):
    if profile == 'annuity':
        f = lambda g: np.nanmin(lender(Sx, p, g, credit, **k2)['dscr'][:n]) - target
    else:
        f = lambda g: np.nanmin(lender(Sx, p, g, credit, debt_profile='sculpt', **k2)['dscr'][:n]) - target
    lo, hi = 0.01, 0.95
    if f(hi) > 0: return hi
    if f(lo) < 0: return lo
    return brentq(f, lo, hi, xtol=1e-8)
for Sx, lab in ((S, 'annuity, no MRA'), (mra(S), 'annuity, MRA')):
    g = g_for(Sx, p0); L = lender(Sx, p0, g)
    e = X.summary(Sx, F, p0, gearing=g, **kw)
    print(f'  {lab:22s}: gearing {100*g:.1f} %  debt {L["debt0"]/1e6:.0f} M (base 763)  -> equity IRR at base tariff incl. H2 {e["equity_irr"]*100:.2f} %  equity {e["equity"]/1e6:.0f} M')
    out[f'capacity_{lab}'] = dict(gearing=g, debt=L['debt0'], equity_irr=e['equity_irr'])
for Sx, lab in ((S, 'sculpted, no MRA'), (mra(S), 'sculpted, MRA')):
    g = g_for(Sx, p0, profile='sculpt'); L = lender(Sx, p0, g, debt_profile='sculpt')
    e = X.build(Sx, F, p0, gearing=g, debt_profile='given', ds_given=L['ds'], **kw)
    print(f'  {lab:22s}: gearing {100*g:.1f} %  debt {L["debt0"]/1e6:.0f} M  -> equity IRR at base tariff incl. H2 {X.xirr(e["eq_cf"], e["eq_t"])*100:.2f} %')
    out[f'capacity_{lab}'] = dict(gearing=g, debt=L['debt0'], equity_irr=X.xirr(e['eq_cf'], e['eq_t']))

print('\n--- (c) tariff for a 14 % equity IRR when debt is limited to 1.30x on electricity-only CFADS (equity keeps H2 revenue) ---')
def solve(Sx, profile, credit=0.0, target=1.30, hurdle=None, **k2):
    k = F['target_equity_irr'] if hurdle is None else hurdle
    def eq_npv(p):
        g = g_for(Sx, p, target, credit, profile, **k2)
        if profile == 'annuity':
            r = X.build(Sx, F, p, gearing=g, **dict(kw, **k2))
        else:
            L = lender(Sx, p, g, credit, debt_profile='sculpt', **k2)
            r = X.build(Sx, F, p, gearing=g, debt_profile='given', ds_given=L['ds'], **dict(kw, **k2))
        return X.npv_t(r['eq_cf'], r['eq_t'], k)
    p = brentq(eq_npv, 100.0, 400.0, xtol=1e-6)
    g = g_for(Sx, p, target, credit, profile, **k2)
    if profile == 'annuity':
        r = X.build(Sx, F, p, gearing=g, **dict(kw, **k2))
    else:
        L = lender(Sx, p, g, credit, debt_profile='sculpt', **k2)
        r = X.build(Sx, F, p, gearing=g, debt_profile='given', ds_given=L['ds'], **dict(kw, **k2))
    return p, g, r
for Sx, prof, credit, tgt, lab in ((S, 'annuity', 0.0, 1.30, 'annuity, no MRA, 0 % H2 credit, 1.30x'), (mra(S), 'annuity', 0.0, 1.30, 'annuity, MRA, 0 % H2 credit, 1.30x'),
                                   (mra(S), 'sculpt', 0.0, 1.30, 'sculpted, MRA, 0 % H2 credit, 1.30x'), (mra(S), 'sculpt', 0.0, 1.20, 'sculpted, MRA, 0 % H2 credit, 1.20x'),
                                   (mra(S), 'sculpt', 0.0, 1.45, 'sculpted, MRA, 0 % H2 credit, 1.45x'),
                                   (mra(S), 'sculpt', 0.5, 1.30, 'sculpted, MRA, 50 % H2 credit, 1.30x'), (mra(S), 'annuity', 0.5, 1.30, 'annuity, MRA, 50 % H2 credit, 1.30x'),
                                   (mra(S), 'sculpt', 1.0, 1.30, 'sculpted, MRA, 100 % H2 credit, 1.30x (all revenue contracted)')):
    p, g, r = solve(Sx, prof, credit, tgt)
    d = r['dscr'][:n]
    print(f'  {lab:62s}: tariff {p:7.2f} ({p - p0:+6.2f}, {100*(p/p0-1):+5.1f} %)  gearing {100*g:5.1f} %  debt {r["debt0"]/1e6:5.0f} M  equity {np.sum(r["eq_draw"])/1e6:5.0f} M  sponsor-case DSCR min {np.nanmin(d):.2f} avg {np.nanmean(d):.2f}  project IRR {X.xirr(r["pr_cf"], r["pr_t"])*100:.2f} %')
    out[f'tariff_{lab}'] = dict(tariff=p, gearing=g, debt=r['debt0'], d=p - p0, pct=100 * (p / p0 - 1))
json.dump(out, open(f'/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/bankability_{name}.json', 'w'), indent=1)
