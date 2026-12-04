"""Lens 'resource': translate resource/performance biases into tariff, without new LP solves.
Scaling a capacity by 1/(1-x) reproduces the same hourly output when its yield is x lower, so the stored
dispatch stays feasible; the tariff change is an upper bound (the optimiser could re-balance slightly)."""
import sys, json, os
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import numpy as np
import model as M, solar_resource as R
from params import BASE
from optimize import Design
import run_study as RS
C = '/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases'
specs = RS.cases()

def load(name):
    j = json.load(open(os.path.join(C, name + ".json")))
    A = BASE.with_(**specs[name].get("over", {}))
    return A, j["design"], j["ops"]

def tariff(A, d, ops):
    f = M.financials(A, Design(**d), ops)
    return f["tariff_for_equity_hurdle"], f["capex_total"], f["lcoe"]

print("=== PV yield haircut -> tariff (PV capacity scaled so that hourly output is unchanged)")
for name in ("F_recommended", "B_pv_battery", "C_pv_battery_h2_free", "S_store_500", "F_no_h2_sales"):
    A, d, ops = load(name)
    t0, c0, l0 = tariff(A, d, ops)
    cb = M.capex_breakdown(A, Design(**d))
    line = f"{name:24s} base tariff {t0:6.1f} capex {c0/1e6:7.1f} M (PV share {100*cb['PV']/c0:4.1f} %) LCOE {l0:6.1f} |"
    for x in (0.01, 0.025, 0.042, 0.078):
        d2 = dict(d); d2["pv_mwac"] = d["pv_mwac"] / (1 - x)
        t, c, l = tariff(A, d2, ops)
        line += f"  -{100*x:.1f}%: {t:6.1f} (+{t-t0:.1f}, +{100*(t/t0-1):.1f} %)"
    print(line)

print("\n=== tower: SAM's 4 % availability and the research-log 0.9 real-world factor are not in the model")
for name in ("D_csp_h2", "E_one_tower_forced"):
    A, d, ops = load(name)
    t0, c0, l0 = tariff(A, d, ops)
    line = f"{name:24s} base tariff {t0:6.1f} capex {c0/1e6:7.1f} M |"
    for f, lab in ((0.96, "x0.96"), (0.96 * 0.9, "x0.96x0.90")):
        d2 = dict(d)
        for k in ("csp_field_mwt", "tes_mwht", "pb_mwt"):
            d2[k] = d[k] / f
        t, c, l = tariff(A, d2, ops)
        line += f"  {lab}: {t:6.1f} (+{t-t0:.1f}, +{100*(t/t0-1):.1f} %)"
    # daytime parasitics: +10 % power block only
    d3 = dict(d); d3["pb_mwt"] = d["pb_mwt"] * 1.10
    t, c, l = tariff(A, d3, ops)
    line += f"  PB +10 %: {t:6.1f} (+{t-t0:.1f})"
    print(line)
    print("     design: field %.0f MWt, TES %.0f MWht, PB %.1f MWt -> SM %.2f, TES %.1f h, PB %.1f MWe gross at design" % (d["csp_field_mwt"], d["tes_mwht"], d["pb_mwt"], d["csp_field_mwt"] / d["pb_mwt"], d["tes_mwht"] / d["pb_mwt"], d["pb_mwt"] * BASE.csp_pb_gross_eff))

print("\n=== tower cost roll-up against SAM (overnight, USD M)")
cc = M.component_costs(BASE)
pb = 115.0 / BASE.csp_pb_gross_eff
sam = {(2.4, 10.0): dict(total=658.3446, land=18.8003, tax=21.8648, A=1.3232e6), (3.0, 15.0): dict(total=790.4273, land=25.0743, tax=26.1659, A=1.6909e6)}
for (sm, ts), s in sam.items():
    f = cc["csp_field_mwt"]["capex"] * sm * pb; t = cc["tes_mwht"]["capex"] * ts * pb; p = cc["pb_mwt"]["capex"] * pb
    tot = f + t + p
    adder = 1 + BASE.integration_adder
    print("SM %.1f / %2.0f h: model field %.1f + TES %.1f + PB %.1f = %.1f (of which 3 %% integration adder %.1f; without it %.1f) | SAM total %.1f, excl. US land and sales tax %.1f -> model without adder / SAM excl. = %.3f ; with adder %.3f" % (
        sm, ts, f / 1e6, t / 1e6, p / 1e6, tot / 1e6, (tot - tot / adder) / 1e6, tot / adder / 1e6, s["total"], s["total"] - s["land"] - s["tax"], tot / adder / 1e6 / (s["total"] - s["land"] - s["tax"]), tot / 1e6 / (s["total"] - s["land"] - s["tax"])))
    print("        model mirror area %.3f Mm2 vs SAM %.3f Mm2 ; model fixed O&M %.1f M/yr (incl. insurance %.1f) = %.0f USD/kWe-net-yr on 101.7 MWe (SAM 66 + 0.5 %% insurance)" % (
        R.csp_design_factors()["mirror_m2_per_mwt"] * sm * pb / 1e6, s["A"] / 1e6,
        (cc["csp_field_mwt"]["fom"] * sm * pb + cc["tes_mwht"]["fom"] * ts * pb + cc["pb_mwt"]["fom"] * pb) / 1e6, BASE.insurance_pct * tot / 1e6,
        (cc["csp_field_mwt"]["fom"] * sm * pb + cc["tes_mwht"]["fom"] * ts * pb + cc["pb_mwt"]["fom"] * pb) / 101.7e3))
