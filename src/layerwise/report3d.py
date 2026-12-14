"""The 3D view in the HTML report: the model itself, to turn and zoom in the browser.

Paul, 11/12/2026: a 3D view embedded in the report. The report is one file that opens anywhere with nothing
alongside it, so this is too: the mesh goes in as data (corners packed to 16 bits each over the part's size, three
corner numbers and a colour number per triangle, deflated and written as base64), and a small viewer written for
it, plain WebGL with no library, draws it. Nothing is fetched from anywhere.

What it shows:
  Checks     the model coloured by every check's worst result per face, as the report's pictures are
  Fixed      (when Scan and Fix has changed the model) the model as it stands, the faces the fixes added in green,
             and what they cut off the original faintly in red
  Original   (the same) the part as it was opened, with what the fixes add faintly in green over it

The faint part is drawn the way the window's Compare view draws it: after the solid one, without writing depth,
pushed a hair back, so only what stands clear of the solid model shows.

A browser without WebGL, or without the built-in inflate (DecompressionStream: every current browser has it),
says so in the card and the report's pictures still stand. On paper the card is left out.
"""
from __future__ import annotations

import base64
import json
import zlib
from dataclasses import dataclass

import numpy as np

from layerwise import brand, compare
from layerwise.rules import Severity

MAX_TRIANGLES = 1_200_000        # both meshes together: beyond this the file would be too heavy to mail
L = brand.THEMES["light"]

# colour numbers, the same in the data and in the viewer's palette
NEUTRAL, OK, WARN, FAIL, SUPPORT, ADDED, REMOVED = range(7)
_OF_SEVERITY = {int(Severity.NEUTRAL): NEUTRAL, int(Severity.OK): OK, int(Severity.WARN): WARN,
                int(Severity.FAIL): FAIL, int(Severity.SUPPORT): SUPPORT}


@dataclass
class View3D:
    mesh: object                         # trimesh: the model as it stands
    cats: np.ndarray | None = None       # per triangle Severity (the combined result), or None when no check ran
    original: object | None = None       # trimesh: the part as opened, when a fix has changed it
    diff: object | None = None           # compare.Diff of the two


def _pack(*arrays: np.ndarray) -> str:
    raw = b"".join(np.ascontiguousarray(a).tobytes() for a in arrays)
    return base64.b64encode(zlib.compress(raw, 6)).decode("ascii")


def _quantise(vertices: np.ndarray, lo: np.ndarray, scale: float) -> np.ndarray:
    q = np.round((np.asarray(vertices, dtype=np.float64) - lo) / scale * 65535.0)
    return np.clip(q, 0, 65535).astype("<u2")


def payload(view: View3D) -> dict | None:
    """Everything the viewer needs, as one JSON-able dict; None when the model is too big to embed."""
    now, orig, d = view.mesh, view.original, view.diff
    if orig is None or d is None or not d.changed:
        orig = d = None
    n_all = len(now.faces) + (len(orig.faces) if orig is not None else 0)
    if n_all == 0 or n_all > MAX_TRIANGLES:
        return None
    pts = [np.asarray(now.vertices)] + ([np.asarray(orig.vertices)] if orig is not None else [])
    lo = np.min([p.min(axis=0) for p in pts], axis=0)
    hi = np.max([p.max(axis=0) for p in pts], axis=0)
    scale = float(max((hi - lo).max(), 1e-6))
    cats = np.zeros(len(now.faces), dtype=np.uint8)
    if view.cats is not None and len(view.cats) == len(now.faces):
        src = np.asarray(view.cats, dtype=np.int64)
        for sev, number in _OF_SEVERITY.items():
            cats[src == sev] = number
    tint = np.zeros(len(now.faces), dtype=np.uint8)
    out = {"lo": [float(v) for v in lo], "scale": scale, "size": [float(v) for v in (hi - lo)],
           "palette": [L["NEUTRAL"], brand.OK, brand.WARN, brand.FAIL, L["SUPPORT"], compare.ADDED, compare.REMOVED],
           "checked": view.cats is not None, "summary": d.summary() if d is not None else ""}
    if d is not None:
        tint[np.asarray(d.added, dtype=np.int64)] = ADDED
    out["now"] = {"nv": int(len(now.vertices)), "nf": int(len(now.faces)),
                  "blob": _pack(_quantise(now.vertices, lo, scale), np.asarray(now.faces, dtype="<u4"), cats, tint)}
    if orig is not None:
        gone = np.zeros(len(orig.faces), dtype=np.uint8)
        gone[np.asarray(d.removed, dtype=np.int64)] = 1
        out["orig"] = {"nv": int(len(orig.vertices)), "nf": int(len(orig.faces)),
                       "blob": _pack(_quantise(orig.vertices, lo, scale), np.asarray(orig.faces, dtype="<u4"), gone)}
    return out


