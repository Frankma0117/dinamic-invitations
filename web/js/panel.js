// Panel: account (sign in / sign up), invitations, plans and purchases, RSVP list, account, administration.
import { h, formatDate, formatTime } from './util.js';
import { THEMES } from './themes.js';
import { api, ApiError, copyText } from './api.js';

const app = document.getElementById('app');
const qs = new URLSearchParams(location.search);
let me = null;            // { role, name, email, wallet, plan_summary }
let plansData = null;     // public /api/plans
let events = [];
let query = '';
if (qs.get('plan')) sessionStorage.setItem('pendingPlan', qs.get('plan'));
let pendingPlan = sessionStorage.getItem('pendingPlan') || '';

/* ---------- Helpers ---------- */

const PLAN_NAME = { gratis: 'Gratis', evento: 'Básico', pro: 'Premium' };
const planName = id => plansData?.plans?.find(p => p.id === id)?.name || PLAN_NAME[id] || id;
const money = n => (Number(n) > 0 ? new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(n) : 'Gratis');
const linkOf = ev => `${location.origin}/${ev.slug}/`;
const waDigits = () => String(plansData?.payments?.whatsapp || '').replace(/\D/g, '');
const waUrl = text => `https://wa.me/${waDigits()}?text=${encodeURIComponent(text)}`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const LIMIT_CODES = /^(limit_|expired$|plan$|no_credit$)/;
const topDialog = () => [...document.querySelectorAll('dialog[open]')].pop();

function when(at) {
  if (!at) return '';
  const d = new Date(typeof at === 'number' ? (at < 1e12 ? at * 1000 : at) : at);
  return isNaN(d) ? '' : d.toLocaleString('es-CO', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

let toastTimer;
function toast(msg, ms = 2800) {
  const t = document.getElementById('toast');
  (topDialog() || document.body).append(t);            // a modal covers the page: the toast must live inside it
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), ms);
}

const spinner = () => h('div', { class: 'dlg-loading' }, h('div', { class: 'loading', 'aria-label': 'Cargando' }));

/** Every dialog: <dialog> gives the focus trap and Esc; backdrop click closes; the toast follows the top dialog. */
function openDialog(d) {
  d.addEventListener('close', () => { const t = document.getElementById('toast'); d.remove(); (topDialog() || document.body).append(t); });
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  document.body.append(d); d.showModal();
  return d;
}

/** Modal; set(title, ...content) redraws it. */
function modal(title, { wide = false } = {}) {
  const body = h('div', { class: 'dlg' });
  const d = openDialog(h('dialog', { class: wide ? 'wide' : null, 'aria-label': title }, body));
  const set = (heading, ...kids) => {
    d.setAttribute('aria-label', heading);
    body.replaceChildren(
      h('div', { class: 'dlg-head' }, h('h2', null, heading),
        h('button', { class: 'btn icon ghost', type: 'button', 'aria-label': 'Cerrar', onclick: () => d.close() }, '✕')),
      ...kids.flat(Infinity).filter(k => k != null && k !== false));
  };
  set(title, spinner());
  return { d, set };
}

/** Own text prompt (replaces prompt()). Resolves the trimmed text or null. */
function askText({ title, value = '', ok = 'Guardar' }) {
  return new Promise(resolve => {
    let answer = null;
    const input = h('input', { type: 'text', value, maxlength: 50, 'aria-label': title });
    const form = h('form', { class: 'dlg' }, h('h2', null, title), input,
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => d.close() }, 'Cancelar'), h('button', { class: 'btn primary', type: 'submit' }, ok)));
    const d = h('dialog', { class: 'small', 'aria-label': title }, form);
    form.onsubmit = e => { e.preventDefault(); answer = input.value.trim() || null; d.close(); };
    d.addEventListener('close', () => resolve(answer));
    openDialog(d); input.focus();
  });
}

/** Own confirmation dialog (replaces confirm()). Resolves true/false. */
function ask({ title, text, ok = 'Aceptar', danger = false }) {
  return new Promise(resolve => {
    let answer = false;
    const d = h('dialog', { class: 'small', 'aria-label': title },
      h('div', { class: 'dlg' }, h('h2', null, title), h('p', { class: 'muted', style: { margin: 0 } }, text),
        h('div', { class: 'dlg-actions' },
          h('button', { class: 'btn', type: 'button', onclick: () => d.close() }, 'Cancelar'),
          h('button', { class: `btn ${danger ? 'danger-solid' : 'primary'}`, type: 'button', onclick: () => { answer = true; d.close(); } }, ok))));
    d.addEventListener('close', () => resolve(answer));
    openDialog(d);
    d.querySelector('.btn').focus();
  });
}

/** Cover: the invitation's image, or a small envelope in its theme colors. */
function cover(theme, img, onclick) {
  const t = THEMES[theme] || THEMES.crema;
  const vars = { '--t-bg': t.bg, '--t-env': t.envelope, '--t-seal': t.seal };
  const attrs = onclick ? { class: 'ev-cover', type: 'button', onclick, style: vars, 'aria-label': 'Editar' } : { class: 'ev-cover', style: vars };
  return h(onclick ? 'button' : 'div', attrs,
    img ? h('img', { src: img, alt: '', loading: 'lazy' }) : h('div', { class: 'mini-env' }, h('i')));
}

function pwField(label, { auto = 'current-password', min = 0 } = {}) {
  const input = h('input', { type: 'password', autocomplete: auto, required: true, placeholder: min ? `Mínimo ${min} caracteres` : 'Tu contraseña' });
  const tog = h('button', { class: 'pw-toggle', type: 'button', 'aria-pressed': 'false', onclick: () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    tog.textContent = show ? 'Ocultar' : 'Mostrar'; tog.setAttribute('aria-pressed', String(show));
  } }, 'Mostrar');
  return { input, el: h('label', { class: 'field' }, label, h('span', { class: 'pw' }, input, tog)) };
}

const walletText = w => {
  const parts = [];
  if (w?.pro > 0) parts.push(plural(w.pro, 'crédito Premium', 'créditos Premium'));
  if (w?.evento > 0) parts.push(plural(w.evento, 'crédito Básico', 'créditos Básico'));
  return parts.join(' · ') || 'Sin créditos';
};

const STATUS = { pending: ['Pendiente', 'warn'], paid: ['Pagada', 'ok'], failed: ['Fallida', 'bad'] };

async function loadPlans() {
  if (plansData) return plansData;
  try { plansData = await api('/api/plans'); } catch { plansData = null; }
  return plansData;
}

/* ---------- Sign in / sign up ---------- */

