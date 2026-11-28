// Guest page. Reads its invitation from the server (/api/i/<event>) — or, inside the editor's preview, the config the
// editor sends. Who is the guest: the page /<event>/<guest>/ (meta "guest-slug"), or ?para=Name for anyone not on the list.
import { loadConfig, normalize, forGuest, introMedia, fixSlugs } from './config.js';
import { applyTheme } from './themes.js';
import { renderInvitation } from './render.js';
import { playOpening, playIntroMedia, prepareIntroVideo } from './opening.js';
import { startParticles, startReveal, startAutoVideos, startCountdown, createMusic } from './fx.js';
import { h, videoEmbed, reducedMotion } from './util.js';
import * as sfx from './sfx.js';

const params = new URLSearchParams(location.search);
const PREVIEW = params.has('preview');
const app = document.getElementById('app');
let cleanups = [];
let music = null;
let opened = false;

function whoIsGuest(cfg, override) {
  const slug = override?.slug ?? (document.querySelector('meta[name="guest-slug"]')?.content || '');
  const g = slug && (cfg.guests || []).find(x => x.slug === slug);
  if (g) return { guest: g, name: g.name || '' };
  const name = override?.name ?? params.get(cfg.guest.param || 'para') ?? '';
  return { guest: null, name: name.trim().slice(0, 60) };
}

function confettiBurst(colors) {
  if (!window.confetti || reducedMotion()) return;
  const opts = { particleCount: 90, spread: 75, startVelocity: 42, colors: [...colors, '#ffffff'], zIndex: 60, disableForReducedMotion: true };
  window.confetti({ ...opts, origin: { x: .2, y: .7 }, angle: 60 });
  window.confetti({ ...opts, origin: { x: .8, y: .7 }, angle: 120 });
}

function goToAlbum() {
  const go = () => document.getElementById('s-album')?.scrollIntoView({ block: 'start', behavior: 'auto' });
  requestAnimationFrame(() => requestAnimationFrame(go));
  setTimeout(go, 700);                       // the images above finish loading and move the page
}

function render(raw, { replay = false, as } = {}) {
  cleanups.forEach(fn => fn()); cleanups = [];
  music?.destroy(); music = null;

  const base = normalize(raw);
  base.guests = fixSlugs(base.guests || []);
  const { guest, name } = whoIsGuest(base, as);
  const cfg = forGuest(base, guest);
  const theme = applyTheme(cfg.theme);

  sfx.configure(cfg.sounds);
  const sound = name => sfx.play(name);
  music = createMusic(cfg.music);
  const ctx = { guest: name, seats: Number(guest?.seats) || 0, decor: theme.decor, music,
    preview: PREVIEW, slug: document.querySelector('meta[name="event"]')?.content || '',
    guestSlug: guest?.slug || document.querySelector('meta[name="guest-slug"]')?.content || '', brand: !!raw?._plan?.brand,
    video: raw?._video || null };
  app.replaceChildren(renderInvitation(cfg, ctx));
  window.scrollTo(0, 0);

  const colors = [theme.primary, theme.secondary];
  cleanups.push(startParticles(theme.particles, colors));
  cleanups.push(startCountdown(app, cfg));

  let shown = false;
  const showCard = () => {
    if (shown) return;
    shown = true;
    document.documentElement.classList.add('opened');
    cleanups.push(startReveal(app, () => sound('page')), startAutoVideos(app));
  };
  // QR del álbum (?album=1): sin sobre ni video, directo a la sección del álbum (si no está habilitado, todo normal).
  const direct = !PREVIEW && params.get('album') === '1' && !!cfg.album?.enabled;
  const iv = direct ? null : introMedia(cfg);
  let ivEl = null;
  // Music + an invitation video: by default the music plays and the video is silent (a designed card); or the video's own sound.
  const musicWithVideo = !!music && iv?.kind === 'video' && cfg.music.duringVideo !== 'video';
  const afterOpen = () => {
    opened = true;
    if (cfg.opening.confetti && !direct) confettiBurst(colors);
    if (iv) {
      if (iv.kind === 'video' && !musicWithVideo) music?.pause();
      const close = playIntroMedia(iv, { videoEmbed, el: ivEl, decor: theme.decor, sound, silent: musicWithVideo,
        onEnd: () => { if (iv.kind === 'video' && !musicWithVideo) music?.play(); music?.show(); showCard(); } });
      cleanups.push(close);
    } else showCard();
  };

  if (opened && !replay) { music?.show(); showCard(); return; }
  document.documentElement.classList.remove('opened');
  if (direct || cfg.opening.style === 'none') {
    // No tap means no audio yet: the music starts with the first touch anywhere.
    if (music) {
      music.show();
      const first = () => { sfx.init(); music?.play(); };
      addEventListener('pointerdown', first, { once: true });
      cleanups.push(() => removeEventListener('pointerdown', first));
    }
    afterOpen();
    if (direct) goToAlbum();
    return;
  }
  cleanups.push(playOpening(cfg, {
    guest: name, decor: theme.decor, sound,
    onTap: () => {
      sfx.init();
      if (iv?.kind === 'video') {
        ivEl = prepareIntroVideo(iv);
        if (musicWithVideo) { ivEl && (ivEl.muted = true); music.play(); } else music?.prime();
      } else music?.play();
    },
    onReveal: () => { if (!iv) showCard(); },
    onDone: afterOpen,
  }));
}

function showError(msg) {
  app.replaceChildren(h('main', { class: 'invite' }, h('article', { class: 'card' }, h('p', { class: 'center' }, msg))));
}

async function boot() {
  if (PREVIEW) {
    // Live preview inside the editor: same origin only.
    addEventListener('message', e => {
      if (e.origin !== location.origin || e.data?.type !== 'config') return;
      if (e.data.replay) opened = false;
      render(e.data.config, { replay: e.data.replay, as: e.data.as });
    });
    parent.postMessage({ type: 'preview-ready' }, location.origin);
    return;
  }
  try {
    const event = document.querySelector('meta[name="event"]')?.content;
    if (!event) throw new Error('Página sin invitación');
    render(await loadConfig(`/api/i/${encodeURIComponent(event)}`));
  } catch (err) {
    console.error(err);
    showError('No se pudo cargar la invitación. Revisa tu conexión e inténtalo de nuevo.');
  }
}

boot();
