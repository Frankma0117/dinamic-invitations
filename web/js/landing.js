// Landing: nav, plantillas, planes (desde /api/plans con respaldo), FAQ JSON-LD, revelado.
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const cop = (n) => '$' + Math.round(Number(n) || 0).toLocaleString('es-CO');

// Colores tomados de THEMES (js/themes.js): p=papel, e=sobre, ei=interior, s=sello, bg=fondo.
const TEMPLATES = [
  { id: 'grado', cat: 'Grados', name: 'Fiesta de grado', desc: 'Azul noche y dorado, con birretes y destellos.', c: { bg: '#0b1734', p: '#10224a', e: '#24407f', ei: '#172d61', s: '#c79a3a' } },
  { id: 'prom', cat: 'Grados', name: 'Prom botánico con video', desc: 'Crema y verde eucalipto; el video sale del sobre.', c: { bg: '#ece6d8', p: '#f5f0e4', e: '#2f4a39', ei: '#233a2c', s: '#b8955a' } },
  { id: 'boda', cat: 'Bodas', name: 'Boda elegante', desc: 'Papel crema, letra serif y corazón dibujado a mano.', c: { bg: '#efe6d6', p: '#f9f3e7', e: '#e9dcc4', ei: '#d6c3a2', s: '#9b2f3b' } },
  { id: 'quince', cat: 'XV', name: 'Quince años', desc: 'Noche de gala: negro y dorado con brillos.', c: { bg: '#0a0a0a', p: '#141312', e: '#1c1b19', ei: '#111111', s: '#b8902f' } },
  { id: 'cumpleanos', cat: 'Infantil', name: 'Cumpleaños infantil', desc: 'Colores pastel, globos y confeti.', c: { bg: '#fff4dc', p: '#fffaf0', e: '#ffd36e', ei: '#ffbe3d', s: '#ff7f9f' } },
  { id: 'babyshower', cat: 'Infantil', name: 'Baby shower', desc: 'Rosa empolvado con flores en acuarela.', c: { bg: '#f6e4e2', p: '#fdf5f3', e: '#f0d2d0', ei: '#e5bcbc', s: '#b4606f' } },
  { id: 'corporativo', cat: 'Empresa', name: 'Evento corporativo', desc: 'Moderno minimalista, blanco y negro.', c: { bg: '#f2f2f0', p: '#ffffff', e: '#ffffff', ei: '#e9e9e9', s: '#141414' } },
  { id: 'blanco', cat: 'Bodas', name: 'En blanco', desc: 'Empieza desde cero con el tema crema.', c: { bg: '#efe6d6', p: '#f9f3e7', e: '#e9dcc4', ei: '#d6c3a2', s: '#9b2f3b' } },
];
const CATS = ['Todas', 'Bodas', 'XV', 'Grados', 'Infantil', 'Empresa'];

const FALLBACK = {
  currency: 'COP',
  plans: [
    { id: 'gratis', name: 'Gratis', price: 0, tagline: 'Para probar tu primera invitación', max_guests: 15, days: 30, video_mb: 0, rsvp_panel: false, rsvp_export: false, custom_slug: false, brand: true,
      features: ['Hasta 15 invitados con enlace propio', 'Todas las plantillas y temas', 'Vigente 30 días', 'Conteo de confirmaciones', 'Lleva la marca «Hecho con Invit»'] },
    { id: 'evento', name: 'Básico', price: 39900, tagline: 'Una invitación completa para tu celebración', max_guests: 100, days: 180, video_mb: 150, rsvp_panel: true, rsvp_export: false, custom_slug: true, brand: false,
      features: ['Hasta 100 invitados con enlace propio', 'Video de hasta 150 MB y música', 'Sin marca de Canix', 'Lista completa de confirmaciones', 'Enlace personalizado', 'Vigente 6 meses'] },
    { id: 'pro', name: 'Premium', price: 69900, tagline: 'Para bodas y eventos grandes', max_guests: 400, days: 365, video_mb: 600, rsvp_panel: true, rsvp_export: true, custom_slug: true, brand: false,
      features: ['Hasta 400 invitados con enlace propio', 'Video de hasta 600 MB y música', 'Sin marca de Canix', 'Lista de confirmaciones y exportación a Excel (CSV)', 'Enlace personalizado', 'Vigente 1 año'] },
  ],
  packs: [
    { id: 'evento-x3', name: 'Paquete 3 Básico', plan: 'evento', qty: 3, price: 99900, saving_pct: 17 },
    { id: 'pro-x3', name: 'Paquete 3 Premium', plan: 'pro', qty: 3, price: 179900, saving_pct: 14 },
    { id: 'pro-x10', name: 'Paquete 10 Premium', plan: 'pro', qty: 10, price: 489000, saving_pct: 30 },
  ],
  addons: [{ id: 'invit-ia', name: 'Invit IA', price: 29900, credits: 2 }],
  payments: { wompi: true },
};
const HOT = 'evento';

