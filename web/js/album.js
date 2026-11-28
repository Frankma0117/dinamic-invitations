// "Álbum del evento" on the guest page: guests upload photos (compressed here first) and everyone sees the grid.
import { h } from './util.js';

const P = {
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  images: '<path d="M18 22H4a2 2 0 0 1-2-2V6"/><path d="m22 13-1.296-1.296a2.41 2.41 0 0 0-3.408 0L11 18"/><circle cx="12" cy="8" r="2"/><rect width="16" height="16" x="6" y="2" rx="2"/>',
};
const ic = (k, cls = 'ic') => h('span', { class: cls, svg: `<svg viewBox="0 0 24 24" aria-hidden="true">${P[k]}</svg>` });

const NAME_KEY = 'album-name';
const MAX_SIDE = 1600;

async function compress(file) {
  let bmp;
  try { bmp = await createImageBitmap(file, { imageOrientation: 'from-image' }); }
  catch { bmp = await createImageBitmap(file); }
  const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const w = Math.max(1, Math.round(bmp.width * k)), hh = Math.max(1, Math.round(bmp.height * k));
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = hh;
  const c = canvas.getContext('2d');
  c.fillStyle = '#fff'; c.fillRect(0, 0, w, hh);
  c.drawImage(bmp, 0, 0, w, hh);
  bmp.close?.();
  const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.82));
  if (!blob) throw new Error('No se pudo preparar la foto.');
  return blob;
}

function lightbox(items, start, opener) {
  let i = start;
  const img = h('img', { alt: '' });
  const cap = h('p', { class: 'lb-cap' });
  const d = h('div', { class: 'lb', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Foto del álbum' },
    h('button', { class: 'lb-btn lb-close', type: 'button', 'aria-label': 'Cerrar', onclick: () => close() }, ic('x')),
    items.length > 1 && h('button', { class: 'lb-btn lb-prev', type: 'button', 'aria-label': 'Foto anterior', onclick: () => go(-1) }, ic('left')),
    h('figure', null, img, cap),
    items.length > 1 && h('button', { class: 'lb-btn lb-next', type: 'button', 'aria-label': 'Foto siguiente', onclick: () => go(1) }, ic('right')));
  const show = () => { const it = items[i]; img.src = it.url; img.alt = it.name ? `Foto de ${it.name}` : `Foto ${i + 1}`; cap.textContent = [it.name, it.challenge, `${i + 1} de ${items.length}`].filter(Boolean).join(' · '); };
  const go = n => { i = (i + n + items.length) % items.length; show(); };
  const key = e => {
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'ArrowLeft' && items.length > 1) go(-1);
    else if (e.key === 'ArrowRight' && items.length > 1) go(1);
    else if (e.key === 'Tab') { e.preventDefault(); d.querySelector('.lb-close').focus(); }
  };
  function close() { removeEventListener('keydown', key); d.remove(); document.documentElement.classList.remove('lb-open'); opener?.focus?.(); }
  d.addEventListener('click', e => { if (e.target === d || e.target.tagName === 'FIGURE') close(); });
  let x0 = null;
  d.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
  d.addEventListener('touchend', e => { if (x0 == null || items.length < 2) return; const dx = e.changedTouches[0].clientX - x0; x0 = null; if (Math.abs(dx) > 50) go(dx < 0 ? 1 : -1); });
  addEventListener('keydown', key);
  document.documentElement.classList.add('lb-open');
  document.body.append(d); show();
  d.querySelector('.lb-close').focus();
}

