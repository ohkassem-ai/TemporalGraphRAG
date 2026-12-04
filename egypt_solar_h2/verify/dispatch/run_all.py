"""No-foresight dispatch review: all policies, both designs, 2009 and 2005-2023 -> results.json

    python3 run_all.py            (about 3-4 minutes on one core)
"""
import json, sys, time
import numpy as np
from common import *

T0 = time.time()
OUT = {}
ENV1 = envelope()
NY = len(YEARS)


def slim(s):
    d = {k: (round(v, 6) if k == 'served_frac' else round(v, 2)) for k, v in s.items() if k != 'x'}
    d.update({k: round(v, 4) for k, v in s['x'].items()})
    for k in ('csp_heat_avail_mwht', 'csp_heat_used_mwht', 'csp_e_mwh', 'heater_mwh'):
        d.pop(k, None)
    return d


def fin_block(A, design, ops, tariff_ref):
    f = financials(A, design, ops)
    i = irr_at_tariff(A, design, ops, tariff_ref)
    return dict(tariff_for_14pct_equity=round(f['tariff'], 2), lcoe_at_wacc=round(f['lcoe'], 2),
                delta_tariff_vs_lp=round(f['tariff'] - tariff_ref, 2),
                equity_irr_at_lp_tariff=round(i['equity_irr'], 4), project_irr_at_lp_tariff=round(i['project_irr'], 4),
                min_dscr_at_lp_tariff=round(i['min_dscr'], 3), h2_revenue_y1_musd=round(f['h2_rev_y1'] / 1e6, 2))


