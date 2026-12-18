// Out-reason the reasoner: a real model, one defined class, three answers.
// The question comes from /api/play/question; the answer key is the same rule trace
// the graph view animates (/api/trace/rule), so the game cannot disagree with the reasoner.
{
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const WORD = { yes: 'it is in the class', no: 'it is not in the class', unknown: 'the reasoner cannot tell (data missing)' };
  let st = { score: 0, played: 0, streak: 0, best: 0 }, q = null, busy = false;
  try { Object.assign(st, JSON.parse(localStorage.getItem('ara-play') || '{}')); } catch (e) {}
  const save = () => { try { localStorage.setItem('ara-play', JSON.stringify(st)); } catch (e) {} };

  function tally() {
    $('p-score').textContent = `${st.score} of ${st.played}`;
    $('p-streak').textContent = st.streak; $('p-best').textContent = st.best;
  }

  async function next() {
    busy = true; $('p-verdict').hidden = true; $('p-ans').querySelectorAll('button').forEach(b => { b.disabled = false; b.className = ''; });
    $('p-q').textContent = 'Picking a model…';
    const r = await fetch('/api/play/question' + (q ? '?avoid=' + encodeURIComponent(q.slug) : ''));
    q = await r.json();
    $('p-rule').textContent = q.rule_label;
    $('p-q').innerHTML = `Will the reasoner put <a href="/model/${esc(q.slug)}">${esc(q.name)}</a> in <b>${esc(q.cls)}</b>?`;
    $('p-def').textContent = q.definition;
    $('p-facts').innerHTML = q.facts.map(([k, v]) => `<div><span>${esc(k)}</span><b class="${v ? '' : 'muted'}">${esc(v || 'not reported')}</b></div>`).join('');
    busy = false; $('p-ans').querySelector('button').focus({ preventScroll: true });
  }

  async function answer(pick, btn) {
    if (busy || !q) return; busy = true;
    $('p-ans').querySelectorAll('button').forEach(b => b.disabled = true);
    const t = await (await fetch(`/api/trace/rule/${encodeURIComponent(q.slug)}?rule=${q.rule}`)).json();
    const v = t.result.verdict, ok = pick === v;
    st.played++; if (ok) { st.score++; st.streak++; st.best = Math.max(st.best, st.streak); } else st.streak = 0; save(); tally();
    btn.className = ok ? 'right' : 'wrong';
    $('p-ans').querySelector(`[data-a="${v}"]`).classList.add('right');
    const box = $('p-verdict'); box.hidden = false; box.className = 'verdict ' + (ok ? 'ok' : 'no');
    $('p-head').textContent = (ok ? 'Right: ' : 'Not this time: ') + WORD[v] + '.';
    $('p-sum').textContent = t.result.summary;
    $('p-graph').href = `/graph?model=${encodeURIComponent(q.slug)}&rule=${q.rule}`;
    const steps = t.steps.filter(s => s.text);
    $('p-steps').innerHTML = steps.map(s => `<li class="s-${esc(s.status)}">${esc(s.text)}</li>`).join('');
    [...$('p-steps').children].forEach((li, i) => setTimeout(() => li.classList.add('on'), reduce ? 0 : 120 + i * 380));
    busy = false; setTimeout(() => $('p-next').focus({ preventScroll: true }), reduce ? 0 : steps.length * 380);
  }

  $('p-ans').addEventListener('click', e => { const b = e.target.closest('button'); if (b) answer(b.dataset.a, b); });
  $('p-next').addEventListener('click', next);
  $('p-reset').addEventListener('click', () => { st = { score: 0, played: 0, streak: 0, best: 0 }; save(); tally(); });
  document.addEventListener('keydown', e => {
    if (e.target.matches('input,textarea')) return;
    const k = { y: 'yes', n: 'no', u: 'unknown', '1': 'yes', '2': 'no', '3': 'unknown' }[e.key.toLowerCase()];
    if (k) { const b = $('p-ans').querySelector(`[data-a="${k}"]`); if (!b.disabled) answer(k, b); }
  });
  tally(); next();
}