function entryView(initial) {
  let mode = initial || (qs.get('registro') ? 'register' : 'login');
  const card = h('div', { class: 'login-card' });
  const draw = () => {
    const chosen = pendingPlan && plansData?.plans?.find(p => p.id === pendingPlan);
    const err = h('p', { class: 'error', role: 'alert' });
    const isAdmin = mode === 'admin';
    const email = h('input', { type: 'email', autocomplete: 'email', required: true, placeholder: 'tucorreo@ejemplo.com' });
    const name = h('input', { type: 'text', autocomplete: 'name', required: true, maxlength: 80, placeholder: 'Tu nombre' });
    const pw = pwField(isAdmin ? 'Contraseña de administrador' : 'Contraseña', mode === 'register' ? { auto: 'new-password', min: 8 } : {});
    const btn = h('button', { class: 'btn primary block', type: 'submit' }, mode === 'register' ? 'Crear mi cuenta' : 'Entrar');
    const forgot = h('p', { class: 'muted small-note', hidden: true });
    const acc = h('input', { type: 'checkbox', id: 'acc' });
    const terms = mode === 'register' && h('label', { class: 'terms' }, acc, h('span', {}, 'Acepto los ', h('a', { href: '/legal#terminos', target: '_blank', rel: 'noopener' }, 'términos'), ' y la ', h('a', { href: '/legal#privacidad', target: '_blank', rel: 'noopener' }, 'política de privacidad'), ' y autorizo el tratamiento de mis datos.'));
    const form = h('form', { novalidate: true }, mode === 'register' && h('label', { class: 'field' }, 'Nombre', name),
      !isAdmin && h('label', { class: 'field' }, 'Correo', email), pw.el, terms, err, btn);
    form.onsubmit = async e => {
      e.preventDefault(); err.textContent = '';
      const fail = (m, el) => { err.textContent = m; el.focus(); };
      if (mode === 'register' && !name.value.trim()) return fail('Escribe tu nombre', name);
      if (!isAdmin && !/^\S+@\S+\.\S+$/.test(email.value.trim())) return fail('Escribe un correo válido', email);
      if (mode === 'register' && pw.input.value.length < 8) return fail('La contraseña debe tener al menos 8 caracteres', pw.input);
      if (!pw.input.value) return fail('Escribe tu contraseña', pw.input);
      if (mode === 'register' && !acc.checked) return fail('Debes aceptar los términos y la política de privacidad', acc);
      btn.disabled = true;
      try {
        if (mode === 'register') await api('/api/register', { method: 'POST', body: { name: name.value.trim(), email: email.value.trim(), password: pw.input.value, accepted: true } });
        else await api('/api/login', { method: 'POST', body: isAdmin ? { password: pw.input.value } : { email: email.value.trim(), password: pw.input.value } });
        await start({ fresh: mode === 'register' });
      } catch (x) { err.textContent = x.message; (isAdmin ? pw.input : mode === 'register' ? email : pw.input).focus(); btn.disabled = false; }
    };
    const tab = (id, label) => h('button', { class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(mode === id || (id === 'login' && isAdmin)),
      onclick: () => { mode = id; draw(); } }, label);
    card.replaceChildren(...[
      h('img', { class: 'logo-env', src: '/assets/invit-mascot.svg', alt: '' }),
      h('h1', { class: 'brand-name' }, 'Invit'),
      h('p', { class: 'brand-sub' }, 'invitaciones con magia'),
      chosen && h('p', { class: 'plan-pick' }, `Elegiste el plan ${chosen.name}. Entra o crea tu cuenta y sigues con la compra.`),
      h('div', { class: 'tabs', role: 'tablist' }, tab('login', 'Entrar'), tab('register', 'Crear cuenta')),
      form,
      mode === 'login' && h('div', { class: 'alt-links' },
        h('button', { class: 'link', type: 'button', onclick: () => {
          forgot.hidden = false;
          forgot.replaceChildren('Escríbenos por WhatsApp y restablecemos tu contraseña. ',
            waDigits() ? h('a', { href: waUrl('Hola, olvidé mi contraseña de Invit.'), target: '_blank', rel: 'noopener' }, 'Abrir WhatsApp') : 'Pídesela a quien te dio acceso.');
        } }, '¿Olvidaste tu contraseña?'),
        h('button', { class: 'link', type: 'button', onclick: () => { mode = 'admin'; draw(); } }, 'Entrar como administrador'),
        forgot),
      isAdmin && h('div', { class: 'alt-links' }, h('button', { class: 'link', type: 'button', onclick: () => { mode = 'login'; draw(); } }, 'Volver a entrar con correo'))].filter(Boolean));
    (mode === 'register' ? name : isAdmin ? pw.input : email).focus();
  };
  app.replaceChildren(h('main', { class: 'login' }, card));
  draw();
}

/* ---------- Event cards ---------- */

function expiry(ev) {
  if (ev.expired) return { cls: 'bad', text: 'Venció' };
  if (ev.days_left == null) return null;
  const n = ev.days_left;
  return { cls: n <= 7 ? 'warn' : 'ok', text: n <= 0 ? 'Vence hoy' : n === 1 ? 'Vence mañana' : `Vence en ${n} días` };
}

