"""Things in the study's perfect-foresight hourly solution that a real plant could not (or would not) do."""
import json
import numpy as np
from common import *

out = {}
for name in ('F_recommended', 'F_no_h2_sales'):
    j, A, P = case(name)
    h = {k: v.astype(float) for k, v in np.load(f'{ROOT}/results/cases/{name}_hourly.npz').items()}
    T = 8760
    bc, bd, be, el, hs, gt, hx, pv, pva = (h[k] for k in ('bc', 'bd', 'be', 'el', 'hs', 'gt', 'hx', 'pv', 'pv_avail'))
    day = np.arange(T) // 24
    E = P.ely_mw
    sim = np.minimum(bc, bd)
    cur = pva - pv
    f = {}
    f['simultaneous_charge_discharge'] = dict(
        hours_gt_1mw=int((sim > 1).sum()), mwh_per_yr=round(float(sim.sum()), 0),
        of_which_hours_without_curtailment=int(((sim > 1) & (cur <= 1)).sum()),
        cycles_reported=round(float(bd.sum() / P.bess_mwh), 1), cycles_net=round(float(np.maximum(bd - bc, 0).sum() / P.bess_mwh), 1),
        energy_destroyed_mwh=round(float(sim.sum() * (1 - P.eta_c * P.eta_d)), 0))
    dmin = np.array([be[day == d].min() for d in range(365)])
    f['battery_state_of_charge'] = dict(
        min_mwh=round(float(be.min()), 2), hours_below_1pct=int((be < 0.01 * P.bess_mwh).sum()), hours_below_5pct=int((be < 0.05 * P.bess_mwh).sum()),
        days_touching_below_1pct=int((dmin < 0.01 * P.bess_mwh).sum()), days_touching_below_5pct=int((dmin < 0.05 * P.bess_mwh).sum()),
        days_touching_below_10pct=int((dmin < 0.10 * P.bess_mwh).sum()))
    if E > 1:
        on = el > 0.01 * E
        night = pva < 1.0
        f['electrolyser'] = dict(
            full_load_hours=round(float(el.sum() / E), 0), hours_idle=int((~on).sum()), hours_full=int((el > 0.99 * E).sum()),
            hours_between_1_and_20pct=int((on & (el < 0.2 * E)).sum()), starts=int((on[1:] & ~on[:-1]).sum()),
            hours_ramping_gt_10pct=int((np.abs(np.diff(el)) > 0.1 * E).sum()), hours_ramping_gt_50pct=int((np.abs(np.diff(el)) > 0.5 * E).sum()),
            share_of_energy_at_night=round(float(el[night].sum() / el.sum()), 3),
            share_of_energy_while_battery_discharging=round(float(el[bd > bc + 1e-3].sum() / el.sum()), 3))
        hx_d = np.bincount(day, hx)
        f['hydrogen_offtake'] = dict(
            t_per_yr=round(float(hx.sum()), 0), daily_min_t=round(float(hx_d.min()), 2), daily_p5_t=round(float(np.percentile(hx_d, 5)), 1),
            daily_median_t=round(float(np.median(hx_d)), 1), daily_max_t=round(float(hx_d.max()), 1), days_below_1t=int((hx_d < 1).sum()),
            days_below_half_median=int((hx_d < 0.5 * np.median(hx_d)).sum()), max_hourly_t=round(float(hx.max()), 2),
            ely_max_hourly_t=round(E / P.ely_mwh_per_t, 2), working_store_t=round(P.h2_store_t - P.h2_reserve_t, 2),
            working_store_hours_of_production=round((P.h2_store_t - P.h2_reserve_t) / (E / P.ely_mwh_per_t), 1))
    g_on = gt > 1e-3
    cap_gt = P.gt_mw_iso * prof(2009)[2]
    f['turbine'] = dict(hours=int(g_on.sum()), mwh=round(float(gt.sum()), 1), starts=int((g_on[1:] & ~g_on[:-1]).sum()),
                        hours_below_25pct_load=int((g_on & (gt < 0.25 * cap_gt)).sum()), hours_below_50pct_load=int((g_on & (gt < 0.5 * cap_gt)).sum()),
                        mw_values=[round(float(v), 1) for v in gt[g_on]][:40], hour_index=[int(i) for i in np.where(g_on)[0]][:40],
                        h2_burnt_t=round(float(gt.sum() * P.gt_t_per_mwh), 2), hs_min_t=round(float(hs.min()), 2), reserve_t=round(P.h2_reserve_t, 2))
    if name == 'F_recommended':
        # anticipation of the design event (6-9 May 2009, hours 3006-3101)
        on = el > 0.01 * E
        first_bad = 3006                       # 06:00 on 6 May: first daylight hour of the first poor day
        t = first_bad
        while not on[t - 1]:
            t -= 1                             # walk back to the hour the electrolyser was switched off
        last_normal = t
        while t > 0 and not (el[t - 1] > 0.99 * E and bd[t - 1] > bc[t - 1] + 1):   # last hour of battery-fed full-load electrolysis
            t -= 1
        f['design_event_anticipation'] = dict(
            event='6-9 May 2009 (day-of-year index 125-128); daily PV available 1,699 / 3,792 / 1,851 / 1,969 MWh vs median 6,069',
            battery_fed_electrolysis_stopped_at_hour=int(t), hours_before_first_poor_daylight=int(first_bad - t),
            battery_full_at_hour=int(np.where(be[2976:3006] > 0.999 * P.bess_mwh)[0][0] + 2976),
            battery_empty_at_hour=int(np.where(be[3006:3110] < 1.0)[0][0] + 3006),
            hours_from_first_preemptive_action_to_end=int(np.where(be[3006:3110] < 1.0)[0][0] + 3006 - t),
            electrolyser_idle_hours_day123_to_129=int((~on[2970:3102]).sum()),
            h2_not_sold_days=int((np.bincount(day, hx)[123:130] < 1).sum()))
    out[name] = f
    print(name, json.dumps(f, indent=1))
json.dump(out, open(HERE + '/lp_hourly_flags.json', 'w'), indent=1)
