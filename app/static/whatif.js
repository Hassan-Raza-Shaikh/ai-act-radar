// Build a model: every change sends the facts to /api/whatif, where HermiT classifies an
// imaginary individual against the real T-Box. The ruler marks where the model would sit.
{
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const ids = ['w-c', 'w-cn', 'w-a', 'w-h', 'w-l', 'w-b'];
  const PRESETS = {
    frontier: { 'w-c': 26.2, 'w-cn': false, 'w-a': 'api', 'w-h': 'nvidia-h100', 'w-l': 1, 'w-b': false },
    open: { 'w-c': 25.4, 'w-cn': false, 'w-a': 'open-restricted', 'w-h': 'nvidia-h800', 'w-l': 2, 'w-b': false },
    small: { 'w-c': 23, 'w-cn': false, 'w-a': 'open', 'w-h': 'huawei-ascend-910b', 'w-l': 1, 'w-b': true },
    blank: { 'w-c': 24, 'w-cn': true, 'w-a': '', 'w-h': '', 'w-l': 0, 'w-b': false },
  };
  const LABEL = { yes: 'Inferred', no: 'Not inferred', unknown: 'Unknown' };
  let timer = 0, seq = 0;
  try { const s = JSON.parse(sessionStorage.getItem('ara-whatif') || 'null'); if (s) apply(s, false); } catch (e) {}

  function vals() {
    const o = {}; ids.forEach(i => { const e = $(i); o[i] = e.type === 'checkbox' ? e.checked : e.value; }); return o;
  }
  function apply(p, go = true) {
    ids.forEach(i => { const e = $(i); if (e.type === 'checkbox') e.checked = p[i]; else e.value = p[i]; });
    if (go) changed();
  }
  function label() {
    const v = vals(); $('w-c').disabled = v['w-cn'];
    $('w-cv').textContent = v['w-cn'] ? 'not reported' : '10' + (+v['w-c']).toFixed(1).replace(/[\d.]/g, ch => ch === '.' ? '·' : '⁰¹²³⁴⁵⁶⁷⁸⁹'[ch]) + ' FLOP';
    $('w-lv').textContent = v['w-l'] === '0' ? 'none given' : v['w-l'];
  }
  function changed() { label(); clearTimeout(timer); timer = setTimeout(ask, 160); try { sessionStorage.setItem('ara-whatif', JSON.stringify(vals())); } catch (e) {} }

  async function ask() {
    const v = vals(), n = ++seq;
    const q = new URLSearchParams({ labs: v['w-l'], base: v['w-b'] ? '1' : '0' });
    if (!v['w-cn']) q.set('compute', (10 ** +v['w-c']).toExponential(3));
    if (v['w-a']) q.set('access', v['w-a']); if (v['w-h']) q.set('chip', v['w-h']);
    $('w-status').textContent = 'Asking HermiT…';
    const [r, rr] = await Promise.all([fetch('/api/whatif?' + q), v['w-cn'] ? null : fetch('/api/ruler?' + new URLSearchParams({ claim: (10 ** +v['w-c']).toExponential(3), label: 'Your model' }))]);
    if (n !== seq) return;
    const d = await r.json();
    $('w-rul').innerHTML = rr && rr.ok ? (await rr.json()).svg : '<p class="note">No compute given, so the model cannot be put on the ruler.</p>';
    $('w-status').textContent = `HermiT classified it from ${d.triples} triples in ${d.seconds} s` +
      (d.subject_to.length ? `. Subject to ${d.subject_to.join(', ')}.` : '.');
    $('w-out').innerHTML = d.classes.map(c => `<li class="c-${esc(c.status)}"><b>${esc(c.class)}</b><span class="st">${LABEL[c.status]}</span>` +
      `<code>${esc(c.axiom)}</code><span class="why">${esc(c.why)}</span></li>`).join('');
  }

  ids.forEach(i => $(i).addEventListener('input', changed));
  document.querySelectorAll('[data-preset]').forEach(b => b.addEventListener('click', () => apply(PRESETS[b.dataset.preset])));
  changed();
}
