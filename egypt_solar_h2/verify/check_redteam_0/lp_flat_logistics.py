"""ONE full-year LP: the reference configuration (1 LM6000, 8 h reserve) re-optimised with hydrogen flat nominal and
0.5 USD/kg logistics deducted (net 2.174 USD/kg flat). gt_units is fixed so optimise() does a single solve."""
import sys, json, time
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2')
import model as M
from params import BASE, H2_LHV_KWH_PER_KG, DIESEL_LHV_KWH_PER_L
K = H2_LHV_KWH_PER_KG / DIESEL_LHV_KWH_PER_L
net = BASE.h2_price_per_kg - 0.5
A = BASE.with_(gt_units=1, h2_reserve_hours=8.0, diesel_price_per_l=net / K, fin_h2_escalation=0.0)
t0 = time.time()
r = M.optimise(A, "PV + battery + H2 turbine", 2009)
out = dict(status=r.get('status'), seconds=round(time.time() - t0, 1), h2_price=A.h2_price_per_kg)
if 'design' in r:
    f = M.financials(A, r['design'], r['annual'])
    out.update(design=r['design'].as_dict(), ops=r['annual'], tariff=f['tariff_for_equity_hurdle'], lcoe=f['lcoe'],
               capex=f['capex_total'], lp_obj_per_mwh=r['objective'] / 876000.0)
json.dump(out, open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/check_redteam_0/lp_flat_logistics.json', 'w'), indent=1)
print({k: v for k, v in out.items() if k not in ('ops',)})
