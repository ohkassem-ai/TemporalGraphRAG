"""Hourly anatomy of F_recommended (and F_no_h2_sales): where the electrolyser's energy comes from, battery wear, on-demand peak headroom."""
import sys, json, math
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, run_study as RS
from params import BASE
C = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/'
for name in ('F_recommended', 'F_no_h2_sales'):
    A = BASE.with_(**RS.cases()[name].get('over', {}))
    tech, costs = M.lp_inputs(A)
    d = json.load(open(C + name + '.json'))['design']
    h = {k: v.astype(float) for k, v in np.load(C + name + '_hourly.npz').items()}
    prof = M.profiles(A, 2009)
    comp = tech.h2_comp_kwh_per_kg / tech.ely_kwh_per_kg
    el_ac = h['el'] * (1 + comp)
    net = h['bd'] - h['bc']                      # net battery flow (+ = discharge)
    dis = np.maximum(net, 0); chg = np.maximum(-net, 0)
    hod = np.arange(8760) % 24
    print(f'\n===== {name}: PV {d["pv_mwac"]:.0f} BESS {d["bess_mw"]:.0f}/{d["bess_mwh"]:.0f} ELY {d["ely_mw"]:.1f} store {d["h2_store_t"]:.1f} GT {d["gt_mw_iso"]:.0f}')
    print('net battery discharge %.0f MWh (gross %.0f) -> net equivalent cycles %.0f/yr ; max SOC %.0f MWh' % (dis.sum(), h['bd'].sum(), dis.sum() / d['bess_mwh'], h['be'].max()))
    # electrolyser energy drawn while the battery is net discharging = energy that came through the battery
    el_from_batt = np.minimum(el_ac, dis)        # load is served first by PV; attribute battery discharge to ely last? -> two bounds
    pv_to_load = np.minimum(h['pv'], h['load'])
    resid_load = h['load'] - pv_to_load - h['gt']
    batt_to_ely = np.clip(dis - np.maximum(resid_load, 0), 0, el_ac)      # battery energy beyond what the firm load needs
    print('electrolyser AC energy %.0f MWh, of which %.0f MWh (%.0f %%) is battery discharge beyond the firm load; ely FLH %.0f' % (
        el_ac.sum(), batt_to_ely.sum(), 100 * batt_to_ely.sum() / max(el_ac.sum(), 1), h['el'].sum() / max(d['ely_mw'], 1e-9)))
    night = (h['pv_avail'] < 1.0)
    print('electrolyser AC energy in dark hours (PV<1 MW): %.0f MWh (%.0f %%)' % (el_ac[night].sum(), 100 * el_ac[night].sum() / max(el_ac.sum(), 1)))
    print('battery discharge needed by the firm load alone (dark + short hours): %.0f MWh -> %.0f cycles-equivalent on this battery' % (
        np.maximum(resid_load, 0).sum(), np.maximum(resid_load, 0).sum() / d['bess_mwh']))
    # hydrogen made from battery energy: cost of the wear if throughput were charged
    for wear in (5.0, 10.0, 15.0):
        print('   throughput wear %4.1f USD/MWh discharged on the ely share -> %.2f M USD/yr = %.2f USD/MWh of firm energy' % (
            wear, wear * batt_to_ely.sum() / 1e6, wear * batt_to_ely.sum() / 876000))
    # on-demand peak headroom above the 100 MW firm block
    gt_head = d['gt_mw_iso'] * prof.gt_avail - h['gt']
    pcs_head = d['bess_mw'] - np.abs(net)            # PCS room left
    shed = el_ac                                       # instantly sheddable electrolyser + compressor load
    print('GT available MW: min %.1f mean %.1f' % ((d['gt_mw_iso'] * prof.gt_avail).min(), (d['gt_mw_iso'] * prof.gt_avail).mean()))
    for lab, m in (('all hours', np.ones(8760, bool)), ('18-22h', (hod >= 18) & (hod < 22)), ('dark hours', night)):
        s = shed[m]; print(f'   {lab:10s}: sheddable electrolyser load: mean {s.mean():6.1f} MW, >=100 MW in {100*np.mean(s>=100):5.1f} % of hours, <10 MW in {100*np.mean(s<10):5.1f} % ; hours ely off: {int(np.sum(s<1))}')
    # days on which the electrolyser is (nearly) off = days with no shed headroom
    el_day = el_ac.reshape(365, 24).sum(1)
    print('days with ely energy < 50 %% of full-day: %d ; < 10 %%: %d' % (int(np.sum(el_day < 0.5 * 24 * d['ely_mw'] * (1 + comp))), int(np.sum(el_day < 0.1 * 24 * d['ely_mw'] * (1 + comp)))))
    # energy headroom: SOC at 18h and at 22h
    be18 = h['be'].reshape(365, 24)[:, 18]; be22 = h['be'].reshape(365, 24)[:, 22]
    print('SOC at 18h: mean %.0f min %.0f MWh ; SOC at 06h: mean %.0f, min %.1f' % (be18.mean(), be18.min(), h['be'].reshape(365, 24)[:, 6].mean(), h['be'].reshape(365, 24)[:, 6].min()))
    print('H2 store: min %.1f max %.1f t ; sold %.0f t; sale rate t/h: max %.2f, hours with zero sales %d, p50 %.2f' % (h['hs'].min(), h['hs'].max(), h['hx'].sum(), h['hx'].max(), int(np.sum(h['hx'] < 1e-4)), np.median(h['hx'])))
    hx_day = h['hx'].reshape(365, 24).sum(1)
    print('daily H2 sales t/d: mean %.1f min %.1f p5 %.1f max %.1f ; days below half the mean: %d ; longest run of days < 10 %% of mean: %d' % (
        hx_day.mean(), hx_day.min(), np.percentile(hx_day, 5), hx_day.max(), int(np.sum(hx_day < 0.5 * hx_day.mean())),
        max([len(s) for s in ''.join('1' if x < 0.1 * hx_day.mean() else '0' for x in hx_day).split('0')] + [0])))
    g = h['gt']; on = g > 0.5
    print('GT: MWh %.0f, hours>0.5MW %d, mean output when on %.1f MW, hours below 25 %% (12.5 MW): %d, below 50 %%: %d' % (g.sum(), on.sum(), g[on].mean() if on.any() else 0, int(np.sum(on & (g < 12.5))), int(np.sum(on & (g < 25)))))
    mon = (np.arange(8760) // 24)
    month = np.searchsorted(np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]), mon, side='right') + 1
    print('GT MWh by month:', [int(g[month == m].sum()) for m in range(1, 13)])
    print('curtailed PV MWh by month:', [int((h['pv_avail'] - h['pv'])[month == m].sum()) for m in range(1, 13)])
