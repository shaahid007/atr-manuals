/* Manual links on the part card of the real ATR 72 model.
   When a part card opens, this adds what the AMM holds for that part: its FIN, the AMM tasks
   (removal, installation, tests, servicing), fault isolation and the wiring sheets that show it.
   A task opens in a reader over the model. The task text is fetched one ATA chapter at a time. */
(() => {
  const X = window.P3DX; if (!X || X.ui) return; X.ui = 1;
  const me = document.currentScript && document.currentScript.src || '', BASE = X.base || me.replace(/[^/]*$/, '');
  X.T = X.T || {}; X.wait = X.wait || {};
  X.put = (ch, o) => { Object.assign(X.T, o); (X.wait[ch] || []).forEach(f => f()); X.wait[ch] = null; X.got = X.got || {}; X.got[ch] = 1; };
  X.load = ch => new Promise((ok, no) => {
    if (X.got && X.got[ch]) return ok();
    if (X.wait[ch]) return X.wait[ch].push(ok);
    X.wait[ch] = [ok]; const s = document.createElement('script'); s.src = BASE + 'amm/' + ch + '.js?v=' + X.v;
    s.onerror = () => { X.wait[ch] = null; no(new Error('not on the server')); }; document.head.append(s);
  });
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const KIND = d => { const c = d.split('-').pop().slice(0, 3), f = (X.H[d] || [])[1]; if (f === 'F') return 'Fault isolation'; if (f === 'S') return 'Description'; if (f === 'W') return 'Wiring'; return c === '520' ? 'Removal' : c === '720' ? 'Installation' : /^[34]/.test(c) ? 'Test or check' : /^2/.test(c) ? 'Servicing' : c === '560' || c === '760' ? 'Deactivation' : 'Task'; };
  const CSS = `.p3dx{margin:10px 0 6px;padding-top:10px;border-top:1px solid #ffffff24}
.p3dx h4{margin:0 0 6px;font-size:13px;letter-spacing:.04em;color:#a9cbd0;text-transform:uppercase}
.p3dx-fin{display:inline-block;margin:0 6px 6px 0;padding:2px 8px;border-radius:8px;background:#ffffff14;font-weight:600}
.p3dx-t{display:flex;flex-direction:column;align-items:flex-start;width:100%;min-height:44px;margin:4px 0;padding:6px 10px;border-radius:12px;border:1px solid #ffffff2e;background:none;color:inherit;text-align:left;font:inherit}
.p3dx-l{margin:4px 0;padding:2px 10px}.p3dx-l small{color:#a9cbd0;font-size:12px}
.p3dx-t small{color:#a9cbd0;font-size:12px}
.p3dx-t b{font-weight:600}
.p3dx-more{min-height:44px;padding:0 12px;margin:4px 0;border-radius:12px;border:1px solid #ffffff3d;background:none;color:inherit;font:inherit}
.p3dx-r{position:absolute;inset:0;z-index:5;background:#092330;overflow:auto;padding:calc(14px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom));box-sizing:border-box}
.p3dx-r header{display:flex;gap:10px;align-items:flex-start;position:sticky;top:-14px;background:#092330;padding:6px 0 10px;z-index:1}
.p3dx-r header div{flex:1}
.p3dx-r h2{margin:0;font-size:18px;line-height:1.3}
.p3dx-r header small{color:#a9cbd0}
.p3dx-r section{margin:12px 0}
.p3dx-r h3{margin:0 0 4px;font-size:13px;letter-spacing:.04em;color:#a9cbd0;text-transform:uppercase}
.p3dx-r ul{margin:0;padding-left:18px}
.p3dx-w{margin:8px 0;padding:8px 10px;border-radius:10px;border-left:4px solid #f87171;background:#f8717122;font-weight:600}
.p3dx-c{border-left-color:#fbbf24;background:#fbbf2422}
.p3dx-st p{margin:6px 0}
.p3dx-st .h{font-weight:700;margin-top:14px}
.p3dx-st .n{color:#fde68a}
.p3dx-x{flex:none;width:44px;height:44px;border-radius:50%;border:1px solid #ffffff3d;background:none;color:inherit;font-size:22px}
.p3dx-foot{color:#fbbf24;font-size:13px}
.p3dx-ref{color:#5eead4}`;
  if (!document.getElementById('p3dx-css')) { const s = document.createElement('style'); s.id = 'p3dx-css'; s.textContent = CSS; document.head.append(s); }

  const row = d => { const h = X.H[d] || [d, 'M', 0]; return h[2] ? `<button class="p3dx-t" data-d="${esc(d)}"><small>${esc(KIND(d))} · ${esc(d)}</small><b>${esc(h[0])}</b></button>` : `<p class="p3dx-l"><small>${esc(KIND(d))} · ${esc(d)}</small><br>${esc(h[0])}</p>`; };
  const list = (ds, n) => ds.slice(0, n).map(row).join('') + (ds.length > n ? `<button class="p3dx-more" data-n="${ds.length}">Show all ${ds.length}</button><div hidden>${ds.slice(n).map(row).join('')}</div>` : '');

  function block(card) {
    const pnEl = card.querySelector('.p3d-pn'); if (!pnEl) return '';
    const pns = [pnEl.textContent.trim(), ...[...card.querySelectorAll('p')].filter(p => /^Also listed:/.test(p.textContent)).flatMap(p => [...p.querySelectorAll('b')].map(b => b.textContent.trim()))];
    const fins = [...new Set(pns.flatMap(p => X.pf[p] || []))];
    const own = [...new Set(fins.flatMap(f => X.ft[f] || []))];
    const fi = own.filter(d => (X.H[d] || [])[1] === 'F'), mp = own.filter(d => (X.H[d] || [])[1] === 'M'), sd = own.filter(d => (X.H[d] || [])[1] === 'S');
    const wire = []; fins.forEach(f => (X.fw[f] || []).forEach(w => { if (!wire.some(x => x[0] === w[0])) wire.push(w); }));
    const sns = [...new Set([(card.textContent.match(/\b(\d\d-\d\d-\d\d)\b/) || [])[1], ...pns.flatMap(p => X.ps[p] || [])].filter(s => s && X.st[s]))];
    const spare = [...new Set(pns.flatMap(p => X.pt[p] || []))].filter(d => !mp.includes(d));
    const unit = [...new Set(sns.flatMap(s => X.st[s]))].filter(d => !mp.includes(d) && !spare.includes(d));
    if (!fins.length && !mp.length && !unit.length && !spare.length) return '';
    let h = '<div class="p3dx">';
    if (fins.length) h += `<h4>FIN</h4><p>${fins.map(f => `<span class="p3dx-fin">${esc(f)}</span>`).join('')}</p>`;
    if (mp.length) h += `<h4>AMM tasks for ${esc(fins.length === 1 ? fins[0] : 'this part')}</h4>${list(mp, 4)}`;
    if (spare.length) h += `<h4>AMM tasks that list it as a spare</h4>${list(spare, 3)}`;
    if (unit.length) h += `<h4>AMM tasks for ${esc(sns.join(', '))}</h4>${list(unit, mp.length || spare.length ? 2 : 4)}`;
    if (fi.length) h += `<h4>Fault isolation</h4>${list(fi, 2)}`;
    if (sd.length) h += `<h4>System description</h4>${list(sd, 1)}`;
    if (wire.length) h += `<h4>Wiring sheets that show ${esc(fins.length === 1 ? fins[0] : 'it')}</h4>${list(wire.map(w => w[0]), 3)}<p class="p3d-s">Found by our reading of the wiring drawings, so a sheet can be missing or wrong. Open the sheet in ATRnavX.</p>`;
    return h + `<p class="p3d-s">From IASL's ATRnavX copy (${esc(X.src)}).</p></div>`;
  }

  const REF = /\[(\d\d-\d\w-\w\w-\w{5}-\w{4}) ?([^\]]*)\]/g;
  const line = t => esc(t).replace(REF, (m, d, n) => `<a href="#" class="p3dx-ref" data-d="${d}">${d}${n ? ' ' + n : ''}</a>`);
  function steps(st) {
    return st.map(([d, t]) => { const pad = `style="margin-left:${Math.min(d, 5) * 14}px"`; if (t[0] === '#') return `<p class="h" ${pad}>${esc(t.slice(1))}</p>`; if (/^NOTE: /.test(t)) return `<p class="n" ${pad}>${line(t)}</p>`; return `<p ${pad}>${line(t)}</p>`; }).join('');
  }
  /* A reference such as 12-37-32-00ZZZ-520Z stands for any variant of that task: open the one we have */
  const find = d => { if (X.T[d]) return d; const k = d.slice(0, 11), i = d.slice(-4, -1); return Object.keys(X.T).find(x => x.slice(0, 11) === k && x.slice(-4, -1) === i) || ''; };
  async function read(host, d) {
    const R = document.createElement('div'); R.className = 'p3dx-r'; R.setAttribute('role', 'dialog'); R.setAttribute('aria-label', 'AMM task');
    R.innerHTML = `<header><div><h2>${esc((X.H[d] || [''])[0])}</h2><small>${esc(d)}</small></div><button class="p3dx-x" aria-label="Close">&#215;</button></header><p class="p3d-s">Getting the task…</p>`;
    host.append(R); const shut = () => R.remove(); R.querySelector('.p3dx-x').onclick = shut;
    try { await X.load(d.slice(0, 2)); } catch (e) { R.lastChild.textContent = 'This task is not on the server.'; return; }
    let k = find(d), t = X.T[k];
    if (t && t[0] === '@') {   /* a container: one version per group of aircraft */
      const v = t.slice(1).map(find).filter(x => X.T[x] && X.T[x][0] !== '@');
      if (v.length === 1) { k = v[0]; t = X.T[k]; }
      else if (v.length) { R.lastChild.outerHTML = `<p>ATR has ${v.length} versions of this task for different aircraft. Check which one applies to yours in ATRnavX.</p>` + v.map(x => `<button class="p3dx-t" data-d="${esc(x)}"><small>${esc(x)}</small><b>${esc(X.T[x][0])}</b></button>`).join(''); R.querySelectorAll('.p3dx-t').forEach(b => { b.onclick = () => { R.remove(); read(host, b.dataset.d); }; }); return; }
      else t = null;
    }
    if (!t) { R.lastChild.textContent = 'There is no text for this task here. Open it in ATRnavX.'; return; }
    if (k !== d) R.querySelector('header small').textContent = k;
    const [title, zones, acc, cond, tools, sup, spares, warn, st] = t, sec = (h, a) => a && a.length ? `<section><h3>${h}</h3><ul>${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul></section>` : '';
    R.lastChild.remove(); if (!R.querySelector('h2').textContent) R.querySelector('h2').textContent = t[0];
    R.insertAdjacentHTML('beforeend', `${warn.map(w => `<div class="p3dx-w${/^CAUTION/.test(w) ? ' p3dx-c' : ''}">${esc(w)}</div>`).join('')}
${sec('Zones', zones)}${sec('Access panels', acc)}${sec('Required conditions', cond)}${sec('Tools and equipment', tools)}${sec('Consumables', sup)}${sec('Spares', spares)}
<section class="p3dx-st"><h3>Procedure</h3>${steps(st)}</section>
<p class="p3dx-foot">From IASL's ATRnavX copy (${esc(X.src)}). The figures and torque values are not shown here. Check effectivity for your aircraft and the current revision in ATRnavX before you do the task.</p>`);
    R.querySelectorAll('.p3dx-ref').forEach(a => { a.onclick = e => { e.preventDefault(); read(host, a.dataset.d); }; });
  }

  const seen = new WeakMap();
  function hook(card) {
    if (card.hidden || card.querySelector('.p3dx')) return;
    const key = card.innerHTML.length + '|' + ((card.querySelector('h3') || {}).textContent || '');
    if (seen.get(card) === key) return;
    const h = block(card); seen.set(card, key); if (!h) return;
    const at = card.querySelector('.p3d-w'); at ? at.insertAdjacentHTML('beforebegin', h) : card.insertAdjacentHTML('beforeend', h);
    card.querySelectorAll('.p3dx-more').forEach(b => { b.onclick = e => { e.stopPropagation(); b.nextElementSibling.hidden = false; b.remove(); }; });
    card.querySelectorAll('.p3dx-t:not([disabled])').forEach(b => { b.onclick = e => { e.stopPropagation(); read(card.closest('.p3d') || document.body, b.dataset.d); }; });
  }
  new MutationObserver(ms => { for (const m of ms) { const c = m.target.closest ? m.target.closest('.p3d-card') : null; if (c) hook(c); else if (m.target.querySelectorAll) m.target.querySelectorAll('.p3d-card').forEach(hook); } })
    .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] });
})();
