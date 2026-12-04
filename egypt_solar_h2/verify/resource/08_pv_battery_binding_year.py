"""Lens 'resource': is 2009 the binding weather year for the PV + battery-only plant (case B)?
Two single-year sizing LPs (PV + battery only: the small, fast LP): 2019 and 2005, the years holding the two
darkest single days of the record."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE
out = {}
b09 = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/results/cases/B_pv_battery.json'))
from optimize import Design
f09 = M.financials(BASE, Design(**b09["design"]), b09["ops"])
print("2009 (stored): PV %.0f MWac, battery %.0f MW / %.0f MWh, tariff %.1f, capex %.1f M" % (b09["design"]["pv_mwac"], b09["design"]["bess_mw"], b09["design"]["bess_mwh"], f09["tariff_for_equity_hurdle"], f09["capex_total"] / 1e6))
for y in (2019, 2005):
    t0 = time.time()
    r = M.optimise(BASE, "PV + battery (no H2)", y)
    d = r["design"]; f = M.financials(BASE, d, r["annual"])
    out[y] = dict(design=d.as_dict(), ops=r["annual"], tariff=f["tariff_for_equity_hurdle"], lcoe=f["lcoe"], capex=f["capex_total"], status=r["status"], seconds=time.time() - t0)
    print("%d: status %s in %.0f s: PV %.0f MWac, battery %.0f MW / %.0f MWh, tariff %.1f (%+.1f %% vs 2009 design), capex %.1f M" % (
        y, r["status"], time.time() - t0, d.pv_mwac, d.bess_mw, d.bess_mwh, f["tariff_for_equity_hurdle"], 100 * (f["tariff_for_equity_hurdle"] / f09["tariff_for_equity_hurdle"] - 1), f["capex_total"] / 1e6), flush=True)
json.dump(out, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/resource/08_pv_battery_binding_year.json', 'w'), indent=1)
