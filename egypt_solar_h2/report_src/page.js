(function () {
  'use strict';
  const R = window.Report, D = R.D, fmt = R.fmt;
  const S = (i) => 'var(--s' + i + ')';
  const MUTED = 'var(--muted)';
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const pts = (a) => a.map((y, i) => ({ x: i, y: y }));
  /* a y-axis floor a little under the lowest point, on a step of 5, so close lines are not flattened against zero */
  const floorOf = (series) => {
    const ys = [].concat(...series.map((s) => s.points.map((p) => p.y))).filter((v) => v !== null && v !== undefined);
    return ys.length ? Math.max(0, Math.floor((Math.min(...ys) - 3) / 5) * 5) : 0;
  };

  /* buttons that switch what a figure shows */
  function switcher(figId, options, initial, onPick) {
    const fig = document.getElementById(figId);
    if (!fig) return;
    const box = fig.querySelector('.controls');
    if (!box || box.children.length) return;
    options.forEach((o) => {
      const b = document.createElement('button');
      b.className = 'seg'; b.type = 'button'; b.textContent = o.label;
      b.setAttribute('aria-pressed', String(o.key === initial));
      b.addEventListener('click', () => {
        box.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
        onPick(o.key); R.start();
      });
      box.appendChild(b);
    });
  }

  /* 1. tariffs against the LNG benchmarks */
  R.register('fig-tariffs', (fig) => R.hbars(fig, D.tariffs.map((t) => ({ label: t.label, value: t.value, color: S(t.color), note: t.note })), {
    unit: 'USD/MWh', digits: 1, cols: ['Plant', 'Tariff, USD/MWh', ''],
    refs: [{ value: D.bm.ccgt, label: 'CCGT ' + fmt(D.bm.ccgt) }, { value: D.bm.fleet, label: 'Fleet ' + fmt(D.bm.fleet), anchor: 'end' }],
    legend: [{ name: 'Recommended phases', color: S(1) }, { name: 'Turbine on own hydrogen', color: S(2) }, { name: 'Other options', color: S(5) }],
  }));

  /* 2. LCOE against the diesel price */
  R.register('fig-dprice', (fig) => {
    const series = D.dprice.series.map((s) => ({ name: s.name, color: S(s.color), points: s.points }))
      .concat(D.dprice.dots.map((s) => ({ name: s.name, color: S(s.color), points: s.points, dots: true })));
    R.lines(fig, series, {
      height: 320, xs: D.dprice.prices, xName: 'Diesel, USD/L', xLabel: 'Diesel import price, USD per litre', xDigits: 2,
      xTitle: (x) => 'Diesel ' + fmt(x, 2) + ' USD/L', yUnit: 'USD/MWh', tableStep: 2, yMin: floorOf(series),
      vrefs: [{ value: 0.65, label: 'Long run 0.65' }, { value: 1.0, label: 'Late 2026 1.00' }],
    });
  });

  /* 3. capex */
  R.register('fig-capex', (fig) => R.stacked(fig, D.capex.rows, D.capex.keys.map((k) => ({ key: k.key, name: k.name, color: S(k.color) })),
    { unit: 'USD m', first: 'Plant' }));

  /* 4. dispatch weeks */
  const dKeys = Object.keys(D.dispatch || {});
  let dWhich = dKeys.indexOf('hyb') >= 0 ? 'hyb' : dKeys[0];
  if (dKeys.length) {
    switcher('fig-dispatch', dKeys.map((k) => ({ key: k, label: D.dispatch_labels[k] })), dWhich, (k) => { dWhich = k; });
    R.register('fig-dispatch', (fig) => {
      const w = D.dispatch[dWhich].winter;
      const ticks = [];
      for (let i = 0; i < w.n; i += 24) ticks.push({ value: i + 12, label: 'Day ' + (i / 24 + 1) });
      R.lines(fig, [
        { name: 'PV direct', color: S(4), band: true, points: pts(w.pv_grid) },
        { name: 'Battery', color: S(2), band: true, points: pts(w.bat_grid) },
        { name: 'Turbine', color: S(5), band: true, points: pts(w.gt) },
        { name: 'Electrolyser', color: S(3), points: pts(w.ely) },
      ], { stack: true, height: 260, xs: w.pv_grid.map((_, i) => i), xTicks: ticks, xName: 'Hour', yUnit: 'MW', yDigits: 0, tableStep: 6,
        xTitle: (x) => 'Day ' + (Math.floor(x / 24) + 1) + ', ' + String(x % 24).padStart(2, '0') + ':00' });
    });
  }

  /* 5. waterfall */
  const wKeys = Object.keys(D.waterfall || {});
  let wWhich = wKeys.indexOf('dsl__cav') >= 0 ? 'dsl__cav' : wKeys[0];
  if (wKeys.length) {
    switcher('fig-waterfall', wKeys.map((k) => ({ key: k, label: D.waterfall[k].a + ' → ' + D.waterfall[k].b })), wWhich, (k) => { wWhich = k; });
    R.register('fig-waterfall', (fig) => {
      const w = D.waterfall[wWhich];
      R.ranges(fig, w.rows.map((r) => ({ label: r.label + ' (' + (r.delta >= 0 ? '+' : '') + fmt(r.delta, 1) + ')', low: r.low, high: r.high,
        lowLabel: 'before', highLabel: 'after' })), { base: w.base, unit: 'USD/MWh', color: S(2) });
    });
  }

  /* 6. hybrid curve */
  if (D.hybrid && D.hybrid.length) {
    R.register('fig-hybrid', (fig) => {
      const cav = D.hybrid.filter((p) => !p.pipe).sort((a, b) => a.x - b.x);
      const pipe = D.hybrid.filter((p) => p.pipe || p.key === 'dsl').sort((a, b) => a.x - b.x);
      const xs = Array.from(new Set(D.hybrid.map((p) => p.x))).sort((a, b) => a - b);
      const series = [{ name: 'Rock cavern (100 USD/kg)', color: S(2), points: cav.map((p) => ({ x: p.x, y: p.y })) }];
      if (pipe.length > 1) series.push({ name: 'Buried pipe (500 USD/kg)', color: S(5), points: pipe.map((p) => ({ x: p.x, y: p.y })) });
      R.lines(fig, series, { height: 300, markers: true, xs: xs, xMin: -3, xMax: 103, yMin: floorOf(series), xName: 'Own hydrogen share', xLabel: 'Share of turbine fuel from the plant\'s own hydrogen, %',
        yUnit: 'USD/MWh', xTitle: (x) => fmt(x) + '% own hydrogen: ' + D.hybrid.filter((p) => p.x === x).map((p) => p.label).join(', ') });
    });
  }

  /* 7. hydrogen price menu */
  if (D.menu && D.menu.length) {
    R.register('fig-menu', (fig) => R.hbars(fig, D.menu.map((m) => ({ label: m.label, value: m.value, color: m.kind === 'marginal' ? S(3) : (m.kind === 'full' ? S(2) : S(1)), note: m.note })), {
      unit: 'USD/kg', digits: 2, cols: ['Source', 'USD/kg', ''],
      refs: [{ value: D.h2_refs.long, label: 'Diesel parity ' + fmt(D.h2_refs.long, 2) }, { value: D.h2_refs.spot, label: 'Late 2026 ' + fmt(D.h2_refs.spot, 2), anchor: 'end' }],
      legend: [{ name: 'Against the diesel-backed plant', color: S(1) }, { name: 'Hybrid, fully charged (overstates)', color: S(2) },
        { name: 'Marginal, on a hydrogen-fuelled plant', color: S(3) }],
    }));
  }

  /* 8. monthly hydrogen */
  const mKeys = Object.keys(D.monthly || {});
  let mWhich = mKeys[0];
  if (mKeys.length) {
    switcher('fig-monthly', mKeys.map((k) => ({ key: k, label: D.monthly_labels[k] })), mWhich, (k) => { mWhich = k; });
    R.register('fig-monthly', (fig) => {
      const m = D.monthly[mWhich];
      const ser = [{ name: 'Made', color: S(3), points: pts(m.made_t) }, { name: 'Sold', color: S(1), points: pts(m.sold_t) }];
      if (m.turbine_h2_t.some((v) => v > 0.5)) ser.push({ name: 'Burned in the turbine', color: S(5), points: pts(m.turbine_h2_t) });
      R.lines(fig, ser, { height: 280, markers: true, xs: MON.map((_, i) => i), xMin: -0.3, xMax: 11.3,
        xTicks: MON.map((s, i) => ({ value: i, label: s })), xName: 'Month', yUnit: 't', yMin: 0, yDigits: 0, xTitle: (x) => MON[x] });
    });
  }

  /* 8b. every MWh used */
  if (D.fulluse && D.fulluse.length) {
    const KC = { base: S(5), h2: S(3), grid: S(1), best: S(4) };
    R.register('fig-fulluse', (fig) => R.hbars(fig, D.fulluse.map((m) => ({ label: m.label, value: m.value, color: KC[m.kind], note: m.note })), {
      unit: 'USD/MWh', digits: 1, cols: ['Plant and variant', 'LCOE, USD/MWh', ''],
      legend: [{ name: 'As sized, surplus unused', color: S(5) }, { name: 'All used: hydrogen only', color: S(3) },
        { name: 'All used: grid or hydrogen', color: S(1) }, { name: 'Best use, curtailment allowed', color: S(4) }],
    }));
  }

  /* 8b. unused PV and wind, month by month */
  if (D.unused_months && D.unused_months.length) {
    R.register('fig-unused', (fig) => R.lines(fig, D.unused_months.map((s) => ({ name: s.name, color: S(s.color), points: pts(s.y) })), {
      height: 280, markers: true, xs: MON.map((_, i) => i), xMin: -0.3, xMax: 11.3, xTicks: MON.map((s, i) => ({ value: i, label: s })),
      xName: 'Month', yUnit: 'GWh', yDigits: 0, yMin: 0, xTitle: (x) => MON[x] }));
  }

  /* 9. wind and PV profiles */
  let prof = 'hour';
  document.querySelectorAll('button[data-prof]').forEach((b) => b.addEventListener('click', () => {
    prof = b.getAttribute('data-prof');
    document.querySelectorAll('button[data-prof]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
    R.start();
  }));
  R.register('fig-profiles', (fig) => {
    const hour = prof === 'hour';
    const ser = (hour ? D.profiles.series : D.profiles.months).map((s) => ({ name: s.name, color: S(s.color), points: pts(s.y) }));
    R.lines(fig, ser, hour ? { height: 280, xs: [...Array(24).keys()], xName: 'Local hour', xLabel: 'Local hour', yUnit: '', yDigits: 2,
      xTitle: (x) => String(x).padStart(2, '0') + ':00', yMin: 0, tableStep: 2 }
      : { height: 280, markers: true, xs: MON.map((_, i) => i), xMin: -0.3, xMax: 11.3, xTicks: MON.map((s, i) => ({ value: i, label: s })),
        xName: 'Month', yUnit: '', yDigits: 2, yMin: 0, xTitle: (x) => MON[x] });
  });

  /* 10. wind level */
  if (D.wind_levels && D.wind_levels.length) {
    R.register('fig-windlevel', (fig) => R.lines(fig, D.wind_levels.map((s) => ({ name: s.name, color: S(s.color), points: s.points })), {
      height: 280, yMin: floorOf(D.wind_levels), markers: true, xs: [0.70, 0.78, 0.89], xMin: 0.68, xMax: 0.91, xDigits: 2, xName: 'Wind level',
      xLabel: 'Benban wind speed as a share of MERRA-2', yUnit: 'USD/MWh', xTitle: (x) => fmt(x, 2) + ' of MERRA-2',
      xTicks: [{ value: 0.70, label: '0.70 low' }, { value: 0.78, label: '0.78 central' }, { value: 0.89, label: '0.89 high' }] }));
  }

  /* 11. DSCR profile */
  if (D.dscr && D.dscr.length) {
    R.register('fig-dscr', (fig) => R.lines(fig, D.dscr.map((s) => ({ name: s.name, color: S(s.color), points: s.points })), {
      height: 280, xName: 'Operating year', xLabel: 'Operating year', yUnit: '', yDigits: 2, xTitle: (x) => 'Year ' + x, yMin: 1.0,
      hrefs: [{ value: 1.3, label: 'Lenders\' usual floor 1.30', short: '1.30' }] }));
  }

  /* 12. IRR against tariff */
  if (D.irr && D.irr.series.length) {
    R.register('fig-irr', (fig) => R.lines(fig, D.irr.series.map((s) => ({ name: s.name, color: S(s.color), points: s.pts })), {
      height: 300, xName: 'Tariff, USD/MWh', xLabel: 'Tariff in 2026 prices, USD/MWh', ySuffix: '%', yUnit: '%', yMin: -5, yMax: 30,
      xMin: 50, xMax: 200, xTitle: (x) => fmt(x) + ' USD/MWh', tableStep: 2,
      hrefs: [{ value: D.irr.hurdle, label: 'Hurdle ' + fmt(D.irr.hurdle) + '%' }],
      vrefs: D.irr.benchmarks.map((b) => ({ value: b.value, label: b.short })) }));
  }

  /* 13. tornado */
  const tKeys = D.tornado_order || [];
  let tWhich = tKeys[0];
  if (tKeys.length) {
    switcher('fig-tornado', tKeys.map((k) => ({ key: k, label: D.tornado[k].label })), tWhich, (k) => { tWhich = k; });
    R.register('fig-tornado', (fig) => {
      const t = D.tornado[tWhich];
      R.ranges(fig, t.rows, { base: t.base, unit: 'USD/MWh', color: S(1) });
    });
  }

  R.start();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(R.start);
})();