def do_case(name):
    j, A, P = case(name)
    E = econ(A)
    lp_ops = j['ops']
    f_lp = financials(A, j['design'], lp_ops)
    tref = f_lp['tariff']
    res = dict(design={k: round(v, 3) for k, v in j['design'].items() if v > 1e-3},
               tech=dict(eta_c=P.eta_c, eta_d=P.eta_d, ely_mwh_per_t=P.ely_mwh_per_t, comp=P.comp, gt_t_per_mwh=P.gt_t_per_mwh,
                         h2_reserve_t=P.h2_reserve_t, h2_working_t=P.h2_store_t - P.h2_reserve_t),
               lp_2009=dict(ops=slim(dict(lp_ops, x={})), tariff=round(tref, 2), lcoe=round(f_lp['lcoe'], 2),
                            capex_musd=round(f_lp['capex'] / 1e6, 1), tariff_no_h2=round(f_lp['tariff_no_h2'], 2)))
    # ---------------- profiles ----------------
    pv1, load1, gt1 = prof(2009)
    pvA, loadA, gtA = prof(YEARS)
    envA = np.tile(ENV1, NY)
    N1 = S.night_need(P.pv_mwac * ENV1, load1); C1 = S.clear_sky_credit(P, P.pv_mwac * ENV1, load1)
    NA = np.tile(N1, NY); CA = np.tile(C1, NY)
    Nrem1 = np.where(load1 - P.pv_mwac * ENV1 > 0, N1, 0.0); NremA = np.tile(Nrem1, NY)

    def rules(spec, multi):
        kw = dict(gt_mode=spec.get('gt_mode', 'last'), gt_margin=spec.get('gt_margin', 0.0),
                  reserve_usable=spec.get('usable', False), unlimited_h2=spec.get('unlimited_h2', False))
        if multi:
            R = S.reserve_level(P, NA, spec['margin'], spec.get('clock', True), spec.get('kappa', 0.0), CA)
            return S.simulate_rules(P, pvA, loadA, gtA, R, NremA, **kw)
        R = S.reserve_level(P, N1, spec['margin'], spec.get('clock', True), spec.get('kappa', 0.0), C1)
        o = S.simulate_rules(P, pv1, load1, gt1, R, Nrem1, **kw)
        return S.simulate_rules(P, pv1, load1, gt1, R, Nrem1, be0=o['be_end'], hs0=o['hs_end'], **kw)   # cyclic

    def rolling(spec, multi):
        kw = dict(horizon=spec['H'], step=spec.get('step', 12), soc_margin=spec['margin'], reserve_usable=spec.get('usable', False))
        if multi:
            return S.simulate_rolling(P, pvA, loadA, gtA, NA, E, **kw), None
        o = S.simulate_rolling(P, np.tile(pv1, 2), np.tile(load1, 2), np.tile(gt1, 2), np.tile(N1, 2), E, **kw)
        return o, slice(8760, 17520)

    def evaluate(kind, spec, label):
        if kind == 'rules':
            o1, sl1 = rules(spec, False), None
            oA = rules(spec, True)
        else:
            o1, sl1 = rolling(spec, False)
            oA, _ = rolling(spec, True)
        s1 = S.summarise(P, o1, sl1)
        sA = S.summarise(P, oA)
        per = [S.summarise(P, oA, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
        ue = [p['unserved_mwh'] for p in per]
        out = dict(label=label, kind=kind, spec=spec,
                   y2009=dict(ops=slim(s1), fin=fin_block(A, j['design'], s1, tref),
                              h2_sold_vs_lp=round(s1['h2_sold_t'] / max(lp_ops['h2_sold_t'], 1e-9), 4)),
                   avg_2005_2023=dict(ops=slim(sA), fin=fin_block(A, j['design'], sA, tref),
                                      years_with_unserved=int(sum(u > 1.0 for u in ue)),
                                      worst_year=int(YEARS[int(np.argmax(ue))]), worst_year_unserved_mwh=round(max(ue), 1),
                                      worst_year_hours_short=per[int(np.argmax(ue))]['hours_short'],
                                      max_gt_mwh_in_a_year=round(max(p['gt_mwh'] for p in per), 1),
                                      max_gt_hours_in_a_year=max(p['gt_hours'] for p in per),
                                      min_h2_inventory_t=round(float(oA['hs'].min()), 2)),
                   per_year={str(y): dict(served_frac=round(p['served_frac'], 6), unserved_mwh=round(p['unserved_mwh'], 1),
                                          hours_short=p['hours_short'], h2_sold_t=round(p['h2_sold_t'], 0),
                                          gt_mwh=round(p['gt_mwh'], 1), gt_hours=p['gt_hours'], gt_starts=p['gt_starts'],
                                          pv_curtailed_gwh=round(p['pv_curtailed_mwh'] / 1e3, 1),
                                          bess_cycles_net=round(p['x']['bess_cycles_net'], 1),
                                          soc_min_frac=round(p['x']['soc_min_frac'], 4),
                                          ely_hours_idle=p['x'].get('ely_hours_idle', 0.0),
                                          ely_hours_ramping_10pct=p['x'].get('ely_hours_ramping_10pct', 0.0))
                             for y, p in zip(YEARS, per)})
        a, b = out['y2009'], out['avg_2005_2023']
        print('%-44s 2009: served %.5f ue %5.0f MWh %3.0f h H2 %6.0f GT %4.0f MWh %3.0f h tariff %6.2f (%+5.1f) | 19y: ue %4.0f MWh/yr yrs %2d H2 %6.0f GT %4.0f MWh tariff %6.2f | %4.0fs' % (
            name[:1] + ' ' + label, s1['served_frac'], s1['unserved_mwh'], s1['hours_short'], s1['h2_sold_t'], s1['gt_mwh'], s1['gt_hours'],
            a['fin']['tariff_for_14pct_equity'], a['fin']['delta_tariff_vs_lp'], sA['unserved_mwh'], b['years_with_unserved'], sA['h2_sold_t'],
            sA['gt_mwh'], b['fin']['tariff_for_14pct_equity'], time.time() - T0), flush=True)
        return out

    has_gt = P.gt_mw_iso > 1e-6
    pol = {}
    # ---- (a) causal rules -------------------------------------------------------------------------------
    pol['a0_naive_const0'] = evaluate('rules', dict(margin=0.0, clock=False), 'causal: electrolyser may always draw on the battery')
    pol['a_const1000'] = evaluate('rules', dict(margin=1000.0, clock=False), 'causal: constant SOC reserve 1000 MWh')
    pol['a1_clock_m0'] = evaluate('rules', dict(margin=0.0), 'causal: clock reserve, margin 0')
    pol['a2_clock_m0_k05'] = evaluate('rules', dict(margin=0.0, kappa=0.5), 'causal: clock reserve, margin 0, clear-sky credit 0.5 (max H2)')
    pol['a3_clock_m400'] = evaluate('rules', dict(margin=400.0, gt_mode='assist', usable=has_gt), 'causal: margin 400, turbine assist, reserve usable')
    pol['a4_clock_m1000'] = evaluate('rules', dict(margin=1000.0, gt_mode='assist', usable=has_gt), 'causal: margin 1000, turbine assist, reserve usable')
    pol['a5_no_battery_to_ely'] = evaluate('rules', dict(margin=1e5), 'causal: electrolyser on PV overflow only')
    # ---- (b) rolling look-ahead ---------------------------------------------------------------------------
    pol['b1_36h_m0'] = evaluate('rolling', dict(H=36, margin=0.0), '36 h look-ahead, margin 0, reserve inviolable')
    pol['b2_36h_m1000'] = evaluate('rolling', dict(H=36, margin=1000.0), '36 h look-ahead, margin 1000, reserve inviolable')
    if has_gt:
        pol['b3_36h_m1000_usable'] = evaluate('rolling', dict(H=36, margin=1000.0, usable=True), '36 h look-ahead, margin 1000, reserve usable')
        pol['b4_24h_m1200_usable'] = evaluate('rolling', dict(H=24, margin=1200.0, usable=True), '24 h look-ahead, margin 1200, reserve usable')
    pol['pf_7day'] = evaluate('rolling', dict(H=168, step=24, margin=0.0), '7-day look-ahead (perfect-foresight proxy)')
    res['policies'] = pol

    # ---- trade-off curve of the causal rule (19-year chronology) ----------------------------------------
    curve = []
    for kappa in (0.0, 0.5):
        for assist in ((False, True) if has_gt else (False,)):
            for m in (0, 100, 200, 300, 400, 500, 600, 700, 800, 850, 900, 950, 1000, 1100, 1200):
                spec = dict(margin=float(m), kappa=kappa, gt_mode='assist' if assist else 'last', usable=assist)
                oA = rules(spec, True)
                sA = S.summarise(P, oA)
                per = [S.summarise(P, oA, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
                f = financials(A, j['design'], sA)
                curve.append(dict(kappa=kappa, turbine_assist_and_reserve_usable=assist, soc_margin_mwh=m,
                                  served_frac=round(sA['served_frac'], 6), unserved_mwh_per_yr=round(sA['unserved_mwh'], 1),
                                  hours_short_per_yr=round(sA['hours_short'], 2),
                                  years_with_unserved=int(sum(p['unserved_mwh'] > 1.0 for p in per)),
                                  worst_year_unserved_mwh=round(max(p['unserved_mwh'] for p in per), 1),
                                  h2_sold_t_per_yr=round(sA['h2_sold_t'], 0), gt_mwh_per_yr=round(sA['gt_mwh'], 1),
                                  tariff=round(f['tariff'], 2), delta_tariff_vs_lp=round(f['tariff'] - tref, 2)))
    res['causal_tradeoff_2005_2023'] = curve
    firm = [c for c in curve if c['unserved_mwh_per_yr'] < 0.5]
    res['causal_cheapest_fully_firm'] = min(firm, key=lambda c: c['tariff']) if firm else None
    print('   cheapest fully firm causal setting:', res['causal_cheapest_fully_firm'], flush=True)

    # ---- look-ahead sweep ---------------------------------------------------------------------------------
    sweep = []
    for H in (24, 36, 48, 72, 96, 168):
        for usable in ((False, True) if has_gt else (False,)):
            spec = dict(H=H, step=12 if H < 168 else 24, margin=0.0, usable=usable)
            o1, sl1 = rolling(spec, False)
            s1 = S.summarise(P, o1, sl1)
            oA, _ = rolling(spec, True)
            sA = S.summarise(P, oA)
            per = [S.summarise(P, oA, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
            sweep.append(dict(horizon_h=H, reserve_usable=usable, unserved_mwh_2009=round(s1['unserved_mwh'], 1),
                              hours_short_2009=s1['hours_short'], h2_sold_t_2009=round(s1['h2_sold_t'], 0), gt_mwh_2009=round(s1['gt_mwh'], 1),
                              unserved_mwh_per_yr_19y=round(sA['unserved_mwh'], 1),
                              years_with_unserved=int(sum(p['unserved_mwh'] > 1.0 for p in per)),
                              h2_sold_t_per_yr_19y=round(sA['h2_sold_t'], 0)))
            print('   look-ahead %3d h usable=%s: 2009 ue %.0f MWh H2 %.0f | 19y ue %.0f MWh/yr in %d yrs' % (
                H, usable, s1['unserved_mwh'], s1['h2_sold_t'], sA['unserved_mwh'], sweep[-1]['years_with_unserved']), flush=True)
    res['lookahead_sweep_margin0'] = sweep

    # ---- 36-h plan on an IMPERFECT forecast, executed against the actual weather (2005-2023) -------------
    fcs = []
    pers = np.concatenate([pvA[:48], pvA[:-48]])           # same clock hour of the last fully observed day
    for tag, fc in (('perfect', pvA), ('skill_0.9', 0.9 * pvA + 0.1 * envA), ('skill_0.8', 0.8 * pvA + 0.2 * envA),
                    ('skill_0.6', 0.6 * pvA + 0.4 * envA), ('skill_0.0_clear_sky_climatology', envA), ('persistence', pers)):
        o = S.simulate_forecast(P, pvA, fc, loadA, gtA, NA, NremA, E, horizon=36, step=12, soc_margin=1000.0, reserve_usable=has_gt)
        sA = S.summarise(P, o)
        per = [S.summarise(P, o, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
        ue = [q['unserved_mwh'] for q in per]
        f = financials(A, j['design'], sA)
        fcs.append(dict(forecast=tag, served_frac=round(sA['served_frac'], 6), unserved_mwh_per_yr=round(sA['unserved_mwh'], 1),
                        hours_short_per_yr=round(sA['hours_short'], 2), years_with_unserved=int(sum(u > 1.0 for u in ue)),
                        worst_year=int(YEARS[int(np.argmax(ue))]), worst_year_unserved_mwh=round(max(ue), 1),
                        h2_sold_t_per_yr=round(sA['h2_sold_t'], 0), gt_mwh_per_yr=round(sA['gt_mwh'], 1),
                        gt_hours_per_yr=round(sA['gt_hours'], 2), max_gt_mwh_in_a_year=round(max(q['gt_mwh'] for q in per), 1),
                        tariff=round(f['tariff'], 2), unserved_mwh_2009=round(per[4]['unserved_mwh'], 1), h2_sold_t_2009=round(per[4]['h2_sold_t'], 0)))
        print('   forecast %-32s' % tag, {k: v for k, v in fcs[-1].items() if k != 'forecast'}, flush=True)
    res['forecast_skill_36h_plan_rule_execution'] = dict(
        note='forecast = skill x actual + (1 - skill) x clear-sky envelope (always optimistic on bad days); terminal margin 1000 MWh; '
             'strategic H2 reserve usable; real-time rules as in nofs_sim.simulate_forecast. The perfect row is ~2 % below the pure '
             'rolling LP because the real-time clock guard on battery-fed electrolysis is conservative.', rows=fcs)

    # ---- how much turbine would a no-forecast operator need to stay 100 % firm at full H2 output? ---------
    if name.startswith('F_rec'):
        from dataclasses import replace as _rep
        diag = []
        for gt_mw in (50.0, 100.0):
            P2 = _rep(P, gt_mw_iso=gt_mw)
            for label, spec in (('max-H2 rule (kappa 0.5, margin 0)', dict(margin=0.0, kappa=0.5)), ('clock rule (kappa 0, margin 0)', dict(margin=0.0))):
                R = S.reserve_level(P2, NA, spec['margin'], True, spec.get('kappa', 0.0), CA)
                o = S.simulate_rules(P2, pvA, loadA, gtA, R, NremA, gt_mode='assist', unlimited_h2=True)
                sA = S.summarise(P2, o)
                per = [S.summarise(P2, o, slice(i * 8760, (i + 1) * 8760)) for i in range(NY)]
                draw = P2.h2_store_t - float(o['hs'].min())
                d2 = dict(j['design'], gt_mw_iso=gt_mw, h2_store_t=draw + 8.0 * gt_mw * P.gt_t_per_mwh)
                f = financials(A, d2, sA)
                diag.append(dict(turbine_mw_iso=gt_mw, rule=label, residual_unserved_mwh_per_yr=round(sA['unserved_mwh'], 1),
                                 gt_mwh_per_yr=round(sA['gt_mwh'], 0), gt_hours_per_yr=round(sA['gt_hours'], 1), gt_starts_per_yr=round(sA['gt_starts'], 1),
                                 max_gt_mwh_in_a_year=round(max(q['gt_mwh'] for q in per), 0), max_gt_hours_in_a_year=max(q['gt_hours'] for q in per),
                                 max_h2_drawdown_t=round(draw, 1), h2_store_assumed_t=round(d2['h2_store_t'], 1), h2_sold_t_per_yr=round(sA['h2_sold_t'], 0),
                                 capex_musd=round(f['capex'] / 1e6, 1), tariff=round(f['tariff'], 2)))
                print('   turbine-need diagnostic:', diag[-1], flush=True)
        res['causal_turbine_need_unlimited_h2'] = dict(
            note='causal rule with turbine assist and NO fuel limit: shows the turbine energy and the hydrogen draw-down a no-forecast '
                 'operator would need for (near) 100 % supply while keeping the hydrogen sales; store assumed = max draw-down + 8 h reserve; '
                 'tariff from model.financials with that turbine and store (not re-optimised)', rows=diag)

    # ---- independent full-year perfect-foresight LP (cyclic) ---------------------------------------------
    pf = {}
    for yr in ((2009, 2019, 2005) if name.startswith('F_rec') else (2009,)):
        p, l, g = prof(yr)
        r = S.perfect_foresight(P, p, l, g, E)
        s = S.summarise(P, r)
        pf[str(yr)] = dict(served_frac=round(s['served_frac'], 6), unserved_mwh=round(s['unserved_mwh'], 1), hours_short=s['hours_short'],
                           max_unserved_mw=round(s['x']['max_unserved_mw'], 1), h2_sold_t=round(s['h2_sold_t'], 1),
                           gt_mwh=round(s['gt_mwh'], 1), gt_hours=s['gt_hours'], bess_cycles_net=round(s['x']['bess_cycles_net'], 1))
        print('   my full-year LP %d:' % yr, pf[str(yr)], flush=True)
    res['independent_full_year_lp'] = pf
    return res


for nm in ('F_recommended', 'C_pv_battery_h2_free'):
    OUT[nm] = do_case(nm)
OUT['meta'] = dict(years=YEARS, weather='PVGIS-SARAH3 as produced by model.profiles (cached)', runtime_s=round(time.time() - T0, 1),
                   notes=['2009 results are a stand-alone cyclic year (second of two passes); 2005-2023 is one continuous chronology',
                          'tariff = model.financials(...)["tariff_for_equity_hurdle"] with the simulated ops; unserved energy only reduces sales (no penalties)',
                          'clock reserve R(t) = margin + (load still to carry to next sunrise under a clear-sky envelope)/eta_d - kappa x clear-sky charging still to come today'])
json.dump(OUT, open(HERE + '/results.json', 'w'), indent=1)
print('written results.json', round(time.time() - T0, 1), 's')
