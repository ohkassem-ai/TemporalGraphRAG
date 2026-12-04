(function () {
  'use strict';
  const R = window.Report, D = R.D, fmt = R.fmt;
  const S = (i) => 'var(--s' + i + ')';
  const MUTED = 'var(--muted)';

  /* 1. cost ladder */
  R.register('fig-ladder', (fig) => R.hbars(fig, D.ladder, {
    unit: 'USD/MWh', cols: ['Option or benchmark', 'USD/MWh', 'Kind'],
    legend: [{ name: 'Plant option: tariff needed for a 14% equity return', color: S(1) }, { name: 'Existing cost of firm power in Egypt', color: MUTED }],
  }));

  /* 2. equity IRR against tariff */
  R.register('fig-irr', (fig) => R.lines(fig, D.irr.series.map((s, i) => ({ name: s.name, color: S(i + 1), points: s.pts })), {
    height: 340, xName: 'Tariff, USD/MWh', xLabel: 'Flat electricity tariff, USD/MWh', ySuffix: '%', yUnit: '%', yMin: -5, yMax: 30,
    xMin: 40, xMax: 200, xTitle: (x) => fmt(x) + ' USD/MWh', endLabels: false, tableStep: 2,
    hrefs: [{ value: D.irr.hurdle, label: 'Minimum acceptable equity return ' + fmt(D.irr.hurdle) + '%', short: 'Hurdle ' + fmt(D.irr.hurdle) + '%' }],
    vrefs: D.irr.benchmarks.map((b, i) => ({ value: b.value, label: ['Grid', 'LNG CCGT', 'LNG fleet', 'Diesel genset'][i] + ' ' + fmt(b.value)})),
  }));

  /* 3. capex */
  R.register('fig-capex', (fig) => R.stacked(fig, D.capex.rows, D.capex.keys, { unit: 'USD m', first: 'Plant' }));

  /* 4. dispatch */
  let which = 'stress';
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function hourLabel(w, i) {
    const h = w.start_hour + i, doy = Math.floor(h / 24), hod = h % 24;
    const d = new Date(Date.UTC(2009, 0, 1 + doy));
    return d.getUTCDate() + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getUTCMonth()] + ', ' + String(hod).padStart(2, '0') + ':00';
  }
  function dayTicks(w) {
    const out = [];
    for (let i = 0; i < w.n; i += 24) {
      const d = new Date(Date.UTC(2009, 0, 1 + Math.floor((w.start_hour + i) / 24)));
      out.push({ value: i + 12, label: d.getUTCDate() + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getUTCMonth()] });
    }
    return out;
  }
  const pts = (a) => a.map((y, i) => ({ x: i, y: y }));
  function dispatchOpts(w, extra) {
    return Object.assign({ height: 230, xs: w.pv_grid.map((_, i) => i), xTicks: dayTicks(w), xTitle: (x) => hourLabel(w, x), xName: 'Hour', yDigits: 0, tableStep: 6 }, extra);
  }
  if (D.dispatch) {
    R.register('fig-serve', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'PV direct', color: S(1), band: true, points: pts(w.pv_grid) },
      { name: 'Battery', color: S(2), band: true, points: pts(w.bat_grid) },
      { name: 'Hydrogen turbine', color: S(5), band: true, points: pts(w.gt) },
    ], dispatchOpts(w, { stack: true, yUnit: 'MW', yMax: 110 })); });
    R.register('fig-pvuse', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'To the grid', color: S(1), band: true, points: pts(w.pv_grid) },
      { name: 'To the battery', color: S(2), band: true, points: pts(w.pv_bat) },
      { name: 'To the electrolyser', color: S(3), band: true, points: pts(w.pv_ely) },
      { name: 'Not used', color: MUTED, band: true, points: pts(w.curt) },
    ], dispatchOpts(w, { stack: true, yUnit: 'MW' })); });
    R.register('fig-soc', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'Battery state of charge', color: S(2), wash: true, points: pts(w.soc) },
    ], dispatchOpts(w, { yUnit: '%', ySuffix: '%', yMin: 0, yMax: 100 })); });
    R.register('fig-ely', (fig) => { const w = D.dispatch[which]; R.lines(fig, [
      { name: 'Electrolyser and compressor load', color: S(3), wash: true, points: pts(w.ely) },
    ], dispatchOpts(w, { yUnit: 'MW', yMin: 0 })); });
    document.querySelectorAll('button[data-week]').forEach((b) => b.addEventListener('click', () => {
      which = b.getAttribute('data-week');
      document.querySelectorAll('button[data-week]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
      R.start();
    }));
  }

  /* 5. diesel price */
  R.register('fig-diesel', (fig) => R.lines(fig, [
    { name: 'Reference plant with one LM6000', color: S(1), points: D.diesel.rec },
    { name: 'Same, optimiser free to drop the turbine', color: S(2), points: D.diesel.free },
    { name: 'Reference plant, hydrogen sales held at 16,000 t a year', color: S(3), points: D.diesel.capped.length > 1 ? D.diesel.capped : [] },
  ].filter((s) => s.points.length), { height: 340, markers: true, xMin: 0.3, xMax: 1.25, xDigits: 2, xTicks: [0.4, 0.6, 0.8, 1.0, 1.2], xName: 'Diesel, USD/L', xLabel: 'Diesel price that sets the hydrogen price, USD per litre',
    yMin: 60, yMax: 160, yUnit: 'USD/MWh', xTitle: (x) => 'Diesel ' + x.toFixed(2) + ' USD/L = hydrogen ' + (x * 3.343).toFixed(2) + ' USD/kg',
    hrefs: D.diesel.refs.map((r) => ({ value: r.value, label: r.label + ' ' + fmt(r.value) })),
    vrefs: [{ value: 0.37, label: 'Egyptian pump price', anchor: 'start' }, { value: 0.8, label: 'Base case' }] }));

  /* 6. storage cost */
  R.register('fig-storage', (fig) => {
    R.lines(fig, [{ name: 'Tariff for a 14% equity return', color: S(1), points: D.storage }], {
      height: 320, markers: true, xMin: 0, xMax: 1050, xTicks: [100, 300, 500, 750, 1000], xName: 'Storage cost, USD/kg', xLabel: 'Installed cost of hydrogen storage, USD per usable kg',
      yMin: 80, yMax: 140, yUnit: 'USD/MWh', xTitle: (x) => fmt(x) + ' USD per kg stored', table: false,
      vrefs: [{ value: 100, label: 'Rock cavern', anchor: 'start' }, { value: 500, label: 'Buried pipe' }, { value: 750, label: 'Steel tubes (base)' }] });
    R.table(fig, ['Storage cost, USD/kg', 'Tariff, USD/MWh', 'PV, MWac', 'Battery, MWh', 'Electrolyser, MW', 'H2 store, t', 'Turbine, h/yr', 'H2 sold, t/yr', 'Capex, USD m'],
      D.storage.map((p) => [fmt(p.x), fmt(p.y, 1), fmt(p.pv), fmt(p.bess), fmt(p.ely), fmt(p.store), fmt(p.gt_h), fmt(p.h2), fmt(p.capex)]));
  });

  /* 7. firmness */
  R.register('fig-firm', (fig) => R.lines(fig, [
    { name: 'PV + battery only', color: S(1), points: D.firm.pvb.map((y, i) => ({ x: i, y: y })) },
    { name: 'PV + battery + electrolyser selling hydrogen', color: S(2), points: D.firm.h2.map((y, i) => ({ x: i, y: y })) },
  ], { height: 320, markers: true, xs: D.firm.labels.map((_, i) => i), xMin: -0.3, xMax: D.firm.labels.length - 0.7,
    xTicks: D.firm.labels.map((l, i) => ({ value: i, label: l })), xName: 'Share of the 100 MW load served', xLabel: 'Share of the year\'s 876 GWh that must be delivered (design weather year)',
    yMin: 60, yMax: 150, yUnit: 'USD/MWh', xTitle: (x) => D.firm.labels[x] + ' of the load served' }));

  /* 8. weather years */
  const Y = D.years;
  R.register('fig-years', (fig) => {
    const nasa = {}; (Y.ref_nasa || []).forEach((y) => { nasa[y.year] = y; });
    R.columns(fig, (Y.ref || []).map((y) => ({
      label: String(y.year).slice(2), title: 'Weather year ' + y.year, value: y.h2_sold_t / 1000, color: y.year === Y.design_year ? S(2) : S(1),
      tag: y.year === Y.design_year ? 'design year' : '', note: 'hydrogen sold; ' + fmt(100 * y.served_frac, 2) + '% of load served',
      cells: [fmt(100 * y.served_frac, 3) + '%', fmt(y.hours_short), fmt(y.h2_sold_t), fmt(y.gt_mwh), nasa[y.year] ? fmt(100 * nasa[y.year].served_frac, 3) + '%' : '', nasa[y.year] ? fmt(nasa[y.year].gt_mwh) : '', nasa[y.year] ? fmt(nasa[y.year].h2_sold_t) : ''],
    })), { unit: 'kt', digits: 1, height: 250, cols: ['Year', 'Load served', 'Hours short', 'H2 sold, t', 'Turbine, MWh', 'NASA data: load served', 'NASA: turbine, MWh', 'NASA: H2 sold, t'],
      legend: [{ name: 'Hydrogen sold in each weather year, kt', color: S(1) }, { name: 'The design year, 2009', color: S(2) }] });
  });
  R.register('fig-years-lean', (fig) => {
    const nasa = {}; (Y.lean_nasa || []).forEach((y) => { nasa[y.year] = y; });
    R.columns(fig, (Y.lean || []).map((y) => ({
      label: String(y.year).slice(2), title: 'Weather year ' + y.year, value: y.gt_hours, color: y.year === Y.design_year ? S(2) : S(5),
      tag: y.year === Y.design_year ? 'design year' : '', note: 'turbine running hours; ' + fmt(100 * y.served_frac, 2) + '% of load served',
      cells: [fmt(100 * y.served_frac, 3) + '%', fmt(y.hours_short), fmt(y.gt_hours), fmt(y.gt_mwh), fmt(y.h2_sold_t), nasa[y.year] ? fmt(100 * nasa[y.year].served_frac, 3) + '%' : '', nasa[y.year] ? fmt(nasa[y.year].gt_hours) : ''],
    })), { unit: 'h', height: 250, cols: ['Year', 'Load served', 'Hours short', 'Turbine, h', 'Turbine, MWh', 'H2 sold, t', 'NASA data: load served', 'NASA: turbine, h'],
      legend: [{ name: 'Turbine running hours in each weather year', color: S(5) }, { name: 'The design year, 2009', color: S(2) }] });
  });

  /* 9. sensitivities */
  R.register('fig-tornado', (fig) => R.ranges(fig, D.tornado.rows, { base: D.tornado.base, unit: 'USD/MWh', color: S(1) }));

  R.start();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(R.start);
})();
