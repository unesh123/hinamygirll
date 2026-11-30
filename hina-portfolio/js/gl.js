/* ============================================================
   HINA — gl.js
   Hand-written WebGL1 cinematic stage:
   raymarched chrome sphere + orbital ring + reflective floor,
   volumetric haze, then a post pass (bloom, chromatic aberration,
   filmic tonemap, grain, vignette).
   No libraries. Graceful CSS fallback if WebGL is unavailable.
   ============================================================ */
(function () {
  'use strict';

  var canvas = document.getElementById('gl');
  if (!canvas) return;

  var gl = null;
  try {
    gl = canvas.getContext('webgl', {
      antialias: false,
      alpha: false,
      depth: false,
      stencil: false,
      premultipliedAlpha: false,
      powerPreference: 'high-performance'
    }) || canvas.getContext('experimental-webgl');
  } catch (e) { gl = null; }

  if (!gl) {
    canvas.style.display = 'none';
    document.body.classList.add('no-gl');
    return;
  }

  /* ---------------- shaders ---------------- */

  var VERT = [
    'attribute vec2 aPos;',
    'varying vec2 vUv;',
    'void main(){',
    '  vUv = aPos * 0.5 + 0.5;',
    '  gl_Position = vec4(aPos, 0.0, 1.0);',
    '}'
  ].join('\n');

  var SCENE = [
    'precision highp float;',
    'varying vec2 vUv;',
    'uniform vec2 uRes;',
    'uniform float uTime;',
    'uniform vec2 uMouse;',
    'uniform float uScroll;',
    'uniform float uReveal;',

    'float hash13(vec3 p){',
    '  p = fract(p * 0.3183099 + 0.1);',
    '  p *= 17.0;',
    '  return fract(p.x * p.y * p.z * (p.x + p.y + p.z));',
    '}',

    'float noise3(vec3 x){',
    '  vec3 i = floor(x);',
    '  vec3 f = fract(x);',
    '  f = f * f * (3.0 - 2.0 * f);',
    '  float n000 = hash13(i + vec3(0.0,0.0,0.0));',
    '  float n100 = hash13(i + vec3(1.0,0.0,0.0));',
    '  float n010 = hash13(i + vec3(0.0,1.0,0.0));',
    '  float n110 = hash13(i + vec3(1.0,1.0,0.0));',
    '  float n001 = hash13(i + vec3(0.0,0.0,1.0));',
    '  float n101 = hash13(i + vec3(1.0,0.0,1.0));',
    '  float n011 = hash13(i + vec3(0.0,1.0,1.0));',
    '  float n111 = hash13(i + vec3(1.0,1.0,1.0));',
    '  return mix(mix(mix(n000,n100,f.x), mix(n010,n110,f.x), f.y),',
    '             mix(mix(n001,n101,f.x), mix(n011,n111,f.x), f.y), f.z);',
    '}',

    'mat3 rotY(float a){ float c = cos(a), s = sin(a); return mat3(c,0.0,-s, 0.0,1.0,0.0, s,0.0,c); }',
    'mat3 rotX(float a){ float c = cos(a), s = sin(a); return mat3(1.0,0.0,0.0, 0.0,c,-s, 0.0,s,c); }',

    'float sdTorus(vec3 p, vec2 t){',
    '  vec2 q = vec2(length(p.xz) - t.x, p.y);',
    '  return length(q) - t.y;',
    '}',

    'vec3 env(vec3 rd){',
    '  float y = clamp(rd.y * 0.5 + 0.5, 0.0, 1.0);',
    '  vec3 col = mix(vec3(0.010,0.011,0.016), vec3(0.052,0.060,0.080), pow(y, 1.4));',
    '  col += vec3(0.30,0.16,0.07) * pow(1.0 - clamp(abs(rd.y) * 2.2, 0.0, 1.0), 4.0) * 0.55;',
    '  vec3 L = normalize(vec3(0.55,0.62,-0.55));',
    '  float sun = pow(max(dot(rd, L), 0.0), 180.0);',
    '  col += vec3(1.0,0.88,0.68) * sun * 4.0;',
    '  col += vec3(0.55,0.34,0.16) * pow(max(dot(rd, L), 0.0), 8.0) * 0.35;',
    '  vec3 L2 = normalize(vec3(-0.70,0.25,0.50));',
    '  col += vec3(0.16,0.28,0.42) * pow(max(dot(rd, L2), 0.0), 24.0) * 0.60;',
    '  float st = hash13(floor(rd * 190.0));',
    '  float star = smoothstep(0.9972, 1.0, st) * smoothstep(0.0, 0.30, rd.y);',
    '  col += vec3(0.85,0.90,1.0) * star * 1.7;',
    '  return col;',
    '}',

    'vec2 map(vec3 p){',
    '  vec2 res = vec2(1e5, 0.0);',
    '  float pl = p.y + 1.45;',
    '  if (pl < res.x) res = vec2(pl, 1.0);',
    '  vec3 q = p;',
    '  float d = length(q) - 1.0;',
    '  d += 0.026 * noise3(q * 2.6 + vec3(0.0, uTime * 0.12, 0.0));',
    '  if (d < res.x) res = vec2(d, 2.0);',
    '  vec3 rp = rotX(1.15) * rotY(uTime * 0.18) * q;',
    '  float ring = sdTorus(rp, vec2(1.62, 0.013));',
    '  if (ring < res.x) res = vec2(ring, 3.0);',
    '  for (int i = 0; i < 3; i++){',
    '    float fi = float(i);',
    '    float a = uTime * 0.34 + fi * 2.0944;',
    '    vec3 sp = vec3(cos(a) * 2.10, sin(a * 1.3 + fi) * 0.55, sin(a) * 2.10);',
    '    float ds = length(q - sp) - 0.070;',
    '    if (ds < res.x) res = vec2(ds, 4.0);',
    '  }',
    '  return res;',
    '}',

    'vec3 calcNormal(vec3 p){',
    '  vec2 e = vec2(0.0016, 0.0);',
    '  return normalize(vec3(',
    '    map(p + e.xyy).x - map(p - e.xyy).x,',
    '    map(p + e.yxy).x - map(p - e.yxy).x,',
    '    map(p + e.yyx).x - map(p - e.yyx).x));',
    '}',

    'vec3 shade(vec3 p, vec3 n, vec3 rd, float mat){',
    '  vec3 L = normalize(vec3(0.55,0.62,-0.55));',
    '  if (mat < 1.5){',
    '    vec3 refl = reflect(rd, n);',
    '    vec3 col = env(refl) * 0.20;',
    '    vec2 gv = abs(fract(p.xz * 0.5) - 0.5);',
    '    float line = smoothstep(0.470, 0.500, max(gv.x, gv.y));',
    '    col += vec3(0.34,0.27,0.17) * line * 0.10;',
    '    float pool = exp(-length(p.xz) * 0.55);',
    '    col += vec3(0.55,0.34,0.14) * pool * 0.30;',
    '    float fog = 1.0 - exp(-length(p) * 0.055);',
    '    col = mix(col, vec3(0.010,0.011,0.016), fog);',
    '    return col;',
    '  }',
    '  if (mat < 2.5){',
    '    vec3 refl = reflect(rd, n);',
    '    vec3 base = env(refl);',
    '    float fres = pow(1.0 - max(dot(n, -rd), 0.0), 3.0);',
    '    vec3 irid = 0.5 + 0.5 * cos(6.2831 * (vec3(0.0,0.33,0.67) + dot(n, vec3(0.3,0.5,0.8)) * 1.4 + uTime * 0.05));',
    '    vec3 col = base * 0.92 + irid * fres * 0.55;',
    '    col += vec3(1.0,0.86,0.62) * pow(max(dot(n, L), 0.0), 42.0) * 1.4;',
    '    col += vec3(0.35,0.50,0.70) * pow(max(dot(n, normalize(vec3(-0.70,0.25,0.50))), 0.0), 18.0) * 0.5;',
    '    return col;',
    '  }',
    '  if (mat < 3.5){',
    '    return vec3(1.0,0.82,0.52) * 1.45;',
    '  }',
    '  return vec3(0.90,0.92,1.0) * 1.15;',
    '}',

    'void main(){',
    '  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;',
    '  float a = uTime * 0.055 + uMouse.x * 0.45;',
    '  float R = 4.9 - uScroll * 1.15;',
    '  vec3 ro = vec3(sin(a) * R, 0.78 + uMouse.y * 0.38 - uScroll * 0.40, cos(a) * R);',
    '  vec3 ta = vec3(0.0, 0.05 - uScroll * 0.18, 0.0);',
    '  vec3 f = normalize(ta - ro);',
    '  vec3 rgt = normalize(cross(f, vec3(0.0,1.0,0.0)));',
    '  vec3 up = cross(rgt, f);',
    '  vec3 rd = normalize(f * 1.35 + rgt * uv.x + up * uv.y);',

    '  float t = 0.02;',
    '  float mat = 0.0;',
    '  float hit = 0.0;',
    '  for (int i = 0; i < 92; i++){',
    '    vec3 p = ro + rd * t;',
    '    vec2 h = map(p);',
    '    if (h.x < 0.0016 * t){ mat = h.y; hit = 1.0; break; }',
    '    t += h.x * 0.86;',
    '    if (t > 42.0) break;',
    '  }',

    '  vec3 col;',
    '  if (hit > 0.5){',
    '    vec3 p = ro + rd * t;',
    '    vec3 n = calcNormal(p);',
    '    col = shade(p, n, rd, mat);',
    '    float fog = 1.0 - exp(-t * 0.045);',
    '    col = mix(col, vec3(0.012,0.013,0.019), fog * 0.85);',
    '  } else {',
    '    col = env(rd);',
    '  }',

    '  float haze = pow(max(0.0, 1.0 - abs(uv.y) * 1.1), 3.0);',
    '  col += vec3(0.10,0.07,0.04) * haze * 0.35;',

    '  gl_FragColor = vec4(col * uReveal, 1.0);',
    '}'
  ].join('\n');

  var POST = [
    'precision highp float;',
    'varying vec2 vUv;',
    'uniform sampler2D uTex;',
    'uniform vec2 uRes;',
    'uniform float uTime;',
    'uniform float uReveal;',

    'float hash21(vec2 p){',
    '  p = fract(p * vec2(123.34, 456.21));',
    '  p += dot(p, p + 45.32);',
    '  return fract(p.x * p.y);',
    '}',

    'void main(){',
    '  vec2 uv = vUv;',
    '  vec2 d = uv - 0.5;',
    '  float r2 = dot(d, d);',
    '  vec2 off = d * (0.0014 + r2 * 0.0055);',
    '  vec3 col;',
    '  col.r = texture2D(uTex, uv + off).r;',
    '  col.g = texture2D(uTex, uv).g;',
    '  col.b = texture2D(uTex, uv - off).b;',

    '  vec3 glow = vec3(0.0);',
    '  float wsum = 0.0;',
    '  for (int i = 0; i < 12; i++){',
    '    float fi = float(i);',
    '    float ang = fi * 2.39996;',
    '    float rad = 0.010 + fi * 0.0072;',
    '    vec2 o = vec2(cos(ang), sin(ang)) * rad;',
    '    vec3 s = texture2D(uTex, uv + o).rgb;',
    '    float w = 1.0 / (1.0 + fi * 0.35);',
    '    glow += max(s - 0.52, 0.0) * w;',
    '    wsum += w;',
    '  }',
    '  col += (glow / wsum) * 1.10;',

    '  col *= 1.0 - smoothstep(0.16, 0.92, r2 * 1.35) * 0.82;',
    '  col = col / (col + vec3(0.86));',
    '  col = pow(max(col, 0.0), vec3(0.92));',
    '  col = mix(col, col * vec3(1.035,1.0,0.955), 0.65);',

    '  float g = hash21(uv * uRes + fract(uTime) * 137.0);',
    '  col += (g - 0.5) * 0.032;',

    '  gl_FragColor = vec4(col * uReveal, 1.0);',
    '}'
  ].join('\n');

  /* ---------------- gl helpers ---------------- */

  function compile(type, src) {
    var s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      var log = gl.getShaderInfoLog(s);
      gl.deleteShader(s);
      throw new Error('shader compile: ' + log);
    }
    return s;
  }

  function program(fragSrc) {
    var p = gl.createProgram();
    gl.attachShader(p, compile(gl.VERTEX_SHADER, VERT));
    gl.attachShader(p, compile(gl.FRAGMENT_SHADER, fragSrc));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      throw new Error('program link: ' + gl.getProgramInfoLog(p));
    }
    return p;
  }

  var progScene, progPost;
  try {
    progScene = program(SCENE);
    progPost = program(POST);
  } catch (err) {
    canvas.style.display = 'none';
    document.body.classList.add('no-gl');
    if (window.console && console.warn) console.warn('[hina] WebGL stage disabled:', err.message);
    return;
  }

  var buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);

  function bindQuad(p) {
    var loc = gl.getAttribLocation(p, 'aPos');
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  }

  var U = {
    scene: {
      res: gl.getUniformLocation(progScene, 'uRes'),
      time: gl.getUniformLocation(progScene, 'uTime'),
      mouse: gl.getUniformLocation(progScene, 'uMouse'),
      scroll: gl.getUniformLocation(progScene, 'uScroll'),
      reveal: gl.getUniformLocation(progScene, 'uReveal')
    },
    post: {
      tex: gl.getUniformLocation(progPost, 'uTex'),
      res: gl.getUniformLocation(progPost, 'uRes'),
      time: gl.getUniformLocation(progPost, 'uTime'),
      reveal: gl.getUniformLocation(progPost, 'uReveal')
    }
  };

  /* ---------------- render target ---------------- */

  var fbo = gl.createFramebuffer();
  var tex = gl.createTexture();
  var RW = 1, RH = 1;

  function allocTarget(w, h) {
    RW = w; RH = h;
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  /* ---------------- sizing ---------------- */

  var dpr = Math.min(window.devicePixelRatio || 1, 1.75);
  var quality = 1.0;

  function resize() {
    var w = Math.max(1, Math.round(window.innerWidth * dpr * quality));
    var h = Math.max(1, Math.round(window.innerHeight * dpr * quality));
    var maxPx = 1500000;
    if (w * h > maxPx) {
      var k = Math.sqrt(maxPx / (w * h));
      w = Math.round(w * k);
      h = Math.round(h * k);
    }
    canvas.width = w;
    canvas.height = h;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    allocTarget(w, h);
  }

  /* ---------------- state ---------------- */

  var mouse = { x: 0, y: 0, tx: 0, ty: 0 };
  var scroll = 0, scrollT = 0;
  var reveal = 0;
  var time = 0;
  var last = 0;
  var running = true;
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function onMove(e) {
    var t = e.touches ? e.touches[0] : e;
    mouse.tx = (t.clientX / window.innerWidth) * 2 - 1;
    mouse.ty = -((t.clientY / window.innerHeight) * 2 - 1);
  }

  function onScroll() {
    var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    scrollT = Math.min(1, Math.max(0, window.scrollY / max));
  }

  window.addEventListener('mousemove', onMove, { passive: true });
  window.addEventListener('touchmove', onMove, { passive: true });
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', resize);
  document.addEventListener('visibilitychange', function () {
    running = !document.hidden;
    if (running) { last = 0; requestAnimationFrame(frame); }
  });

  resize();
  onScroll();

  /* ---------------- loop ---------------- */

  function frame(now) {
    if (!running) return;
    if (!last) last = now;
    var dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    time += reduced ? dt * 0.15 : dt;

    mouse.x += (mouse.tx - mouse.x) * 0.045;
    mouse.y += (mouse.ty - mouse.y) * 0.045;
    scroll += (scrollT - scroll) * 0.06;
    reveal += (1 - reveal) * 0.02;

    /* scene pass */
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.viewport(0, 0, RW, RH);
    gl.useProgram(progScene);
    bindQuad(progScene);
    gl.uniform2f(U.scene.res, RW, RH);
    gl.uniform1f(U.scene.time, time);
    gl.uniform2f(U.scene.mouse, mouse.x, mouse.y);
    gl.uniform1f(U.scene.scroll, scroll);
    gl.uniform1f(U.scene.reveal, reveal);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    /* post pass */
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.useProgram(progPost);
    bindQuad(progPost);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.uniform1i(U.post.tex, 0);
    gl.uniform2f(U.post.res, canvas.width, canvas.height);
    gl.uniform1f(U.post.time, time);
    gl.uniform1f(U.post.reveal, reveal);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    requestAnimationFrame(frame);
  }

  requestAnimationFrame(frame);

  /* expose a tiny hook so the page can nudge the stage */
  window.HinaStage = {
    setQuality: function (q) {
      quality = Math.max(0.5, Math.min(1, q));
      resize();
    },
    get ready() { return true; }
  };
})();