async function loadPlans() {
  try {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 4000);
    const r = await fetch('/api/plans', { signal: ctl.signal, headers: { Accept: 'application/json' } });
    clearTimeout(t);
    if (!r.ok) throw new Error(r.status);
    const d = await r.json();
    if (!d || !Array.isArray(d.plans) || !d.plans.length) throw new Error('vacío');
    return d;
  } catch { return FALLBACK; }
}

function renderPlans(d) {
  const hot = d.plans.some((p) => p.id === HOT) ? HOT : d.plans[Math.min(1, d.plans.length - 1)].id;
  const maxG = Math.max(...d.plans.map((p) => p.max_guests || 0), 1);
  const maxD = Math.max(...d.plans.map((p) => p.days || 0), 1);
  const durLabel = (n) => (!n ? 'sin límite' : n >= 360 ? '1 año' : n >= 150 ? Math.round(n / 30) + ' meses' : n + ' días');
  $('#plans').innerHTML = d.plans.map((p) => `
    <article class="plan rv${p.id === hot ? ' plan--hot' : ''}">
      ${p.id === hot ? '<span class="plan__badge">Más elegido</span>' : ''}
      <h3>${esc(p.name)}</h3>
      <p class="plan__tag">${esc(p.tagline)}</p>
      <p class="plan__price">${cop(p.price)}</p>
      <p class="plan__once">${Number(p.price) ? 'Pago único por invitación' : 'Sin tarjeta, sin cobros'}</p>
      <div class="meters">
        <div class="meter"><span>Invitados <b>${p.max_guests || '∞'}</b></span><i style="--w:${Math.max(6, Math.round(((p.max_guests || maxG) / maxG) * 100))}%"></i></div>
        <div class="meter"><span>Activa <b>${durLabel(p.days)}</b></span><i style="--w:${Math.max(6, Math.round(((p.days || maxD) / maxD) * 100))}%"></i></div>
      </div>
      <ul>${(p.features || []).map((f) => `<li>${esc(f)}</li>`).join('')}</ul>
      <a class="btn ${p.id === hot ? 'btn--primary' : 'btn--ghost'}" href="/panel?registro=1&plan=${encodeURIComponent(p.id)}">${Number(p.price) ? 'Elegir ' + esc(p.name) : 'Empezar gratis'}</a>
    </article>`).join('');

  const rows = [
    ['Precio', (p) => cop(p.price)],
    ['Invitados', (p) => (p.max_guests ? p.max_guests : 'Ilimitados')],
    ['Vigencia', (p) => (p.days ? p.days + ' días' : '—')],
    ['Plantillas y temas', () => 'Todas'],
    ['Video propio', (p) => (p.video ? 'Hasta ' + (p.video_mb || 0) + ' MB' : 'No')],
    ['Música', (p) => (p.audio ? 'Sí' : 'No')],
    ['Lista de confirmaciones', (p) => (p.rsvp_panel ? 'Completa' : 'Solo el conteo')],
    ['Descarga en Excel (CSV)', (p) => (p.rsvp_export ? 'Sí' : 'No')],
    ['Enlace personalizado', (p) => (p.custom_slug ? 'Sí' : 'No')],
    ['Marca de Invit', (p) => (p.brand ? 'Sí' : 'Sin marca')],
  ];
  $('#cmp').innerHTML = `<table><thead><tr><th scope="col"><span class="sr">Concepto</span></th>${d.plans.map((p) => `<th scope="col">${esc(p.name)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(([l, f]) => `<tr><th scope="row" style="font-weight:400;text-align:left;color:var(--muted)">${l}</th>${d.plans.map((p) => `<td>${esc(f(p))}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

  if (Array.isArray(d.packs) && d.packs.length) {
    const nm = (id) => (d.plans.find((p) => p.id === id) || {}).name || id;
    const unit = (id) => Number((d.plans.find((p) => p.id === id) || {}).price) || 0;
    $('#packs').innerHTML = d.packs.map((k) => {
      const q = Number(k.qty) || 1, normal = unit(k.plan) * q;
      return `<article class="pack rv"><h4>${q} invitaciones ${esc(nm(k.plan))}</h4>
        <div class="pack__env" aria-hidden="true">${Array.from({ length: q }, (_, i) => `<i style="--i:${i}"></i>`).join('')}</div>
        <p class="pack__p">${cop(k.price)}${normal > k.price ? ` <s>${cop(normal)}</s>` : ''}</p>
        ${k.saving_pct ? `<span class="pack__s">Ahorras ${esc(k.saving_pct)} %</span>` : ''}
        <p class="pack__u"><b>${cop(k.price / q)}</b> cada una · para ${q} eventos distintos</p></article>`;
    }).join('');
    $('#packs-box').hidden = false;
  }
  const ia = Array.isArray(d.addons) ? d.addons.find((a) => a.id === 'invit-ia') : null;
  if (ia) {
    const n = Number(ia.credits) || 1;
    $('#ia-line').innerHTML = `<b>${cop(ia.price)}</b> por ${n} ${n === 1 ? 'video' : 'videos'} con voz y música`;
    $('#ia-box').hidden = false;
  }
  $('#pay-note').hidden = !(d.payments && d.payments.wompi === true);
  observe();
}

function cardsFromApi(d) {
  const names = Object.fromEntries(d.categories.map((c) => [c.id, c.name]));
  const order = d.categories.map((c) => c.id);
  const list = d.templates.filter((t) => names[t.category]).sort((x, y) => order.indexOf(x.category) - order.indexOf(y.category));
  const ok = (v, f) => (/^#[0-9a-f]{3,8}$/i.test(v || '') ? v : f);
  return {
    cats: d.categories.map((c) => c.name),
    items: list.map((t) => {
      const pr = ok(t.primary, '#8a6d3b');
      return { id: t.id, cat: names[t.category], name: t.label, desc: t.description || '', tier: t.tier, tierName: t.tier_name,
        c: { bg: ok(t.bg, '#efe6d6'), p: '#f9f3e7', e: pr, ei: `color-mix(in srgb, ${pr} 70%, #000)`, s: ok(t.secondary, '#c79a3a') } };
    }),
  };
}

async function renderTemplates() {
  let cats = CATS.slice(1), items = TEMPLATES;
  try {
    const r = await fetch('/api/public/templates', { headers: { Accept: 'application/json' } });
    if (r.ok) { const d = await r.json(); if (d.templates && d.templates.length) ({ cats, items } = cardsFromApi(d)); }
  } catch { /* se usa el respaldo */ }
  const all = ['Todas', ...cats];
  $('#filters').innerHTML = all.map((c, i) => `<button type="button" class="chip" aria-pressed="${i === 0}" data-cat="${esc(c)}">${esc(c)}</button>`).join('');
  $('#tpls').innerHTML = items.map((t) => `
    <li class="pcard" data-cat="${esc(t.cat)}">
      <div class="pcard__ph"><img src="/assets/demos/${esc(t.id)}-b.jpg" alt="" width="390" height="780" loading="lazy" decoding="async"><img class="b-s" src="/assets/demos/${esc(t.id)}-a.jpg" alt="" width="390" height="780" loading="lazy" decoding="async"></div>
      <p class="pcard__tag">${esc(t.cat)}${t.tierName && t.tier !== 'gratis' ? `<span class="pcard__tier">${esc(t.tierName)}</span>` : ''}</p>
      <h3>${esc(t.name)}</h3><p>${esc(t.desc)}</p>
      <a class="btn btn--ghost" href="/demo-${esc(t.id)}/" target="_blank" rel="noopener">Abrir demo<span class="sr"> de ${esc(t.name)} (se abre en otra pestaña)</span></a>
    </li>`).join('');
  document.querySelectorAll('#n-plantillas, #n-tpl').forEach((n) => { n.textContent = String(items.length); });
  const rail = $('#tpls'), more = $('#tpl-more'), LIM = 8;
  let cat = 'Todas', expanded = false;
  const apply = () => {
    let n = 0, shown = 0;
    rail.querySelectorAll('.pcard').forEach((c) => {
      const ok = cat === 'Todas' || c.dataset.cat === cat;
      if (ok) n++;
      const vis = ok && (cat !== 'Todas' || expanded || shown < LIM);
      c.hidden = !vis; if (vis) shown++;
    });
    $('#n-tpl').textContent = String(n);
    more.hidden = !(cat === 'Todas' && !expanded && n > LIM);
    if (!more.hidden) more.textContent = `Ver las ${n} plantillas`;
  };
  more.addEventListener('click', () => { expanded = true; apply(); });
  const openIO = new IntersectionObserver((es) => es.forEach((e) => e.target.classList.toggle('is-open', e.isIntersecting)), { threshold: .9 });
  if (!matchMedia('(hover: hover)').matches) rail.querySelectorAll('.pcard').forEach((c) => openIO.observe(c));
  apply();
  $('#filters').addEventListener('click', (e) => {
    const b = e.target.closest('.chip'); if (!b) return;
    document.querySelectorAll('.chip').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    cat = b.dataset.cat; apply();
  });
}

function faqSchema() {
  const items = [...document.querySelectorAll('#faq details')].map((d) => ({
    '@type': 'Question', name: d.querySelector('summary').textContent.trim(),
    acceptedAnswer: { '@type': 'Answer', text: d.querySelector('div').textContent.trim() },
  }));
  const s = document.createElement('script'); s.type = 'application/ld+json';
  s.textContent = JSON.stringify({ '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: items });
  document.head.appendChild(s);
}

let io;
function observe() {
  if (!io) io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }), { threshold: .12 });
  document.querySelectorAll('.rv:not(.in)').forEach((el) => io.observe(el));
}

// Envuelve cada palabra del h1 en <span class="w" style="--i:n"> (texto accesible vía aria-label).
function splitHero() {
  const h = $('.hero h1'); if (!h) return;
  h.setAttribute('aria-label', h.textContent.trim().replace(/\s+/g, ' '));
  let n = 0;
  const walk = (node) => [...node.childNodes].forEach((c) => {
    if (c.nodeType === 3) {
      const f = document.createDocumentFragment();
      c.textContent.split(/(\s+)/).forEach((t) => {
        if (!t) return;
        if (/^\s+$/.test(t)) { f.appendChild(document.createTextNode(' ')); return; }
        const s = document.createElement('span'); s.className = 'w'; s.style.setProperty('--i', n++); s.setAttribute('aria-hidden', 'true'); s.textContent = t; f.appendChild(s);
      });
      c.replaceWith(f);
    } else if (c.nodeType === 1) walk(c);
  });
  walk(h);
}

// Línea de progreso de los pasos y tilt 3D de tarjetas (solo con puntero fino).
function motion() {
  const steps = $('.steps');
  if (steps) new IntersectionObserver((es, o) => es.forEach((e) => { if (e.isIntersecting) { steps.classList.add('is-drawn'); o.disconnect(); } }), { threshold: .35 }).observe(steps);
  const grid = $('#tpls');
  if (grid && matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference)').matches) {
    grid.addEventListener('pointermove', (e) => {
      const c = e.target.closest('.pcard__ph'); if (!c) return;
      const r = c.getBoundingClientRect();
      c.style.setProperty('--ry', ((e.clientX - r.left) / r.width - .5) * 8 + 'deg');
      c.style.setProperty('--rx', (-((e.clientY - r.top) / r.height - .5)) * 8 + 'deg');
    });
    grid.addEventListener('pointerout', (e) => { const c = e.target.closest('.pcard__ph'); if (c) { c.style.removeProperty('--rx'); c.style.removeProperty('--ry'); } });
  }
}

function init() {
  splitHero(); motion();
  const applyTheme = (t) => {
    document.documentElement.dataset.theme = t;
    document.getElementById('tc')?.setAttribute('content', t === 'light' ? '#f4ede0' : '#1c1a15');
    document.querySelectorAll('.theme').forEach((b) => b.setAttribute('aria-label', t === 'light' ? 'Cambiar a modo oscuro' : 'Cambiar a modo claro'));
    try { localStorage.setItem('theme', t); } catch (e) { /* sin almacenamiento */ }
  };
  applyTheme(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark');
  document.querySelectorAll('.theme').forEach((b) => b.addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light')));
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const px = [...document.querySelectorAll('.blob')];
    const ph = [...document.querySelectorAll('.b--photo')];
    let tick = false;
    addEventListener('scroll', () => { if (tick) return; tick = true; requestAnimationFrame(() => { const y = scrollY; px.forEach((el, i) => { el.style.translate = `0 ${Math.round(y * (0.08 + i * 0.05))}px`; }); ph.forEach((el) => { const r = el.getBoundingClientRect(); const k = (r.top + r.height / 2 - innerHeight / 2) / innerHeight; el.style.backgroundPosition = `center ${Math.round(50 + Math.max(-1, Math.min(1, k)) * 22)}%`; }); tick = false; }); }, { passive: true });
  }
  const nav = $('#nav'), burger = $('#burger'), menu = $('#menu');
  const setMenu = (o) => { burger.setAttribute('aria-expanded', String(o)); burger.setAttribute('aria-label', o ? 'Cerrar menú' : 'Abrir menú'); menu.classList.toggle('is-open', o); };
  burger.addEventListener('click', () => setMenu(burger.getAttribute('aria-expanded') !== 'true'));
  menu.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && menu.classList.contains('is-open')) { setMenu(false); burger.focus(); } });
  addEventListener('scroll', () => nav.classList.toggle('is-stuck', scrollY > 8), { passive: true });
  // menú oculto no debe ser enfocable en móvil
  const mq = matchMedia('(max-width: 900px)');
  const inert = () => { menu.inert = mq.matches && !menu.classList.contains('is-open'); };
  new MutationObserver(inert).observe(menu, { attributes: true, attributeFilter: ['class'] });
  mq.addEventListener('change', inert); inert();

  const scene = $('#scene'), pause = $('#pause');
  pause.addEventListener('click', () => {
    const p = pause.getAttribute('aria-pressed') !== 'true';
    pause.setAttribute('aria-pressed', String(p)); scene.classList.toggle('is-paused', p);
    pause.textContent = p ? 'Reanudar animación' : 'Pausar animación';
  });
  $('#yr').textContent = new Date().getFullYear();

  renderTemplates();
  document.querySelectorAll('.steps li, .b, .faq details, .foot__giant').forEach((el) => el.classList.add('rv'));
  observe();
  faqSchema();
  renderPlans(FALLBACK); // pinta ya el respaldo; se reemplaza si la API responde
  loadPlans().then((d) => { if (d !== FALLBACK) renderPlans(d); });
  const cmp = $('#cmp-box'); if (matchMedia('(max-width: 640px)').matches) cmp.open = false;
}
init();

/* Ocasiones: tarjetas que se abren */
(function () {
  const box = document.getElementById('occ'); if (!box) return;
  const cs = [...box.querySelectorAll('.occ__c')];
  const on = (c) => cs.forEach((x) => x.classList.toggle('is-on', x === c));
  cs.forEach((c) => {
    c.addEventListener('mouseenter', () => { if (matchMedia('(hover:hover)').matches) on(c); });
    c.addEventListener('focus', () => on(c));
    c.addEventListener('click', (e) => { if (!c.classList.contains('is-on')) { e.preventDefault(); on(c); } });
  });
})();

/* Contadores */
(function () {
  const els = document.querySelectorAll('[data-count]'); if (!els.length) return;
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const run = (el) => {
    const to = +el.dataset.count; if (still || !to) { el.textContent = to; return; }
    const t0 = performance.now(), d = 1200;
    const f = (t) => { const p = Math.min(1, (t - t0) / d); el.textContent = Math.round(to * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(f); };
    el.textContent = 0; requestAnimationFrame(f);
  };
  const io2 = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { run(e.target); io2.unobserve(e.target); } }), { threshold: .6 });
  els.forEach((el) => io2.observe(el));
})();
