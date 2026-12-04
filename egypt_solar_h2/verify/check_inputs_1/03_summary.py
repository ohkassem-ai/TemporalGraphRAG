"""Like-for-like table from 02_impact.json: tariff (USD/MWh, 14 % equity IRR) by design and debt-sizing convention."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
J = json.load(open(os.path.join(HERE, '02_impact.json')))
convs = ['annuity, min DSCR incl. yr-14 lump, cap 70 % (reviewer)', 'annuity, min DSCR, maintenance reserve, cap 70 %',
         'annuity, min DSCR, maintenance reserve, cap 80 %', 'annuity, AVERAGE DSCR 1.30x, cap 70 %',
         'sculpted 1.30x, maintenance reserve, cap 70 %', 'sculpted 1.30x, maintenance reserve, cap 80 %']
names = ['F_recommended', 'F_no_h2_sales', 'S_store_500', 'C_pv_battery_h2_free', 'B_pv_battery', 'S_h2cap_5000', 'S_h2cap_10000']
for credit in (0, 50):
    print('\nH2 credit in lender case %d %%  (reported tariff at 70 %% in brackets)' % credit)
    print('%-58s' % 'convention' + ''.join('%22s' % n[:21] for n in names) + '   F_rec minus F_no_h2')
    print('%-58s' % 'reported (70 % annuity, all revenue)' + ''.join('%22.1f' % J[n]['base'] for n in names) + '   %+.1f' % (J['F_recommended']['base'] - J['F_no_h2_sales']['base']))
    for c in convs:
        row = []
        for n in names:
            k = 'c%d | %s' % (credit, c)
            if k not in J[n]:
                k = 'c0 | %s' % c           # designs without hydrogen sales: credit irrelevant
            row.append(J[n][k])
        print('%-58s' % c[:57] + ''.join('%14.1f (%4.1f%%)' % (r['tariff'], 100 * r['gearing']) for r in row) + '   %+.1f' % (row[0]['tariff'] - row[1]['tariff']))
