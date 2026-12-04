import sys, json
import numpy as np
sys.path.insert(0, '/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance')
import cf as X
I = json.load(open('/home/user/TemporalGraphRAG/egypt_solar_h2/verify/finance/inputs.json'))
for name in ('F_recommended', 'S_store_500', 'F_no_h2_sales'):
    S, F, levy = I[name]['streams'], I[name]['fin'], I[name]['land_levy']
    print(name)
    for g in (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8):
        p = X.tariff_for_equity(S, F, levy=levy, gearing=g)
        s = X.summary(S, F, p, levy=levy, gearing=g)
        L = X.build(S, F, p, levy=levy, gearing=g, h2_volume_mult=0.0); n = L['n']
        print(f'  gearing {g:.2f}: tariff {p:7.2f}  debt {s["debt"]/1e6:5.0f} M  equity {s["equity"]/1e6:4.0f} M  DSCR all revenue min {s["min_dscr"]:.2f} avg {s["avg_dscr"]:.2f} | electricity only min {np.nanmin(L["dscr"][:n]):.2f} avg {np.nanmean(L["dscr"][:n]):.2f}')
