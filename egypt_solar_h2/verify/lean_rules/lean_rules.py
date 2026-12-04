"""Causal (no-forecast) operating rules for a lean hydrogen-reserve plant, as a check on the perfect-foresight LP.

Rules, hour by hour, using only the clock and the current state:
  1. PV serves the load first; surplus PV charges the battery; what is left runs the electrolyser.
  2. Hydrogen fills the store first and is sold only when the store is full.
  4. Optional: in a daytime hour when PV output is below a set share of its clear-sky value (dust, cloud) and
     the battery is not full, the turbine runs at once so that the PV can charge the battery.
  3. When PV is short, the battery discharges. The turbine starts when the battery holds less energy than is
     needed to reach the next clear-sky sunrise (a clock rule built from the clear-sky PV shape), and runs flat out.
The electrolyser never draws on the battery.

    python lean_rules.py S_store_500 [margin] [poor-sun threshold]
"""
import json
import math
import sys

import numpy as np

sys.path.insert(0, "/home/user/TemporalGraphRAG/egypt_solar_h2")
import model as M          # noqa: E402
import run_study as RS     # noqa: E402
from params import BASE    # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "S_store_500"
margin = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
THR = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0     # poor-sun trigger: PV below this share of clear-sky output
A = BASE.with_(**RS.cases()[name].get("over", {}))
d = json.load(open(f"/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/{name}.json"))["design"]
eta = math.sqrt(A.bess_rte)
kwh_per_kg = A.ely_kwh_per_kg / (1 - A.h2_loss_frac)
comp = A.h2_comp_kwh_per_kg / kwh_per_kg
k_h2 = 1.0 / kwh_per_kg                       # t per MWh of stack input
kg_mwh = A.gt_kg_h2_per_mwh / 1000.0          # t per MWh of turbine output
# same conventions as the optimiser: battery and electrolyser availability, cells hold nameplate / discharge
# efficiency, and the site house load rides on top of the firm load
PV, GT, H = d["pv_mwac"], d["gt_mw_iso"], d["h2_store_t"]
P = d["bess_mw"] * A.bess_availability
E = d["bess_mwh"] * A.bess_availability / eta
ELY = d["ely_mw"] * A.ely_availability
BUY = A.gt_fuel_buy_diesel_per_l is not None    # dual-fuel turbine: the tank is topped up with bought diesel

rows = []
for year in RS.YEARS:
    pr = M.profiles(A, year)
    pv_av = PV * pr.pv_cf
    load = pr.load * (1.0 + A.site_aux_frac)
    # clear-sky clock: for each hour of the year, hours until PV can next cover the load on a clear day
    cs = np.array([pr.pv_cf.reshape(365, 24)[max(0, dd - 10):dd + 11].max(0) for dd in range(365)]).ravel() * PV
    can = cs >= load
    until = np.zeros(8760)
    nxt = 0
    for t in range(2 * 8760 - 1, -1, -1):
        i = t % 8760
        nxt = 0 if can[i] else nxt + 1
        until[i] = nxt
    soc, hs = 0.6 * E, H
    ue = sold = gt_mwh = gt_h = starts = prod = curt = bought = 0.0
    short_h = 0
    prev_on = False
    for t in range(8760):
        # rule 4 (optional): on a poor-sun daytime hour the turbine runs at once and PV goes to the battery
        pre = 0.0
        if THR > 0 and cs[t] >= load[t] and pv_av[t] < THR * cs[t] and soc < 0.95 * E and hs > 1e-9:
            pre = min(load[t], GT * pr.gt_avail[t], hs / kg_mwh)
            hs -= pre * kg_mwh
            gt_mwh += pre
            gt_h += 1
        direct = min(pv_av[t], load[t] - pre)
        surplus, deficit = pv_av[t] - direct, load[t] - pre - direct
        if surplus > 0:
            ch = min(surplus, P, (E - soc) / eta)
            soc += ch * eta
            surplus -= ch
            el = min(surplus / (1 + comp), ELY)
            h2 = el * k_h2
            room = H - hs
            hs += min(h2, room)
            sold += max(0.0, h2 - room)
            prod += h2
            curt += surplus - el * (1 + comp)
        on = False
        if deficit > 0:
            need = until[t] * load[t] / eta * margin
            g = 0.0
            if soc < need and hs > 1e-9 and pre == 0.0:
                g = min(deficit, GT * pr.gt_avail[t], hs / kg_mwh)
                hs -= g * kg_mwh
                gt_mwh += g
                gt_h += 1
                on = True
            dis = min(deficit - g, P, soc * eta)
            soc -= dis / eta
            u = deficit - g - dis
            if u > 0.05:
                short_h += 1
            ue += max(0.0, u)
        if BUY:
            bought += H - hs
            hs = H
        on = on or pre > 0
        starts += on and not prev_on
        prev_on = on
    rows.append(dict(year=year, served=1 - ue / load.sum(), unserved_mwh=ue, hours_short=short_h, h2_sold_t=sold,
                     gt_mwh=gt_mwh, gt_hours=gt_h, gt_starts=starts, end_store_t=hs, curtailed_mwh=curt,
                     fuel_bought_t=bought))
    print(f"{year}: served {rows[-1]['served']:.5f}  short {short_h:3d} h  unserved {ue:7.0f} MWh  turbine {gt_h:4.0f} h / {gt_mwh:6.0f} MWh "
          f"/ {starts:3.0f} starts  H2 sold {sold:6.0f} t  store at year end {hs:5.0f} of {H:.0f} t", flush=True)
tot = dict(case=name, margin=margin, poor_sun_threshold=THR, design=d, years=rows,
           mean_h2_sold_t=float(np.mean([r["h2_sold_t"] for r in rows])), mean_gt_hours=float(np.mean([r["gt_hours"] for r in rows])),
           total_hours_short=int(sum(r["hours_short"] for r in rows)), min_served=min(r["served"] for r in rows))
json.dump(tot, open(f"/home/user/TemporalGraphRAG/egypt_solar_h2/verify/lean_rules/{name}_margin{margin}_thr{THR}.json", "w"), indent=1)
print({k: v for k, v in tot.items() if k not in ("design", "years")})
