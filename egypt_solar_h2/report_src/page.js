(function () {
  'use strict';
  const R = window.Report, D = R.D, fmt = R.fmt;
  const S = (i) => 'var(--s' + i + ')';
  const MUTED = 'var(--muted)';

  /* 1. cost ladder */
  R.register('fig-ladder', (fig) => R.hbars(fig, D.ladder, {
    unit: 'USD/MWh', cols: ['Option or benchmark', 'USD/MWh', 'Kind'],
    legend: [{ name: 'Plant option: tariff needed for a 14% equity return', color: S(1) }, { name: 'Existing cost of firm power, long-run fuel prices', color: MUTED },
      { name: 'Same benchmarks at late-2026 fuel prices', color: S(4) }],
  }));

  /* 2. equity IRR against tariff */
  R.register('fig-irr', (fig) => R.lines(fig, D.irr.series.map((s, i) => ({ name: s.name, color: S(i + 1), points: s.pts })), {
    height: 340, xName: 'Tariff, USD/MWh', xLabel: 'Electricity tariff in 2026 prices, USD/MWh', ySuffix: '%', yUnit: '%', yMin: -5, yMax: 30,
    xMin: 40, xMax: 200, xTitle: (x) => fmt(x) + ' USD/MWh', endLabels: false, tableStep: 2,
    hrefs: [{ value: D.irr.hurdle, label: 'Minimum acceptable equity return ' + fmt(D.irr.hurdle) + '%', short: 'Hurdle ' + fmt(D.irr.hurdle) + '%' }],
    vrefs: D.irr.benchmarks.map((b) => ({ value: b.value, label: b.short + ' ' + fmt(b.value) })),
  }));

  /* 3. capex */
  R.register('fig-capex', (fig) => R.stacked(fig, D.capex.rows, D.capex.keys, { unit: 'USD m', first: 'Plant' }));

  /* 4. dispatch */
  let which = 'winter';
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function hourLabel(w, i) {
    const h = w.start_hour + i, doy = Math.floor(h / 24), hod = h % 24;
    const d = new Date(Date.UTC(2009, 0, 1 + doy));
    return d.getUTCDate() + ' ' + MON[d.getUTCMonth()] + ', ' + String(hod).padStart(2, '0') + ':00';
  }
  function dayTicks(w) {
    const out = [];
    for (let i = 0; i < w.n; i += 24) {
      const d = new Date(Date.UTC(2009, 0, 1 + Math.floor((w.start_hour + i) / 24)));
      out.push({ value: i + 12, label: d.getUTCDate() + ' ' + MON[d.getUTCMonth()] });
    }
    return out;
  }
  const pts = (a) => a.map((y, i) => ({ x: i, y: y }));
  function dispatchOpts(w, extra) {
    return Object.assign({ height: 230, xs: w.pv_grid.map((_, i) => i), xTicks: dayTicks(w), xTitle: (x) => hourLabel(w, x), xName: 'Hour', yDigits: 0, tableStep: 6 }, extra);
  }
  if (D.dispatch) {
    const hasEly = !!D.dispatch.has_ely;
    R.register('fig-serve', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'PV direct', color: S(1), band: true, points: pts(w.pv_grid) },
      { name: 'Battery', color: S(2), band: true, points: pts(w.bat_grid) },
      { name: 'Turbine', color: S(5), band: true, points: pts(w.gt) },
    ], dispatchOpts(w, { stack: true, yUnit: 'MW', yMax: 110 })); });
    R.register('fig-pvuse', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'To the grid', color: S(1), band: true, points: pts(w.pv_grid) },
      { name: 'To the battery', color: S(2), band: true, points: pts(w.pv_bat) },
    ].concat(hasEly ? [{ name: 'To the electrolyser', color: S(3), band: true, points: pts(w.pv_ely) }] : []).concat([
      { name: 'Not used', color: MUTED, band: true, points: pts(w.curt) },
    ]), dispatchOpts(w, { stack: true, yUnit: 'MW', yMax: D.dispatch.pv_max })); });
    R.register('fig-soc', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'Battery state of charge', color: S(2), wash: true, points: pts(w.soc) },
    ], dispatchOpts(w, { yUnit: '%', ySuffix: '%', yMin: 0, yMax: 100 })); });
    document.querySelectorAll('button[data-week]').forEach((b) => b.addEventListener('click', () => {
      which = b.getAttribute('data-week');
      document.querySelectorAll('button[data-week]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
      R.start();
    }));
  }
  if (D.months) {
    R.register('fig-month', (fig) => R.columns(fig, D.months.hours.map((v, i) => ({
      label: MON[i], title: MON[i], value: v, note: 'turbine running hours, average year; most in any year ' + fmt(D.months.hours_max[i]),
      cells: [fmt(v), fmt(D.months.hours_max[i]), fmt(D.months.mwh[i])],
    })), { unit: 'h', height: 230, color: S(5), cols: ['Month', 'Turbine hours, average year', 'Most in any year', 'Turbine output, MWh'] }));
  }

  if (D.season) {
    R.register('fig-season', (fig) => R.lines(fig, [
      { name: 'Hydrogen the unused solar output could make', color: S(3), points: D.season.possible.map((y, i) => ({ x: i, y: y })) },
      { name: 'Hydrogen the turbine needs', color: S(5), points: D.season.needed.map((y, i) => ({ x: i, y: y })) },
    ], { height: 300, markers: true, xs: MON.map((_, i) => i), xMin: -0.3, xMax: 11.3, xTicks: MON.map((m, i) => ({ value: i, label: m })),
      xName: 'Month', yUnit: 't', yMin: 0, yDigits: 0, xTitle: (x) => MON[x] }));
  }

  /* 5. diesel price */
  R.register('fig-diesel', (fig) => R.lines(fig, [
    { name: 'Hydrogen plant with one LM6000', color: S(1), points: D.diesel.rec },
    { name: 'Optimiser free to drop the turbine', color: S(2), points: D.diesel.free },
  ].filter((s) => s.points.length), { height: 340, markers: true, xMin: 0.3, xMax: 1.05, xDigits: 2, xTicks: [0.4, 0.6, 0.8, 1.0], xName: 'Diesel, USD/L', xLabel: 'Diesel price that sets the hydrogen price at the plant gate, USD per litre',
    yMin: D.diesel.ymin, yMax: D.diesel.ymax, yUnit: 'USD/MWh', xTitle: (x) => 'Diesel ' + x.toFixed(2) + ' USD/L = hydrogen ' + (x * 3.343).toFixed(2) + ' USD/kg',
    hrefs: D.diesel.refs.map((r) => ({ value: r.value, label: r.label + ' ' + fmt(r.value) })),
    vrefs: [{ value: 0.37, label: 'Egyptian pump price', anchor: 'start' }, { value: 0.65, label: 'Central case' }, { value: 1.0, label: 'Late-2026 spot', anchor: 'end' }] }));

  /* 6. storage cost */
  R.register('fig-storage', (fig) => {
    R.lines(fig, [{ name: 'Tariff for a 14% equity return', color: S(1), points: D.storage }], {
      height: 320, markers: true, xMin: 0, xMax: 900, xTicks: [100, 300, 500, 830], xName: 'Storage cost, USD/kg', xLabel: 'Installed cost of hydrogen storage, USD per usable kg',
      yMin: D.storage_range[0], yMax: D.storage_range[1], yUnit: 'USD/MWh', xTitle: (x) => fmt(x) + ' USD per kg stored', table: false,
      vrefs: [{ value: 100, label: 'Rock cavern', anchor: 'start' }, { value: 500, label: 'Buried pipe' }, { value: 830, label: 'Steel tubes (base)' }] });
    R.table(fig, ['Storage cost, USD/kg', 'Tariff, USD/MWh', 'PV, MWac', 'Battery, MWh', 'Electrolyser, MW', 'H2 store, t', 'Turbine, h/yr', 'H2 sold, t/yr', 'Capex, USD m'],
      D.storage.map((p) => [fmt(p.x), fmt(p.y, 1), fmt(p.pv), fmt(p.bess), fmt(p.ely), fmt(p.store), fmt(p.gt_h), fmt(p.h2), fmt(p.capex)]));
  });

  /* 7. firmness */
  R.register('fig-firm', (fig) => R.lines(fig, [
    { name: 'PV + battery only', color: S(1), points: D.firm.pvb.map((y, i) => ({ x: i, y: y })) },
    { name: 'PV + battery, optimiser free to add hydrogen', color: S(2), points: D.firm.h2.map((y, i) => ({ x: i, y: y })) },
  ], { height: 320, markers: true, xs: D.firm.labels.map((_, i) => i), xMin: -0.3, xMax: D.firm.labels.length - 0.7,
    xTicks: D.firm.labels.map((l, i) => ({ value: i, label: l })), xName: 'Share of the 100 MW load served', xLabel: 'Share of the year\'s 876 GWh that must be delivered (design weather year)',
    yMin: D.firm.ymin, yMax: D.firm.ymax, yUnit: 'USD/MWh', xTitle: (x) => D.firm.labels[x] + ' of the load served' }));

  /* 8. weather years */
  const Y = D.years;
  function yearChart(id, rows, nasaRows, color, withFuel) {
    R.register(id, (fig) => {
      const nasa = {}; (nasaRows || []).forEach((y) => { nasa[y.year] = y; });
      const cols = ['Year', 'Load served', 'Hours short', 'Turbine, h', 'Turbine, MWh'].concat(withFuel ? ['Diesel, thousand litres'] : ['H2 sold, t'])
        .concat(['NASA data: load served', 'NASA: turbine, h']);
      R.columns(fig, (rows || []).map((y) => ({
        label: String(y.year).slice(2), rowLabel: String(y.year), title: 'Weather year ' + y.year, value: y.gt_hours, color: y.year === Y.design_year ? S(2) : color,
        tag: '', note: 'turbine running hours; ' + fmt(100 * y.served_frac, 2) + '% of load served',
        cells: [fmt(100 * y.served_frac, 3) + '%', fmt(y.hours_short), fmt(y.gt_hours), fmt(y.gt_mwh), withFuel ? fmt(y.gt_mwh * Y.litres_per_mwh / 1000) : fmt(y.h2_sold_t),
          nasa[y.year] ? fmt(100 * nasa[y.year].served_frac, 3) + '%' : '', nasa[y.year] ? fmt(nasa[y.year].gt_hours) : ''],
      })), { unit: 'h', height: 250, cols: cols,
        legend: [{ name: 'Turbine running hours in each weather year', color: color }, { name: '2009, the year of the four-day dust spell', color: S(2) }] });
    });
  }
  yearChart('fig-years', Y.ref, Y.ref_nasa, S(5), false);
  yearChart('fig-years-dual', Y.dual, Y.dual_nasa, S(5), true);

  /* 9. sensitivities */
  R.register('fig-tornado', (fig) => R.ranges(fig, D.tornado.rows, { base: D.tornado.base, unit: 'USD/MWh', color: S(1) }));

  R.start();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(R.start);
})();
