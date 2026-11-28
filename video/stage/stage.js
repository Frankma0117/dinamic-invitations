// Escenario del video del evento. Lo maneja el render: window.load(spec) -> window.ready -> window.stageAt(t) (determinista).
// Escenas (spec.scenes, segun el tipo de evento; sin spec.scenes se usa el orden clasico): cover, photo (hasta 8, fundido lento),
// date (cuenta regresiva + lugar y hora), countdown, details (lugar y hora), program (itinerario), dress (vestimenta)
// y closing con el sobre (la mascota, siempre quieta).
// Modo publicidad (spec.promo, ver video/promo): hook (portada con el sobre), phone (captura real en un celular con recuadros
// que señalan cada parte + subtitulo) y outro (cierre con la direccion). La mascota solo mueve la boca y el sello al hablar.
(() => {
  const FADE = 1.3;            // fundido entre escenas
  const PHOTO_SECONDS = 5.5;
  const ICONS = {
    calendar: '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    pin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    shirt: '<path d="M20.38 3.46 16 2a4 4 0 0 1-8 0L3.62 3.46a2 2 0 0 0-1.34 2.23l.58 3.47a1 1 0 0 0 .99.84H6v10c0 1.1.9 2 2 2h8a2 2 0 0 0 2-2V10h2.15a1 1 0 0 0 .99-.84l.58-3.47a2 2 0 0 0-1.34-2.23z"/>',
    list: '<path d="M3 5h.01"/><path d="M3 12h.01"/><path d="M3 19h.01"/><path d="M8 5h13"/><path d="M8 12h13"/><path d="M8 19h13"/>',
    heart: '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
  };

  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const ease = x => 1 - Math.pow(1 - clamp(x), 3);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const icon = name => { const s = el('span', 'ic'); s.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`; return s; };

  function shade(hex, k) {              // k < 0 oscurece, k > 0 aclara
    const m = /^#([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return hex;
    const c = [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16));
    return '#' + c.map(v => Math.round(k < 0 ? v * (1 + k) : v + (255 - v) * k).toString(16).padStart(2, '0')).join('');
  }

  // Envuelve un nodo en un bloque que aparece despacio (opacidad + subida corta) en `at` segundos de la escena.
  function reveal(scene, node, at, dur = 1.5, rise = 26) {
    scene.reveals.push({ node, at, dur, rise });
    node.style.opacity = '0';
    return node;
  }

  function fit(node, maxLines, start, min = 44) {
    let size = start;
    node.style.fontSize = size + 'px';
    while (size > min && (node.offsetHeight > size * 1.25 * maxLines || node.scrollWidth > node.clientWidth + 1)) {
      size -= 4;
      node.style.fontSize = size + 'px';
    }
  }

  function envelopeSvg(th, talk = false) {
    const flap = shade(th.envelope, th.dark ? 0.12 : -0.08), inner = shade(th.envelope, th.dark ? -0.2 : -0.16);
    const wrap = el('div');
    wrap.innerHTML = `<svg class="env" viewBox="0 0 240 180" role="img" aria-label="El sobre de la invitación">
      <rect x="6" y="14" width="228" height="156" rx="14" fill="${inner}"/>
      <path d="M6 30 120 110 234 30V158a12 12 0 0 1-12 12H18a12 12 0 0 1-12-12Z" fill="${th.envelope}"/>
      <path d="M6 28a14 14 0 0 1 14-14h200a14 14 0 0 1 14 14L120 112Z" fill="${flap}"/>
      <circle cx="120" cy="104" r="26" fill="${th.seal}"/>
      <g transform="translate(106 90) scale(1.17)" fill="${th.sealInk}" stroke="${th.sealInk}" stroke-width="1.2" stroke-linejoin="round">${ICONS.heart}</g>
      ${talk ? `<ellipse class="mouth" cx="120" cy="146" rx="13" ry="2" fill="${shade(th.envelope, -0.62)}"/>` : ''}
    </svg>`;
    return wrap.firstElementChild;
  }

  const S = { scenes: [], total: 0, posterAt: 1, root: null, speech: [], mascots: [], mini: null };

  // Mascota que habla: solo se mueven la boca y el sello (sin rebotes). S.speech = [[desde, hasta]] en segundos absolutos.
  const mouthAt = t => {
    for (const [a, b] of S.speech) {
      if (t >= a && t <= b) {
        const edge = clamp(Math.min(t - a, b - t) / 0.12);
        return edge * (0.55 + 0.45 * Math.sin(t * 19)) * (0.65 + 0.35 * Math.sin(t * 7.3 + 1));
      }
    }
    return 0;
  };
  // Mascota de Invit (sobre con sello): mismo dibujo que web/assets/invit-mascot.svg, sin ids (se repite en varias escenas).
  const MASCOT_SVG = `<svg class="env" viewBox="0 0 200 180" role="img" aria-label="Invit, la mascota: un sobre con sello">
  <ellipse cx="100" cy="166" rx="62" ry="6" fill="#1c1a15" opacity=".13"/>
  <path d="M20 44Q21 37 29 37L171 35Q180 35 181 43L183 139Q183 147 175 148L26 150Q18 150 17 142Z" fill="#efe3c9" stroke="#1c1a15" stroke-width="4" stroke-linejoin="round"/>
  <path d="M21 146L84 100M179 146L116 100" fill="none" stroke="#1c1a15" stroke-width="2.5" stroke-linecap="round" opacity=".5"/>
  <path d="M22 40L97 106Q100 108 103 106L179 38Q100 27 22 40Z" fill="#f7eed9" stroke="#1c1a15" stroke-width="4" stroke-linejoin="round"/>
  <g class="eyes" fill="#1c1a15">
    <ellipse class="eye" cx="80" cy="64" rx="5" ry="6"/><ellipse class="eye" cx="120" cy="64" rx="5" ry="6"/>
    <circle cx="81.8" cy="61.8" r="1.7" fill="#f7eed9"/><circle cx="121.8" cy="61.8" r="1.7" fill="#f7eed9"/>
  </g>
  <g class="seal">
    <path d="M96.9 79.6Q100.0 78.0 103.1 79.5Q106.2 81.0 109.4 81.5Q112.7 82.0 114.7 84.6Q116.8 87.2 119.7 89.1Q122.6 90.9 122.4 94.5Q122.1 98.1 124.4 101.0Q126.6 104.0 124.5 107.0Q122.4 110.0 122.3 113.4Q122.3 116.9 119.6 118.9Q116.9 120.9 114.8 123.5Q112.7 126.0 109.4 126.4Q106.1 126.7 103.0 128.6Q100.0 130.4 97.0 128.2Q94.1 126.0 90.4 126.5Q86.8 126.9 85.1 123.7Q83.4 120.6 80.7 118.7Q77.9 116.7 77.4 113.5Q76.8 110.2 75.6 107.1Q74.3 104.0 75.9 101.0Q77.6 98.0 77.3 94.3Q77.0 90.7 80.4 89.3Q83.8 87.8 85.4 84.6Q86.9 81.3 90.4 81.2Q93.9 81.1 96.9 79.6Z" fill="#c8643c" stroke="#1c1a15" stroke-width="3.5" stroke-linejoin="round"/>
    <circle cx="100" cy="104" r="17" fill="none" stroke="#9c4424" stroke-width="2"/>
    <path d="M92.5 95h15v4h-5.3v10h5.3v4h-15v-4h5.3V99h-5.3z" fill="#f7eed9"/>
  </g>
  <g class="mouth">
    <path class="m-closed" d="M89 135Q100 142 111 135" fill="none" stroke="#1c1a15" stroke-width="3.5" stroke-linecap="round"/>
    <ellipse class="m-open" cx="100" cy="137" rx="9" ry="7" fill="#5a1f12" stroke="#1c1a15" stroke-width="3" opacity="0"/>
  </g>
  <path d="M164 8l3.2 8.2 8.2 3.2-8.2 3.2L164 31l-3.2-8.4-8.2-3.2 8.2-3.2z" fill="#d9a441" stroke="#1c1a15" stroke-width="2.5" stroke-linejoin="round"/>
  <path d="M40 14l1.8 4.6 4.6 1.8-4.6 1.8L40 27l-1.8-4.8-4.6-1.8 4.6-1.8z" fill="#d9a441" stroke="#1c1a15" stroke-width="2" stroke-linejoin="round"/>
</svg>`;
  function mascot(th, width) {
    const wrap = el('div');
    wrap.innerHTML = MASCOT_SVG;
    const svg = wrap.firstElementChild;
    svg.style.width = width + 'px';
    svg.style.filter = 'drop-shadow(0 10px 16px rgba(28,26,21,.22))';
    S.mascots.push({ closed: svg.querySelector('.m-closed'), open: svg.querySelector('.m-open'), seal: svg.querySelector('.seal') });
    return svg;
  }

  function addScene(cls, build) {
    const scene = { node: el('section', 'scene ' + (cls || '')), reveals: [], kb: null, start: 0, end: 0 };
    build(scene);
    S.root.appendChild(scene.node);
    S.scenes.push(scene);
    return scene;
  }

  function cover(spec, land) {
    return addScene('', sc => {
      const col = el('div', 'col');
      sc.node.appendChild(col);
      if (spec.pretitle) col.appendChild(reveal(sc, el('div', 'pre', spec.pretitle), 0.6));
      const ttl = el('div', 'ttl', spec.title); col.appendChild(reveal(sc, ttl, 1.2, 1.8));
      if (spec.names) { const n = el('div', 'nam', spec.names); col.appendChild(reveal(sc, n, 2.2, 1.8)); sc.names = n; }
      const rule = el('div', 'rule'); rule.append(el('i'), el('b'), el('i')); col.appendChild(reveal(sc, rule, 3.2, 1.2, 0));
      const when = [spec.when, spec.time].filter(Boolean).join(' · ');
      if (when) { const r = el('div', 'row'); r.append(icon('calendar'), el('span', '', when)); col.appendChild(reveal(sc, r, 3.8)); }
      if (spec.venue) { const r = el('div', 'row'); r.append(icon('pin'), el('span', '', spec.venue)); col.appendChild(reveal(sc, r, 4.6)); }
      sc.fits = () => { fit(ttl, 3, land ? 120 : 148, 60); if (sc.names) fit(sc.names, 2, land ? 120 : 150, 60); };
    });
  }

  function photo(spec, p, land) {
    return addScene('', sc => {
      const bg = el('div', 'bg-blur');
      bg.style.backgroundImage = `url("${p.url}")`;
      const frame = el('div', 'frame');
      frame.style.width = (land ? 1240 : 900) + 'px';
      frame.style.height = (land ? 900 : 1260) + 'px';
      const shot = el('div', 'shot'), img = el('img'); img.src = p.url; img.alt = p.caption || '';
      shot.appendChild(img);
      frame.appendChild(shot);
      if (p.caption) frame.appendChild(el('div', 'cap', p.caption));
      sc.node.append(bg, frame);
      sc.kb = img;
      if (p.clip) sc.clip = { img, base: p.clip.base, frames: p.clip.frames, fps: p.clip.fps || 25, cur: 0 };   // modo IA: cuadros del clip animado
      sc.frame = reveal(sc, frame, 0.3, 1.6, 30);
    });
  }

  // mode: 'all' = cuenta regresiva + datos (escena "date"), 'count' = solo cuenta regresiva, 'details' = solo lugar y hora.
  function dateScene(spec, mode = 'all') {
    const d = spec.days_left;
    const showCount = mode !== 'details' && d != null, showRows = mode !== 'count';
    if (mode === 'count' && d == null) return null;
    if (showRows && !spec.when && !spec.time && !spec.venue && !showCount) return null;
    return addScene('', sc => {
      const col = el('div', 'col');
      sc.node.appendChild(col);
      if (showCount) {
        if (d === 0) { col.appendChild(reveal(sc, el('div', 'ttl count-t', '¡Hoy es el gran día!'), 0.6)); }
        else {
          col.appendChild(reveal(sc, el('div', 'pre', d === 1 ? 'Falta' : 'Faltan'), 0.6));
          col.appendChild(reveal(sc, el('div', 'count-n', String(d)), 1.2, 1.8));
          col.appendChild(reveal(sc, el('div', 'count-t', d === 1 ? 'día' : 'días'), 2.0));
        }
        if (showRows) { const rule = el('div', 'rule'); rule.append(el('i'), el('b'), el('i')); col.appendChild(reveal(sc, rule, 2.6, 1.2, 0)); }
      } else if (showRows) {
        col.appendChild(reveal(sc, el('div', 'nam', 'Te esperamos'), 0.6, 1.8));
        sc.fits = () => fit(col.firstElementChild, 1, 140, 60);
      }
      let at = showCount ? 3.0 : 1.8;
      const row = (name, main, sub) => {
        const r = el('div', 'row'), t = el('span');
        t.appendChild(document.createTextNode(main));
        if (sub) t.appendChild(el('small', '', sub));
        r.append(icon(name), t);
        col.appendChild(reveal(sc, r, at)); at += 0.8;
      };
      if (showRows) {
        if (spec.when) row('calendar', spec.when);
        if (spec.time) row('clock', spec.time);
        if (spec.venue) row('pin', spec.venue, spec.address);
      }
    });
  }

  function programScene(spec) {
    const items = (spec.program || []).slice(0, 6);
    if (!items.length) return null;
    return addScene('', sc => {
      const col = el('div', 'col');
      sc.node.appendChild(col);
      col.appendChild(reveal(sc, icon('list'), 0.4, 1.4, 0));
      const ttl = el('div', 'nam', 'Programa');
      col.appendChild(reveal(sc, ttl, 0.9, 1.8));
      const rule = el('div', 'rule'); rule.append(el('i'), el('b'), el('i')); col.appendChild(reveal(sc, rule, 1.6, 1.2, 0));
      const list = el('div', 'prog');
      items.forEach((it, i) => {
        const r = el('div', 'prog-row');
        r.append(el('span', 'prog-t', it.time || ''), el('span', 'prog-n', it.title));
        list.appendChild(reveal(sc, r, 2.2 + i * 0.7));
      });
      col.appendChild(list);
      sc.fits = () => fit(ttl, 1, 140, 60);
    });
  }

  function dressScene(spec) {
    const d = spec.dress || {};
    const colors = (d.colors || []).slice(0, 6);
    if (!d.text && !colors.length) return null;
    return addScene('', sc => {
      const col = el('div', 'col');
      sc.node.appendChild(col);
      col.appendChild(reveal(sc, icon('shirt'), 0.4, 1.4, 0));
      const ttl = el('div', 'nam', 'Vestimenta');
      col.appendChild(reveal(sc, ttl, 0.9, 1.8));
      const rule = el('div', 'rule'); rule.append(el('i'), el('b'), el('i')); col.appendChild(reveal(sc, rule, 1.6, 1.2, 0));
      if (d.text) col.appendChild(reveal(sc, el('div', 'note', d.text), 2.2));
      if (colors.length) {
        const sw = el('div', 'swatches');
        colors.forEach(c => { const i = el('i'); i.style.background = c; sw.appendChild(i); });
        col.appendChild(reveal(sc, sw, 3.0));
      }
      sc.fits = () => fit(ttl, 1, 140, 60);
    });
  }

  function closing(spec) {
    return addScene('', sc => {
      const col = el('div', 'col');
      col.style.gap = '44px';
      sc.node.appendChild(col);
      col.appendChild(reveal(sc, envelopeSvg(spec.theme), 0.5, 1.8, 0));
      if (spec.closing) { const n = el('div', 'note', spec.closing); col.appendChild(reveal(sc, n, 1.6)); }
      if (spec.signature) { const g = el('div', 'sig', spec.signature); col.appendChild(reveal(sc, g, 2.4)); sc.fits = () => fit(g, 2, 110, 56); }
      if (spec.brand) col.appendChild(reveal(sc, el('div', 'brand', 'Hecho con Invit'), 3.2, 1.4, 10));
    });
  }

  // ---------- modo publicidad ----------
  function subtitle(sc, def, light) {
    const n = el('div', 'p-sub' + (light ? ' light' : ''), def.sub || '');
    sc.node.appendChild(reveal(sc, n, def.lead || 0.6, 1.0, 14));
    return n;
  }

  function hook(spec, def) {
    return addScene('p-green', sc => {
      const col = el('div', 'p-center');
      sc.node.appendChild(col);
      col.appendChild(reveal(sc, mascot(spec.theme, 560), 0.3, 1.4, 0));
      const t = el('div', 'p-hook');
      t.append(document.createTextNode(def.title + ' '), el('em', '', def.accent || ''));
      col.appendChild(reveal(sc, t, 0.9, 1.6));
      sc.big = true;
      const s = subtitle(sc, def, true);
      sc.fits = () => fit(s, 3, 68, 46);
    });
  }

  function outro(spec, def) {
    return addScene('p-green', sc => {
      const col = el('div', 'p-center');
      sc.node.appendChild(col);
      col.appendChild(reveal(sc, mascot(spec.theme, 440), 0.3, 1.4, 0));
      col.appendChild(reveal(sc, el('div', 'p-hook small', def.title), 0.8, 1.6));
      col.appendChild(reveal(sc, el('div', 'p-url', def.url), 1.6, 1.4));
      sc.big = true;
      const s = subtitle(sc, def, true);
      sc.fits = () => fit(s, 3, 68, 46);
    });
  }

  // Celular con una captura real; cada recuadro {box:[x,y,w,h] en fracciones de la captura, label} es solo contorno (no tapa el
  // texto) y su rotulo va en el costado libre con una linea hasta el recuadro.
  const SCREEN_W = 540, SCREEN_H = Math.round(540 * 844 / 390), BEZEL = 14, PH_TOP = 300;
  function phone(spec, def) {
    return addScene('', sc => {
      const right = def.side !== 'l';
      const left = right ? 1080 - (SCREEN_W + 2 * BEZEL) - 48 : 48;
      sc.node.appendChild(reveal(sc, el('div', 'p-kick', def.kicker || ''), 0.2, 1.2, 12));
      const ph = el('div', 'p-phone');
      ph.style.cssText = `left:${left}px;top:${PH_TOP}px;width:${SCREEN_W + 2 * BEZEL}px;height:${SCREEN_H + 2 * BEZEL}px`;
      const img = el('img'); img.src = '/f/' + def.shot; img.alt = '';
      ph.appendChild(img);
      sc.node.appendChild(reveal(sc, ph, 0.2, 1.2, 30));
      const sx = left + BEZEL, sy = PH_TOP + BEZEL;
      const gx0 = right ? 48 : left + SCREEN_W + 2 * BEZEL + 36, gw = right ? left - 48 - 36 : 1080 - gx0 - 48;
      const chips = [];
      (def.callouts || []).forEach((c, i) => {
        const [bx, by, bw, bh] = c.box, pad = 8, at = (def.lead || 0.6) + 0.9 + i * 1.3;
        const rect = el('div', 'p-box');
        rect.style.cssText = `left:${sx + bx * SCREEN_W - pad}px;top:${sy + by * SCREEN_H - pad}px;width:${bw * SCREEN_W + 2 * pad}px;height:${bh * SCREEN_H + 2 * pad}px`;
        sc.node.appendChild(reveal(sc, rect, at, 0.9, 0));
        const chip = el('div', 'p-chip', c.label);
        chip.style.cssText = `left:${gx0}px;width:${gw}px`;
        sc.node.appendChild(reveal(sc, chip, at + 0.2, 0.9, 10));
        chips.push({ chip, cy: sy + (by + bh / 2) * SCREEN_H, tx: right ? sx + bx * SCREEN_W - pad : sx + (bx + bw) * SCREEN_W + pad, at });
      });
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('class', 'p-lines'); svg.setAttribute('viewBox', '0 0 1080 1920');
      sc.node.appendChild(svg);
      const s = subtitle(sc, def, false);
      sc.fits = () => {
        fit(s, 3, 68, 46);
        let floor = PH_TOP;
        chips.sort((a, b) => a.cy - b.cy).forEach(k => {
          const h = k.chip.offsetHeight;
          const top = Math.max(floor, Math.min(k.cy - h / 2, PH_TOP + SCREEN_H + 2 * BEZEL - h));
          k.chip.style.top = top + 'px';
          floor = top + h + 28;
          const x1 = right ? gx0 + gw : gx0, y1 = top + h / 2;
          const ln = document.createElementNS('http://www.w3.org/2000/svg', 'g');
          ln.innerHTML = `<line x1="${x1}" y1="${y1}" x2="${k.tx}" y2="${k.cy}" stroke="${spec.promo.accent}" stroke-width="5" stroke-linecap="round"/><circle cx="${k.tx}" cy="${k.cy}" r="9" fill="${spec.promo.accent}"/>`;
          ln.style.opacity = '0';
          svg.appendChild(ln);
          sc.reveals.push({ node: ln, at: k.at + 0.3, dur: 0.8, rise: 0 });
        });
      };
    });
  }

  function loadImage(url) {
    return new Promise(res => {
      const i = new Image();
      i.onload = () => res(true);
      i.onerror = () => res(false);
      i.src = url;
    });
  }

  window.ready = false;
  window.load = async spec => {
    const w = window.innerWidth, land = w > window.innerHeight, th = spec.theme;
    const root = document.getElementById('stage');
    root.innerHTML = '';
    S.root = root; S.scenes = []; S.speech = []; S.mascots = []; S.mini = null;
    const vars = {
      '--bg': th.bg, '--paper': th.paper, '--ink': th.ink, '--primary': th.primary,
      '--muted': `color-mix(in srgb, ${th.ink} 68%, ${th.bg})`, '--colw': (land ? 1500 : 940) + 'px', '--dim': th.dark ? 0.45 : 0.8,
    };
    for (const [k, v] of Object.entries(vars)) root.style.setProperty(k, v);

    await Promise.all([document.fonts.load('600 60px Title'), document.fonts.load('60px Script')]);
    const photos = [];                       // alineadas con spec.photos; null = esa foto no cargó
    for (const p of spec.photos || []) {
      const url = '/f/' + p.src;
      const c = p.clip && /^[a-f0-9]+\/\d$/.test(p.clip.base || '') && p.clip.frames > 1 ? p.clip : null;
      photos.push((await loadImage(url)) ? { url, caption: p.caption || '', clip: c } : null);
    }

    for (const d of spec.promo ? spec.scenes || [] : []) {
      if (d.kind === 'phone' && !(await loadImage('/f/' + d.shot))) throw new Error('Falta la captura ' + d.shot);
    }
    const hasDate = !!(spec.when || spec.venue || spec.days_left != null);
    const plan = Array.isArray(spec.scenes) && spec.scenes.length ? spec.scenes : [
      { kind: 'cover' }, ...photos.map((_, i) => ({ kind: 'photo', photo: i })), ...(hasDate ? [{ kind: 'date' }] : []), { kind: 'closing' }];
    for (const def of plan) {
      let sc = null, idx = 0;
      if (def.kind === 'cover') sc = cover(spec, land);
      else if (def.kind === 'photo') { idx = def.photo || 0; const p = photos[idx]; if (p) sc = photo(spec, p, land); }
      else if (def.kind === 'date') sc = dateScene(spec, 'all');
      else if (def.kind === 'countdown') sc = dateScene(spec, 'count');
      else if (def.kind === 'details') sc = dateScene(spec, 'details');
      else if (def.kind === 'program') sc = programScene(spec);
      else if (def.kind === 'dress') sc = dressScene(spec);
      else if (def.kind === 'closing') sc = closing(spec);
      else if (spec.promo && def.kind === 'hook') sc = hook(spec, def);
      else if (spec.promo && def.kind === 'phone') sc = phone(spec, def);
      else if (spec.promo && def.kind === 'outro') sc = outro(spec, def);
      if (sc) { sc.lead = Number(def.lead) || 0; sc.speak = Number(def.speak) || 0; sc.needs = Number(def.need) || 0; }
      if (sc) { sc.kind = def.kind; sc.role = def.role || ''; sc.idx = idx; sc.base = Number(def.seconds) > 0 ? Number(def.seconds) : 0; }
    }

    // Tiempos: cada escena se solapa FADE con la anterior; la portada y el cierre se quedan un poco más.
    // Con voz narrada, spec.timing trae lo que necesita cada frase (arranque + frase + aire) y la escena se alarga si hace falta.
    const need = sc => {
      if (sc.needs > 0) return sc.needs + FADE;
      const tm = spec.timing;
      if (!tm) return 0;
      const v = sc.kind === 'photo' ? (tm.photo && tm.photo.length ? tm.photo[sc.idx % tm.photo.length] : 0) : tm[sc.kind];
      return v > 0 ? v + FADE : 0;
    };
    let t = 0;
    S.scenes.forEach((sc, i) => {
      const dur = Math.max(sc.base || (i === 0 ? 8.5 : i === S.scenes.length - 1 ? 8 : sc.kb ? PHOTO_SECONDS : 8), need(sc));
      sc.start = t; sc.end = t + dur;
      t = sc.end - FADE;
    });
    S.total = S.scenes[S.scenes.length - 1].end;
    S.posterAt = Number(spec.poster_at) > 0 ? Number(spec.poster_at) : 5.5;
    S.scenes.forEach(sc => { if (sc.speak > 0) S.speech.push([sc.start + sc.lead, sc.start + sc.lead + sc.speak]); });
    if (spec.promo) {                      // mascota pequeña fija; solo la boca y el sello se mueven al hablar
      const m = el('div', 'p-mini'); m.appendChild(mascot(th, 210)); root.appendChild(m); S.mini = m;
      for (const [k, v] of Object.entries({ '--accent': spec.promo.accent })) root.style.setProperty(k, v);
    }
    window.total = S.total;
    window.sceneList = S.scenes.map(sc => ({ kind: sc.kind, role: sc.role || '', idx: sc.idx || 0, start: sc.start, end: sc.end }));
    window.posterAt = S.posterAt;
    S.scenes.forEach(sc => { sc.node.style.visibility = 'visible'; sc.node.style.opacity = '1'; sc.fits && sc.fits(); });
    window.stageAt(0);
    window.ready = true;
  };

  window.stageAt = t => {
    const last = S.scenes.length - 1, pending = [];
    let big = 0;
    S.scenes.forEach((sc, i) => {
      const inn = i === 0 ? ease(t / 0.9) : clamp((t - sc.start) / FADE);
      const out = i === last ? 1 : clamp((sc.end - t) / FADE);
      const o = Math.min(inn, out);
      sc.node.style.opacity = String(o);
      sc.node.style.visibility = o > 0 ? 'visible' : 'hidden';
      if (sc.big) big = Math.max(big, o);
      if (o <= 0) return;
      const local = t - sc.start;
      for (const r of sc.reveals) {
        const k = ease((local - r.at) / r.dur);
        r.node.style.opacity = String(k);
        r.node.style.transform = r.rise ? `translateY(${((1 - k) * r.rise).toFixed(2)}px)` : 'none';
      }
      if (sc.clip) {
        // Clip de IA: el cuadro sale del segundo local (sin zoom extra); el último cuadro se mantiene si la escena dura más.
        const c = sc.clip, n = Math.min(c.frames, Math.max(1, Math.floor(Math.max(0, local) * c.fps) + 1));
        if (n !== c.cur) { c.cur = n; c.img.src = `/clip/${c.base}/${n}`; }
        pending.push(c.img.decode().catch(() => {}));
      } else if (sc.kb) sc.kb.style.transform = `scale(${(1 + 0.07 * clamp(local / (sc.end - sc.start))).toFixed(4)})`;
    });
    if (S.mini) S.mini.style.opacity = String(clamp(1 - big));
    const v = mouthAt(t);
    S.mascots.forEach(m => {
      const talking = v > 0.06;
      m.closed.setAttribute('opacity', talking ? '0' : '1');
      m.open.setAttribute('opacity', talking ? '1' : '0');
      m.open.setAttribute('ry', (1.5 + 8 * v).toFixed(2));
      m.seal.style.transformOrigin = '100px 104px';
      m.seal.style.transform = `scale(${(1 + 0.05 * v).toFixed(3)})`;
    });
    return Promise.all(pending).then(() => undefined);
  };
})();