function card(ev) {
  const edit = () => { location.href = `/panel/editar/${ev.id}`; };
  const date = [ev.date && formatDate(ev.date), ev.time && formatTime(ev.time)].filter(Boolean).join(' · ');
  const exp = expiry(ev);
  const plan = ev.plan || 'gratis';
  const r = ev.rsvp || { yes: 0, no: 0, seats: 0 };
  return h('article', { class: `ev${ev.expired ? ' expired' : ''}` },
    h('div', { style: { position: 'relative' } }, cover(ev.theme, ev.cover, edit),
      h('div', { class: 'ev-badges' },
        h('span', { class: `badge plan plan-${plan}` }, ev.plan_name || planName(plan)),
        ev.has_video && h('span', { class: 'badge' }, '🎬 Video'))),
    h('div', { class: 'ev-body' },
      h('h2', { class: 'ev-title' }, ev.title),
      h('div', { class: 'ev-meta' }, date && h('span', null, '📅 ', date), h('span', null, `👥 ${plural(ev.guests, 'invitado', 'invitados')}`)),
      exp && h('div', { class: `expiry ${exp.cls}` }, exp.text,
        ev.expired && h('button', { class: 'btn sm renew', type: 'button', onclick: () => plansDialog({ event: ev }) }, 'Renovar')),
      h('div', { class: 'rsvp-count', title: `${r.seats || 0} cupos confirmados` },
        h('span', { class: 'yes' }, `✔ ${r.yes || 0}`), h('span', { class: 'no' }, `✖ ${r.no || 0}`)),
      h('a', { class: 'ev-link', href: linkOf(ev), target: '_blank', rel: 'noopener' }, linkOf(ev).replace(/^https?:\/\//, ''))),
    h('div', { class: 'ev-actions' },
      h('button', { class: 'btn primary', type: 'button', onclick: edit }, '✏️ Editar'),
      h('button', { class: 'btn icon', type: 'button', title: 'Copiar enlace', 'aria-label': 'Copiar enlace',
        onclick: async () => toast((await copyText(linkOf(ev))) ? 'Enlace copiado' : linkOf(ev)) }, '🔗'),
      h('button', { class: 'btn icon', type: 'button', title: 'Duplicar', 'aria-label': 'Duplicar', onclick: () => duplicate(ev) }, '⧉'),
      h('button', { class: 'btn icon danger', type: 'button', title: 'Eliminar', 'aria-label': 'Eliminar', onclick: () => remove(ev) }, '🗑')),
    h('div', { class: 'ev-actions second' },
      h('button', { class: 'btn sm', type: 'button', onclick: () => rsvpDialog(ev) }, '💬 Confirmaciones'),
      h('button', { class: 'btn sm', type: 'button', onclick: () => albumDialog(ev) }, ico('camera'), 'Álbum'),
      h('button', { class: 'btn sm', type: 'button', onclick: () => printDialog(ev) }, ico('printer'), 'Imprimibles'),
      (plan !== 'pro' || ev.expired) && h('button', { class: 'btn sm gold', type: 'button', onclick: () => plansDialog({ event: ev }) }, '✨ Mejorar plan')));
}

function renderList() {
  const grid = document.getElementById('grid');
  if (!grid) return;
  const q = query.trim().toLowerCase();
  const list = events.filter(e => !q || `${e.title} ${e.slug}`.toLowerCase().includes(q));
  if (!events.length) {
    grid.replaceWith(h('div', { id: 'grid', class: 'empty' },
      h('div', { class: 'empty-art', 'aria-hidden': 'true' }, h('img', { class: 'empty-mascot', src: '/assets/invit-mascot.svg', alt: '' })),
      h('h2', null, 'Crea tu primera invitación'),
      h('p', { class: 'muted' }, 'Elige una plantilla, cambia los textos, sube tu imagen o video y comparte un enlace por invitado. Puedes empezar gratis.'),
      h('button', { class: 'btn primary', type: 'button', onclick: newDialog }, '+ Nueva invitación')));
    return;
  }
  grid.className = 'grid';
  grid.replaceChildren(...(list.length ? list.map(card) : [h('p', { class: 'muted' }, 'Ninguna invitación coincide con la búsqueda.')]));
}

async function dashboard() {
  [me, events] = await Promise.all([api('/api/me'), api('/api/events')]);
  await loadPlans();
  const s = me.plan_summary || {};
  const search = h('input', { type: 'search', placeholder: 'Buscar…', 'aria-label': 'Buscar invitaciones', value: query, oninput: e => { query = e.target.value; renderList(); } });
  const noPay = plansData && !plansData.payments?.wompi && !plansData.payments?.manual;
  const credits = (me.wallet?.pro || 0) + (me.wallet?.evento || 0);
  app.replaceChildren(
    h('header', { class: 'top' },
      h('a', { class: 'brand', href: '/panel' }, h('img', { src: '/assets/invit-mark.svg', alt: '' }), 'Invit'),
      h('nav', null,
        h('button', { class: `wallet${credits ? ' has' : ''}`, type: 'button', title: 'Ver planes y créditos', onclick: () => plansDialog() }, '✨ ', walletText(me.wallet)),
        h('button', { class: 'btn ghost plans-btn', type: 'button', onclick: () => plansDialog() }, '🏷️', h('span', { class: 'label' }, 'Planes')),
        me.role === 'admin' && h('button', { class: 'btn ghost', type: 'button', onclick: adminDialog }, '🛠️', h('span', { class: 'label' }, 'Administración')),
        h('button', { class: 'btn ghost', type: 'button', onclick: accountDialog }, '👤', h('span', { class: 'label' }, 'Mi cuenta')),
        h('button', { class: 'btn ghost', type: 'button', onclick: logout }, '↩', h('span', { class: 'label' }, 'Salir')))),
    h('main', { class: 'wrap' },
      h('div', { id: 'notices' }, noPay && h('div', { class: 'banner warn', role: 'note' }, 'Los pagos todavía no están activos. Puedes crear y editar invitaciones gratis; los planes de pago se habilitarán pronto.')),
      h('section', { class: 'hero' },
        h('div', null, h('h1', null, me.role !== 'admin' && me.name ? `Hola, ${me.name.split(' ')[0]}` : 'Mis invitaciones'),
          h('p', { class: 'muted' }, events.length
            ? `${plural(s.eventos ?? events.length, 'invitación', 'invitaciones')}${s.activos != null ? ` · ${plural(s.activos, 'activa', 'activas')}` : ''}`
            : 'Aún no tienes invitaciones')),
        h('div', { class: 'tools' }, events.length > 3 && search, h('button', { class: 'btn primary', type: 'button', onclick: newDialog }, '+ Nueva invitación'))),
      h('div', { id: 'grid', class: 'grid' })));
  renderList();
}

function notice(kind, text) {
  const box = document.getElementById('notices');
  if (!box) return toast(text, 5000);
  const el = h('div', { class: `banner ${kind}`, role: 'status' }, h('span', null, text),
    h('button', { class: 'link', type: 'button', 'aria-label': 'Cerrar aviso', onclick: () => el.remove() }, '✕'));
  box.prepend(el);
}

/* ---------- Actions ---------- */

/** A limit error becomes a clear message plus the path to the plans. */
function limitToast(e, ev) { toast(e.message, 4500); plansDialog({ event: ev || null }); }

async function duplicate(ev) {
  try {
    await api(`/api/events/${ev.id}/duplicate`, { method: 'POST' });
    await dashboard(); toast('Copia creada');
  } catch (e) { if (LIMIT_CODES.test(e.code || '')) limitToast(e, ev); else toast(e.message); }
}

async function remove(ev) {
  if (!await ask({ title: `¿Eliminar "${ev.title}"?`, text: 'Se borran también sus imágenes y videos, y el enlace deja de funcionar. No se puede deshacer.', ok: 'Eliminar', danger: true })) return;
  try {
    await api(`/api/events/${ev.id}`, { method: 'DELETE' });
    events = events.filter(e => e.id !== ev.id); renderList(); toast('Invitación eliminada');
  } catch (e) { toast(e.message); }
}

async function logout() {
  await api('/api/logout', { method: 'POST' }).catch(() => {});
  me = null; entryView('login');
}

async function newDialog() {
  const m = modal('Nueva invitación');
  let templates;
  try { templates = await api('/api/templates'); } catch (e) { m.d.close(); return toast(e.message); }
  const cats = templates.categories, list = templates.templates;
  let chosen = list[0].id;
  const title = h('input', { type: 'text', placeholder: 'Ej. Prom Grado Décimo', maxlength: 120, required: true });
  const err = h('p', { class: 'error', role: 'alert' });
  const tiles = list.map(t => {
    const el = h('button', { type: 'button', class: `tpl${t.id === chosen ? ' on' : ''}`, 'aria-pressed': String(t.id === chosen), onclick: () => { chosen = t.id; tiles.forEach(x => { x.classList.toggle('on', x === el); x.setAttribute('aria-pressed', String(x === el)); }); } },
      cover(t.theme, '', null), h('b', null, t.label), h('span', null, t.description),
      t.tier !== 'gratis' && h('em', { class: `tier tier-${t.tier}` }, t.tier_name));
    el.dataset.cat = t.category;
    return el;
  });
  const groups = cats.map(c => {
    const mine = tiles.filter(x => x.dataset.cat === c.id);
    return mine.length ? h('section', { class: 'tpl-group' }, h('h3', null, c.name), h('div', { class: 'tpls' }, mine)) : null;
  });
  const create = h('button', { class: 'btn primary', type: 'submit' }, 'Crear y editar');
  const form = h('form', { class: 'stack' },
    h('label', { class: 'field' }, 'Nombre (solo lo ves tú; también arma el enlace)', title),
    h('div', { class: 'field' }, h('span', { class: 'muted', style: { 'font-weight': 600, 'font-size': '.9rem' } }, 'Plantilla o tarjeta'), ...groups),
    err,
    h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cancelar'), create));
  form.onsubmit = async e => {
    e.preventDefault();
    if (!title.value.trim()) { err.textContent = 'Ponle un nombre a la invitación'; title.focus(); return; }
    create.disabled = true; err.textContent = '';
    try {
      const ev = await api('/api/events', { method: 'POST', body: { title: title.value.trim(), template: chosen } });
      location.href = `/panel/editar/${ev.id}`;
    } catch (x) {
      create.disabled = false;
      if (LIMIT_CODES.test(x.code || '')) { m.d.close(); limitToast(x); } else err.textContent = x.message;
    }
  };
  m.set('Nueva invitación', form);
  title.focus();
}

/* ---------- Plans and purchases ---------- */

async function checkout(item, event, btn, show) {
  const label = btn?.textContent;
  if (btn) { btn.disabled = true; btn.textContent = 'Un momento…'; }
  try {
    const r = await api('/api/checkout', { method: 'POST', body: { item, ...(event ? { event_id: event.id } : {}) } });
    if (r.url) { location.href = r.url; return; }
    if (r.manual) { show(r); return; }
    throw new Error('No pudimos iniciar el pago. Inténtalo de nuevo.');
  } catch (e) {
    toast(e.message, 4500);
    if (btn) { btn.disabled = false; btn.textContent = label; }
  }
}

function manualView(m, r, back, what) {
  m.set('Último paso: el pago',
    h('div', { class: 'manual' },
      h('p', null, h('b', null, `Pedido #${r.order_id}`), what ? ` · ${what}` : ''),
      h('ol', null,
        h('li', null, 'Escríbenos por WhatsApp con el número de pedido.'),
        h('li', null, 'Te indicamos cómo pagar (transferencia, Nequi o similar).'),
        h('li', null, 'Cuando confirmemos el pago, tu plan o créditos se activan y verás el aviso en el panel.')),
      !r.whatsapp_url && h('p', { class: 'muted' }, 'Guarda el número de pedido: te lo pediremos para activar tu compra.')),
    h('div', { class: 'dlg-actions' },
      h('button', { class: 'btn', type: 'button', onclick: back }, 'Volver a los planes'),
      r.whatsapp_url ? h('a', { class: 'btn primary', href: r.whatsapp_url, target: '_blank', rel: 'noopener' }, 'Escribir por WhatsApp')
        : h('button', { class: 'btn primary', type: 'button', onclick: () => m.d.close() }, 'Listo')));
}

const COMPARE = [
  ['Invitados', p => (p.max_guests ? `Hasta ${p.max_guests}` : 'Sin límite')],
  ['Video propio', p => (p.video ? (p.video_mb ? `Hasta ${p.video_mb} MB` : '✓') : '—')],
  ['Música y audio', p => (p.audio ? '✓' : '—')],
  ['Sin marca de Invit', p => (p.brand ? '—' : '✓')],
  ['Vigencia', p => (p.days ? `${p.days} días` : 'Sin vencimiento')],
  ['Ver quién confirmó', p => (p.rsvp_panel ? '✓' : '—')],
  ['Descargar confirmaciones', p => (p.rsvp_export ? '✓' : '—')],
  ['Dirección personalizada', p => (p.custom_slug ? '✓' : '—')],
];

async function plansDialog({ event = null, highlight = null } = {}) {
  const m = modal(event ? 'Plan de tu invitación' : 'Planes', { wide: true });
  await loadPlans();
  if (!plansData) {
    m.set('Planes', h('p', { class: 'error' }, 'No pudimos cargar los planes. Revisa tu conexión e inténtalo de nuevo.'),
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
    return;
  }
  highlight = highlight || pendingPlan || null;
  if (pendingPlan) { pendingPlan = ''; sessionStorage.removeItem('pendingPlan'); }
  const { plans, packs = [], payments = {} } = plansData;
  const canPay = payments.wompi || payments.manual;

  const draw = () => {
    const wallet = me?.wallet || {};
    const cards = plans.map(p => {
      const current = event && (event.plan || 'gratis') === p.id && !event.expired;
      let action;
      if (p.id === 'gratis') action = h('button', { class: 'btn', type: 'button', disabled: true }, event ? (current ? 'Plan actual' : 'Incluido') : 'Siempre gratis');
      else if (event && current) action = h('button', { class: 'btn', type: 'button', disabled: true }, 'Plan actual');
      else if (event && wallet[p.id] > 0) {
        const text = `Usar crédito (${wallet[p.id]})`;
        const b = h('button', { class: 'btn primary', type: 'button' }, text);
        b.onclick = async () => {
          b.disabled = true; b.textContent = 'Aplicando…';
          try {
            await api(`/api/events/${event.id}/plan`, { method: 'POST', body: { plan: p.id } });
            m.d.close(); await dashboard(); toast(`Plan ${p.name} aplicado ✓`);
          } catch (e) { b.disabled = false; b.textContent = text; toast(e.code === 'no_credit' ? 'Ya no te quedan créditos de este plan.' : e.message, 4500); }
        };
        action = b;
      } else {
        const renew = event?.expired && event.plan === p.id;
        const b = h('button', { class: 'btn primary', type: 'button', disabled: !canPay || null }, `${renew ? 'Renovar' : 'Comprar'} · ${money(p.price)}`);
        b.onclick = () => checkout(p.id, event, b, r => manualView(m, r, draw, `Plan ${p.name}`));
        action = b;
      }
      return h('article', { class: `plan-card plan-${p.id}${highlight === p.id ? ' hl' : ''}${p.id === 'pro' ? ' best' : ''}` },
        p.id === 'pro' && h('span', { class: 'ribbon' }, 'Más completo'),
        h('h3', null, p.name),
        h('div', { class: 'price' }, h('b', null, money(p.price)), p.price > 0 && h('span', { class: 'muted' }, ' / invitación')),
        h('p', { class: 'muted tagline' }, p.tagline),
        h('ul', null, (p.features || []).map(f => h('li', null, f))),
        action);
    });
    const table = h('table', { class: 'cmp' },
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, h('span', { class: 'sr' }, 'Característica')), plans.map(p => h('th', { scope: 'col' }, p.name)))),
      h('tbody', null, COMPARE.map(([label, fn]) => h('tr', null, h('th', { scope: 'row' }, label), plans.map(p => h('td', null, fn(p)))))));
    m.set(event ? `Plan para "${event.title}"` : 'Planes',
      event && h('p', { class: 'muted', style: { margin: 0 } }, `Plan actual: ${event.plan_name || planName(event.plan || 'gratis')}${event.expired ? ' (vencida)' : ''}. Cada plan se aplica a una sola invitación.`),
      h('p', { class: 'wallet-line' }, '✨ Tus créditos: ', h('b', null, walletText(wallet))),
      !canPay && h('div', { class: 'banner warn', role: 'note' }, 'Los pagos todavía no están activos. Si tienes créditos puedes usarlos; para comprar, vuelve pronto.'),
      h('div', { class: 'plan-grid' }, cards),
      h('details', { class: 'compare' }, h('summary', null, 'Comparar planes'), h('div', { class: 'table-wrap' }, table)),
      packs.length > 0 && h('section', { class: 'packs' },
        h('h3', null, 'Paquetes con descuento'),
        h('p', { class: 'muted', style: { margin: '0 0 10px' } }, 'Compra créditos y úsalos cuando quieras, en las invitaciones que quieras.'),
        h('div', { class: 'pack-list' }, packs.map(k => {
          const b = h('button', { class: 'btn', type: 'button', disabled: !canPay || null }, `Comprar · ${money(k.price)}`);
          b.onclick = () => checkout(k.id, null, b, r => manualView(m, r, draw, k.name));
          return h('div', { class: 'pack' },
            h('div', null, h('b', null, k.name), h('span', { class: 'muted' }, ` · ${plural(k.qty, 'crédito', 'créditos')} ${planName(k.plan)}`),
              k.saving_pct > 0 && h('span', { class: 'save' }, `Ahorras ${k.saving_pct} %`)), b);
        }))),
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
  };
  draw();
}

/* ---------- Album ---------- */

const ICO = {
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>',
  printer: '<path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><path d="M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6"/><rect x="6" y="14" width="12" height="8" rx="1"/>',
  qr: '<rect width="5" height="5" x="3" y="3" rx="1"/><rect width="5" height="5" x="16" y="3" rx="1"/><rect width="5" height="5" x="3" y="16" rx="1"/><path d="M21 16h-3a2 2 0 0 0-2 2v3"/><path d="M21 21v.01"/><path d="M12 7v3a2 2 0 0 1-2 2H7"/><path d="M3 12h.01"/><path d="M12 3h.01"/><path d="M12 16v.01"/><path d="M16 12h1"/><path d="M21 12v.01"/><path d="M12 21v-1"/>',
  grid: '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
};
const ico = k => h('span', { class: 'ico', 'aria-hidden': 'true', svg: `<svg viewBox="0 0 24 24" class="ic">${ICO[k]}</svg>` });

async function albumDialog(ev) {
  const m = modal('Álbum', { wide: true });
  let data = null, confirming = null, busy = false;
  const draw = error => {
    const items = data?.items || [];
    const counts = {};                                  // same as the server's by_challenge, kept in step with deletions
    items.forEach(it => { if (it.challenge) counts[it.challenge] = (counts[it.challenge] || 0) + 1; });
    const summary = Object.entries(counts);
    const grid = h('div', { class: 'album-adm' }, items.map(it => {
      const ask = confirming === it.id;
      return h('figure', { class: `album-tile${ask ? ' asking' : ''}` },
        h('a', { href: it.url, target: '_blank', rel: 'noopener', 'aria-label': 'Abrir foto' }, h('img', { src: it.url, alt: it.name ? `Foto de ${it.name}` : 'Foto del álbum', loading: 'lazy' })),
        (it.name || it.challenge) && h('figcaption', { title: [it.name, it.challenge].filter(Boolean).join(' · ') }, [it.name, it.challenge].filter(Boolean).join(' · ')),
        ask
          ? h('div', { class: 'album-confirm', role: 'alertdialog', 'aria-label': 'Confirmar borrado' },
            h('span', null, '¿Borrar esta foto?'),
            h('div', null,
              h('button', { class: 'btn sm', type: 'button', disabled: busy || null, onclick: () => { confirming = null; draw(); } }, 'No'),
              h('button', { class: 'btn sm danger-solid', type: 'button', disabled: busy || null, onclick: () => del(it) }, 'Sí, borrar')))
          : h('button', { class: 'btn icon sm album-del', type: 'button', title: 'Borrar foto', 'aria-label': 'Borrar foto', onclick: () => { confirming = it.id; draw(); } }, ico('trash')));
    }));
    m.set(`Álbum · ${ev.title}`,
      error && h('p', { class: 'error' }, error),
      data && h('div', { class: 'album-bar' },
        h('b', null, `${data.count} de ${data.max} fotos`),
        items.length > 0 && h('a', { class: 'btn sm', href: `/api/events/${ev.id}/album.zip`, download: `album-${ev.slug}.zip` }, ico('download'), 'Descargar todo (.zip)')),
      summary.length > 0 && h('ul', { class: 'album-retos' }, summary.map(([r, n]) => h('li', null, h('span', null, r), h('b', null, `${n} ${n === 1 ? 'foto' : 'fotos'}`)))),
      data && (items.length
        ? grid
        : h('p', { class: 'muted', style: { margin: 0 } }, ev.limits?.album === false
          ? 'Tu plan no incluye el álbum. Mejóralo para que tus invitados suban fotos.'
          : 'Todavía no hay fotos. Activa el álbum en el editor (pestaña Compartir) y tus invitados podrán subirlas desde la invitación.')),
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
  };
  async function del(it) {
    busy = true; draw();
    try {
      await api(`/api/events/${ev.id}/album/${encodeURIComponent(it.id)}`, { method: 'DELETE' });
      data.items = data.items.filter(x => x.id !== it.id); data.count = data.items.length; confirming = null;
      busy = false; draw();
    } catch (e) { busy = false; confirming = null; draw(); toast(e.message); }
  }
  try { data = await api(`/api/events/${ev.id}/album`); draw(); }
  catch (e) { draw(e.message); }
}

/* ---------- Imprimibles ---------- */

async function printDialog(ev) {
  const m = modal('Imprimibles', { wide: true });
  const draw = (cfg, error) => {
    const albumOn = !!cfg?.album?.enabled && ev.limits?.album !== false;
    const warn = ev.limits?.album === false ? 'Tu plan no incluye el álbum.' : 'Activa el álbum en Compartir.';
    const piece = (key, icon, title, text, needsAlbum) => {
      const off = needsAlbum && !albumOn;
      return h('div', { class: `print-piece${off ? ' off' : ''}` },
        h('div', { class: 'print-ico' }, ico(icon)),
        h('div', { class: 'print-txt' }, h('b', null, title), h('span', { class: 'muted' }, text),
          off && h('span', { class: 'print-warn' }, warn)),
        off
          ? h('a', { class: 'btn sm', href: `/panel/editar/${ev.id}` }, 'Ir al editor')
          : h('a', { class: 'btn sm primary', href: `/panel/imprimir/${ev.id}?pieza=${key}`, target: '_blank', rel: 'noopener' }, ico('printer'), 'Abrir'));
    };
    m.set(`Imprimibles · ${ev.title}`,
      error && h('p', { class: 'error' }, error),
      h('p', { class: 'muted', style: { margin: 0 } }, 'Cada pieza se abre en otra pestaña lista para imprimir o guardar como PDF (tamaño A4).'),
      h('div', { class: 'print-list' },
        piece('cartel', 'camera', 'Cartel del álbum', 'Una hoja con el QR grande y "Escanea y sube tus fotos". Para pegar en la entrada o en las mesas.', true),
        piece('tarjetas', 'grid', 'Tarjetas de retos', '8 tarjetas recortables con un reto de fotos y el QR del álbum.', true),
        piece('invitacion', 'qr', 'Tarjetas con el QR de la invitación', '4 tarjetas por hoja para pegar en un regalo o un sobre.', false)),
      h('div', { class: 'print-dl' },
        h('a', { class: 'btn sm', href: `/api/events/${ev.id}/qr.svg?target=invite&download=1`, download: `qr-invitacion-${ev.slug}.svg` }, ico('download'), 'Descargar QR de la invitación (.svg)'),
        h('a', { class: 'btn sm', href: `/api/events/${ev.id}/qr.svg?target=album&download=1`, download: `qr-album-${ev.slug}.svg` }, ico('download'), 'Descargar QR del álbum (.svg)')),
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
  };
  try { const full = await api(`/api/events/${ev.id}`); draw(full.config); }
  catch (e) { draw(null, e.message); }
}

/* ---------- RSVP ---------- */

async function rsvpDialog(ev) {
  const m = modal('Confirmaciones', { wide: true });
  let find = '';
  const draw = (data, error) => {
    const sum = data?.summary || { yes: 0, no: 0, seats_yes: 0, total: 0 };
    const list = h('div', { class: 'rsvp-list' });
    const fill = () => {
      const q = find.trim().toLowerCase();
      const all = data?.items || [];
      const rows = all.filter(i => !q || `${i.name} ${i.note || ''}`.toLowerCase().includes(q));
      list.replaceChildren(...(rows.length ? rows.map(i => h('div', { class: 'rsvp-row' },
        h('span', { class: `att ${i.attending ? 'yes' : 'no'}`, title: i.attending ? 'Asistirá' : 'No asistirá' }, i.attending ? '✔' : '✖'),
        h('div', null, h('b', null, i.name || 'Sin nombre'), i.attending && i.seats > 0 && h('span', { class: 'muted' }, ` · ${plural(i.seats, 'cupo', 'cupos')}`),
          i.note && h('p', { class: 'note' }, `“${i.note}”`)),
        h('span', { class: 'muted when' }, when(i.at))))
        : [h('p', { class: 'muted', style: { margin: 0 } }, all.length ? 'Nadie coincide con la búsqueda.' : 'Todavía nadie ha respondido. Comparte el enlace y aquí verás las respuestas.')]));
    };
    const canExport = !!ev.limits?.rsvp_export && !data?.locked;
    const refresh = h('button', { class: 'btn sm', type: 'button', onclick: load }, '↻ Actualizar');
    const csv = h('button', { class: 'btn sm', type: 'button' }, '⬇ Descargar CSV');
    csv.onclick = async () => {
      if (!canExport) { m.d.close(); return plansDialog({ event: ev }); }
      csv.disabled = true;
      try {
        const res = await fetch(`/api/events/${ev.id}/rsvp.csv`, { credentials: 'same-origin' });
        if (!res.ok) { const d = await res.json().catch(() => ({})); throw new ApiError(res.status, d.detail || 'No se pudo descargar', d.code || ''); }
        const a = h('a', { href: URL.createObjectURL(await res.blob()), download: `confirmaciones-${ev.slug}.csv` });
        document.body.append(a); a.click(); a.remove();
      } catch (e) {
        if (e.code === 'plan') { m.d.close(); toast('Tu plan no incluye descargar las confirmaciones.', 4500); plansDialog({ event: ev }); } else toast(e.message);
      } finally { csv.disabled = false; }
    };
    m.set(`Confirmaciones · ${ev.title}`,
      error && h('p', { class: 'error' }, error),
      h('div', { class: 'stats' },
        h('div', { class: 'stat yes' }, h('b', null, sum.yes), h('span', null, 'Asistirán')),
        h('div', { class: 'stat no' }, h('b', null, sum.no), h('span', null, 'No asistirán')),
        h('div', { class: 'stat' }, h('b', null, sum.seats_yes), h('span', null, 'Cupos'))),
      data?.locked
        ? h('div', { class: 'locked' }, h('b', null, '🔒 Mejora tu plan para ver quién confirmó'),
          h('p', { class: 'muted', style: { margin: '4px 0 12px' } }, 'Con tu plan actual ves los totales. Con Básico o Premium ves los nombres, los mensajes y puedes descargar la lista.'),
          h('button', { class: 'btn primary', type: 'button', onclick: () => { m.d.close(); plansDialog({ event: ev }); } }, 'Ver planes'))
        : [h('div', { class: 'rsvp-tools' },
          h('input', { type: 'search', placeholder: 'Buscar por nombre…', 'aria-label': 'Buscar confirmaciones', oninput: e => { find = e.target.value; fill(); } }), refresh, csv), list],
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
    if (!data?.locked) fill();
  };
  async function load() {
    try { draw(await api(`/api/events/${ev.id}/rsvp`)); }
    catch (e) { draw(null, e.message); }
  }
  load();
}

/* ---------- Account ---------- */

async function accountDialog() {
  const m = modal('Mi cuenta', { wide: true });
  let orders = [];
  try { orders = await api('/api/orders'); } catch { /* shown as empty */ }
  const cur = pwField('Contraseña actual', {});
  const nw = pwField('Contraseña nueva', { auto: 'new-password', min: 8 });
  const err = h('p', { class: 'error', role: 'alert' });
  const save = h('button', { class: 'btn primary', type: 'submit' }, 'Cambiar contraseña');
  const form = h('form', { class: 'stack', novalidate: true }, cur.el, nw.el, err, h('div', { class: 'dlg-actions' }, save));
  form.onsubmit = async e => {
    e.preventDefault(); err.textContent = '';
    if (nw.input.value.length < 8) { err.textContent = 'La nueva contraseña debe tener al menos 8 caracteres'; nw.input.focus(); return; }
    save.disabled = true;
    try {
      await api('/api/password', { method: 'POST', body: { current: cur.input.value, new: nw.input.value } });
      form.reset(); toast('Contraseña cambiada ✓');
    } catch (x) { err.textContent = x.message; }
    finally { save.disabled = false; }
  };
  m.set('Mi cuenta',
    h('section', { class: 'acct' },
      h('div', null, h('span', { class: 'muted' }, 'Nombre'), h('b', null, me?.name || '—')),
      h('div', null, h('span', { class: 'muted' }, 'Correo'), h('b', null, me?.email || (me?.role === 'admin' ? 'Administrador' : '—'))),
      h('div', null, h('span', { class: 'muted' }, 'Créditos'), h('b', null, walletText(me?.wallet)))),
    h('section', null, h('h3', null, 'Cambiar contraseña'), form),
    h('section', null, h('h3', null, 'Mis compras'),
      orders.length ? h('div', { class: 'orders' }, orders.map(o => {
        const [label, cls] = STATUS[o.status] || [o.status, ''];
        return h('div', { class: 'order' },
          h('div', null, h('b', null, o.item_name || planName(o.item) || o.item), h('span', { class: 'muted' }, ` · pedido #${o.id}`), h('p', { class: 'muted note' }, when(o.created_at))),
          h('div', { class: 'order-r' }, h('span', { class: 'amount' }, money(o.amount)), h('span', { class: `chip ${cls}` }, label)));
      })) : h('p', { class: 'muted', style: { margin: 0 } }, 'Aún no has hecho compras.')),
    h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
}

/* ---------- Administration ---------- */

async function adminDialog() {
  const m = modal('Administración', { wide: true });
  let tab = 'users', users = [], orders = [], find = '', cat = null;
  const load = async () => {
    try { [users, orders, cat] = await Promise.all([api('/api/admin/users'), api('/api/admin/orders'), api('/api/admin/catalog')]); draw(); }
    catch (e) { m.set('Administración', h('p', { class: 'error' }, e.message)); }
  };
  const act = async (fn, okMsg) => { try { await fn(); await load(); toast(okMsg); } catch (e) { toast(e.message, 4000); } };

  const grantDialog = u => {
    const plan = h('select', { 'aria-label': 'Plan' }, h('option', { value: 'evento' }, 'Básico'), h('option', { value: 'pro' }, 'Premium'));
    const qty = h('input', { type: 'number', min: 1, max: 100, value: 1, 'aria-label': 'Cantidad' });
    const form = h('form', { class: 'dlg' },
      h('h2', null, 'Otorgar créditos'), h('p', { class: 'muted', style: { margin: 0 } }, `Para ${u.name} (${u.email})`),
      h('label', { class: 'field' }, 'Plan', plan), h('label', { class: 'field' }, 'Cantidad', qty),
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => d.close() }, 'Cancelar'), h('button', { class: 'btn primary', type: 'submit' }, 'Otorgar')));
    const d = h('dialog', { class: 'small', 'aria-label': 'Otorgar créditos' }, form);
    form.onsubmit = e => { e.preventDefault(); d.close(); act(() => api(`/api/admin/users/${u.id}/grant`, { method: 'POST', body: { plan: plan.value, qty: Math.max(1, Number(qty.value) || 1) } }), 'Créditos otorgados ✓'); };
    openDialog(d); qty.focus();
  };
  const resetDialog = u => {
    const pw = pwField('Contraseña nueva', { auto: 'new-password', min: 8 });
    const err = h('p', { class: 'error', role: 'alert' });
    const form = h('form', { class: 'dlg', novalidate: true },
      h('h2', null, 'Restablecer contraseña'), h('p', { class: 'muted', style: { margin: 0 } }, `Para ${u.name} (${u.email}). Compártela por un canal seguro.`),
      pw.el, err,
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => d.close() }, 'Cancelar'), h('button', { class: 'btn primary', type: 'submit' }, 'Guardar')));
    const d = h('dialog', { class: 'small', 'aria-label': 'Restablecer contraseña' }, form);
    form.onsubmit = async e => {
      e.preventDefault();
      if (pw.input.value.length < 8) { err.textContent = 'Mínimo 8 caracteres'; return; }
      try { await api(`/api/admin/users/${u.id}/password`, { method: 'POST', body: { new: pw.input.value } }); d.close(); toast('Contraseña restablecida ✓'); }
      catch (x) { err.textContent = x.message; }
    };
    openDialog(d); pw.input.focus();
  };

  const userRows = () => {
    const q = find.trim().toLowerCase();
    const rows = users.filter(u => !q || `${u.name} ${u.email}`.toLowerCase().includes(q));
    return rows.length ? rows.map(u => h('div', { class: `urow${u.disabled ? ' off' : ''}` },
      h('div', { class: 'u-main' }, h('b', null, u.name, u.disabled && h('span', { class: 'chip bad' }, 'Deshabilitado')),
        h('span', { class: 'muted' }, u.email), h('span', { class: 'muted note' }, `${plural(u.events || 0, 'invitación', 'invitaciones')} · ${walletText(u.wallet)}`)),
      h('div', { class: 'u-act' },
        h('button', { class: 'btn sm', type: 'button', onclick: () => grantDialog(u) }, 'Otorgar plan'),
        h('button', { class: 'btn sm', type: 'button', onclick: () => resetDialog(u) }, 'Contraseña'),
        h('button', { class: `btn sm${u.disabled ? '' : ' danger'}`, type: 'button', onclick: async () => {
          if (!u.disabled && !await ask({ title: `¿Deshabilitar a ${u.name}?`, text: 'No podrá entrar al panel hasta que lo habilites de nuevo. Sus invitaciones siguen activas.', ok: 'Deshabilitar', danger: true })) return;
          act(() => api(`/api/admin/users/${u.id}/disable`, { method: 'POST', body: { disabled: !u.disabled } }), u.disabled ? 'Usuario habilitado' : 'Usuario deshabilitado');
        } }, u.disabled ? 'Habilitar' : 'Deshabilitar')))) : [h('p', { class: 'muted' }, 'Sin resultados.')];
  };
  const orderRows = () => (orders.length ? orders.map(o => {
    const [label, cls] = STATUS[o.status] || [o.status, ''];
    return h('div', { class: 'urow' },
      h('div', { class: 'u-main' }, h('b', null, `#${o.id} · ${o.item}`), h('span', { class: 'muted' }, `${o.user_name || o.user_email || o.user || ''} · ${o.provider || ''}`), h('span', { class: 'muted note' }, when(o.created_at))),
      h('div', { class: 'u-act' }, h('span', { class: 'amount' }, money(o.amount)), h('span', { class: `chip ${cls}` }, label),
        o.status === 'pending' && h('button', { class: 'btn sm primary', type: 'button', onclick: async () => {
          if (await ask({ title: `¿Marcar el pedido #${o.id} como pagado?`, text: 'Se activan los créditos o el plan del cliente.', ok: 'Marcar pagada' }))
            act(() => api(`/api/admin/orders/${o.id}/paid`, { method: 'POST' }), 'Pedido marcado como pagado ✓');
        } }, 'Marcar pagada')));
  }) : [h('p', { class: 'muted' }, 'No hay pedidos todavía.')]);

  const saveCat = body => act(() => api('/api/admin/catalog', { method: 'PUT', body }), 'Catálogo guardado ✓');
  const catalogRows = () => {
    const tierSel = t => h('select', { 'aria-label': `Nivel de ${t.label}`, onchange: e => saveCat({ templates: { [t.id]: { tier: e.target.value } } }) },
      ...cat.tiers.map(x => h('option', { value: x.id, selected: x.id === t.tier }, x.name)));
    const catSel = t => h('select', { 'aria-label': `Categoría de ${t.label}`, onchange: e => saveCat({ templates: { [t.id]: { category: e.target.value } } }) },
      ...cat.categories.map(c => h('option', { value: c.id, selected: c.id === t.category }, c.name)));
    const rows = [];
    const newName = h('input', { type: 'text', placeholder: 'Nueva categoría…', maxlength: 50, 'aria-label': 'Nueva categoría' });
    rows.push(h('div', { class: 'urow' }, newName, h('button', { class: 'btn small', type: 'button', onclick: () => {
      const name = newName.value.trim(); if (!name) return newName.focus();
      saveCat({ categories: [...cat.categories, { id: '', name }] });
    } }, 'Añadir categoría')));
    cat.categories.forEach((c, i) => rows.push(h('div', { class: 'urow' }, h('b', null, c.name),
      h('button', { class: 'btn small', type: 'button', disabled: i === 0, 'aria-label': `Subir ${c.name}`, onclick: () => { const a = [...cat.categories]; [a[i - 1], a[i]] = [a[i], a[i - 1]]; saveCat({ categories: a }); } }, '↑'),
      h('button', { class: 'btn small', type: 'button', onclick: async () => {
        const name = await askText({ title: 'Renombrar categoría', value: c.name }); if (!name) return;
        saveCat({ categories: cat.categories.map(x => x === c ? { ...x, name } : x) });
      } }, 'Renombrar'),
      h('button', { class: 'btn small danger', type: 'button', disabled: cat.categories.length < 2 || cat.templates.some(t => t.category === c.id), title: 'Solo se borra si está vacía', onclick: async () => {
        if (await ask({ title: `¿Borrar la categoría «${c.name}»?`, ok: 'Borrar', danger: true })) saveCat({ categories: cat.categories.filter(x => x !== c) });
      } }, 'Borrar'))));
    cat.templates.forEach(t => rows.push(h('div', { class: 'urow' }, h('span', null, t.label), tierSel(t), catSel(t),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: t.enabled, onchange: e => saveCat({ templates: { [t.id]: { enabled: e.target.checked } } }) }), ' Visible'))));
    return rows;
  };

  function draw() {
    const list = h('div', { class: 'ulist' }, tab === 'users' ? userRows() : tab === 'orders' ? orderRows() : catalogRows());
    m.set('Administración',
      h('div', { class: 'tabs', role: 'tablist' },
        h('button', { class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(tab === 'users'), onclick: () => { tab = 'users'; draw(); } }, `Usuarios (${users.length})`),
        h('button', { class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(tab === 'orders'), onclick: () => { tab = 'orders'; draw(); } }, `Órdenes (${orders.length})`),
        h('button', { class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(tab === 'catalog'), onclick: () => { tab = 'catalog'; draw(); } }, 'Catálogo')),
      tab === 'users' && h('input', { type: 'search', placeholder: 'Buscar por nombre o correo…', 'aria-label': 'Buscar usuarios', value: find,
        oninput: e => { find = e.target.value; list.replaceChildren(...userRows()); } }),
      list,
      h('div', { class: 'dlg-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => m.d.close() }, 'Cerrar')));
  }
  load();
}

/* ---------- Start ---------- */

/** After a Wompi payment: ask for the order (retrying while pending), tell the user and reload. */
async function handlePayment(orderId) {
  let status = 'pending';
  for (let i = 0; i < 6; i++) {
    try { status = (await api(`/api/orders/${encodeURIComponent(orderId)}`)).status; } catch { status = 'pending'; }
    if (status !== 'pending') break;
    await new Promise(r => setTimeout(r, 2000));
  }
  try { await dashboard(); } catch { /* keep going */ }
  if (status === 'paid') notice('ok', '¡Pago recibido! Tu plan o tus créditos ya están activos.');
  else if (status === 'failed') notice('bad', 'El pago no se completó. No se te cobró nada; puedes intentarlo de nuevo desde "Planes".');
  else notice('warn', `Estamos confirmando tu pago. Si en unos minutos no ves tus créditos, escríbenos con el número de pedido #${orderId}.`);
}

async function start({ fresh = false } = {}) {
  await loadPlans();
  try { await dashboard(); }
  catch (e) {
    if (e instanceof ApiError && e.status === 401) return entryView();
    app.replaceChildren(h('main', { class: 'login' }, h('div', { class: 'login-card' },
      h('h1', { class: 'brand-name' }, 'Sin conexión'), h('p', { class: 'muted' }, 'No pudimos cargar tu panel. Revisa tu conexión.'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => start() }, 'Reintentar'))));
    return;
  }
  const pago = qs.get('pago'), planes = qs.get('planes');
  if (pago || planes || qs.has('plan') || qs.has('registro')) history.replaceState(null, '', '/panel');
  if (pago) await handlePayment(pago);
  else if (planes) plansDialog();
  else if (pendingPlan) plansDialog({ highlight: pendingPlan });
  void fresh;
}

start();
