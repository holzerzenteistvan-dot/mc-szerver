/* MCSERVER NETWORK┃HU, interakció: töltőképernyő, hamburger-menü, sima görgetés, oldalváltás, WebGL-es hero. */
(() => {
  const gsap = window.gsap;
  const ScrollTrigger = window.ScrollTrigger;
  const Lenis = window.Lenis;
  const root = document.documentElement;
  if (!gsap || !ScrollTrigger) return;
  root.classList.add("js");
  gsap.registerPlugin(ScrollTrigger);

  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const desktop = window.matchMedia("(min-width: 961px)").matches;

  /* ---------- Sima görgetés ---------- */
  let lenis = null;
  if (!reduce && Lenis) {
    lenis = new Lenis({ lerp: 0.085, smoothWheel: true, wheelMultiplier: 0.9 });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add((time) => lenis.raf(time * 1000));
    gsap.ticker.lagSmoothing(0);
    root.classList.add("lenis");
  }

  /* ---------- Oldalváltás ----------
     Ahol a böngésző támogatja (View Transitions), a CSS-ben megadott natív átmenet fut.
     Máshol egy függöny fedi le az oldalt, mielőtt a navigáció megtörténik. */
  const nativeTransitions = "startViewTransition" in document;
  const curtain = document.getElementById("curtain");
  if (curtain && !nativeTransitions && !reduce) {
    gsap.fromTo(curtain, { scaleY: 1 }, { scaleY: 0, duration: 1.1, ease: "expo.inOut", delay: 0.1, transformOrigin: "top" });
  } else if (curtain) {
    gsap.set(curtain, { scaleY: 0 });
  }
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin) return;
    if (url.pathname === location.pathname && url.hash) {
      const target = document.querySelector(url.hash);
      if (!target) return;
      event.preventDefault();
      if (lenis) lenis.scrollTo(target, { offset: -40, duration: 1.4 });
      else target.scrollIntoView({ behavior: "smooth" });
      return;
    }
    if (nativeTransitions || !curtain || reduce || url.pathname.startsWith("/admin")) return;
    event.preventDefault();
    gsap.to(curtain, {
      scaleY: 1, duration: 0.75, ease: "expo.inOut", transformOrigin: "bottom",
      onComplete: () => { location.href = url.href; },
    });
  });
  window.addEventListener("pageshow", () => { if (curtain) gsap.set(curtain, { scaleY: 0 }); });

  /* ---------- Aktív menüpont ---------- */
  const here = location.pathname.replace(/\/$/, "") || "/";
  const activeKey = here === "/bemutatkozas" ? "home" : (here === "/" || here === "/partnerek") ? "all" : here === "/jatekmodok" ? "modes" : null;
  document.querySelectorAll("[data-nav]").forEach((link) => {
    link.classList.toggle("is-active", link.dataset.nav === activeKey);
    if (link.dataset.nav === activeKey) link.setAttribute("aria-current", "page");
  });

  /* ---------- Szövegek ---------- */
  const wrapWords = (el) => {
    const walk = (node) => {
      [...node.childNodes].forEach((child) => {
        if (child.nodeType === 3) {
          const frag = document.createDocumentFragment();
          child.textContent.split(/(\s+)/).forEach((part) => {
            if (!part) return;
            if (/^\s+$/.test(part)) { frag.append(" "); return; }
            const span = document.createElement("span");
            span.className = "w";
            span.textContent = part;
            frag.append(span);
          });
          child.replaceWith(frag);
        } else if (child.nodeType === 1 && child.tagName !== "BR") walk(child);
      });
    };
    walk(el);
    return el.querySelectorAll(".w");
  };

  /* ---------- WebGL hero: folyadék-zaj a paletta színeiben ---------- */
  const VERT = "attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }";
  const FRAG = `
    precision highp float;
    uniform vec2 uRes; uniform float uT; uniform vec2 uM; uniform float uAct; uniform float uScroll;
    float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
    float n(vec2 p){
      vec2 i = floor(p), f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
      return mix(mix(h(i), h(i + vec2(1.0, 0.0)), u.x), mix(h(i + vec2(0.0, 1.0)), h(i + vec2(1.0, 1.0)), u.x), u.y);
    }
    float fbm(vec2 p){
      float v = 0.0, a = 0.5; mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
      for (int i = 0; i < 5; i++) { v += a * n(p); p = m * p; a *= 0.5; }
      return v;
    }
    void main(){
      vec2 uv = gl_FragCoord.xy / uRes;
      vec2 p = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
      vec2 m = (uM - 0.5 * uRes) / uRes.y;
      float d = length(p - m);
      p += normalize(p - m + 1e-4) * exp(-d * d * 5.0) * uAct * 0.12;
      p.y += uScroll * 0.25;
      float t = uT * 0.035;
      vec2 q = vec2(fbm(p * 1.5 + vec2(0.0, t)), fbm(p * 1.5 + vec2(5.2, 1.3) - t));
      vec2 r = vec2(fbm(p * 1.3 + 3.0 * q + vec2(1.7, 9.2) + t * 0.6), fbm(p * 1.3 + 3.0 * q + vec2(8.3, 2.8) - t * 0.4));
      float f = fbm(p * 1.2 + 2.6 * r);
      vec3 ink = vec3(0.063, 0.043, 0.031);
      vec3 deep = vec3(0.14, 0.09, 0.06);
      vec3 bronze = vec3(0.741, 0.529, 0.333);
      vec3 copper = vec3(0.824, 0.604, 0.392);
      vec3 col = mix(ink, deep, smoothstep(0.2, 0.75, f));
      col = mix(col, bronze * 0.32, smoothstep(0.55, 1.0, f) * 0.8);
      float c = abs(fract(f * 12.0 - uT * 0.02) - 0.5);
      col += copper * (1.0 - smoothstep(0.0, 0.03, c)) * 0.07;
      col += bronze * exp(-d * d * 4.0) * 0.14 * uAct;
      float vig = smoothstep(1.25, 0.3, length(uv - 0.5) * 1.3);
      col *= mix(0.55, 1.0, vig);
      gl_FragColor = vec4(col, 1.0);
    }`;

  // A töltőképernyő ezt a jelzést várja: az első WebGL-képkocka elkészült.
  const glSignal = { done: false, cbs: [] };
  const markGL = () => { if (!glSignal.done) { glSignal.done = true; glSignal.cbs.forEach((cb) => cb()); } };

  const initGL = (canvas) => {
    const host = canvas.parentElement;
    const gl = canvas.getContext("webgl", { antialias: false, alpha: false });
    if (!gl) { canvas.style.display = "none"; return; }
    const compile = (type, src) => {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
    };
    const vs = compile(gl.VERTEX_SHADER, VERT), fs = compile(gl.FRAGMENT_SHADER, FRAG);
    if (!vs || !fs) { canvas.style.display = "none"; return; }
    const prog = gl.createProgram();
    gl.attachShader(prog, vs); gl.attachShader(prog, fs); gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { canvas.style.display = "none"; return; }
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const U = {
      res: gl.getUniformLocation(prog, "uRes"), t: gl.getUniformLocation(prog, "uT"),
      m: gl.getUniformLocation(prog, "uM"), act: gl.getUniformLocation(prog, "uAct"),
      scroll: gl.getUniformLocation(prog, "uScroll"),
    };
    const s = { w: 1, h: 1, mx: 0, my: 0, tx: 0, ty: 0, act: 0, tact: 0, visible: true, dpr: 1 };
    const resize = () => {
      const r = canvas.getBoundingClientRect();
      if (!r.width || !r.height) return;
      s.dpr = Math.min(window.devicePixelRatio || 1, desktop ? 1.5 : 1.1);
      canvas.width = Math.round(r.width * s.dpr);
      canvas.height = Math.round(r.height * s.dpr);
      gl.viewport(0, 0, canvas.width, canvas.height);
      s.w = canvas.width; s.h = canvas.height;
    };
    host.addEventListener("pointermove", (event) => {
      const r = host.getBoundingClientRect();
      s.tx = (event.clientX - r.left) * s.dpr;
      s.ty = (r.height - (event.clientY - r.top)) * s.dpr;
      s.tact = 1;
    }, { passive: true });
    host.addEventListener("pointerleave", () => { s.tact = 0; });
    const draw = (time) => {
      if (!s.w) return;
      if (!s.mx && !s.my) { s.mx = s.tx || s.w / 2; s.my = s.ty || s.h / 2; }
      s.mx += (s.tx - s.mx) * 0.08; s.my += (s.ty - s.my) * 0.08;
      s.act += (s.tact - s.act) * 0.06;
      gl.uniform2f(U.res, s.w, s.h);
      gl.uniform1f(U.t, reduce ? 0 : time);
      gl.uniform2f(U.m, s.mx, s.my);
      gl.uniform1f(U.act, reduce ? 0 : s.act);
      gl.uniform1f(U.scroll, reduce ? 0 : Math.max(0, -host.getBoundingClientRect().top / Math.max(1, host.offsetHeight)));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    resize();
    window.addEventListener("resize", resize, { passive: true });
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((entries) => { s.visible = entries[0].isIntersecting; }).observe(host);
    }
    const first = () => { markGL(); };
    if (reduce) { draw(0); first(); return; }
    let drawn = false;
    gsap.ticker.add((time) => {
      if (s.visible && !document.hidden) { draw(time); if (!drawn) { drawn = true; first(); } }
    });
  };
  document.querySelectorAll("[data-gl]").forEach(initGL);

  /* ---------- Hero bevezető (később, a töltőképernyő után indul) ---------- */
  const intro = gsap.timeline({ paused: true, defaults: { ease: "expo.out" } });
  intro
    .from(".home-landing .hero .ln > span", { yPercent: 110, duration: 1.5, stagger: 0.12 }, 0)
    .from(".home-landing .hero-kicker, .home-landing .hero-lead, .home-landing .hero-actions, .home-landing .hero-stats, .hero-compact .hero-kicker, .hero-compact .hero-lead", { opacity: 0, y: 22, duration: 1.2, stagger: 0.1 }, 0.35)
    .from(".category-cover .category-kicker, .category-cover .category-title, .category-cover .category-lead, .category-cover .category-actions", { opacity: 0, y: 28, duration: 1.2, stagger: 0.1 }, 0.2);

  /* ---------- Töltőképernyő: valós betöltési jelekhez kötve, minden oldalbetöltésnél ----------
     A haladás abból számolódik, mi készül el ténylegesen: a dokumentum és az erőforrások,
     a betűtípusok, a WebGL első képkocka és a számlálók/listák adata. Nincs előre futó,
     kitalált számláló. A töltés legalább MIN_MS ideig látszik, hogy ne villanjon fel. */
  const loader = document.getElementById("loader");
  const MIN_MS = 1000;
  const MAX_MS = 9000;
  const startedAt = performance.now();
  const showIntro = () => { root.classList.remove("is-loading"); intro.play(0); };

  if (loader && !reduce) {
    root.classList.add("is-loading");
    const count = loader.querySelector("#loader-count");
    const bar = loader.querySelector("#loader-bar");
    const ring = loader.querySelector(".lm-ring");
    const glyph = loader.querySelector(".lm-glyph");

    // Jelek és súlyuk (összesen 100)
    const signals = { load: false, fonts: false, gl: false, data: false };
    const weights = { load: 30, fonts: 15, gl: 20, data: 35 };
    const target = { v: 0 };
    const shown = { v: 0 };
    const recompute = () => {
      target.v = Object.keys(weights).reduce((sum, k) => sum + (signals[k] ? weights[k] : 0), 0);
      gsap.to(shown, {
        v: target.v, duration: 0.6, ease: "power2.out", overwrite: true,
        onUpdate: () => {
          if (count) count.textContent = String(Math.round(shown.v));
          if (bar) bar.style.transform = `scaleX(${shown.v / 100})`;
        },
      });
    };

    // Rajzolás: a logó köre és a jel indul
    if (ring) {
      const len = ring.getTotalLength ? ring.getTotalLength() : 120;
      ring.style.strokeDasharray = `${len}`;
      gsap.fromTo(ring, { strokeDashoffset: len }, { strokeDashoffset: 0, duration: 1.4, ease: "expo.inOut" });
    }
    if (glyph) gsap.fromTo(glyph, { opacity: 0 }, { opacity: 1, duration: 0.8, delay: 0.3, ease: "expo.out" });

    // 1) dokumentum és erőforrások
    const markLoad = () => { signals.load = true; recompute(); };
    if (document.readyState === "complete") markLoad();
    else window.addEventListener("load", markLoad, { once: true });

    // 2) betűtípusok
    const markFonts = () => { signals.fonts = true; recompute(); };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(markFonts, markFonts);
    else markFonts();

    // 3) WebGL első képkocka (ha nincs WebGL-es elem, azonnal kész)
    const hasGL = document.querySelector("[data-gl]");
    const markGlDone = () => { signals.gl = true; recompute(); };
    if (!hasGL) markGlDone();
    else if (glSignal.done) markGlDone();
    else glSignal.cbs.push(markGlDone);

    // 4) adatok: a számlálók és a listák nem mutatnak töltésjelet
    const LOADING = /…|Betöltés/;
    const dataReady = () => [...document.querySelectorAll("[data-count-for], .mode-count, .spotlight-placeholder")]
      .every((el) => !LOADING.test(el.textContent || ""));
    const markData = () => { signals.data = true; recompute(); };
    if (dataReady()) markData();
    else {
      const poll = window.setInterval(() => { if (dataReady()) { window.clearInterval(poll); markData(); } }, 80);
    }

    // Kész-állapot: a sáv 100-ra fut, majd lecsúszik a függöny
    const enterDone = new Promise((resolve) => {
      const check = () => {
        const all = Object.values(signals).every(Boolean);
        const minElapsed = performance.now() - startedAt >= MIN_MS;
        if (all && minElapsed) resolve();
        else window.setTimeout(check, 60);
      };
      check();
    });
    const hardStop = new Promise((resolve) => window.setTimeout(resolve, MAX_MS));

    Promise.race([enterDone, hardStop]).then(() => {
      gsap.to(shown, {
        v: 100, duration: 0.35, ease: "power1.out", overwrite: true,
        onUpdate: () => {
          if (count) count.textContent = String(Math.round(shown.v));
          if (bar) bar.style.transform = `scaleX(${shown.v / 100})`;
        },
        onComplete: () => {
          const exit = gsap.timeline({ onComplete: () => { loader.hidden = true; showIntro(); } });
          exit
            .to(loader.querySelector(".loader-inner"), { opacity: 0, y: -18, duration: 0.45, ease: "power2.in" })
            .to(loader, { yPercent: -100, duration: 1.05, ease: "expo.inOut" }, "-=0.05");
        },
      });
    });
  } else {
    if (loader) loader.hidden = true;
    showIntro();
  }

  /* ---------- Hamburger-menü ---------- */
  const menu = document.getElementById("menu");
  const toggle = document.getElementById("menu-toggle");
  if (menu && toggle) {
    const menuTl = gsap.timeline({
      paused: true,
      defaults: { ease: "expo.inOut" },
      onReverseComplete: () => { menu.classList.remove("is-open"); },
    });
    menuTl
      .fromTo(menu, { clipPath: "inset(0% 0% 100% 0%)" }, { clipPath: "inset(0% 0% 0% 0%)", duration: 0.9 }, 0)
      .fromTo(".menu-link", { yPercent: 115 }, { yPercent: 0, duration: 0.9, stagger: 0.07 }, 0.3)
      .fromTo(".menu-side, .menu-idx", { opacity: 0 }, { opacity: 1, duration: 0.7, stagger: 0.04 }, 0.45);
    const setOpen = (open) => {
      if (open) menu.classList.add("is-open");
      menu.setAttribute("aria-hidden", String(!open));
      toggle.setAttribute("aria-expanded", String(open));
      root.classList.toggle("menu-open", open);
      if (lenis) (open ? lenis.stop() : lenis.start());
      if (open) menuTl.play(0); else menuTl.reverse();
    };
    toggle.addEventListener("click", () => setOpen(toggle.getAttribute("aria-expanded") !== "true"));
    menu.querySelectorAll(".menu-link").forEach((link) => link.addEventListener("click", () => setOpen(false)));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") setOpen(false);
    });
  }

  /* ---------- Szekciók görgetéshez kötve ---------- */
  document.querySelectorAll("[data-words]").forEach((el) => {
    const words = wrapWords(el);
    if (reduce) return;
    gsap.fromTo(words, { opacity: 0.12 }, {
      opacity: 1, ease: "none", stagger: 0.12,
      scrollTrigger: { trigger: el, start: "top 80%", end: "bottom 55%", scrub: true },
    });
  });

  const revealTargets = (scope = document) => {
    const els = [...scope.querySelectorAll("[data-reveal]:not([data-rv])")];
    if (!els.length) return;
    els.forEach((el) => el.setAttribute("data-rv", ""));
    if (reduce) return;
    gsap.set(els, { opacity: 0, y: 44 });
    ScrollTrigger.batch(els, {
      start: "top 90%",
      once: true,
      onEnter: (batch) => gsap.to(batch, { opacity: 1, y: 0, duration: 1.2, stagger: 0.1, ease: "expo.out" }),
    });
  };
  revealTargets();
  ["content-area", "home-spotlight-grid"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el || !("MutationObserver" in window)) return;
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; revealTargets(el); ScrollTrigger.refresh(); });
    }).observe(el, { childList: true, subtree: true });
  });

  // Kategóriák: vízszintesen görgetett, rögzített szekció (asztali nézet)
  const track = document.getElementById("home-mode-grid");
  const section = document.getElementById("home-mode-section");
  if (track && section && desktop && !reduce) {
    const distance = () => Math.max(0, track.scrollWidth - section.clientWidth);
    gsap.to(track, {
      x: () => -distance(),
      ease: "none",
      scrollTrigger: { trigger: section, start: "top top", end: () => `+=${distance()}`, pin: true, scrub: 1, invalidateOnRefresh: true },
    });
  }

  if (!reduce) {
    gsap.to(".home-landing .hero-inner, .hero-compact .hero-inner", {
      yPercent: -12, opacity: 0.2, ease: "none",
      scrollTrigger: { trigger: ".hero", start: "top top", end: "bottom top", scrub: true },
    });
  }

  /* ---------- Fejléc állapota ---------- */
  const header = document.getElementById("site-header");
  ScrollTrigger.create({
    start: 0, end: "max",
    onUpdate: () => header && header.classList.toggle("is-scrolled", window.scrollY > 8),
  });

  /* ---------- "/" a kereséshez ---------- */
  const search = document.getElementById("search-input");
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && search && !/input|textarea|select/i.test(document.activeElement?.tagName || "")) {
      event.preventDefault();
      if (lenis) lenis.scrollTo(search, { offset: -120, duration: 1.2 });
      search.focus({ preventScroll: true });
    }
  });

  window.addEventListener("load", () => ScrollTrigger.refresh());
  if (document.fonts?.ready) document.fonts.ready.then(() => ScrollTrigger.refresh());
})();
