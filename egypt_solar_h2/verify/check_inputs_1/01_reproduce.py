"""Verifier step 1: reproduce the reviewer's DSCR figures with an independent engine, and cross-check the engine
against finance.py in the sponsor (all revenue) case."""
import json, os, sys
from dataclasses import replace, asdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
sys.path.insert(0, HERE)
import numpy as np
import finance as F
import model as M
import run_study as RS
from optimize import Design
from params import BASE
import engine as E

np.set_printoptions(linewidth=250, precision=2, suppress=True)
CASES = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
allc = RS.cases()


def load(name):
    j = json.load(open(os.path.join(CASES, name + '.json')))
    A = BASE.with_(**allc[name].get('over', {}))
    d = Design(**j['design'])
    s = M.streams(A, d, j['ops'])
    fin = dict(life=A.fin.life, constr_split=A.fin.constr_split, inflation=A.fin.inflation, tax=A.fin.tax,
               dep_years=A.fin.dep_years, gearing=A.fin.gearing, debt_rate=A.fin.debt_rate, debt_tenor=A.fin.debt_tenor,
               upfront_fee=A.fin.upfront_fee, target_equity_irr=A.fin.target_equity_irr, levy=A.land_levy)
    S = dict(capex=s.capex, fixed_opex=s.fixed_opex, var_opex=s.var_opex, sustaining=dict(s.sustaining),
             energy_mwh=s.energy_mwh, h2_t=s.h2_t, h2_price=s.h2_price)
    vc = M.variable_costs(A)
    # electrolyser variable cost attributable to hydrogen that is sold (stack wear + water), year-1 USD
    S['ely_var_sold'] = vc['ely'] * j['ops']['ely_mwh'] * (j['ops']['h2_sold_t'] / max(j['ops']['h2_prod_t'], 1e-9))
    return A, s, S, fin


if __name__ == '__main__':
    out = {}
    for name in ('F_recommended', 'C_pv_battery_h2_free', 'F_no_h2_sales', 'B_pv_battery', 'S_store_500'):
        A, s, S, fin = load(name)
        ffin = replace(A.fin, elec_revenue_levy=A.land_levy)
        t_model = F.tariff_for_equity_irr(s, ffin)
        ev = F.evaluate(s, ffin, t_model)
        g = fin['gearing']
        t_mine = E.tariff_annuity(S, fin, g)
        sp = E.sponsor(S, fin, t_mine, g)
        print('\n=== %s  capex %.1f M  H2 sold %.0f t at %.0f USD/t' % (name, S['capex'] / 1e6, S['h2_t'], S['h2_price']))
        print('tariff: finance.py %.3f | mine %.3f ; debt finance.py %.1f M | mine %.1f M ; equity %.1f | %.1f ; min/avg DSCR finance.py %.3f/%.3f | mine %.3f/%.3f ; eq IRR mine %.4f'
              % (t_model, t_mine, ev['debt'] / 1e6, sp['debt0'] / 1e6, ev['equity'] / 1e6, sp['equity'] / 1e6, ev['min_dscr'], ev['avg_dscr'],
                 sp['dscr'].min(), sp['dscr'].mean(), E.irr(sp['eq_cf'])))
        O = sp['O']
        tot = O['rev_e'] + O['rev_h']
        print('hydrogen share of revenue (net of levy): y1 %.1f %%  y18 %.1f %%  y25 %.1f %%' % (100 * O['rev_h'][0] / tot[0], 100 * O['rev_h'][17] / tot[17], 100 * O['rev_h'][24] / tot[24]))
        print('debt service %.1f M/yr ; year-1 electricity revenue %.1f M, hydrogen %.1f M, opex+sustaining %.1f M' % (sp['ds'][0] / 1e6, O['rev_e'][0] / 1e6, O['rev_h'][0] / 1e6, (tot[0] - O['ebitda'][0]) / 1e6))
        res = dict(tariff_model=t_model, tariff_mine=t_mine, min_dscr_all=float(sp['dscr'].min()))
        for credit in (1.0, 0.5, 0.0):
            d = E.lender_dscr(S, fin, t_mine, g, credit)
            dm = E.lender_dscr(S, fin, t_mine, g, credit, mra=True)
            print('lender case, H2 credit %3.0f %%: DSCR' % (100 * credit), d, ' min %.2f (yr %d) avg %.2f y1 %.2f y18 %.2f | <1.30x in %d yrs, <1.00x in %d yrs | with maintenance reserve: min %.2f avg %.2f'
                  % (d.min(), int(d.argmin()) + 1, d.mean(), d[0], d[-1], int((d < 1.30).sum()), int((d < 1.0).sum()), dm.min(), dm.mean()))
            res['credit_%d' % int(100 * credit)] = dict(min=float(d.min()), avg=float(d.mean()), y1=float(d[0]), y18=float(d[-1]), min_mra=float(dm.min()))
        if S['h2_t'] > 0:
            dv = E.lender_dscr(S, fin, t_mine, g, 0.0, drop_ely_var=S['ely_var_sold'])
            print('lender case, no H2 sales AND electrolyser variable cost of the sold hydrogen removed (%.2f M/yr): min %.2f avg %.2f y1 %.2f y18 %.2f' % (S['ely_var_sold'] / 1e6, dv.min(), dv.mean(), dv[0], dv[-1]))
            # H2 credit needed for min DSCR 1.30 at 70 % and base tariff
            for mra in (False, True):
                f = lambda c: E.lender_dscr(S, fin, t_mine, g, c, mra=mra).min() - 1.30
                c = E.bisect(f, 0.0, 1.5) if f(0.0) < 0 else 0.0
                print('   H2 credit needed for min DSCR 1.30x at 70 %% gearing and the reported tariff (%s): %.0f %%' % ('maintenance reserve' if mra else 'lump in yr 14', 100 * c))
                res['credit_needed_mra%d' % mra] = c
            f = lambda c: E.lender_dscr(S, fin, t_mine, g, c).mean() - 1.30
            print('   H2 credit needed for AVERAGE DSCR 1.30x: %.0f %%' % (100 * E.bisect(f, 0.0, 1.5)))
        out[name] = res
    json.dump(out, open(os.path.join(HERE, '01_reproduce.json'), 'w'), indent=1)
