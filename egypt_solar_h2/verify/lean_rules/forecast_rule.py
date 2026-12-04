"""Operate the diesel-backed plant hour by hour with a short solar forecast instead of the optimiser's perfect foresight.

Each hour the operator looks H hours ahead with a PV forecast and projects the battery with the turbine off.
If the battery would run out, the turbine must make up the shortfall before then. It is started at the last
moment that still leaves it enough running hours (plus a margin), and then runs flat out. If the battery
empties anyway, the turbine starts at once.

The forecast sees only part of any departure from clear sky:  forecast = clear - skill * (clear - actual).
skill = 1 is a perfect forecast, skill = 0 knows the clock and the season only.

    python forecast_rule.py <case> [horizon_h] [skill] [margin] [buffer_mwh] [battery_scale]

margin is the extra turbine energy planned for, as a share of the projected shortfall; buffer_mwh is a fixed amount of
stored energy held back on top. Writes forecast_<case>_h<H>_s<skill>_m<margin>_b<buffer>.json next to this file.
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


def run(name, H=36, skill=1.0, margin=0.15, buffer=0.0, years=None, verbose=True, bess_scale=1.0):
    A = BASE.with_(**RS.cases()[name].get("over", {}))
    d = json.load(open(os.path.join(ROOT, "results", "cases", name + ".json")))["design"]
    eta = math.sqrt(A.bess_rte)
    # same conventions as the optimiser: availability on battery power and energy, cells hold nameplate / discharge
    # efficiency, house load on top of the firm load
    PV, GT = d["pv_mwac"], d["gt_mw_iso"]
    P = d["bess_mw"] * A.bess_availability * bess_scale
    E = d["bess_mwh"] * A.bess_availability / eta * bess_scale
    kg_mwh = A.gt_kg_h2_per_mwh / 1000.0
    rows = []
    for year in (years or RS.YEARS):
        pr = M.profiles(A, year)
        pv = PV * pr.pv_cf
        load = pr.load * (1.0 + A.site_aux_frac)
        gcap = np.minimum(GT * pr.gt_avail, load)
        cs = np.array([pr.pv_cf.reshape(365, 24)[max(0, dd - 10):dd + 11].max(0) for dd in range(365)]).ravel() * PV
        fc = cs - skill * (cs - pv)                      # what the forecast shows for future hours
        soc = 0.6 * E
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
            g = gcap[t] if run_now else 0.0
            net = pv[t] + g - load[t]
            if net >= 0:
                soc = min(E, soc + eta * min(net, P))
            else:
                dis = min(-net, P, soc * eta)
                soc -= dis / eta
                u = -net - dis
                if u > 0.05 and g == 0.0:               # last resort: the turbine starts when the battery is empty
                    g2 = min(gcap[t], u)
                    g += g2
                    u -= g2
                if u > 0.05:
                    short_h += 1
                ue += max(0.0, u)
            gt_mwh += g
            on = g > 0.05 * GT
            gt_h += on
            starts += on and not prev_on
            prev_on = on
        rows.append(dict(year=year, served=1 - ue / load.sum(), unserved_mwh=ue, hours_short=short_h, gt_mwh=gt_mwh,
                         gt_hours=int(gt_h), gt_starts=int(starts), fuel_t=gt_mwh * kg_mwh))
        if verbose:
            print(f"{year}: served {rows[-1]['served']:.5f}  short {short_h:3d} h  unserved {ue:7.1f} MWh  "
                  f"turbine {gt_h:4d} h / {gt_mwh:6.0f} MWh / {starts:3d} starts", flush=True)
    tot = dict(case=name, horizon_h=H, skill=skill, margin=margin, buffer_mwh=buffer, bess_scale=bess_scale, years=rows,
               mean_gt_hours=float(np.mean([r["gt_hours"] for r in rows])), mean_gt_mwh=float(np.mean([r["gt_mwh"] for r in rows])),
               mean_starts=float(np.mean([r["gt_starts"] for r in rows])),
               total_hours_short=int(sum(r["hours_short"] for r in rows)), total_unserved_mwh=float(sum(r["unserved_mwh"] for r in rows)),
               years_short=int(sum(1 for r in rows if r["hours_short"] > 0)), min_served=float(min(r["served"] for r in rows)))
    return tot


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "L_diesel_turbine_robust"
    H = int(sys.argv[2]) if len(sys.argv) > 2 else 36
    skill = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    margin = float(sys.argv[4]) if len(sys.argv) > 4 else 0.15
    buffer = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
    scale = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0      # battery larger than designed, as a margin
    tot = run(name, H, skill, margin, buffer, verbose=False, bess_scale=scale)
    tag = f"_x{scale}" if scale != 1.0 else ""
    json.dump(tot, open(os.path.join(HERE, f"forecast_{name}_h{H}_s{skill}_m{margin}_b{buffer:.0f}{tag}.json"), "w"), indent=1)
    print({k: v for k, v in tot.items() if k != "years"})