/** Returns the section element. ctx: { slug, guest, preview }. */
export function albumSection(ctx) {
  const api = `/api/i/${encodeURIComponent(ctx.slug || '')}/album`;
  let saved = '';
  try { saved = localStorage.getItem(NAME_KEY) || ''; } catch { /* private mode */ }
  const nameIn = ctx.guest ? null : h('input', { class: 'input', type: 'text', maxlength: '40', placeholder: 'Tu nombre (opcional)', 'aria-label': 'Tu nombre', autocomplete: 'name', value: saved,
    onchange: e => { try { localStorage.setItem(NAME_KEY, e.target.value.trim()); } catch { /* ignore */ } } });
  const grid = h('div', { class: 'album-grid' });
  const empty = h('p', { class: 'album-empty muted' }, 'Aún no hay fotos. ¡Sé la primera persona en compartir un recuerdo!');
  const status = h('p', { class: 'album-status', role: 'status', 'aria-live': 'polite' });
  const file = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true, onchange: () => { const fs = [...file.files]; file.value = ''; if (fs.length) upload(fs); } });
  // Retos de la fiesta: own list, cleaned like the server does; done ones are remembered on this device only
  const retos = [];
  for (const x of Array.isArray(ctx.challenges) ? ctx.challenges : []) {
    const t = String(x ?? '').trim().slice(0, 80);
    if (t && !retos.includes(t) && retos.length < 20) retos.push(t);
  }
  const doneKey = `album-retos-${ctx.slug || ''}`;
  let done = [];
  try { const d = JSON.parse(localStorage.getItem(doneKey) || '[]'); if (Array.isArray(d)) done = d.filter(x => typeof x === 'string'); } catch { /* private mode */ }
  let pending = '';
  const retoFile = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: () => { const fs = [...retoFile.files]; retoFile.value = ''; if (fs.length) upload(fs, pending); } });
  const retosBox = retos.length ? h('div', { class: 'retos' }) : null;
  const drawRetos = () => {
    if (!retosBox) return;
    const n = retos.filter(r => done.includes(r)).length;
    const all = n === retos.length;
    retosBox.replaceChildren(...[
      h('h3', { class: 'retos-h' }, 'Retos de la fiesta'),
      h('div', { class: 'retos-prog' },
        h('span', { class: 'retos-bar', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(retos.length), 'aria-valuenow': String(n), 'aria-label': 'Retos cumplidos' }, h('i', { style: { width: `${Math.round(100 * n / retos.length)}%` } })),
        h('span', { class: 'retos-n' }, `${n} de ${retos.length} ${retos.length === 1 ? 'reto' : 'retos'}`)),
      all ? h('p', { class: 'retos-win', role: 'status' }, ic('check'), '¡Completaste todos los retos! Gracias por animar la fiesta.') : null,
      h('ul', { class: 'retos-list' }, retos.map(r => {
        const ok = done.includes(r);
        return h('li', { class: `reto${ok ? ' ok' : ''}` },
          h('span', { class: 'reto-mark', 'aria-hidden': 'true' }, ok && ic('check')),
          h('span', { class: 'reto-txt' }, r, ok && h('span', { class: 'sr' }, ' (cumplido)')),
          h('button', { class: 'btn reto-go', type: 'button', onclick: () => { if (ctx.preview) return say('Aquí tus invitados podrán subir la foto de cada reto.'); pending = r; retoFile.click(); } },
            ic('camera'), ok ? 'Subir otra' : 'Hacer este reto'));
      }))].filter(Boolean));
  };
  const btn = h('button', { class: 'btn solid', type: 'button', onclick: () => (ctx.preview ? say('Aquí tus invitados podrán subir fotos.') : file.click()) }, ic('camera'), 'Subir fotos');
  let items = [];

  const say = (msg, err = false) => { status.textContent = msg; status.classList.toggle('err', err); };
  const draw = () => {
    empty.hidden = items.length > 0;
    grid.replaceChildren(...items.map((it, n) => {
      const b = h('button', { class: 'album-ph', type: 'button', 'aria-label': it.name ? `Ver foto de ${it.name}` : `Ver foto ${n + 1}`, onclick: () => lightbox(items, n, b) },
        h('img', { src: it.url, alt: '', loading: 'lazy', decoding: 'async' }),
        it.challenge && h('span', { class: 'album-cap' }, it.challenge));
      return b;
    }));
  };
  const nameValue = () => (ctx.guest || nameIn?.value || '').trim().slice(0, 40);

  async function upload(files, challenge = '') {
    const name = nameValue();
    if (nameIn) { try { localStorage.setItem(NAME_KEY, name); } catch { /* ignore */ } }
    btn.disabled = true;
    let ok = 0, fail = 0, stop = '';
    for (let n = 0; n < files.length && !stop; n++) {
      say(files.length > 1 ? `Subiendo ${n + 1} de ${files.length}…` : 'Subiendo…');
      try {
        if (!/^image\//.test(files[n].type) && !/\.(jpe?g|png|webp|heic|heif)$/i.test(files[n].name)) throw new Error('skip');
        const blob = await compress(files[n]);
        const q = new URLSearchParams({ ...(name ? { name } : {}), ...(challenge ? { challenge } : {}) });
        const r = await fetch(`${api}${q.toString() ? '?' + q : ''}`, { method: 'POST', body: blob, headers: { 'Content-Type': 'image/jpeg' } });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          if (r.status === 409) stop = 'El álbum está lleno: ya no caben más fotos.';
          else if (r.status === 429) stop = 'Subiste muchas fotos seguidas. Espera un rato e inténtalo de nuevo.';
          else if (r.status === 403) stop = 'El álbum no está disponible por ahora.';
          else { fail++; continue; }
          if (typeof d.detail === 'string' && r.status !== 409 && r.status !== 429) stop = d.detail;
          break;
        }
        const it = await r.json();
        items = [it, ...items]; ok++; draw();
        if (challenge && it.challenge === challenge && !done.includes(challenge)) {
          done = [...done, challenge];
          try { localStorage.setItem(doneKey, JSON.stringify(done)); } catch { /* ignore */ }
          drawRetos();
        }
      } catch { fail++; }
    }
    btn.disabled = false;
    if (stop) say(ok ? `Se subieron ${ok}. ${stop}` : stop, true);
    else if (fail) say(ok ? `Se subieron ${ok} y ${fail} no se pudieron subir.` : 'No se pudo subir la foto. Revisa tu conexión e inténtalo de nuevo.', true);
    else say(ok === 1 ? '¡Foto subida! Gracias por compartirla.' : `¡${ok} fotos subidas! Gracias por compartirlas.`);
  }

  if (!ctx.preview) {
    fetch(api, { cache: 'no-cache' }).then(r => (r.ok ? r.json() : [])).then(list => { items = Array.isArray(list) ? list : []; draw(); }).catch(() => {});
  }
  draw(); drawRetos();
  return h('section', { class: 'sec sec-album', id: 's-album' },
    h('h2', { class: 'sec-title' }, 'Álbum del evento'),
    h('p', { class: 'lead' }, 'Comparte las fotos que tomes y mira las de los demás invitados.'),
    nameIn && h('div', { class: 'center' }, nameIn),
    retosBox,
    h('div', { class: 'btn-row' }, btn), file, retoFile, status, empty, grid);
}