CSS = """
    .view3d .v3d-bar { display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center; margin-bottom: 10px; }
    .view3d .v3d-bar span { display: inline-flex; gap: 4px; flex-wrap: wrap; }
    .view3d button {
      font: inherit; font-size: 13px; padding: 5px 12px; border-radius: 5px; cursor: pointer;
      background: var(--paper); color: var(--navy); border: 1px solid var(--track);
    }
    .view3d button:hover { border-color: var(--blue); }
    .view3d button.on { background: var(--navy); color: #fff; border-color: var(--navy); }
    .view3d .v3d-wrap {
      position: relative; height: 520px; border-radius: 6px; overflow: hidden;
      background: linear-gradient(#F4F7FC, #DCE4F1); border: 1px solid var(--track);
    }
    .view3d canvas { width: 100%; height: 100%; display: block; touch-action: none; cursor: grab; outline: none; }
    .view3d canvas:active { cursor: grabbing; }
    .view3d .v3d-msg {
      position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
      text-align: center; padding: 24px; color: var(--grey); font-size: 14px; pointer-events: none;
    }
    .view3d .v3d-help { margin-top: 8px; font-size: 12.5px; color: var(--light); }
    @media (max-width: 640px) { .view3d .v3d-wrap { height: 360px; } }
    @media print { .view3d { display: none; } }
"""

