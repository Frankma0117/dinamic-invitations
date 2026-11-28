// Piezas imprimibles: cartel del álbum, tarjetas de retos y tarjetas con el QR de la invitación.
// Hoja A4 lista para "Imprimir → Guardar como PDF". Los QR los genera el servidor (/api/events/<id>/qr.svg).
import { h } from './util.js';
import { RETOS_DEFAULT, retosFor } from './retos-default.js';

const params = new URLSearchParams(location.search);
const id = decodeURIComponent(location.pathname.replace(/\/+$/, '').split('/').pop() || '');
const pieza = params.get('pieza') || 'cartel';
const app = document.getElementById('app');
const PAGE_PX = 794;                                          // 210 mm a 96 dpi
const TEMAS = [['beige', 'Beige', '#f4efe6'], ['blanco', 'Blanco', '#ffffff'], ['oscuro', 'Oscuro suave', '#2b2823']];
const TITULOS = { cartel: 'Cartel del álbum', tarjetas: 'Tarjetas de retos', invitacion: 'Tarjetas con el QR de la invitación' };

const ICONS = {
  printer: '<path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><path d="M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6"/><rect x="6" y="14" width="12" height="8" rx="1"/>',
  back: '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3"/>',
};
const ic = k => h('span', { 'aria-hidden': 'true', style: { display: 'inline-flex' }, svg: `<svg viewBox="0 0 24 24" class="ic">${ICONS[k]}</svg>` });

let tema = 'beige';
try { const t = localStorage.getItem('print-tema'); if (TEMAS.some(x => x[0] === t)) tema = t; } catch { /* modo privado */ }

const qr = (target, alt) => h('div', { class: 'qr-frame' }, h('img', { src: `/api/events/${encodeURIComponent(id)}/qr.svg?target=${target}`, alt, width: 400, height: 400 }));

function fit() {                                              // en pantallas estrechas la hoja se reduce para verla entera
  const z = Math.min(1, (document.documentElement.clientWidth - 24) / PAGE_PX);
  document.querySelectorAll('.sheet').forEach(s => { s.style.zoom = z < 1 ? String(z) : ''; });
}

// Texts by event type (they come from the server: backend/app/video_kinds.py); same wording as before when there is no type.
const TEXTOS = { album_kicker: 'Álbum de fotos', album_lead: 'Escanea el código y comparte las fotos de la fiesta', card_foot: 'Súbela al álbum',
  invite_caption: 'Escanea para ver tu invitación', retos: [] };
const textos = ev => ({ ...TEXTOS, ...(ev.kind?.print || {}) });

function cartel(ev, shortUrl) {
  const tx = textos(ev);
  const len = ev.title.length;
  const size = len > 40 ? '11mm' : len > 28 ? '14mm' : len > 18 ? '18mm' : '22mm';
  return [h('section', { class: 'sheet cartel', 'data-tema': tema },
    h('p', { class: 'kicker' }, ic('camera'), tx.album_kicker),
    h('h2', { class: 'serif', style: { '--tsize': size } }, ev.title),
    qr('album', 'Código QR para subir fotos al álbum'),
    h('p', { class: 'lead' }, tx.album_lead),
    h('p', { class: 'url' }, shortUrl))];
}

function tarjetas(ev, retos) {                                // 8 cards per A4 sheet: more than 8 challenges make more sheets
  const sheets = [];
  for (let from = 0; from < retos.length; from += 8) {
    sheets.push(h('section', { class: 'sheet', 'data-tema': tema },
      h('div', { class: 'grid tarjetas' }, retos.slice(from, from + 8).map((r, i) => h('div', { class: 'cut' },
        qr('album', 'Código QR del álbum'),
        h('div', { class: 'txt' },
          h('p', { class: 'tag' }, `Reto ${from + i + 1}`),
          h('p', { class: 'reto serif' }, r),
          h('p', { class: 'ev' }, `${textos(ev).card_foot} · ${ev.title}`)))))));
  }
  return sheets;
}

function invitacion(ev) {
  return [h('section', { class: 'sheet', 'data-tema': tema },
    h('div', { class: 'grid invites' }, [0, 1, 2, 3].map(() => h('div', { class: 'cut' },
      h('h2', { class: 'serif' }, ev.title),
      qr('invite', 'Código QR de la invitación'),
      h('p', null, textos(ev).invite_caption)))))];
}

const ownCount = c => (Array.isArray(c) ? c : []).filter(x => String(x?.text ?? x ?? '').trim()).length;

function notice(msg, back) {
  app.replaceChildren(h('div', { class: 'aviso' }, h('p', null, msg), h('a', { class: 'btn primary', href: back || '/panel' }, ic('back'), 'Volver')));
}

async function boot() {
  if (!['cartel', 'tarjetas', 'invitacion'].includes(pieza)) return notice('Esa pieza no existe.');
  let ev;
  try {
    const r = await fetch(`/api/events/${encodeURIComponent(id)}`, { cache: 'no-cache' });
    if (r.status === 401) { location.href = '/panel'; return; }
    if (!r.ok) return notice('No se encontró esta invitación.');
    ev = await r.json();
  } catch { return notice('No se pudo cargar. Revisa tu conexión e inténtalo de nuevo.'); }
  document.title = `${TITULOS[pieza]} · ${ev.title}`;

  const needsAlbum = pieza !== 'invitacion';
  const albumOn = !!ev.config?.album?.enabled && ev.limits?.album !== false;
  if (needsAlbum && !albumOn) {
    return notice(ev.limits?.album === false ? 'Tu plan no incluye el álbum. Mejóralo para usar esta pieza.' : 'Activa el álbum en Compartir (editor) para usar esta pieza.',
      `/panel/editar/${encodeURIComponent(id)}`);
  }

  const shortUrl = `${location.host}/${ev.slug}/`;
  const content = pieza === 'cartel' ? cartel(ev, shortUrl)
    : pieza === 'tarjetas' ? tarjetas(ev, retosFor(ev.config?.album?.challenges, Math.min(20, Math.max(RETOS_DEFAULT.length, ownCount(ev.config?.album?.challenges))), textos(ev).retos))
      : invitacion(ev);
  const sheets = h('main', { class: 'sheets' }, content);

  const setTema = t => { tema = t; try { localStorage.setItem('print-tema', t); } catch { /* ignore */ } sheets.querySelectorAll('.sheet').forEach(s => { s.dataset.tema = t; }); };
  const picker = h('fieldset', { class: 'tema' }, h('legend', null, 'Color de la hoja'),
    TEMAS.map(([key, label, color]) => h('label', null,
      h('input', { type: 'radio', name: 'tema', value: key, checked: key === tema, onchange: () => setTema(key) }),
      h('span', null, h('i', { style: { background: color } }), label))));

  app.replaceChildren(
    h('header', { class: 'bar' },
      h('a', { class: 'btn', href: '/panel' }, ic('back'), 'Panel'),
      h('h1', null, TITULOS[pieza], h('small', null, ev.title)),
      picker,
      h('button', { class: 'btn primary', type: 'button', onclick: () => window.print() }, ic('printer'), 'Imprimir / Guardar PDF')),
    sheets,
    h('p', { class: 'hint' }, 'En el diálogo de impresión elige "Guardar como PDF", tamaño A4, márgenes "Ninguno" y activa "Gráficos de fondo".'));
  fit();
}

addEventListener('resize', fit);
boot();
