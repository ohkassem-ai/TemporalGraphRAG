"""Operate the diesel-backed plant hour by hour with a short solar forecast instead of the optimiser's perfect foresight.

Each hour the operator looks H hours ahead with a PV forecast and projects the battery with the turbine off.
If the battery would run out, the turbine must make up the shortfall before then. It is started at the last
moment that still leaves it enough running hours (plus a margin), and then runs flat out. If the battery
empties anyway, the turbine starts at once. Where the plant buys diesel under a delivery limit, the fuel tank is
tracked too: it starts full, is refilled at no more than the tanker rate, and the turbine cannot run on an empty tank.

The forecast sees only part of any departure from clear sky:  forecast = clear - skill * (clear - actual).
skill = 1 is a perfect forecast, skill = 0 knows the clock and the season only.

    python forecast_rule.py <case> [horizon_h] [skill] [margin] [buffer_mwh] [battery_scale] [fail_p] [repair_h] [seed] [tank_scale]

margin is the extra turbine energy planned for, as a share of the projected shortfall; buffer_mwh is a fixed amount of
stored energy held back on top. fail_p is the chance that a turbine unit fails when it is started; a failed unit is
out for repair_h hours (a random draw, repeatable through seed). Writes forecast_<case>_h<H>_s<skill>_m<margin>_b<buffer>.json next to this file.
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import model as M          # noqa: E402
import run_study as RS     # noqa: E402
from params import BASE    # noqa: E402


def run(name, H=36, skill=1.0, margin=0.15, buffer=0.0, years=None, verbose=True, bess_scale=1.0,
        fail_p=0.0, repair_h=24, seed=0, tank_scale=1.0):
    """fail_p: chance that a turbine unit fails when it is started; it is then out for repair_h hours."""
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    eta = math.sqrt(A.bess_rte)
    # same conventions as the optimiser: availability on battery power and energy, cells hold nameplate / discharge
    # efficiency, house load on top of the firm load
    PV, GT = d["pv_mwac"], d["gt_mw_iso"]
    P = d["bess_mw"] * A.bess_availability * bess_scale
    E = d["bess_mwh"] * A.bess_availability / eta * bess_scale
    kg_mwh = A.gt_kg_h2_per_mwh / 1000.0                 # tonnes of fuel (hydrogen-equivalent) per MWh
    # fuel tank: the whole tank is usable here, deliveries arrive at no more than the tanker rate
    tank = d.get("h2_store_t", 0.0) * tank_scale
    rate = M.lp_inputs(A)[0].fuel_buy_max_t_per_h
    track_fuel = A.gt_fuel_buy_diesel_per_l is not None and rate is not None and tank > 0.0
    rows = []
    units = max(1, int(round(GT / 50.0))) if GT > 0 else 0
    rng = np.random.RandomState(seed)
    for year in (years or RS.YEARS):
        pr = M.profiles(A, year)
        pv = PV * pr.pv_cf
        load = pr.load * (1.0 + A.site_aux_frac)
        gcap_all = np.minimum(GT * pr.gt_avail, load)
        gcap = gcap_all.copy()                           # what the operator plans with: all units available
        back = np.zeros(units)                           # hour at which each failed unit is back in service
        failed_starts = 0
        cs = np.array([pr.pv_cf.reshape(365, 24)[max(0, dd - 10):dd + 11].max(0) for dd in range(365)]).ravel() * PV
        fc = cs - skill * (cs - pv)                      # what the forecast shows for future hours
        soc = 0.6 * E
        lvl = lvl_min = tank
        fuel_short_h = 0
        ue = gt_mwh = 0.0
        short_h = gt_h = starts = 0
        prev_on = False
        for t in range(8760):
            # --- project the battery over the horizon with the turbine off ---------------------------------
            # The turbine must make up every projected shortfall before it happens. cap is the stored energy it
            # can still add from the next hour up to each future hour; if that is not enough for some hour, start now.
            s, need, cap, run_now = soc, 0.0, 0.0, False
            for k in range(H):
                i = (t + k) % 8760
                net = (pv[i] if k == 0 else fc[i]) - load[i]
                if k >= 1:
                    if net < 0:
                        dsp = min(gcap[i], -net)                     # displaces battery discharge
                        cap += dsp / eta + eta * min(gcap[i] - dsp, P)
                    else:
                        cap += eta * min(gcap[i], max(0.0, P - net))  # frees PV to charge, within the charger rating
                if net >= 0:
                    s = min(E, s + eta * min(net, P))
                    if s + need >= E - 1e-9:
                        break                                         # battery fills: later nights are a later decision
                else:
                    s -= -net / eta
                    if s < 0:
                        need = max(need, -s)
                        if cap < need * (1.0 + margin) + buffer:
                            run_now = True
                            break
            # --- this hour -----------------------------------------------------------------------------------
            if fail_p > 0.0 and units:
                up = int((back <= t).sum())
                gnow = min(GT * pr.gt_avail[t] * up / units, load[t])
                if run_now and not prev_on and up:       # a start: each available unit may fail
                    for u_ in np.where(back <= t)[0]:
                        if rng.rand() < fail_p:
                            back[u_] = t + repair_h
                            failed_starts += 1
                    up = int((back <= t).sum())
                    gnow = min(GT * pr.gt_avail[t] * up / units, load[t])
                # the plan for later hours counts only the units that are in service now
                gcap = gcap_all * (up / units) if up < units else gcap_all
            else:
                gnow = gcap_all[t]
            if track_fuel:
                lvl = min(tank, lvl + rate)                   # this hour's delivery
                gmax = min(gnow, lvl / kg_mwh)                # the turbine cannot burn fuel that is not there
                fuel_short_h += gmax < gnow - 1e-6 and run_now
            else:
                gmax = gnow
            g = gmax if run_now else 0.0
            net = pv[t] + g - load[t]
            if net >= 0:
                soc = min(E, soc + eta * min(net, P))
            else:
                dis = min(-net, P, soc * eta)
                soc -= dis / eta
                u = -net - dis
                if u > 0.05 and g == 0.0:               # last resort: the turbine starts when the battery is empty
                    g2 = min(gmax, u)
                    g += g2
                    u -= g2
                if u > 0.05:
                    short_h += 1
                ue += max(0.0, u)
            gt_mwh += g
            if track_fuel:
                lvl -= g * kg_mwh
                lvl_min = min(lvl_min, lvl)
            on = g > 0.05 * GT
            gt_h += on
            starts += on and not prev_on
            prev_on = on
        rows.append(dict(year=year, served=1 - ue / load.sum(), unserved_mwh=ue, hours_short=short_h, gt_mwh=gt_mwh,
                         gt_hours=int(gt_h), gt_starts=int(starts), fuel_t=gt_mwh * kg_mwh,
                         tank_min_t=float(lvl_min), fuel_limited_h=int(fuel_short_h), failed_starts=int(failed_starts)))
        if verbose:
            print(f"{year}: served {rows[-1]['served']:.5f}  short {short_h:3d} h  unserved {ue:7.1f} MWh  "
                  f"turbine {gt_h:4d} h / {gt_mwh:6.0f} MWh / {starts:3d} starts", flush=True)
    tot = dict(case=name, horizon_h=H, skill=skill, margin=margin, buffer_mwh=buffer, bess_scale=bess_scale, years=rows,
               fail_p=fail_p, repair_h=repair_h, seed=seed, failed_starts=int(sum(r["failed_starts"] for r in rows)),
               mean_gt_hours=float(np.mean([r["gt_hours"] for r in rows])), mean_gt_mwh=float(np.mean([r["gt_mwh"] for r in rows])),
               mean_starts=float(np.mean([r["gt_starts"] for r in rows])),
               total_hours_short=int(sum(r["hours_short"] for r in rows)), total_unserved_mwh=float(sum(r["unserved_mwh"] for r in rows)),
               years_short=int(sum(1 for r in rows if r["hours_short"] > 0)), min_served=float(min(r["served"] for r in rows)),
               tank_t=float(tank), delivery_t_per_h=rate, tank_min_t=float(min(r["tank_min_t"] for r in rows)),
               fuel_limited_h=int(sum(r["fuel_limited_h"] for r in rows)))
    return tot


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "L_diesel_turbine_robust"
    H = int(sys.argv[2]) if len(sys.argv) > 2 else 36
    skill = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    margin = float(sys.argv[4]) if len(sys.argv) > 4 else 0.15
    buffer = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
    scale = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0      # battery larger than designed, as a margin
    fail_p = float(sys.argv[7]) if len(sys.argv) > 7 else 0.0     # chance that a unit fails at a start
    repair_h = int(sys.argv[8]) if len(sys.argv) > 8 else 24      # hours a failed unit is out
    seed = int(sys.argv[9]) if len(sys.argv) > 9 else 0
    tank_scale = float(sys.argv[10]) if len(sys.argv) > 10 else 1.0   # fuel tank larger than designed
    tot = run(name, H, skill, margin, buffer, verbose=False, bess_scale=scale, fail_p=fail_p, repair_h=repair_h, seed=seed,
              tank_scale=tank_scale)
    tag = f"_x{scale}" if scale != 1.0 else ""
    if tank_scale != 1.0:
        tag += f"_tank{tank_scale}"
    if fail_p > 0.0:
        tag += f"_f{fail_p}_r{repair_h}_seed{seed}"
    json.dump(tot, open(os.path.join(HERE, f"forecast_{name}_h{H}_s{skill}_m{margin}_b{buffer:.0f}{tag}.json"), "w"), indent=1)
    print({k: v for k, v in tot.items() if k != "years"})