# The viewer. Plain script, no template fields: the data comes from the JSON block beside it.
JS = r"""
(function () {
  'use strict';
  var D = JSON.parse(document.getElementById('lw3d-data').textContent);
  var cv = document.getElementById('lw3d'), msg = document.getElementById('lw3d-msg');
  var legend = document.getElementById('lw3d-legend');
  function say(text) { msg.textContent = text; msg.style.display = text ? 'flex' : 'none'; }
  var gl = cv.getContext('webgl', { antialias: true, alpha: true }) || cv.getContext('experimental-webgl');
  if (!gl) { say('This browser cannot draw the 3D view (no WebGL). The pictures in this report show the same model.'); return; }
  if (typeof DecompressionStream === 'undefined') {
    say('This browser is too old to unpack the 3D view. The pictures in this report show the same model.'); return;
  }

  function inflate(b64) {
    var bin = atob(b64), n = bin.length, u = new Uint8Array(n);
    for (var i = 0; i < n; i++) u[i] = bin.charCodeAt(i);
    var stream = new Blob([u]).stream().pipeThrough(new DecompressionStream('deflate'));
    return new Response(stream).arrayBuffer();
  }

  // ---- shaders: flat colour per triangle from a small palette, lit from the camera
  function shader(type, src) {
    var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  var prog = gl.createProgram();
  gl.attachShader(prog, shader(gl.VERTEX_SHADER,
    'attribute vec3 a_pos; attribute vec3 a_nor; attribute float a_cat;' +
    'uniform mat4 u_mvp; uniform mat3 u_rot; uniform vec3 u_pal[7];' +
    'varying vec3 v_col; varying vec3 v_n;' +
    'void main() { gl_Position = u_mvp * vec4(a_pos, 1.0); v_n = u_rot * a_nor; v_col = u_pal[int(a_cat + 0.5)]; }'));
  gl.attachShader(prog, shader(gl.FRAGMENT_SHADER,
    'precision mediump float; varying vec3 v_col; varying vec3 v_n; uniform float u_alpha;' +
    'void main() { vec3 n = normalize(v_n);' +
    '  float d = 0.34 + 0.50 * abs(n.z) + 0.22 * abs(dot(n, normalize(vec3(-0.45, 0.55, 0.70))));' +
    '  gl_FragColor = vec4(v_col * min(d, 1.08), u_alpha); }'));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { say('The 3D view could not start on this graphics driver.'); return; }
  gl.useProgram(prog);
  var A = { pos: gl.getAttribLocation(prog, 'a_pos'), nor: gl.getAttribLocation(prog, 'a_nor'), cat: gl.getAttribLocation(prog, 'a_cat') };
  var U = { mvp: gl.getUniformLocation(prog, 'u_mvp'), rot: gl.getUniformLocation(prog, 'u_rot'),
            pal: gl.getUniformLocation(prog, 'u_pal'), alpha: gl.getUniformLocation(prog, 'u_alpha') };
  var pal = new Float32Array(21);
  D.palette.forEach(function (hex, i) {
    var v = parseInt(hex.slice(1), 16);
    pal[i * 3] = ((v >> 16) & 255) / 255; pal[i * 3 + 1] = ((v >> 8) & 255) / 255; pal[i * 3 + 2] = (v & 255) / 255;
  });
  gl.uniform3fv(U.pal, pal);

  // ---- meshes: unpacked to one corner per triangle corner, so every triangle is flat and has its own colour
  function buffer(data) { var b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return b; }
  function unpack(m, buf, extras) {
    var o = 0;
    var v = new Uint16Array(buf.slice(o, o += m.nv * 6));
    var f = new Uint32Array(buf.slice(o, o += m.nf * 12));
    var per = [];
    for (var e = 0; e < extras; e++) per.push(new Uint8Array(buf.slice(o, o += m.nf)));
    var pos = new Float32Array(m.nf * 9), nor = new Float32Array(m.nf * 9), k = D.scale / 65535;
    for (var t = 0; t < m.nf; t++) {
      var p = t * 9;
      for (var c = 0; c < 3; c++) {
        var i = f[t * 3 + c] * 3;
        pos[p + c * 3] = D.lo[0] + v[i] * k; pos[p + c * 3 + 1] = D.lo[1] + v[i + 1] * k; pos[p + c * 3 + 2] = D.lo[2] + v[i + 2] * k;
      }
      var ux = pos[p + 3] - pos[p], uy = pos[p + 4] - pos[p + 1], uz = pos[p + 5] - pos[p + 2];
      var wx = pos[p + 6] - pos[p], wy = pos[p + 7] - pos[p + 1], wz = pos[p + 8] - pos[p + 2];
      var nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx;
      var len = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
      for (c = 0; c < 3; c++) { nor[p + c * 3] = nx / len; nor[p + c * 3 + 1] = ny / len; nor[p + c * 3 + 2] = nz / len; }
    }
    return { nf: m.nf, pos: pos, nor: nor, per: per };
  }
  function corners(perFace) {                        // one colour number per triangle -> one per corner
    var out = new Uint8Array(perFace.length * 3);
    for (var t = 0; t < perFace.length; t++) { out[t * 3] = out[t * 3 + 1] = out[t * 3 + 2] = perFace[t]; }
    return out;
  }
  function subset(mesh, pick) {                      // the triangles where pick[t] is set, as their own buffers
    var n = 0, t;
    for (t = 0; t < mesh.nf; t++) if (pick[t]) n++;
    if (!n) return null;
    var pos = new Float32Array(n * 9), nor = new Float32Array(n * 9), q = 0;
    for (t = 0; t < mesh.nf; t++) if (pick[t]) {
      pos.set(mesh.pos.subarray(t * 9, t * 9 + 9), q); nor.set(mesh.nor.subarray(t * 9, t * 9 + 9), q); q += 9;
    }
    return { n: n * 3, pos: buffer(pos), nor: buffer(nor) };
  }

  var scene = { now: null, orig: null }, mode = D.checked ? 'checks' : 'model';

  // ---- camera: turns about the part's centre with Z up
  var C = [D.lo[0] + D.size[0] / 2, D.lo[1] + D.size[1] / 2, D.lo[2] + D.size[2] / 2];
  var R = 0.5 * Math.sqrt(D.size[0] * D.size[0] + D.size[1] * D.size[1] + D.size[2] * D.size[2]);
  var FOV = 28 * Math.PI / 180;
  var VIEWS = { iso: [-50, 28], top: [-90, 89.9], front: [-90, 0], right: [0, 0], under: [-50, -38] };
  var cam = {};
  function setView(name) {
    cam.yaw = VIEWS[name][0] * Math.PI / 180; cam.pitch = VIEWS[name][1] * Math.PI / 180;
    cam.dist = R / Math.sin(FOV / 2) * 1.08; cam.tx = C[0]; cam.ty = C[1]; cam.tz = C[2];
    draw();
  }
  function eye() {
    var cp = Math.cos(cam.pitch);
    return [cam.tx + cam.dist * cp * Math.cos(cam.yaw), cam.ty + cam.dist * cp * Math.sin(cam.yaw), cam.tz + cam.dist * Math.sin(cam.pitch)];
  }
  function basis() {                                 // right, up, back (unit), from the angles
    var cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw), cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    return { r: [-sy, cy, 0], u: [-sp * cy, -sp * sy, cp], b: [cp * cy, cp * sy, sp] };
  }

  var pending = false;
  function draw() { if (!pending) { pending = true; requestAnimationFrame(render); } }
  function bind(mesh, cat) {
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.pos); gl.enableVertexAttribArray(A.pos); gl.vertexAttribPointer(A.pos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.nor); gl.enableVertexAttribArray(A.nor); gl.vertexAttribPointer(A.nor, 3, gl.FLOAT, false, 0, 0);
    if (typeof cat === 'number') { gl.disableVertexAttribArray(A.cat); gl.vertexAttrib1f(A.cat, cat); }
    else { gl.bindBuffer(gl.ARRAY_BUFFER, cat); gl.enableVertexAttribArray(A.cat); gl.vertexAttribPointer(A.cat, 1, gl.UNSIGNED_BYTE, false, 0, 0); }
  }
  function render() {
    pending = false;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.max(1, Math.round(cv.clientWidth * dpr)), h = Math.max(1, Math.round(cv.clientHeight * dpr));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!scene.now) return;
    var e = eye(), B = basis();
    var de = Math.sqrt((e[0] - C[0]) * (e[0] - C[0]) + (e[1] - C[1]) * (e[1] - C[1]) + (e[2] - C[2]) * (e[2] - C[2]));
    var near = Math.max(de - R * 1.05, de / 400, R / 2000), far = de + R * 1.05;
    var f = 1 / Math.tan(FOV / 2), asp = w / h;
    if (asp < 1) f *= asp;                           // a tall window: fit the width instead
    // view (rows r, u, b; translation -eye) then perspective, written out column-major
    var tx = -(B.r[0] * e[0] + B.r[1] * e[1] + B.r[2] * e[2]);
    var ty = -(B.u[0] * e[0] + B.u[1] * e[1] + B.u[2] * e[2]);
    var tz = -(B.b[0] * e[0] + B.b[1] * e[1] + B.b[2] * e[2]);
    var px = f / asp, py = f, pz = (far + near) / (near - far), pw = 2 * far * near / (near - far);
    var mvp = new Float32Array([
      px * B.r[0], py * B.u[0], pz * B.b[0], -B.b[0],
      px * B.r[1], py * B.u[1], pz * B.b[1], -B.b[1],
      px * B.r[2], py * B.u[2], pz * B.b[2], -B.b[2],
      px * tx, py * ty, pz * tz + pw, -tz]);
    gl.uniformMatrix4fv(U.mvp, false, mvp);
    gl.uniformMatrix3fv(U.rot, false, new Float32Array([B.r[0], B.u[0], B.b[0], B.r[1], B.u[1], B.b[1], B.r[2], B.u[2], B.b[2]]));
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.disable(gl.BLEND); gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.uniform1f(U.alpha, 1.0);
    var solid = mode === 'original' ? scene.orig : scene.now;
    var cat = mode === 'checks' ? scene.now.cats : mode === 'fixed' ? scene.now.tint : 0;
    bind(solid, cat);
    gl.drawArrays(gl.TRIANGLES, 0, solid.n);
    var ghost = mode === 'fixed' ? scene.removed : mode === 'original' ? scene.added : null;
    if (ghost) {
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1.0, 4.0);
      gl.uniform1f(U.alpha, 0.45);
      bind(ghost, mode === 'fixed' ? 6 : 5);
      gl.drawArrays(gl.TRIANGLES, 0, ghost.n);
      gl.depthMask(true);
    }
  }

  // ---- the buttons and the key under the view
  var KEY = { ok: [1, 'OK'], warn: [2, 'Struggles'], fail: [3, 'Fails'], support: [4, 'Needs support'], none: [0, 'Not flagged'],
              added: [5, 'Added by the fixes'], removed: [6, 'Removed by the fixes'], same: [0, 'Unchanged'] };
  function setMode(m) {
    mode = m;
    var all = document.querySelectorAll('.view3d [data-mode]');
    for (var i = 0; i < all.length; i++) all[i].className = all[i].getAttribute('data-mode') === m ? 'on' : '';
    var keys = m === 'checks' ? ['ok', 'warn', 'fail', 'support', 'none'] : m === 'fixed' ? ['added', 'removed', 'same']
             : m === 'original' ? ['added', 'same'] : [];
    legend.innerHTML = keys.map(function (k) {
      return '<span><span class="dot" style="background:' + D.palette[KEY[k][0]] + (k === 'added' && m === 'original' || k === 'removed' ? ';opacity:.55' : '') +
             '"></span>' + KEY[k][1] + (k === 'added' && m === 'original' ? ' (shown faintly)' : '') + '</span>';
    }).join('') + (m !== 'checks' && D.summary ? '<span>' + D.summary + '</span>' : '');
    draw();
  }
  document.querySelector('.view3d').addEventListener('click', function (ev) {
    var b = ev.target.closest ? ev.target.closest('button') : null;
    if (!b) return;
    if (b.hasAttribute('data-mode')) setMode(b.getAttribute('data-mode'));
    if (b.hasAttribute('data-view')) setView(b.getAttribute('data-view'));
  });

  // ---- mouse, wheel and touch
  var ptrs = {}, pinch = 0;
  function count() { return Object.keys(ptrs).length; }
  function pan(dx, dy) {
    var B = basis(), k = 2 * cam.dist * Math.tan(FOV / 2) / Math.max(cv.clientHeight, 1);
    cam.tx += (-dx * B.r[0] + dy * B.u[0]) * k; cam.ty += (-dx * B.r[1] + dy * B.u[1]) * k; cam.tz += (-dx * B.r[2] + dy * B.u[2]) * k;
  }
  function zoom(factor) { cam.dist = Math.min(Math.max(cam.dist * factor, R * 0.02), R * 40); }
  cv.addEventListener('pointerdown', function (ev) {
    cv.setPointerCapture(ev.pointerId);
    ptrs[ev.pointerId] = { x: ev.clientX, y: ev.clientY, pan: ev.button === 2 || ev.button === 1 || ev.shiftKey };
    pinch = 0;
  });
  cv.addEventListener('pointermove', function (ev) {
    var p = ptrs[ev.pointerId];
    if (!p) return;
    var dx = ev.clientX - p.x, dy = ev.clientY - p.y;
    p.x = ev.clientX; p.y = ev.clientY;
    if (count() >= 2) {                              // two fingers: spread to zoom, drag to move
      var ids = Object.keys(ptrs), a = ptrs[ids[0]], b = ptrs[ids[1]];
      var gap = Math.sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
      if (pinch > 0 && gap > 0) zoom(pinch / gap);
      pinch = gap;
      pan(dx / 2, dy / 2);
    } else if (p.pan) {
      pan(dx, dy);
    } else {
      cam.yaw -= dx * 0.008;
      cam.pitch = Math.min(Math.max(cam.pitch + dy * 0.008, -1.568), 1.568);
    }
    draw();
  });
  function up(ev) { delete ptrs[ev.pointerId]; pinch = 0; }
  cv.addEventListener('pointerup', up);
  cv.addEventListener('pointercancel', up);
  cv.addEventListener('wheel', function (ev) { ev.preventDefault(); zoom(Math.exp(ev.deltaY * (ev.deltaMode ? 0.05 : 0.0012))); draw(); }, { passive: false });
  cv.addEventListener('contextmenu', function (ev) { ev.preventDefault(); });
  cv.addEventListener('dblclick', function () { setView('iso'); });
  window.addEventListener('resize', draw);
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(draw).observe(cv);

  // ---- load
  var jobs = [inflate(D.now.blob)];
  if (D.orig) jobs.push(inflate(D.orig.blob));
  Promise.all(jobs).then(function (bufs) {
    var now = unpack(D.now, bufs[0], 2);
    scene.now = { n: now.nf * 3, pos: buffer(now.pos), nor: buffer(now.nor), cats: buffer(corners(now.per[0])), tint: buffer(corners(now.per[1])) };
    if (D.orig) {
      var orig = unpack(D.orig, bufs[1], 1);
      scene.orig = { n: orig.nf * 3, pos: buffer(orig.pos), nor: buffer(orig.nor) };
      scene.removed = subset(orig, orig.per[0]);
      scene.added = subset(now, now.per[1]);
    }
    say('');
    setMode(mode);
    setView('iso');
  }).catch(function (err) {
    say('The 3D view could not be unpacked in this browser. The pictures in this report show the same model.');
    if (window.console) console.error(err);
  });
})();
"""


