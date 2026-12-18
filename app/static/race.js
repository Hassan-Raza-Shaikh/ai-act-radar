// The race to 10^25 FLOP: every model with known compute, by publication date.
// Data comes from /api/race (SPARQL over the inferred graph); red means the reasoner put
// the model in SystemicRiskModel. Pressing play replays the years; each model that lands
// past the line is announced and added to the list on the right.
{
  const cv = document.getElementById('race'), yr = document.getElementById('race-year'),
        play = document.getElementById('race-play'), yv = document.getElementById('race-y'),
        nv = document.getElementById('race-n'), list = document.getElementById('race-list'),
        tip = document.getElementById('race-tip');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const sup = e => String(e).replace(/\d/g, d => '⁰¹²³⁴⁵⁶⁷⁸⁹'[d]);
  const Y0 = 2010, LO = 14, HI = 27.5, PRE = 34;   // PRE: px strip for models before 2010
  let P = [], Y1 = 2027, now = 0, raf = 0, born = new Map(), geo = null, hover = null;

  function scales() {
    const w = cv.clientWidth, h = cv.clientHeight, L = 52 + PRE, R = 12, T = 16, B = 30;
    return { w, h, L, R, T, B,
      x: y => y < Y0 ? L - PRE / 2 - 4 + ((y * 37) % 1) * 10 : L + (y - Y0) / (Y1 - Y0) * (w - L - R),
      y: v => T + (HI - Math.max(LO, Math.min(HI, v))) / (HI - LO) * (h - T - B) };
  }

  function draw(t) {
    const d = devicePixelRatio || 1, s = geo = scales();
    if (cv.width !== Math.round(s.w * d)) { cv.width = s.w * d; cv.height = s.h * d; }
    const c = cv.getContext('2d'); c.setTransform(d, 0, 0, d, 0, 0); c.clearRect(0, 0, s.w, s.h);
    c.font = '12px "Inter var",Inter,sans-serif'; c.fillStyle = css('--muted'); c.strokeStyle = css('--rule'); c.lineWidth = 1;
    for (let e = 15; e <= 27; e += 2) { const y = s.y(e); c.beginPath(); c.moveTo(s.L, y); c.lineTo(s.w - s.R, y); c.stroke(); c.fillText('10' + sup(e), 6, y + 4); }
    for (let yy = Y0 + 2, st = s.w < 600 ? 4 : 2; yy <= Y1; yy += st) c.fillText(yy, s.x(yy) - 14, s.h - 8);
    c.fillText('earlier', s.L - PRE - 8, s.h - 8);
    // the law's line
    const ly = s.y(25); c.strokeStyle = css('--red'); c.lineWidth = 2; c.beginPath(); c.moveTo(s.L - PRE, ly); c.lineTo(s.w - s.R, ly); c.stroke();
    c.fillStyle = css('--red'); c.font = '600 12.5px "Inter var",Inter,sans-serif'; c.fillText('10²⁵ FLOP: EU AI Act, Article 51', s.L + 6, ly - 8);
    // frontier: the running record, as a step line
    c.strokeStyle = css('--ink'); c.lineWidth = 1.5; c.setLineDash([3, 3]); c.beginPath();
    let best = -1, first = true;
    for (const p of P) { if (p.year > now || p.year < Y0) continue; if (p.log > best) { const x = s.x(p.year), y = s.y(p.log);
      if (first) { c.moveTo(x, y); first = false; } else { c.lineTo(x, s.y(best)); c.lineTo(x, y); } best = p.log; } }
    if (!first) c.lineTo(s.x(Math.min(now, Y1)), s.y(best)); c.stroke(); c.setLineDash([]);
    // dots
    for (const p of P) {
      if (p.year > now) continue;
      const age = born.has(p.slug) ? (t - born.get(p.slug)) / 420 : 1, k = Math.min(1, Math.max(0, age));
      const r = (p.risk ? 4.6 : 2.7) * (k < 1 ? 1 + (1 - k) * 1.6 : 1);
      c.globalAlpha = 0.35 + 0.65 * k; c.fillStyle = p.risk ? css('--red') : css('--dot');
      c.beginPath(); c.arc(s.x(p.year), s.y(p.log), r, 0, 7); c.fill();
      if (p.risk && p.open) { c.strokeStyle = css('--ink'); c.lineWidth = 1.5; c.stroke(); }
    }
    c.globalAlpha = 1;
    // labels for fresh crossings
    for (const p of P) {
      if (!p.risk || p.year > now || !born.has(p.slug)) continue;
      const a = (t - born.get(p.slug)) / 2600; if (a > 1) continue;
      c.globalAlpha = 1 - a * a; c.fillStyle = css('--ink'); c.font = '600 13px "Inter var",Inter,sans-serif';
      const x = s.x(p.year), y = s.y(p.log) - 12 - a * 14, tw = c.measureText(p.name).width;
      c.fillText(p.name, Math.min(x - tw / 2, s.w - s.R - tw), y);
    }
    c.globalAlpha = 1;
    if (hover) { c.strokeStyle = css('--ink'); c.lineWidth = 2; c.beginPath(); c.arc(s.x(hover.year), s.y(hover.log), 7, 0, 7); c.stroke(); }
  }

  function setYear(v, t) {
    const before = now; now = v;
    for (const p of P) if (p.year > before && p.year <= now && t) born.set(p.slug, t);
    const past = P.filter(p => p.risk && p.year <= now);
    yv.textContent = Math.floor(Math.min(now, Y1 - 0.01)); nv.textContent = past.length;
    if (list.childElementCount !== past.length)
      list.innerHTML = past.slice().reverse().map(p => `<li><a href="/model/${esc(p.slug)}">${esc(p.name)}</a>` +
        `<span>${esc(p.org)}${p.org ? ', ' : ''}${esc(p.date)}${p.open ? ', open weights' : ''}</span></li>`).join('');
    yr.value = Math.min(now, Y1);
  }

  function run() {
    cancelAnimationFrame(raf); born = new Map(); setYear(Y0 - 0.01, 0);
    if (reduce) { setYear(Y1, 0); draw(0); return; }
    play.textContent = 'Replay the race';
    const t0 = performance.now(), dur = 15000;
    const step = t => { const k = Math.min(1, (t - t0) / dur), e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
      setYear(Y0 + e * (Y1 - Y0), t); draw(t); if (k < 1 || [...born.values()].some(b => t - b < 2600)) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
  }

  function nearest(ev) {
    if (!geo) return null; const b = cv.getBoundingClientRect(), mx = ev.clientX - b.left, my = ev.clientY - b.top;
    let best = null, bd = 100;
    for (const p of P) { if (p.year > now) continue; const dx = geo.x(p.year) - mx, dy = geo.y(p.log) - my, dd = dx * dx + dy * dy;
      if (dd < bd) { bd = dd; best = p; } }
    return best;
  }
  cv.addEventListener('mousemove', ev => { const p = nearest(ev); if (p !== hover) { hover = p; draw(performance.now()); }
    cv.style.cursor = p ? 'pointer' : 'default';
    if (p) { tip.hidden = false; tip.textContent = `${p.name} (${p.date}): 10^${p.log.toFixed(1)} FLOP`;
      const b = cv.getBoundingClientRect(); tip.style.left = Math.min(ev.clientX - b.left + 14, b.width - 260) + 'px'; tip.style.top = (ev.clientY - b.top + 14) + 'px'; }
    else tip.hidden = true; });
  cv.addEventListener('mouseleave', () => { hover = null; tip.hidden = true; draw(performance.now()); });
  cv.addEventListener('click', ev => { const p = nearest(ev); if (p) location.href = '/model/' + p.slug; });
  yr.addEventListener('input', () => { cancelAnimationFrame(raf); born = new Map(); setYear(+yr.value, 0); draw(0); });
  play.addEventListener('click', run);
  new ResizeObserver(() => draw(performance.now())).observe(cv);

  fetch('/api/race').then(r => r.json()).then(d => {
    P = d; Y1 = Math.max(...P.map(p => p.year)) + 0.15; yr.min = Y0; yr.max = Y1;
    let played = false; try { played = sessionStorage.getItem('ara-race') === '1'; sessionStorage.setItem('ara-race', '1'); } catch (e) {}
    if (played || reduce) { setYear(Y1, 0); draw(0); } else run();
  });
}
