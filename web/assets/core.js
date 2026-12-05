(() => {
  const canvas = document.getElementById("core-canvas");
  const stage = document.getElementById("stage");
  const caption = document.getElementById("core-caption");
  if (!canvas || !stage) return;

  const ctx = canvas.getContext("2d");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const TAU = Math.PI * 2;

  const PRESETS = {
    idle:       { spin: 0.05, glow: 0.5,  open: 0.3,  breath: 0.03, scan: 0, rip: 0,   dir: 1,  white: 0.1 },
    listening:  { spin: 0.12, glow: 0.78, open: 0.6,  breath: 0.04, scan: 0, rip: 1.6, dir: -1, white: 0.2 },
    processing: { spin: 1.0,  glow: 0.85, open: 0.12, breath: 0.07, scan: 1, rip: 0,   dir: 1,  white: 0.3 },
    responding: { spin: 0.28, glow: 1.0,  open: 1,    breath: 0.06, scan: 0, rip: 0.8, dir: 1,  white: 0.6 },
    offline:    { spin: 0.02, glow: 0.16, open: 0.08, breath: 0.015, scan: 0, rip: 0,  dir: 1,  white: 0 }
  };
  const LABELS = { idle: "Em espera", listening: "Escutando", processing: "Processando", responding: "Respondendo", offline: "Núcleo offline" };

  let online = true;
  let pulseState = null;
  let pulseUntil = 0;
  let state = "idle";
  let cur = { ...PRESETS.idle };
  let angle = 0, scanAngle = 0, lastRipple = 0, last = performance.now();
  let ripples = [];
  let colors = { a: [92, 225, 255], b: [59, 130, 255] };
  let size = 0;

  function parseColor(value, fallback) {
    const v = String(value || "").trim();
    let m = v.match(/^#([0-9a-f]{6})$/i);
    if (m) return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4, 6), 16)];
    m = v.match(/^#([0-9a-f]{3})$/i);
    if (m) return m[1].split("").map(ch => parseInt(ch + ch, 16));
    m = v.match(/rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)/i);
    return m ? [+m[1], +m[2], +m[3]] : fallback;
  }
  function refreshColors() {
    const style = getComputedStyle(document.documentElement);
    colors = {
      a: parseColor(style.getPropertyValue("--accent"), colors.a),
      b: parseColor(style.getPropertyValue("--accent-2"), colors.b)
    };
  }
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${Math.max(0, Math.min(1, a))})`;
  const mix = (c, t) => c.map(v => Math.round(v + (255 - v) * t));

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    size = rect.width;
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (reduced) draw(performance.now());
  }

  function micLevel() {
    const fill = document.getElementById("voice-meter-fill");
    const value = fill ? parseFloat(fill.style.width) : 0;
    return Number.isFinite(value) ? Math.min(1, value / 100) : 0;
  }

  function derive() {
    if (!online) return "offline";
    if (pulseState && performance.now() < pulseUntil) return pulseState;
    if (typeof voiceSpeaking !== "undefined" && voiceSpeaking) return "responding";
    if (typeof busy !== "undefined" && busy) return "processing";
    if (typeof voiceEnabled !== "undefined" && voiceEnabled) return "listening";
    return "idle";
  }

  function applyState(next) {
    if (next === state && caption.dataset.ready) return;
    state = next;
    stage.dataset.coreState = next;
    caption.dataset.ready = "1";
    caption.style.color = next === "offline" ? "var(--alert)" : "";
    syncCaption();
    if (reduced) draw(performance.now());
  }

  function syncCaption() {
    const armed = typeof wakeArmed !== "undefined" && wakeArmed;
    const label = state === "listening" && armed ? "Pode falar" : LABELS[state];
    if (caption.textContent !== label) caption.textContent = label;
  }

  function arc(r, start, len, width, color) {
    ctx.beginPath();
    ctx.arc(0, 0, r, start, start + len);
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke();
  }

  function draw(now) {
    const R = size / 2;
    if (!R) return;
    const t = now / 1000;
    const breath = Math.sin(t * (state === "processing" ? 5 : 1.25)) * cur.breath;
    const level = state === "listening" ? micLevel() : 0;
    const A = colors.a, B = colors.b;

    ctx.clearRect(0, 0, size, size);
    ctx.save();
    ctx.translate(R, R);
    ctx.lineCap = "round";

    const halo = ctx.createRadialGradient(0, 0, R * 0.1, 0, 0, R);
    halo.addColorStop(0, rgba(A, 0.30 * cur.glow));
    halo.addColorStop(0.5, rgba(B, 0.10 * cur.glow));
    halo.addColorStop(1, rgba(B, 0));
    ctx.fillStyle = halo;
    ctx.fillRect(-R, -R, size, size);

    const ticks = 96;
    ctx.save();
    ctx.rotate(angle * 0.25);
    for (let i = 0; i < ticks; i++) {
      const long = i % 6 === 0;
      const a = (i / ticks) * TAU;
      const r1 = R * 0.965, r2 = R * (long ? 0.90 : 0.935);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
      ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
      ctx.lineWidth = long ? 1.6 : 1;
      ctx.strokeStyle = rgba(A, (long ? 0.5 : 0.22) * (0.5 + cur.glow * 0.5));
      ctx.stroke();
    }
    ctx.restore();

    arc(R * 0.84, 0, TAU, 1, rgba(A, 0.16));

    ripples = ripples.filter(rp => now - rp.t0 < 2200);
    for (const rp of ripples) {
      const k = (now - rp.t0) / 2200;
      const e = 1 - Math.pow(1 - k, 2.2);
      const r = rp.dir > 0 ? R * (0.3 + 0.55 * e) : R * (0.85 - 0.55 * e);
      arc(r, 0, TAU, 1.5, rgba(A, (1 - k) * 0.5 * rp.gain));
    }

    ctx.save();
    ctx.rotate(angle * cur.dir);
    const w = R * 0.034;
    for (let i = 0; i < 3; i++) arc(R * 0.76, (i / 3) * TAU, TAU / 3 - 0.9, w, rgba(A, 0.85));
    ctx.restore();

    ctx.save();
    ctx.rotate(-angle * 1.6);
    ctx.setLineDash([R * 0.05, R * 0.045]);
    arc(R * 0.64, 0, TAU, R * 0.016, rgba(B, 0.8));
    ctx.setLineDash([]);
    ctx.restore();

    ctx.save();
    ctx.rotate(angle * 0.7);
    arc(R * 0.53, 0.3, 1.5, R * 0.012, rgba(mix(A, 0.4), 0.7));
    arc(R * 0.53, 3.6, 1.1, R * 0.012, rgba(mix(A, 0.4), 0.5));
    ctx.restore();

    if (cur.scan > 0.02) {
      ctx.save();
      ctx.rotate(scanAngle);
      const seg = 24;
      for (let i = 0; i < seg; i++) {
        const k = i / seg;
        arc(R * 0.7, -k * 1.5, 0.08, R * 0.03, rgba(mix(A, 0.5), (1 - k) * 0.8 * cur.scan));
      }
      ctx.restore();
    }

    if (state === "offline") {
      const pulse = 0.5 + 0.5 * Math.sin(t * 2);
      arc(R * 0.76, -0.5, 1.0, R * 0.04, `rgba(255,93,99,${0.45 + pulse * 0.45})`);
    }

    const open = cur.open * (1 + level * 0.5);
    const petals = 6;
    ctx.save();
    ctx.rotate(-angle * 0.9);
    for (let i = 0; i < petals; i++) {
      ctx.save();
      ctx.rotate((i / petals) * TAU);
      const inner = R * (0.10 + open * 0.10), outer = R * 0.4, sweep = 0.42;
      ctx.beginPath();
      ctx.moveTo(inner, 0);
      ctx.quadraticCurveTo(outer * 0.8, -outer * sweep, outer, -outer * 0.05);
      ctx.quadraticCurveTo(outer * 0.55, outer * 0.08, inner, 0);
      ctx.fillStyle = rgba(B, 0.22 + 0.2 * cur.glow);
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = rgba(A, 0.55);
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();

    const coreR = R * (0.17 + breath + level * 0.05 + open * 0.03);
    const hot = mix(A, 0.35 + cur.white * 0.6);
    const core = ctx.createRadialGradient(0, 0, 0, 0, 0, coreR * 2.4);
    core.addColorStop(0, rgba([255, 255, 255], 0.95));
    core.addColorStop(0.28, rgba(hot, 0.95));
    core.addColorStop(0.55, rgba(A, 0.5 * cur.glow + 0.2));
    core.addColorStop(1, rgba(A, 0));
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, 0, coreR * 2.4, 0, TAU);
    ctx.fill();
    ctx.restore();
  }

  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const next = derive();
    if (next !== state) applyState(next);
    syncCaption();

    const target = PRESETS[state];
    const k = 1 - Math.exp(-dt * 4.5);
    for (const key of Object.keys(target)) cur[key] += (target[key] - cur[key]) * k;

    angle += dt * cur.spin;
    scanAngle += dt * 5.5 * cur.scan;

    const armed = typeof wakeArmed !== "undefined" && wakeArmed;
    const gap = target.rip && armed ? target.rip * 0.55 : target.rip;
    if (gap && now - lastRipple > gap * 1000) {
      lastRipple = now;
      ripples.push({ t0: now, dir: state === "responding" ? 1 : -1, gain: state === "listening" ? 0.7 + micLevel() : 1 });
    }

    draw(now);
    requestAnimationFrame(frame);
  }

  window.JarvisCore = {
    pulse(next, ms) { pulseState = next; pulseUntil = performance.now() + ms; },
    setOnline(value) { online = Boolean(value); },
    refreshColors
  };

  refreshColors();
  new ResizeObserver(resize).observe(canvas);
  resize();
  applyState(derive());

  if (reduced) {
    window.setInterval(() => { const next = derive(); if (next !== state) applyState(next); }, 300);
    draw(performance.now());
  } else {
    requestAnimationFrame(frame);
  }
})();