def section(view: View3D) -> str:
    """The card for the report: buttons, the canvas, the key, the data and the viewer. Empty when the model is too
    big to embed."""
    data = payload(view)
    if data is None:
        return ""
    modes = []
    if data["checked"]:
        modes.append(("checks", "Checks"))
    if "orig" in data:
        modes += [("fixed", "Fixed"), ("original", "Original")]
    mode_buttons = "".join(f'<button type="button" data-mode="{k}">{label}</button>' for k, label in modes)
    view_buttons = "".join(f'<button type="button" data-view="{k}">{label}</button>' for k, label in
                           (("iso", "Isometric"), ("top", "Top"), ("front", "Front"), ("right", "Right"),
                            ("under", "From below")))
    intro = ("The model itself. " + ("Checks colours it by every check's worst result per face; Fixed and Original "
                                     "show what Scan and Fix changed. " if "orig" in data else ""))
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return f"""
<div class="card view3d" style="margin-top:16px">
  <h2>3D view</h2>
  <div style="font-size:13px;margin-bottom:10px">{intro}Drag to turn it, scroll to zoom, right-drag or Shift-drag to move
  it, double-click to start again.</div>
  <div class="v3d-bar">{f'<span>{mode_buttons}</span>' if len(modes) > 1 else ''}<span>{view_buttons}</span></div>
  <div class="v3d-wrap"><canvas id="lw3d" tabindex="0"></canvas><div class="v3d-msg" id="lw3d-msg">Unpacking the 3D view...</div></div>
  <div class="legend" id="lw3d-legend"></div>
  <script type="application/json" id="lw3d-data">{blob}</script>
  <script>{JS}</script>
</div>
"""
