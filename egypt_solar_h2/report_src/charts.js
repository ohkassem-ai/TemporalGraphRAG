/* Small SVG chart kit for the report. Colours come from CSS custom properties, so the charts follow the theme. */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const D = JSON.parse(document.getElementById('report-data').textContent);
  const charts = [];

  function svg(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function html(tag, props, parent) {
    const e = document.createElement(tag);
    for (const k in props || {}) {
      if (k === 'text') e.textContent = props[k];
      else if (k === 'class') e.className = props[k];
      else e.setAttribute(k, props[k]);
    }
    if (parent) parent.appendChild(e);
    return e;
  }
  function fmt(v, d) {
    if (v === null || v === undefined || !isFinite(v)) return 'n/a';
    return Number(v).toLocaleString('en-US', { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
  }
  function niceTicks(lo, hi, n) {
    const span = hi - lo || 1;
    const raw = span / Math.max(1, n);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || 10 * mag;
    const out = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
    return out;
  }
  function decimalsFor(ticks) {
    const step = ticks.length > 1 ? Math.abs(ticks[1] - ticks[0]) : 1;
    return step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  }
  const lin = (d0, d1, r0, r1) => (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);

  /* ---------- tooltip ---------- */
  const tip = html('div', { class: 'tip', role: 'status', 'aria-live': 'polite' }, document.body);
  function showTip(x, y, title, rows) {
    tip.textContent = '';
    if (title) html('div', { class: 'tip-title', text: title }, tip);
    rows.forEach((r) => {
      const row = html('div', { class: 'tip-row' }, tip);
      const key = html('span', { class: 'tip-key' }, row);
      if (r.color) key.style.background = r.color; else key.style.visibility = 'hidden';
      html('span', { class: 'tip-val', text: r.value }, row);
      html('span', { class: 'tip-lab', text: r.label }, row);
    });
    tip.style.display = 'block';
    const w = tip.offsetWidth, h = tip.offsetHeight;
    const px = Math.min(Math.max(8, x + 14), document.documentElement.clientWidth - w - 8);
    let py = y - h - 12;
    if (py < 8) py = y + 16;
    tip.style.left = px + window.scrollX + 'px';
    tip.style.top = py + window.scrollY + 'px';
  }
  function hideTip() { tip.style.display = 'none'; }
  function hover(node, title, rows) {
    node.setAttribute('tabindex', '0');
    node.addEventListener('pointermove', (e) => { node.classList.add('hot'); showTip(e.clientX, e.clientY, title, rows); });
    node.addEventListener('pointerleave', () => { node.classList.remove('hot'); hideTip(); });
    node.addEventListener('focus', () => { const b = node.getBoundingClientRect(); showTip(b.left + b.width / 2, b.top, title, rows); });
    node.addEventListener('blur', hideTip);
  }

  /* ---------- legend and table view ---------- */
  function legend(fig, items, kind) {
    const box = fig.querySelector('.legend');
    if (!box) return;
    box.textContent = '';
    items.forEach((it) => {
      const s = html('span', { class: 'legend-item' }, box);
      const k = html('span', { class: 'legend-key ' + (it.kind || kind || 'rect') }, s);
      k.style.background = it.color;
      html('span', { text: it.name }, s);
    });
  }
  function table(fig, cols, rows) {
    const box = fig.querySelector('.tbl');
    if (!box) return;
    box.textContent = '';
    const t = html('table', {}, box);
    const hr = html('tr', {}, html('thead', {}, t));
    cols.forEach((c, i) => html('th', { text: c, class: i ? 'num' : '' }, hr));
    const tb = html('tbody', {}, t);
    rows.forEach((r) => {
      const tr = html('tr', {}, tb);
      r.forEach((c, i) => html(i ? 'td' : 'th', { text: c, class: i ? 'num' : '', scope: i ? '' : 'row' }, tr));
    });
  }
  function barPath(x, y, w, t, r, horizontal) {
    w = Math.max(w, 0.5);
    r = Math.min(r, w, t / 2);
    return horizontal
      ? `M${x},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${t - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`
      : `M${x},${y}v${-(w - r)}a${r},${r} 0 0 1 ${r},${-r}h${t - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${w - r}z`;
  }
  function frame(fig, height) {
    const plot = fig.querySelector('.plot');
    plot.textContent = '';
    const W = Math.max(280, Math.floor(plot.clientWidth));
    const s = svg('svg', { viewBox: `0 0 ${W} ${height}`, width: W, height: height, role: 'img' }, plot);
    const cap = fig.querySelector('h3');
    if (cap) s.setAttribute('aria-label', cap.textContent);
    return { s, W };
  }
  function register(id, draw) {
    const fig = document.getElementById(id);
    if (!fig) return;
    charts.push(() => draw(fig));
  }

  /* ---------- ranked horizontal bars (one number per bar) ---------- */
  function hbars(fig, rows, o) {
    const narrow = fig.querySelector('.plot').clientWidth < 560;
    const rowH = narrow ? 44 : 30, bar = 14, top = o.refs ? 30 : 8;
    const { s, W } = frame(fig, top + rows.length * rowH + 26);
    const labW = narrow ? 0 : Math.min(300, Math.round(W * 0.36));
    const x0 = labW + 4, x1 = W - 64;
    const max = o.max || Math.max(...rows.map((r) => r.value)) * 1.02;
    const sx = lin(0, max, x0, x1);
    const ticks = niceTicks(0, max, narrow ? 4 : 6);
    ticks.forEach((t) => {
      svg('line', { x1: sx(t), x2: sx(t), y1: top - 2, y2: top + rows.length * rowH, class: t ? 'grid' : 'axis' }, s);
      svg('text', { x: sx(t), y: top + rows.length * rowH + 16, class: 'tick', 'text-anchor': 'middle' }, s).textContent = fmt(t);
    });
    (o.refs || []).forEach((r) => {
      svg('line', { x1: sx(r.value), x2: sx(r.value), y1: top - 8, y2: top + rows.length * rowH, class: 'ref' }, s);
      svg('text', { x: sx(r.value), y: top - 14, class: 'tick strong', 'text-anchor': r.anchor || 'middle' }, s).textContent = r.label;
    });
    rows.forEach((r, i) => {
      const y = top + i * rowH + (narrow ? 20 : (rowH - bar) / 2);
      const lab = svg('text', { x: narrow ? x0 : labW - 8, y: narrow ? y - 6 : y + bar / 2 + 4, class: 'cat' + (r.strong ? ' strong' : ''), 'text-anchor': narrow ? 'start' : 'end' }, s);
      lab.textContent = r.label;
      const g = svg('g', { class: 'mark' }, s);
      svg('path', { d: barPath(sx(0), y, sx(r.value) - sx(0), bar, 4, true), style: 'fill:' + r.color }, g);
      svg('rect', { x: x0, y: y - 6, width: x1 - x0 + 60, height: bar + 12, class: 'hit' }, g);
      svg('text', { x: sx(r.value) + 6, y: y + bar / 2 + 4, class: 'val' }, s).textContent = (o.prefix || '') + fmt(r.value, o.digits || 0);
      hover(g, r.label, [{ color: r.color, value: (o.prefix || '') + fmt(r.value, o.digits || 0) + (o.unit ? ' ' + o.unit : ''), label: r.note || '' }]);
    });
    if (o.legend) legend(fig, o.legend);
    table(fig, o.cols, rows.map((r) => [r.label, (o.prefix || '') + fmt(r.value, o.digits || 0), r.kind || '']));
  }

  /* ---------- stacked horizontal bars ---------- */
  function stacked(fig, rows, keys, o) {
    const narrow = fig.querySelector('.plot').clientWidth < 560;
    const rowH = narrow ? 46 : 32, bar = 16, top = 6;
    const { s, W } = frame(fig, top + rows.length * rowH + 26);
    const labW = narrow ? 0 : Math.min(300, Math.round(W * 0.34));
    const x0 = labW + 4, x1 = W - 66;
    const max = Math.max(...rows.map((r) => r.total)) * 1.02;
    const sx = lin(0, max, x0, x1);
    niceTicks(0, max, narrow ? 4 : 6).forEach((t) => {
      svg('line', { x1: sx(t), x2: sx(t), y1: top, y2: top + rows.length * rowH, class: t ? 'grid' : 'axis' }, s);
      svg('text', { x: sx(t), y: top + rows.length * rowH + 16, class: 'tick', 'text-anchor': 'middle' }, s).textContent = fmt(t);
    });
    rows.forEach((r, i) => {
      const y = top + i * rowH + (narrow ? 22 : (rowH - bar) / 2);
      svg('text', { x: narrow ? x0 : labW - 8, y: narrow ? y - 6 : y + bar / 2 + 4, class: 'cat' + (r.strong ? ' strong' : ''), 'text-anchor': narrow ? 'start' : 'end' }, s).textContent = r.label;
      let acc = 0;
      const present = keys.filter((k) => (r.values[k.key] || 0) > max * 0.002);
      present.forEach((k, j) => {
        const v = r.values[k.key];
        const xa = sx(acc) + (j ? 1 : 0), xb = sx(acc + v) - (j < present.length - 1 ? 1 : 0);
        const g = svg('g', { class: 'mark' }, s);
        if (j === present.length - 1) svg('path', { d: barPath(xa, y, xb - xa, bar, 4, true), style: 'fill:' + k.color }, g);
        else svg('rect', { x: xa, y: y, width: Math.max(0.5, xb - xa), height: bar, style: 'fill:' + k.color }, g);
        svg('rect', { x: xa, y: y - 6, width: Math.max(6, xb - xa), height: bar + 12, class: 'hit' }, g);
        hover(g, r.label, [{ color: k.color, value: (o.prefix || '') + fmt(v, o.digits || 0) + ' ' + (o.unit || ''), label: k.name + ' (' + fmt((100 * v) / r.total) + '%)' }]);
        acc += v;
      });
      svg('text', { x: sx(r.total) + 6, y: y + bar / 2 + 4, class: 'val' }, s).textContent = (o.prefix || '') + fmt(r.total, o.digits || 0);
    });
    legend(fig, keys.filter((k) => rows.some((r) => (r.values[k.key] || 0) > max * 0.002)));
    table(fig, [o.first || 'Case'].concat(keys.map((k) => k.name), ['Total']),
      rows.map((r) => [r.label].concat(keys.map((k) => fmt(r.values[k.key] || 0, o.digits || 0)), [fmt(r.total, o.digits || 0)])));
  }

  /* ---------- floating range bars (sensitivity) ---------- */
  function ranges(fig, rows, o) {
    const narrow = fig.querySelector('.plot').clientWidth < 560;
    const rowH = narrow ? 46 : 30, bar = 12, top = 30;
    const { s, W } = frame(fig, top + rows.length * rowH + 26);
    const labW = narrow ? 0 : Math.min(330, Math.round(W * 0.4));
    const x0 = labW + 40, x1 = W - 44;
    const lo = Math.min(o.base, ...rows.map((r) => Math.min(r.low, r.high))), hi = Math.max(o.base, ...rows.map((r) => Math.max(r.low, r.high)));
    const pad = (hi - lo) * 0.06;
    const sx = lin(lo - pad, hi + pad, x0, x1);
    niceTicks(lo - pad, hi + pad, narrow ? 4 : 6).forEach((t) => {
      svg('line', { x1: sx(t), x2: sx(t), y1: top - 2, y2: top + rows.length * rowH, class: 'grid' }, s);
      svg('text', { x: sx(t), y: top + rows.length * rowH + 16, class: 'tick', 'text-anchor': 'middle' }, s).textContent = fmt(t);
    });
    svg('line', { x1: sx(o.base), x2: sx(o.base), y1: top - 8, y2: top + rows.length * rowH, class: 'ref' }, s);
    svg('text', { x: sx(o.base), y: top - 14, class: 'tick strong', 'text-anchor': 'middle' }, s).textContent = 'Base ' + fmt(o.base);
    rows.forEach((r, i) => {
      const y = top + i * rowH + (narrow ? 22 : (rowH - bar) / 2);
      svg('text', { x: narrow ? 4 : labW - 8, y: narrow ? y - 7 : y + bar / 2 + 4, class: 'cat', 'text-anchor': narrow ? 'start' : 'end' }, s).textContent = r.label;
      const a = Math.min(r.low, r.high), b = Math.max(r.low, r.high);
      const g = svg('g', { class: 'mark' }, s);
      svg('rect', { x: sx(a), y: y, width: Math.max(2, sx(b) - sx(a)), height: bar, rx: 4, style: 'fill:' + o.color }, g);
      svg('rect', { x: x0 - 36, y: y - 8, width: x1 - x0 + 76, height: bar + 16, class: 'hit' }, g);
      svg('text', { x: sx(a) - 6, y: y + bar / 2 + 4, class: 'val', 'text-anchor': 'end' }, s).textContent = fmt(a);
      svg('text', { x: sx(b) + 6, y: y + bar / 2 + 4, class: 'val' }, s).textContent = fmt(b);
      hover(g, r.label, [
        { color: o.color, value: fmt(r.low, 1) + ' ' + o.unit, label: r.lowLabel },
        { color: o.color, value: fmt(r.high, 1) + ' ' + o.unit, label: r.highLabel },
      ]);
    });
    table(fig, ['Input', 'Low case', o.unit, 'High case', o.unit], rows.map((r) => [r.label, r.lowLabel, fmt(r.low, 1), r.highLabel, fmt(r.high, 1)]));
  }

  /* ---------- lines (optionally stacked bands) with a crosshair ---------- */
  function lines(fig, series, o) {
    const narrow = fig.querySelector('.plot').clientWidth < 560;
    const H = o.height || 300, mb = 44, ml = 50, mr = o.endLabels && !narrow ? 150 : 18;
    // reference labels above the plot: place each on the first row where it does not touch its neighbour
    const vr = (o.vrefs || []).map((r) => Object.assign({}, r)).sort((a, b) => a.value - b.value);
    let vrows = 0;
    const mt = vr.length ? 0 : 14;
    const { s, W } = frame(fig, H);
    const xs = o.xs || Array.from(new Set(series.flatMap((se) => se.points.map((p) => p.x)))).sort((a, b) => a - b);
    const x0d = o.xMin !== undefined ? o.xMin : xs[0], x1d = o.xMax !== undefined ? o.xMax : xs[xs.length - 1];
    let ys = series.flatMap((se) => se.points.map((p) => p.y)).filter((v) => v !== null && isFinite(v));
    if (o.stack) {
      const tot = xs.map((x, i) => series.filter((se) => se.band).reduce((a, se) => a + (se.points[i].y || 0), 0));
      ys = ys.concat(tot);
    }
    (o.hrefs || []).forEach((r) => ys.push(r.value));
    const yLo = o.yMin !== undefined ? o.yMin : Math.min(0, ...ys), yHi = o.yMax !== undefined ? o.yMax : Math.max(...ys) * 1.06;
    const sx0 = lin(x0d, x1d, ml, W - mr);
    const rowEnd = [];
    vr.forEach((r) => {
      const w = r.label.length * 6.0 + 6, c = sx0(r.value);
      const a = r.anchor === 'start' ? c : r.anchor === 'end' ? c - w : c - w / 2;
      let row = 0;
      while (rowEnd[row] !== undefined && rowEnd[row] > a) row++;
      rowEnd[row] = a + w; r.row = row; vrows = Math.max(vrows, row + 1);
    });
    const mtop = vr.length ? 16 + 13 * vrows : mt;
    const sx = sx0, sy = lin(yLo, yHi, H - mb, mtop);
    const yt = niceTicks(yLo, yHi, 5), yd = decimalsFor(yt);
    yt.forEach((t) => {
      svg('line', { x1: ml, x2: W - mr, y1: sy(t), y2: sy(t), class: t === 0 ? 'axis' : 'grid' }, s);
      svg('text', { x: ml - 8, y: sy(t) + 4, class: 'tick', 'text-anchor': 'end' }, s).textContent = fmt(t, yd) + (o.ySuffix || '');
    });
    const xt = o.xTicks || niceTicks(x0d, x1d, narrow ? 4 : 7);
    xt.forEach((t) => {
      const v = typeof t === 'object' ? t.value : t;
      svg('line', { x1: sx(v), x2: sx(v), y1: H - mb, y2: H - mb + 4, class: 'axis' }, s);
      svg('text', { x: sx(v), y: H - mb + 17, class: 'tick', 'text-anchor': 'middle' }, s).textContent = typeof t === 'object' ? t.label : (o.xPrefix || '') + fmt(v, o.xDigits || 0);
    });
    svg('line', { x1: ml, x2: W - mr, y1: H - mb, y2: H - mb, class: 'axis' }, s);
    if (o.xLabel) svg('text', { x: (ml + W - mr) / 2, y: H - 6, class: 'tick', 'text-anchor': 'middle' }, s).textContent = o.xLabel;
    vr.forEach((r) => {
      const ty = mtop - 10 - 13 * r.row;
      svg('line', { x1: sx(r.value), x2: sx(r.value), y1: ty + 4, y2: H - mb, class: 'ref' }, s);
      svg('text', { x: sx(r.value) + (r.anchor === 'start' ? 3 : r.anchor === 'end' ? -3 : 0), y: ty, class: 'tick strong halo', 'text-anchor': r.anchor || 'middle' }, s).textContent = r.label;
    });
    const clipId = 'clip-' + fig.id;
    svg('rect', { x: ml, y: mtop - 2, width: W - mr - ml, height: H - mb - mtop + 3 }, svg('clipPath', { id: clipId }, s));
    const plotG = svg('g', { 'clip-path': 'url(#' + clipId + ')' }, s);
    // stacked bands first
    if (o.stack) {
      const base = xs.map(() => 0);
      series.filter((se) => se.band).forEach((se) => {
        const topv = se.points.map((p, i) => base[i] + (p.y || 0));
        let d = '';
        xs.forEach((x, i) => { d += (i ? 'L' : 'M') + sx(x).toFixed(1) + ',' + sy(topv[i]).toFixed(1); });
        for (let i = xs.length - 1; i >= 0; i--) d += 'L' + sx(xs[i]).toFixed(1) + ',' + sy(base[i]).toFixed(1);
        svg('path', { d: d + 'z', style: 'fill:' + se.color, class: 'band' }, plotG);
        topv.forEach((v, i) => { base[i] = v; });
      });
    }
    const ends = [];
    series.filter((se) => !se.band).forEach((se) => {
      const pts = se.points.filter((p) => p.y !== null && isFinite(p.y));
      if (!pts.length) return;
      let d = '';
      pts.forEach((p, i) => { d += (i ? 'L' : 'M') + sx(p.x).toFixed(1) + ',' + sy(p.y).toFixed(1); });
      if (se.dots) {     // markers only (e.g. re-sized results on a re-priced curve)
        pts.forEach((p) => svg('circle', { cx: sx(p.x), cy: sy(p.y), r: 5, style: 'fill:' + se.color, class: 'dot' }, s));
        ends.push({ se, x: sx(pts[pts.length - 1].x), y: sy(pts[pts.length - 1].y) });
        return;
      }
      if (se.wash) svg('path', { d: d + `L${sx(pts[pts.length - 1].x)},${sy(Math.max(yLo, 0))}L${sx(pts[0].x)},${sy(Math.max(yLo, 0))}z`, style: 'fill:' + se.color, class: 'wash' }, plotG);
      svg('path', { d: d, style: 'stroke:' + se.color, class: 'line' + (se.light ? ' light' : '') }, plotG);
      if (o.markers) pts.forEach((p) => svg('circle', { cx: sx(p.x), cy: sy(p.y), r: 4, style: 'fill:' + se.color, class: 'dot' }, s));
      ends.push({ se, x: sx(pts[pts.length - 1].x), y: sy(pts[pts.length - 1].y) });
    });
    (o.hrefs || []).forEach((r) => {
      svg('line', { x1: ml, x2: W - mr, y1: sy(r.value), y2: sy(r.value), class: 'ref' }, s);
      svg('text', { x: ml + 6, y: sy(r.value) - 6, class: 'tick strong halo', 'text-anchor': 'start' }, s).textContent = narrow && r.short ? r.short : r.label;
    });
    if (o.endLabels && !narrow) {
      ends.sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 14) ends[i].ly = (ends[i - 1].ly || ends[i - 1].y) + 14;
      ends.forEach((e) => {
        const ly = e.ly || e.y;
        if (e.ly) svg('line', { x1: e.x + 4, x2: e.x + 12, y1: e.y, y2: ly, class: 'leader' }, s);
        svg('text', { x: e.x + (e.ly ? 14 : 8), y: ly + 4, class: 'cat', 'text-anchor': 'start' }, s).textContent = e.se.short || e.se.name;
      });
    }
    // crosshair
    const cross = svg('line', { y1: mtop, y2: H - mb, class: 'cross', style: 'display:none' }, s);
    const hit = svg('rect', { x: ml, y: mtop, width: W - mr - ml, height: H - mb - mtop, class: 'hit', tabindex: '0' }, s);
    const at = (px, cx, cy) => {
      let best = 0, bd = Infinity;
      xs.forEach((x, i) => { const dd = Math.abs(sx(x) - px); if (dd < bd) { bd = dd; best = i; } });
      const xv = xs[best];
      cross.setAttribute('x1', sx(xv)); cross.setAttribute('x2', sx(xv)); cross.style.display = '';
      const rows = series.map((se) => {
        const p = se.points.find((q) => q.x === xv);
        return p && p.y !== null && isFinite(p.y) ? { color: se.color, value: (o.yPrefix || '') + fmt(p.y, o.yDigits === undefined ? 1 : o.yDigits) + (o.yUnit ? ' ' + o.yUnit : ''), label: se.name } : null;
      }).filter(Boolean);
      showTip(cx, cy, o.xTitle ? o.xTitle(xv, best) : String(xv), rows);
    };
    hit.addEventListener('pointermove', (e) => { const b = s.getBoundingClientRect(); at(((e.clientX - b.left) * W) / b.width, e.clientX, e.clientY); });
    hit.addEventListener('pointerleave', () => { cross.style.display = 'none'; hideTip(); });
    let kidx = 0;
    hit.addEventListener('focus', () => { const b = s.getBoundingClientRect(); at(sx(xs[kidx]), b.left + (sx(xs[kidx]) * b.width) / W, b.top + 40); });
    hit.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      kidx = Math.min(xs.length - 1, Math.max(0, kidx + (e.key === 'ArrowRight' ? 1 : -1)));
      const b = s.getBoundingClientRect(); at(sx(xs[kidx]), b.left + (sx(xs[kidx]) * b.width) / W, b.top + 40);
    });
    hit.addEventListener('blur', () => { cross.style.display = 'none'; hideTip(); });
    if (series.length > 1 || o.forceLegend) legend(fig, series.map((se) => ({ name: se.name, color: se.color, kind: se.band ? 'rect' : se.dots ? 'dot' : 'line' })));
    if (o.table !== false) {
      const step = o.tableStep || 1;
      table(fig, [o.xName || 'x'].concat(series.map((se) => se.name)), xs.filter((x, i) => i % step === 0).map((x) => [o.xTitle ? o.xTitle(x, xs.indexOf(x)) : String(x)].concat(series.map((se) => {
        const p = se.points.find((q) => q.x === x);
        return p && p.y !== null && isFinite(p.y) ? fmt(p.y, o.yDigits === undefined ? 1 : o.yDigits) : '';
      }))));
    }
  }

  /* ---------- columns ---------- */
  function columns(fig, rows, o) {
    const H = o.height || 240, mt = 22, mb = 30, ml = 46, mr = 10;
    const { s, W } = frame(fig, H);
    const max = (o.max || Math.max(...rows.map((r) => r.value))) * 1.08;
    const sy = lin(0, max, H - mb, mt);
    const band = (W - ml - mr) / rows.length, bw = Math.min(24, band - 4);
    const yt = niceTicks(0, max, 4), yd = decimalsFor(yt);
    yt.forEach((t) => {
      svg('line', { x1: ml, x2: W - mr, y1: sy(t), y2: sy(t), class: t ? 'grid' : 'axis' }, s);
      svg('text', { x: ml - 8, y: sy(t) + 4, class: 'tick', 'text-anchor': 'end' }, s).textContent = fmt(t, yd);
    });
    const every = band < 34 ? 2 : 1;
    rows.forEach((r, i) => {
      const x = ml + i * band + (band - bw) / 2;
      const g = svg('g', { class: 'mark' }, s);
      svg('path', { d: barPath(x, sy(0), sy(0) - sy(r.value), bw, 4, false), style: 'fill:' + (r.color || o.color) }, g);
      svg('rect', { x: ml + i * band, y: mt, width: band, height: H - mb - mt, class: 'hit' }, g);
      if (i % every === 0) svg('text', { x: x + bw / 2, y: H - mb + 16, class: 'tick', 'text-anchor': 'middle' }, s).textContent = r.label;
      if (r.tag) svg('text', { x: x + bw / 2, y: sy(r.value) - 6, class: 'tick strong', 'text-anchor': 'middle' }, s).textContent = r.tag;
      hover(g, r.title || r.label, [{ color: r.color || o.color, value: fmt(r.value, o.digits || 0) + ' ' + (o.unit || ''), label: r.note || '' }]);
    });
    if (o.legend) legend(fig, o.legend);
    table(fig, o.cols, rows.map((r) => [r.rowLabel || r.label].concat(r.cells || [fmt(r.value, o.digits || 0)])));
  }

  window.Report = { D, register, hbars, stacked, ranges, lines, columns, legend, table, fmt, html };
  let timer = null;
  const redraw = () => charts.forEach((c) => { try { c(); } catch (e) { console.error(e); } });
  window.addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(redraw, 150); });
  window.Report.start = redraw;
})();
