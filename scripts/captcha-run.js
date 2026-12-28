// Captcha run. Click the pixel cursor and jump over captchas. No dependencies, no network, nothing is stored but the best score.
// captchaRun(svg) opens the game from where the cursor stands. captchaRun.attach(svg, area, options) makes the area a button.
// options.onOpen: called each time the game opens. options.white: the cursor stays white in dark mode, for pages that draw it so.
(() => {
  'use strict';
  const INK = 'M0 0h2v1h-2zM0 1h1v1h-1zM2 1h1v1h-1zM0 2h1v1h-1zM3 2h1v1h-1zM0 3h1v1h-1zM4 3h1v1h-1zM0 4h1v1h-1zM5 4h1v1h-1zM0 5h1v1h-1zM6 5h1v1h-1zM0 6h1v1h-1zM7 6h1v1h-1zM0 7h1v1h-1zM8 7h1v1h-1zM0 8h1v1h-1zM9 8h1v1h-1zM0 9h1v1h-1zM10 9h1v1h-1zM0 10h1v1h-1zM11 10h1v1h-1zM0 11h1v1h-1zM12 11h1v1h-1zM0 12h1v1h-1zM13 12h1v1h-1zM0 13h1v1h-1zM9 13h6v1h-6zM0 14h1v1h-1zM9 14h1v1h-1zM0 15h10v1h-10z';
  const FILL = 'M1 1h1v1h-1zM1 2h2v1h-2zM1 3h3v1h-3zM1 4h4v1h-4zM1 5h5v1h-5zM1 6h6v1h-6zM1 7h7v1h-7zM1 8h8v1h-8zM1 9h9v1h-9zM1 10h10v1h-10zM1 11h11v1h-11zM1 12h12v1h-12zM1 13h8v1h-8zM1 14h8v1h-8z';
  const FONT = { A: '757 75', H: '55755', U: '55557', M: '57755', N: '65555', R: '65655', O: '75557', B: '65656', T: '72222', '?': '71202', W: '55775', 7: '71122', K: '55655', X: '55255', 4: '55711', Q: '75573', 2: '71747', '+': '02720', 1: '26227' };
  FONT.A = '75755';
  const THEMES = {
    light: { bg: '#f6f2ea', card: '#fffcf6', ink: '#1e1915', soft: '#d9d1c3', hill: ['#efe3d2', '#ecdcc6'], white: '#ffffff', mute: '#6b6f76' },
    dark: { bg: '#08090a', card: '#17181a', ink: '#f7f8f8', soft: '#3a3c40', hill: ['#121315', '#17181a'], white: '#0f1011', mute: '#8a8f98' },
  };
  const RUST = '#b8411b', ORANGE = '#e0653a', YELLOW = '#edb84c', PINK = '#f2a0a8';
  const BLOCKS = [RUST, ORANGE, YELLOW];
  const JUMP = 38, AIR = 0.72, G = (8 * JUMP) / (AIR * AIR), V0 = (G * AIR) / 2;
  const BEST = 'captcha-run-best';
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const inOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
  const out = (t) => 1 - (1 - t) ** 3;
  const noise = (n) => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };
  const readBest = () => { try { return +localStorage.getItem(BEST) || 0; } catch { return 0; } };
  const saveBest = (n) => { try { localStorage.setItem(BEST, n); } catch { /* private window */ } };

  const CSS = `
.cr{position:fixed;inset:0;z-index:2147483000;overflow:hidden;font-family:inherit;-webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent;touch-action:none;outline:0}
.cr canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
.cr-bar{position:absolute;inset:0 0 auto;display:flex;align-items:center;gap:7px;height:calc(48px + env(safe-area-inset-top));padding:env(safe-area-inset-top) env(safe-area-inset-right) 0 max(18px,env(safe-area-inset-left));background:${RUST};color:#fff;font-size:15px;transform:translateY(-100%);transition:transform .32s cubic-bezier(.2,.8,.2,1)}
.cr[data-on] .cr-bar{transform:none}
.cr-bar i{width:8px;height:8px;border-radius:50%;background:#fff}
.cr-bar span{margin-left:8px}
.cr-score{margin-left:auto;font-variant-numeric:tabular-nums;font-weight:600}
.cr-x{all:unset;box-sizing:border-box;width:52px;height:48px;display:grid;place-items:center;cursor:pointer}
.cr-x:focus-visible,.cr-box:focus-visible{outline:2px solid currentColor;outline-offset:-6px}
.cr-hint,.cr-over{position:absolute;left:0;right:0;text-align:center;color:var(--ink);transition:opacity .2s}
.cr-hint{top:24%;font-size:18px;opacity:0;pointer-events:none}
.cr[data-hint] .cr-hint{opacity:1}
.cr-over{top:max(16%,calc(56px + env(safe-area-inset-top)));display:none;padding:0 20px}
.cr[data-over] .cr-over{display:block;animation:cr-pop .25s steps(4)}
.cr-over strong{display:block;font-size:clamp(28px,5vw,44px);line-height:1.1;letter-spacing:-.035em;font-weight:600;color:var(--ink)}
.cr-over p{margin:10px 0 24px;font-size:17px;color:var(--mute)}
.cr-box{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:16px;width:min(300px,100%);height:74px;padding:0 20px;border:2px solid var(--ink);background:var(--card);color:var(--ink);font-size:17px;cursor:pointer;text-align:left}
.cr-box i{flex:none;width:28px;height:28px;border:2px solid var(--ink);background:var(--white);display:grid;place-items:center}
.cr-box i:after{content:"";width:14px;height:7px;margin-top:-5px;border:solid ${RUST};border-width:0 0 4px 4px;transform:rotate(-45deg) scale(0)}
.cr-box:hover i{background:${YELLOW}}
.cr-box[data-ok] i:after{transform:rotate(-45deg);transition:transform .12s steps(3)}
.cr-live{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
@keyframes cr-pop{from{opacity:0;transform:translateY(12px)}}
@media (prefers-reduced-motion:reduce){.cr *,.cr-box i:after{animation:none!important;transition:none!important}}
`;

  // A captcha: size in pixels of the cursor's own grid, and how to draw it.
  const text = (d, s, x, y, c) => {
    for (const ch of s) {
      const rows = FONT[ch];
      if (rows) [...rows].forEach((r, j) => { for (let i = 0; i < 3; i++) if (r & (4 >> i)) d(x + i, y + j, 1, 1, c); });
      x += 4;
    }
  };
  const frame = (d, t, w, h) => { d(0, 0, w, h, t.ink); d(1, 1, w - 2, h - 2, t.card); };
  const tick = (d, x, y, c) => { d(x, y + 2, 1, 1, c); d(x + 1, y + 3, 1, 1, c); d(x + 2, y + 2, 1, 1, c); d(x + 3, y + 1, 1, 1, c); d(x + 4, y, 1, 1, c); };
  const KINDS = [
    { w: 27, h: 11, from: 0, draw(d, t, ok) { frame(d, t, 27, 11); d(2, 2, 7, 7, t.ink); d(3, 3, 5, 5, t.white); if (ok) tick(d, 3, 3, RUST); text(d, 'BOT?', 10, 3, t.ink); } },
    { w: 17, h: 21, from: 2, draw(d, t, ok, s) {
      frame(d, t, 17, 21); d(1, 1, 15, 3, RUST); d(2, 2, 8, 1, '#fff');
      for (let i = 0; i < 9; i++) {
        const x = 2 + (i % 3) * 5 - (i % 3 ? 0 : 0), y = 5 + ((i / 3) | 0) * 5, hit = noise(s + i) > 0.55;
        d(x, y, 4, 4, hit ? YELLOW : t.soft);
        if (hit) { d(x + 1, y, 2, 4, '#1e1915'); d(x + 1, y + 1, 2, 1, ok ? '#fff' : ORANGE); } else d(x, y + 2, 4, 2, t.mute);
      }
    } },
    { w: 21, h: 14, from: 5, draw(d, t, ok, s) {
      frame(d, t, 21, 14); d(2, 2, 17, 10, t.soft);
      const word = ['W7K', 'X4Q', 'K2W', '7XQ'][(noise(s) * 4) | 0];
      [...word].forEach((c, i) => text(d, c, 4 + i * 5, 4 + (i % 2), t.ink));
      if (!ok) for (let i = 0; i < 17; i++) d(2 + i, 6 + Math.round(Math.sin(i / 2 + s) * 1.6), 1, 1, RUST);
    } },
    { w: 20, h: 17, from: 9, draw(d, t, ok) {
      frame(d, t, 20, 17); d(2, 2, 16, 8, YELLOW); d(2, 7, 16, 3, ORANGE); d(12, 4, 4, 4, ok ? RUST : t.ink);
      if (!ok) { d(4, 4, 4, 4, RUST); d(8, 5, 1, 2, RUST); }
      d(2, 13, 16, 1, t.ink); d(ok ? 13 : 4, 12, 3, 3, RUST);
    } },
  ];

  let open = false;

  function captchaRun(svg, { white = false } = {}) {
    if (open || !svg) return null;
    open = true;
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const theme = document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    const T = THEMES[theme], HERO = white && theme === 'dark' ? { body: '#fff', ink: '#1e1915', legs: '#fff' } : { body: T.white, ink: T.ink, legs: T.ink }, ink = new Path2D(INK), fill = new Path2D(FILL);
    const root = document.createElement('div');
    root.className = 'cr ph-no-capture'; // fast taps are play, not rage clicks: PostHog leaves them out
    root.tabIndex = -1;
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-modal', 'true');
    root.setAttribute('aria-label', 'Captcha run, a small jumping game');
    for (const k of ['ink', 'mute', 'card', 'white']) root.style.setProperty('--' + k, T[k]);
    const touch = matchMedia('(pointer: coarse)').matches;
    root.innerHTML = `<style>${CSS}</style><canvas aria-hidden="true"></canvas>
<div class="cr-bar"><i></i><i></i><i></i><span>example.com</span><b class="cr-score" aria-hidden="true">0</b><button class="cr-x" aria-label="Close the game"><svg width="16" height="16" viewBox="0 0 8 8" shape-rendering="crispEdges" fill="currentColor"><path d="M0 0h2v1h1v1h2v-1h1v-1h2v2h-1v1h-1v2h1v1h1v2h-2v-1h-1v-1h-2v1h-1v1h-2v-2h1v-1h1v-2h-1v-1h-1z"/></svg></button></div>
<div class="cr-hint">${touch ? 'Tap to jump' : 'Press space to jump'}</div>
<div class="cr-over"><strong>A captcha got you.</strong><p></p><button class="cr-box" aria-label="I’m not a robot. Play again"><i></i><span>I’m not a robot</span></button></div>
<div class="cr-live" aria-live="polite"></div>`;
    const $ = (s) => root.querySelector(s);
    const cv = $('canvas'), g = cv.getContext('2d'), scoreEl = $('.cr-score'), box = $('.cr-box');

    let W, H, dpr, u, floor, homeX, cells, cell;
    // A cursor that walks on the page stands still while the game is open, so it lands where it left.
    const walk = (svg.getAnimations?.({ subtree: true }) ?? []).filter((a) => a.playState === 'running');
    walk.forEach((a) => a.pause());
    const start = svg.getBoundingClientRect();
    const o = { x: start.left, y: start.top, u: start.width / 15 };
    const layout = () => {
      const was = homeX / u;
      dpr = Math.min(3, devicePixelRatio || 1);
      W = root.clientWidth; H = root.clientHeight;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      u = clamp(Math.round(Math.min(W / 100, H / 95)), 3, 7);
      floor = Math.round(H * (H > W ? 0.68 : 0.76));
      homeX = Math.round(W > 700 ? W * 0.14 : u * 7);
      if (foes.length) { const by = homeX / u - was; for (const f of foes) f.x += by; next += by; } // turning the phone keeps the distance to the next captcha
      cell = Math.ceil(Math.max(W, H) / 16);
      cells = [];
      const cx = o.x + o.u * 7, cy = o.y + o.u * 10, far = Math.hypot(Math.max(cx, W - cx), Math.max(cy, H - cy));
      for (let y = 0; y * cell < H; y++) for (let x = 0; x * cell < W; x++) {
        const n = noise(x * 13 + y * 57);
        cells.push({ x: x * cell, y: y * cell, d: (Math.hypot((x + 0.5) * cell - cx, (y + 0.5) * cell - cy) / far) * 0.62 + n * 0.12, c: BLOCKS[(noise(x * 7 + y * 31) * 3) | 0] });
      }
    };

    // ---- state
    let mode = 'in', t = 0, last = 0, raf = 0, best = readBest(), played = false;
    let y = 0, vy = 0, buffer = 0, squash = 0, dist = 0, speed = 0, score = 0, next = 0, shake = 0, flash = 0, landed = false;
    let foes = [], bits = [];
    const base = () => clamp(W / u * 0.5, 70, 100);
    const reset = () => {
      y = vy = 0; foes = []; bits = []; score = 0; speed = base(); next = dist + base() * 1.3; shake = 0;
      scoreEl.textContent = '0';
      delete root.dataset.over; delete box.dataset.ok;
      mode = 'run'; t = 0;
    };
    const puff = (x, yy, n, colors, power = 1) => {
      if (calm) return;
      for (let i = 0; i < n; i++) bits.push({ x, y: yy, vx: (Math.random() - 0.5) * 70 * power, vy: -Math.random() * 60 * power, life: 0.3 + Math.random() * 0.4, c: colors[i % colors.length], s: Math.random() > 0.6 ? 2 : 1 });
    };
    const press = () => { if (mode !== 'run') return; buffer = 0.12; if (!played) { played = true; delete root.dataset.hint; } };

    const spawn = () => {
      const pool = KINDS.filter((k) => score + foes.length >= k.from), k = pool[(Math.random() * pool.length) | 0];
      foes.push({ k, x: dist + W / u + 4, seed: Math.random() * 99, ok: false });
      // The gap always leaves room for one full jump and a moment to react, at any speed.
      next = dist + k.w + speed * (AIR + 0.34 + Math.random() * 0.6);
    };
    const lose = () => {
      mode = 'over'; t = 0; shake = calm ? 0 : 0.35; flash = calm ? 0 : 0.12;
      delete root.dataset.hint;
      const record = score > best;
      if (record) saveBest(best = score);
      puff(homeX / u + 7, -y - 8, 22, [...BLOCKS, T.ink], 1.6);
      $('.cr-over p').textContent = `${score} jumped. ${record ? 'New best!' : `Best ${best}.`} Tick to play again.`;
      $('.cr-live').textContent = $('.cr-over p').textContent;
      setTimeout(() => { if (mode === 'over') { root.dataset.over = ''; box.focus({ preventScroll: true }); } }, calm ? 0 : 420);
    };
    const retry = () => { if (mode !== 'over' || !('over' in root.dataset) || 'ok' in box.dataset) return; box.dataset.ok = ''; setTimeout(() => { if (mode === 'over') { reset(); root.focus({ preventScroll: true }); } }, 260); };

    // ---- drawing, all on the cursor's own grid
    const px = (x, yy, w, h, c) => { g.fillStyle = c; const X = Math.round(x), Y = Math.round(yy); g.fillRect(X, Y, Math.round(x + w) - X, Math.round(yy + h) - Y); };
    const hero = (X, Y, s, { legs = 0, spin = 0, sq = 0, sad = false } = {}) => {
      g.save();
      g.translate(Math.round(X * dpr) / dpr + s * 7, Math.round(Y * dpr) / dpr + s * 19);
      if (spin) { g.translate(0, -s * 9); g.rotate(spin); g.translate(0, s * 9); }
      g.scale(s * (1 + sq * 0.5), s * (1 - sq));
      g.translate(-7, -19);
      g.fillStyle = HERO.body; g.fill(fill);
      g.fillStyle = HERO.ink; g.fill(ink);
      if (sad) for (const x of [2, 6]) { g.fillRect(x, 8, 1, 1); g.fillRect(x + 2, 8, 1, 1); g.fillRect(x + 1, 9, 1, 1); g.fillRect(x, 10, 1, 1); g.fillRect(x + 2, 10, 1, 1); }
      else { g.fillRect(2, 8, 2, 3); g.fillRect(6, 8, 2, 3); }
      g.fillRect(4, 12, 2, 1);
      g.fillStyle = PINK; g.fillRect(1, 12, 2, 1); g.fillRect(7, 12, 2, 1);
      g.fillStyle = HERO.legs;
      const [a, b] = [[2, 6], [1, 7], [3, 5]][legs];
      g.fillRect(a, 16, 2, 2); g.fillRect(b, 16, 2, 2); g.fillRect(a, 18, 3, 1); g.fillRect(b, 18, 3, 1);
      g.restore();
    };
    const world = (line, rise = 1) => {
      const D = dist * u;
      for (let l = 0; l < 2; l++) {
        const bw = u * (l ? 16 : 24), off = D * (l ? 0.28 : 0.12), first = Math.floor(off / bw);
        for (let i = first; i * bw - off < W; i++) {
          const n = noise(i * 3 + l * 91), h = n > 0.62 ? 0 : Math.round(Math.ceil(n * 6) * (l ? 4 : 8) * rise) * u;
          px(i * bw - off, floor - h, bw, h, T.hill[l]);
          if (h && n > 0.52 && n <= 0.62) px(i * bw - off, floor - h, bw, u * 2, BLOCKS[i % 3 < 0 ? 0 : i % 3]);
        }
      }
      px(homeX - (homeX) * line, floor, W * line, Math.max(2, u / 2), T.ink);
      for (let i = Math.floor(D / (u * 11)); i * u * 11 - D < W * line; i++) px(i * u * 11 - D + noise(i) * u * 6, floor + u * (3 + ((noise(i + 9) * 6) | 0)), u * (1 + ((noise(i + 4) * 3) | 0)), Math.max(1, u / 2), T.soft);
    };
    const drawFoes = () => {
      for (const f of foes) {
        const X = (f.x - dist) * u + homeX * 0, step = mode === 'run' && !f.ok && !calm ? Math.floor(dist / 7 + f.seed) % 2 : 0;
        const top = floor - (f.k.h + 2 + step) * u;
        f.k.draw((x, yy, w, h, c) => px(X + x * u, top + yy * u, w * u, h * u, c), T, f.ok, f.seed);
        const a = 3 + step, b = f.k.w - 5 - step;
        for (const x of [a, b]) px(X + x * u, top + f.k.h * u, 2 * u, floor - top - f.k.h * u, T.ink);
      }
      for (const b of bits) px(b.x * u, floor + b.y * u, b.s * u, b.s * u, b.c);
    };
    // Blocks spread out from the cursor, first in color, then as the empty page of the game.
    const wipe = (p) => {
      for (const c of cells) {
        const q = (p * 1.3 - c.d) / 0.28;
        if (q <= 0) continue;
        const a = clamp(q * 2, 0, 1), b = clamp(q * 2 - 1, 0, 1);
        const s = Math.ceil(cell * Math.ceil(a * 5) / 5), m = (cell - s) / 2;
        if (b < 1) px(c.x + m, c.y + m, s, s, c.c);
        const s2 = Math.ceil(cell * Math.ceil(b * 5) / 5), m2 = (cell - s2) / 2;
        if (b > 0) px(c.x + m2, c.y + m2, s2 + (b === 1 ? 1 : 0), s2 + (b === 1 ? 1 : 0), T.bg);
      }
    };

    const IN = calm ? 0.25 : 1.35, OUT = calm ? 0.2 : 0.8;
    const travel = (p) => { // p 0: on the page, 1: at its place in the game
      const e = inOut(p), s = o.u + (u - o.u) * e, tx = homeX, ty = floor - 19 * u;
      const arc = Math.sin(Math.PI * p) * Math.min(H * 0.3, Math.max(60, Math.min(o.y, H * 0.3)));
      return { x: o.x + (tx - o.x) * e, y: o.y + (ty - o.y) * e - arc, s };
    };

    const update = (dt) => {
      t += dt;
      shake = Math.max(0, shake - dt); flash = Math.max(0, flash - dt);
      squash += (0 - squash) * Math.min(1, dt * 14);
      for (const b of bits) { b.x += b.vx * dt; b.y = Math.min(0, b.y + b.vy * dt); b.vy += 260 * dt; b.life -= dt; if (mode === 'run') b.x -= speed * dt * 0.6; }
      bits = bits.filter((b) => b.life > 0);
      if (mode === 'in' && t >= IN) { mode = 'land'; t = 0; squash = 0.35; root.dataset.on = ''; puff(homeX / u + 6, 0, 16, BLOCKS, 1.2); }
      else if (mode === 'land' && t > 0.3) { reset(); if (!played) root.dataset.hint = ''; }
      else if (mode === 'out' && t >= OUT) destroy();
      if (mode !== 'run') return;
      speed = Math.min(base() * 2, speed + dt * 1.5);
      dist += speed * dt;
      buffer -= dt;
      if (y === 0 && buffer > 0) { vy = V0; y = 0.01; buffer = 0; squash = -0.22; landed = false; puff(homeX / u + 5, 0, 5, [T.soft, T.ink], 0.6); }
      if (y > 0) {
        vy -= G * dt; // every press is a full jump: on narrow screens a shorter one cannot clear a captcha
        y += vy * dt;
        if (y <= 0) { y = vy = 0; squash = 0.26; puff(homeX / u + 5, 0, 5, [T.soft, T.ink], 0.6); }
      }
      if (dist >= next) spawn();
      const hx = homeX / u + dist;
      for (const f of foes) {
        if (!f.ok && f.x + f.k.w < hx + 2) {
          f.ok = true; score++; scoreEl.textContent = score;
          if (score % 10 === 0) { puff(homeX / u + 8, -y - 22, 30, BLOCKS, 2); $('.cr-live').textContent = score + ' captchas jumped'; }
        }
        // forgiving: only the body counts, not the tip of the cursor
        if (!f.ok && hx + 9 > f.x + 1 && hx + 1 < f.x + f.k.w - 1 && y < f.k.h + 1) { lose(); break; }
      }
      foes = foes.filter((f) => f.x + f.k.w > dist - 5);
    };
    const draw = () => {
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      if (mode === 'in') {
        const p = clamp(t / IN, 0, 1);
        if (calm) { g.globalAlpha = p; px(0, 0, W, H, T.bg); g.globalAlpha = 1; const a = travel(1); hero(a.x, a.y, a.s); return; }
        wipe(clamp((p - 0.16) / 0.84, 0, 1));
        if (p < 0.2) return hero(o.x, o.y, o.u, { sq: Math.sin((p / 0.2) * Math.PI) * 0.32 }); // crouch
        const j = (p - 0.2) / 0.8, a = travel(j), w = clamp((p - 0.66) / 0.34, 0, 1);
        if (w) world(out(w), out(w));
        return hero(a.x, a.y, a.s, { spin: inOut(j) * Math.PI * 2, legs: 1 });
      }
      if (mode === 'out') {
        const p = clamp(1 - t / OUT, 0, 1);
        if (calm) { g.globalAlpha = p; px(0, 0, W, H, T.bg); g.globalAlpha = 1; return; }
        wipe(p);
        const a = travel(p);
        return hero(a.x, a.y, a.s, { spin: -(1 - inOut(p)) * Math.PI * 2, legs: 1 });
      }
      px(0, 0, W, H, T.bg);
      if (shake) g.translate(Math.round((Math.random() - 0.5) * shake * 30), Math.round((Math.random() - 0.5) * shake * 30));
      world(1);
      drawFoes();
      const run = mode === 'run' ? (y > 0 ? 1 : [0, 1, 0, 2][Math.floor(dist / 6) % 4]) : 0;
      hero(homeX, floor - (19 + y) * u, u, { legs: run, sq: squash, sad: mode === 'over' });
      if (flash) { g.globalAlpha = 0.35; px(-40, -40, W + 80, H + 80, ORANGE); g.globalAlpha = 1; }
    };
    const loop = (now) => {
      if (!open) return;
      if (!svg.isConnected) return destroy(); // the page behind changed, for example with the Back button
      let dt = Math.min(0.1, (now - last) / 1000 || 0);
      last = now;
      while (dt > 0 && open) { update(Math.min(dt, 1 / 120)); dt -= 1 / 120; }
      if (open) { draw(); raf = requestAnimationFrame(loop); }
    };

    // ---- open and close
    const close = () => {
      if (mode === 'out' || !open) return;
      if (bar && svg.isConnected) scrollTo({ left: from[0], top: from[1], behavior: 'instant' }); // the scroll bar can still be dragged while the game is open
      const r = svg.getBoundingClientRect(); if (r.width) { o.x = r.left; o.y = r.top; o.u = r.width / 15; } // no width: the page hides the cursor at this size
      t = mode === 'in' ? OUT * (1 - clamp((t / IN - 0.2) / 0.8, 0, 1)) : 0; // closed while opening: turn back from there
      mode = 'out'; layout(); for (const k of ['on', 'hint', 'over']) delete root.dataset[k];
    };
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); return close(); }
      if (e.key === 'Tab') { // stay inside the game
        e.preventDefault();
        const list = 'over' in root.dataset ? [box, $('.cr-x')] : [$('.cr-x')];
        list[(list.indexOf(document.activeElement) + 1) % list.length].focus();
        return;
      }
      e.stopPropagation(); // the page's own shortcuts rest while the game is open, also the ones with Ctrl or Cmd
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if ([' ', 'ArrowUp', 'Enter', 'w'].includes(e.key)) {
        if (e.repeat) return e.preventDefault();
        if (document.activeElement === $('.cr-x') && e.key !== 'ArrowUp') return;
        e.preventDefault();
        if (mode === 'over') retry(); else press();
      } else if (['ArrowDown', 'PageDown', 'PageUp', 'Home', 'End'].includes(e.key)) e.preventDefault(); // these scroll the page
    };
    const down = (e) => { if (!e.target.closest('button')) { e.preventDefault(); press(); } };
    const away = () => { last = performance.now(); };
    const html = document.documentElement.style, oldVis = svg.style.visibility, oldOver = html.overflow;
    const from = [scrollX, scrollY], bar = innerWidth > document.documentElement.clientWidth; // a scroll bar that takes room: hiding it would move the page
    const gone = document.activeElement;
    // The page's analytics listen on the document: clicks and moves in the game stop before it, so play is not counted as clicks on the page.
    const quiet = (e) => {
      if (!root.contains(e.target)) return;
      e.stopPropagation();
      if (e.type !== 'click') return;
      if (e.target.closest('.cr-x')) close();
      else if (e.target.closest('.cr-box')) retry();
    };
    // A key still held down after closing must not reach the page: Enter would send the form that gets the focus back.
    const free = () => { removeEventListener('keydown', held, true); removeEventListener('keyup', free, true); };
    const held = (e) => { if (!e.repeat) return free(); e.preventDefault(); e.stopPropagation(); };
    function destroy() {
      if (!open) return;
      open = false; cancelAnimationFrame(raf);
      removeEventListener('click', quiet, true); removeEventListener('mousemove', quiet, true); removeEventListener('keydown', key, true); removeEventListener('resize', layout); document.removeEventListener('visibilitychange', away);
      removeEventListener('popstate', destroy);
      walk.forEach((a) => a.play());
      addEventListener('keydown', held, true); addEventListener('keyup', free, true);
      root.remove(); svg.style.visibility = oldVis; html.overflow = oldOver;
      if (gone && gone.isConnected && gone.focus) gone.focus({ preventScroll: true });
    }
    addEventListener('popstate', destroy); // the browser's back button leaves the page under the game
    addEventListener('keydown', key, true); addEventListener('resize', layout); document.addEventListener('visibilitychange', away);
    root.addEventListener('pointerdown', down);
    root.addEventListener('contextmenu', (e) => e.preventDefault());
    addEventListener('click', quiet, true); addEventListener('mousemove', quiet, true);
    root.addEventListener('wheel', (e) => { if (!e.ctrlKey) e.preventDefault(); }, { passive: false }); // the page does not scroll behind the game
    if (!bar) html.overflow = 'hidden';
    document.body.append(root);
    try { layout(); draw(); } catch { destroy(); return null; } // no canvas: leave the page usable
    svg.style.visibility = 'hidden';
    root.focus({ preventScroll: true });
    last = performance.now(); raf = requestAnimationFrame(loop);
    return { close, press, get state() { return { mode, score, y, speed, u, W, homeX, foes: foes.map((f) => ({ x: f.x - dist, w: f.k.w, h: f.k.h, ok: f.ok })) }; } };
  }

  // area: a bigger place to click, for example the window the cursor walks in.
  captchaRun.attach = (svg, area = svg, { onOpen, ...options } = {}) => {
    if (!svg || !area || svg.dataset.captchaRun) return;
    svg.dataset.captchaRun = '1';
    area.setAttribute('role', 'button');
    area.setAttribute('tabindex', '0');
    area.setAttribute('aria-label', 'Play a small game: jump over captchas');
    area.removeAttribute('aria-hidden');
    area.style.cursor = 'pointer';
    const go = (e) => { e.preventDefault(); e.stopPropagation(); const game = captchaRun(svg, options); if (game) { captchaRun.last = game; onOpen?.(); } };
    area.addEventListener('mousedown', (e) => e.preventDefault()); // a click leaves the focus where it was, so it is still there after the game
    area.addEventListener('click', go);
    area.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') go(e); });
  };
  window.captchaRun = captchaRun;
})();
