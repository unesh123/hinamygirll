/* ============================================================
   HINA — app.js
   Loader, split-text, scroll reveals, magnetic buttons,
   card tilt, custom cursor, clock, scroll progress.
   Vanilla, no dependencies, reduced-motion aware.
   ============================================================ */
(function () {
  'use strict';

  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var fine = window.matchMedia && window.matchMedia('(hover:hover) and (pointer:fine)').matches;
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };

  /* ---------------- 1. split hero word into glyphs ---------------- */
  function splitHero() {
    var word = $('[data-split]');
    if (!word) return;
    var text = word.textContent.trim();
    word.textContent = '';
    var frag = document.createDocumentFragment();
    for (var i = 0; i < text.length; i++) {
      var s = document.createElement('span');
      s.className = 'ch';
      s.textContent = text[i];
      s.style.transitionDelay = (0.16 + i * 0.075).toFixed(3) + 's';
      frag.appendChild(s);
    }
    word.appendChild(frag);
  }

  /* ---------------- 2. split headings into line masks ---------------- */
  function splitLines(el) {
    if (!el || el.dataset.splitDone) return;
    var raw = el.textContent.replace(/\s+/g, ' ').trim();
    el.dataset.splitDone = '1';
    el.textContent = '';

    /* manual line breaks authored with "|" in markup, else auto by width */
    var parts = raw.split('|');
    parts.forEach(function (part) {
      var ln = document.createElement('span');
      ln.className = 'ln';
      var inner = document.createElement('span');
      inner.textContent = part.trim();
      ln.appendChild(inner);
      el.appendChild(ln);
    });
  }

  /* ---------------- 3. loader ---------------- */
  function runLoader(done) {
    var loader = $('#loader');
    var bar = $('#loaderBar');
    var count = $('#loaderCount');
    if (!loader) { done(); return; }

    var p = 0;
    var tick = setInterval(function () {
      p += Math.random() * 16 + 6;
      if (p > 100) p = 100;
      if (bar) bar.style.width = p + '%';
      if (count) count.textContent = (p < 10 ? '0' : '') + Math.floor(p);
      if (p >= 100) {
        clearInterval(tick);
        setTimeout(function () {
          loader.classList.add('is-done');
          document.body.classList.add('is-ready');
          done();
        }, 260);
      }
    }, 110);
  }

  /* ---------------- 4. scroll reveals ---------------- */
  function initReveals() {
    var targets = $$('[data-reveal], [data-lines]');
    if (!('IntersectionObserver' in window) || reduced) {
      targets.forEach(function (t) { t.classList.add('is-in'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) {
          e.target.classList.add('is-in');
          io.unobserve(e.target);
        }
      });
    }, { rootMargin: '0px 0px -12% 0px', threshold: 0.12 });
    targets.forEach(function (t) { io.observe(t); });
  }

  /* ---------------- 5. nav stuck + progress ---------------- */
  function initScrollChrome() {
    var nav = $('#nav');
    var bar = document.createElement('div');
    bar.className = 'progress';
    document.body.appendChild(bar);

    var raf = false;
    function update() {
      raf = false;
      var y = window.scrollY || window.pageYOffset;
      if (nav) nav.classList.toggle('is-stuck', y > 40);
      var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      bar.style.width = Math.min(100, (y / max) * 100) + '%';
    }
    window.addEventListener('scroll', function () {
      if (!raf) { raf = true; requestAnimationFrame(update); }
    }, { passive: true });
    update();
  }

  /* ---------------- 6. custom cursor ---------------- */
  function initCursor() {
    if (!fine || reduced) return;
    var cur = $('#cursor');
    if (!cur) return;
    var label = document.createElement('span');
    label.className = 'cursor__label';
    label.textContent = 'View';
    cur.appendChild(label);
    document.body.classList.add('has-cursor');

    var x = window.innerWidth / 2, y = window.innerHeight / 2;
    var rx = x, ry = y;

    window.addEventListener('mousemove', function (e) {
      x = e.clientX; y = e.clientY;
      cur.style.transform = 'translate3d(' + x + 'px,' + y + 'px,0)';
    }, { passive: true });

    (function loop() {
      rx += (x - rx) * 0.16;
      ry += (y - ry) * 0.16;
      var ring = cur.querySelector('.cursor__ring');
      if (ring) ring.style.transform = 'translate(-50%,-50%) translate(' + (rx - x) + 'px,' + (ry - y) + 'px)';
      requestAnimationFrame(loop);
    })();

    $$('[data-cursor]').forEach(function (el) {
      var mode = el.getAttribute('data-cursor');
      el.addEventListener('mouseenter', function () {
        cur.classList.add(mode === 'view' ? 'is-view' : 'is-link');
        if (mode === 'view') label.textContent = 'View';
      });
      el.addEventListener('mouseleave', function () {
        cur.classList.remove('is-view', 'is-link');
      });
    });
  }

  /* ---------------- 7. magnetic buttons ---------------- */
  function initMagnetic() {
    if (!fine || reduced) return;
    $$('[data-magnetic]').forEach(function (el) {
      el.addEventListener('mousemove', function (e) {
        var r = el.getBoundingClientRect();
        var mx = e.clientX - r.left - r.width / 2;
        var my = e.clientY - r.top - r.height / 2;
        el.classList.add('is-pulling');
        el.style.transform = 'translate(' + (mx * 0.22) + 'px,' + (my * 0.28) + 'px)';
      });
      el.addEventListener('mouseleave', function () {
        el.classList.remove('is-pulling');
        el.style.transform = '';
      });
    });
  }

  /* ---------------- 8. card tilt ---------------- */
  function initTilt() {
    if (!fine || reduced) return;
    $$('[data-tilt]').forEach(function (card) {
      card.addEventListener('mousemove', function (e) {
        var r = card.getBoundingClientRect();
        var px = (e.clientX - r.left) / r.width - 0.5;
        var py = (e.clientY - r.top) / r.height - 0.5;
        card.classList.add('is-tilting');
        card.style.transform =
          'perspective(1100px) rotateY(' + (px * 5.5).toFixed(2) + 'deg) rotateX(' +
          (-py * 4.5).toFixed(2) + 'deg) translateZ(0)';
      });
      card.addEventListener('mouseleave', function () {
        card.classList.remove('is-tilting');
        card.style.transform = '';
      });
    });
  }

  /* ---------------- 9. clock (Kathmandu, UTC+5:45) ---------------- */
  function initClock() {
    var el = $('#clock');
    if (!el) return;
    function tick() {
      var now = new Date();
      var utc = now.getTime() + now.getTimezoneOffset() * 60000;
      var ktm = new Date(utc + 5.75 * 3600000);
      var hh = String(ktm.getHours()).padStart(2, '0');
      var mm = String(ktm.getMinutes()).padStart(2, '0');
      var ss = String(ktm.getSeconds()).padStart(2, '0');
      el.textContent = hh + ':' + mm + ':' + ss + ' NPT';
    }
    tick();
    setInterval(tick, 1000);
  }

  /* ---------------- 10. smooth anchor scroll ---------------- */
  function initAnchors() {
    $$('a[href^="#"]').forEach(function (a) {
      a.addEventListener('click', function (e) {
        var id = a.getAttribute('href');
        if (!id || id === '#') return;
        var t = document.querySelector(id);
        if (!t) return;
        e.preventDefault();
        var top = t.getBoundingClientRect().top + window.scrollY - 10;
        window.scrollTo({ top: top, behavior: reduced ? 'auto' : 'smooth' });
      });
    });
  }

  /* ---------------- 11. adaptive quality ---------------- */
  function initPerf() {
    if (!window.HinaStage) return;
    var frames = 0, t0 = performance.now(), checked = 0;
    function sample(now) {
      frames++;
      if (now - t0 > 1200) {
        var fps = (frames * 1000) / (now - t0);
        if (fps < 34 && checked < 2) {
          checked++;
          window.HinaStage.setQuality(0.72 - checked * 0.12);
        }
        frames = 0; t0 = now;
      }
      if (checked < 2) requestAnimationFrame(sample);
    }
    requestAnimationFrame(sample);
  }

  /* ---------------- boot ---------------- */
  function boot() {
    splitHero();
    $$('[data-lines]').forEach(splitLines);
    initScrollChrome();
    initCursor();
    initMagnetic();
    initTilt();
    initClock();
    initAnchors();
    initPerf();
    initReveals();

    document.body.classList.add('is-locked');
    runLoader(function () {
      document.body.classList.remove('is-locked');
      initReveals();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
