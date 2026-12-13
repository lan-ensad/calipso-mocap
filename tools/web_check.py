#!/usr/bin/env python3
"""Playwright harness for web exports: loading, rendering, fps, memory.

Usage:
  tools/web_check.py URL [--browser chromium|firefox] [--duration 20]
                     [--cpu-throttle 4] [--mobile] [--screenshot capture.png]
                     [--json results.json] [--headless] [--timeout 180]
                     [--webgpu] [--executable /snap/bin/chromium] [--inline-workers]
                     [--settle-on REGEX [--settle-timeout 60]] [--landscape]

Measurements:
  - full console ("[gdgs]", "[perf]", "[xr]" lines, errors,
    warnings, page exceptions, tab crash);
  - times since navigation: end of the .wasm and .pck downloads,
    engine start ("[probe] start"), scene ready ("[perf] setup_ms"),
    first sorted frame ("[perf] first_sorted_frame"), or failing that the
    first "[perf]" message;
  - fps: median of the "[perf] fps=..." lines received during --duration
    seconds after the first frame;
  - memory: wasm heap size (WebAssembly.Memory intercepted at
    startup, maximum observed), JS heap (performance.memory, Chromium);
  - context: crossOriginIsolated, WebGL renderer (UNMASKED_RENDERER), WebXR
    (navigator.xr.isSessionSupported for immersive-vr / immersive-ar),
    WebGPU adapter (vendor, architecture);
  - network: end of download of the main files and total of all
    requests (count, bytes received according to Content-Length);
  - PlayCanvas pages (web/): "[probe] device=..." line kept as the
    backend, "[perf] sort_bench_ms" = median of the worker sorts (WebGL2)
    or sum of the GPU sort passes (WebGPU with ?gpuprof);
  - screenshot at the end of the measurement;
  - --settle-on REGEX: after the measurement, wait for a matching console
    line (for example "flux_termine", end of the LOD streaming
    of the PlayCanvas page) before the screenshot, at most --settle-timeout s;
  - --landscape: with --mobile, Pixel 7 held in landscape (viewport width
    and height swapped);
  - --warmup-visit S: first visit of S seconds, then measurement on the
    second visit (PWA service worker already active, like a reload).

Smartphone approximation (Chromium only):
  --cpu-throttle N   CPU slowdown through CDP (Emulation.setCPUThrottlingRate).
                     Limitation: only the main thread of the page is throttled; the
                     workers (Godot threads) and the GPU are not;
  --mobile           viewport, pixel density and user agent of a Pixel 7
                     (Playwright descriptor), touch;
  --inline-workers   run the workers created from a blob: URL (PlayCanvas
                     splat sorting) on the main thread, so that CDP
                     throttling also applies to sorting. Pessimistic estimate
                     of the fps (sorting then blocks rendering), realistic for the
                     sort time of a slow processor.

WebGPU on Linux (Playwright Chromium 140 as well as snap Chromium 159,
NVIDIA driver): disabled by default. --webgpu adds
"--enable-unsafe-webgpu --enable-features=Vulkan"; the first flag alone
gives a SwiftShader adapter (software rendering): check the adapter
shown in the summary. --executable launches another Chromium binary (for
example /snap/bin/chromium, version 159) with the same protocol.

Locked session or screen off (DPMS): rendering throttled to about
1 frame/s (2 s windows, ms_max ≈ 2000); measure with the screen on and the
session unlocked.

Observed limitation: the Firefox bundled with Playwright (141) runs wasm 5 to
9 times slower than system Firefox 158 (GDGS sort 1979 ms versus 179 ms);
its performance figures do not hold for Firefox, only its errors do.

Requirements: Playwright for Python and its browsers; a display (DISPLAY)
for headed mode, the only one that guarantees GPU-accelerated WebGL.
Example:
  tools/serve_web.py godot/build/web --quiet &
  tools/web_check.py http://localhost:8060/ --duration 20 --screenshot /tmp/web.png
"""
import argparse
import json
import re
import statistics
import sys
import time

from playwright.sync_api import sync_playwright

# Interception of WebAssembly.Memory (threaded build: memory created in
# JS; non-threaded build: memory exported by the instance).
INIT_SCRIPT = r"""
(() => {
  const mems = [];
  window.__wasmMems = mems;
  const OrigMemory = WebAssembly.Memory;
  function PatchedMemory(desc) { const m = new OrigMemory(desc); mems.push(m); return m; }
  PatchedMemory.prototype = OrigMemory.prototype;
  WebAssembly.Memory = PatchedMemory;
  const grab = (res) => {
    const inst = res && (res.instance || res);
    if (inst && inst.exports) {
      for (const v of Object.values(inst.exports)) {
        if (v instanceof OrigMemory && !mems.includes(v)) mems.push(v);
      }
    }
    return res;
  };
  const origInst = WebAssembly.instantiate;
  WebAssembly.instantiate = function (...a) { return origInst.apply(this, a).then(grab); };
  if (WebAssembly.instantiateStreaming) {
    const origStream = WebAssembly.instantiateStreaming;
    WebAssembly.instantiateStreaming = function (...a) { return origStream.apply(this, a).then(grab); };
  }
})();
"""

# "blob:" workers run on the main thread (--inline-workers option):
# simulated port, asynchronous messages, transfers emulated with structuredClone.
INLINE_WORKERS_JS = r"""
(() => {
  const OrigWorker = window.Worker;
  const clone = (data, transfer) => {
    try { return structuredClone(data, { transfer: (transfer || []).filter((t) => t instanceof ArrayBuffer) }); }
    catch (e) { return data; }
  };
  class InlineWorker extends EventTarget {
    constructor(url) {
      super();
      this.onmessage = null;
      const worker = this;
      const port = new EventTarget();
      port.onmessage = null;
      port.postMessage = (data, transfer) => {
        const msg = clone(data, transfer);
        setTimeout(() => {
          const ev = new MessageEvent('message', { data: msg });
          worker.dispatchEvent(ev);
          if (worker.onmessage) worker.onmessage(ev);
        }, 0);
      };
      this._port = port;
      const xhr = new XMLHttpRequest();
      xhr.open('GET', url, false);
      xhr.send();
      new Function('self', xhr.responseText)(port);
      console.log('[probe] worker exécuté sur le fil principal (--inline-workers)');
    }
    postMessage(data, transfer) {
      const msg = clone(data, transfer);
      const port = this._port;
      setTimeout(() => {
        const ev = new MessageEvent('message', { data: msg });
        port.dispatchEvent(ev);
        if (port.onmessage) port.onmessage(ev);
      }, 0);
    }
    terminate() {}
  }
  window.Worker = function (url, opts) {
    const href = typeof url === 'string' ? url : String(url);
    if (href.startsWith('blob:')) return new InlineWorker(href);
    return new OrigWorker(url, opts);
  };
})();
"""

PROBE_JS = r"""
async () => {
  const out = {};
  out.crossOriginIsolated = self.crossOriginIsolated === true;
  out.userAgent = navigator.userAgent;
  out.devicePixelRatio = window.devicePixelRatio;
  out.viewport = [window.innerWidth, window.innerHeight];
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl2');
    if (gl) {
      const ext = gl.getExtension('WEBGL_debug_renderer_info');
      out.webglRenderer = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
      out.maxTextureSize = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    } else {
      out.webglRenderer = null;
    }
  } catch (e) { out.webglRenderer = 'erreur: ' + e; }
  out.webgpu = null;
  if (navigator.gpu) {
    try {
      const a = await navigator.gpu.requestAdapter({ powerPreference: 'high-performance' });
      out.webgpu = a ? (a.info ? `${a.info.vendor}/${a.info.architecture}` : 'adaptateur') : 'aucun adaptateur';
    } catch (e) { out.webgpu = 'erreur: ' + e; }
  }
  out.xr = { api: 'xr' in navigator };
  if (navigator.xr) {
    for (const mode of ['immersive-vr', 'immersive-ar', 'inline']) {
      try { out.xr[mode] = await navigator.xr.isSessionSupported(mode); }
      catch (e) { out.xr[mode] = 'erreur: ' + e.message; }
    }
  }
  return out;
}
"""

MEM_JS = r"""
() => {
  const mems = window.__wasmMems || [];
  const wasm = mems.map((m) => m.buffer.byteLength);
  const pm = performance.memory;
  return {
    wasmBytes: wasm.length ? Math.max(...wasm) : null,
    jsHeapUsed: pm ? pm.usedJSHeapSize : null,
    jsHeapTotal: pm ? pm.totalJSHeapSize : null,
  };
}
"""

PERF_RE = re.compile(r"(\w+)=([^\s]+)")


def parse_kv(text):
    out = {}
    for key, value in PERF_RE.findall(text):
        try:
            out[key] = float(value)
        except ValueError:
            out[key] = value
    return out


def run(args):
    result = {"url": args.url, "browser": args.browser, "cpu_throttle": args.cpu_throttle,
              "mobile": args.mobile, "console": [], "errors": [], "perf": [], "events": {},
              "network": {}, "network_total": {"requests": 0, "body_bytes": 0},
              "memory": {}, "crashed": False}
    t0 = None

    def now():
        return round(time.monotonic() - t0, 3) if t0 is not None else 0.0

    def on_console(msg):
        text = msg.text
        stamp = now()
        result["console"].append({"t": stamp, "type": msg.type, "text": text})
        if msg.type == "error" or "ERROR" in text or "SCRIPT ERROR" in text:
            result["errors"].append({"t": stamp, "text": text})
        ev = result["events"]
        if text.startswith("[probe] start") and "engine_start" not in ev:
            ev["engine_start"] = stamp
        elif text.startswith("[perf] setup_ms"):
            ev.setdefault("splat_ready", stamp)
            result["setup"] = parse_kv(text)
        elif text.startswith("[perf] first_sorted_frame"):
            ev.setdefault("first_sorted", stamp)
        elif text.startswith("[perf] source="):
            result["load"] = parse_kv(text)
        elif text.startswith("[perf] sort_bench_ms"):
            result["sort_bench"] = parse_kv(text)
        elif text.startswith("[perf] fps="):
            kv = parse_kv(text)
            kv["t"] = stamp
            result["perf"].append(kv)
            ev.setdefault("first_perf", stamp)
        elif "[gdgs] rendering backend" in text or text.startswith("[probe] device="):
            result["backend_line"] = text
        if not args.quiet and (text.startswith("[") or msg.type in ("error", "warning")):
            print(f"  {stamp:7.2f}s {msg.type:7s} {text}", flush=True)

    def on_pageerror(err):
        result["errors"].append({"t": now(), "text": f"pageerror: {err}"})
        if not args.quiet:
            print(f"  {now():7.2f}s PAGEERROR {err}", flush=True)

    def on_crash(_page):
        result["crashed"] = True
        result["errors"].append({"t": now(), "text": "crash de l'onglet"})
        print(f"  {now():7.2f}s CRASH de l'onglet", flush=True)

    def on_finished(req):
        url = req.url.split("?")[0]
        name = url.rsplit("/", 1)[-1]
        total = result["network_total"]
        total["requests"] += 1
        total["t_last"] = now()
        # Bytes received: Content-Length header (compressed body if any);
        # Playwright's responseBodySize underestimates large files.
        try:
            resp = req.response()
            length = resp.headers.get("content-length") if resp is not None else None
            if length is not None:
                total["body_bytes"] += int(length)
            elif args.browser == "chromium":
                total["body_bytes"] += req.sizes().get("responseBodySize") or 0
        except Exception:  # noqa: BLE001 - best-effort measurement
            pass
        if not re.search(r"\.(wasm|pck|js|mjs|html|glb)$|meta\.json$", name):
            return
        entry = {"t_done": now()}
        try:
            resp = req.response()
            if resp is not None:
                entry["status"] = resp.status
                entry["encoding"] = resp.headers.get("content-encoding")
                entry["content_length"] = resp.headers.get("content-length")
        except Exception:  # noqa: BLE001 - best-effort measurement
            pass
        if args.browser == "chromium":
            try:
                sizes = req.sizes()
                entry["body_bytes"] = sizes.get("responseBodySize")
            except Exception:  # noqa: BLE001
                pass
        result["network"][name] = entry

    with sync_playwright() as p:
        btype = getattr(p, args.browser)
        launch = {"headless": args.headless}
        if args.browser == "chromium":
            # Prevent the 1 frame/s throttling of a hidden or background window.
            launch["args"] = ["--ignore-gpu-blocklist", "--enable-gpu-rasterization",
                              "--disable-backgrounding-occluded-windows",
                              "--disable-renderer-backgrounding",
                              "--disable-background-timer-throttling"]
            if args.webgpu:
                # Without "Vulkan", the WebGPU adapter obtained is SwiftShader (software).
                launch["args"] += ["--enable-unsafe-webgpu", "--enable-features=Vulkan"]
        elif args.webgpu:
            print("--webgpu : drapeaux réservés à Chromium, ignoré", file=sys.stderr)
        if args.executable:
            launch["executable_path"] = args.executable
        browser = btype.launch(**launch)
        ctx_opts = {"viewport": {"width": args.width, "height": args.height}}
        if args.mobile:
            if args.browser != "chromium":
                print("--mobile : émulation complète réservée à Chromium ; viewport seul appliqué",
                      file=sys.stderr)
                dev = dict(p.devices["Pixel 7"])
                ctx_opts = {"viewport": dev["viewport"]}
            else:
                ctx_opts = dict(p.devices["Pixel 7"])
            if args.landscape:
                vp = ctx_opts["viewport"]
                ctx_opts["viewport"] = {"width": vp["height"], "height": vp["width"]}
                if "screen" in ctx_opts:
                    sc = ctx_opts["screen"]
                    ctx_opts["screen"] = {"width": sc["height"], "height": sc["width"]}
        if args.ignore_https_errors:
            ctx_opts["ignore_https_errors"] = True
        context = browser.new_context(**ctx_opts)
        context.add_init_script(INIT_SCRIPT)
        if args.inline_workers:
            context.add_init_script(INLINE_WORKERS_JS)
        page = context.new_page()
        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("crash", on_crash)
        page.on("requestfinished", on_finished)
        if args.cpu_throttle and args.cpu_throttle > 1:
            if args.browser != "chromium":
                print("--cpu-throttle : Chromium seulement, ignoré", file=sys.stderr)
            else:
                cdp = context.new_cdp_session(page)
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": args.cpu_throttle})

        if args.warmup_visit > 0:
            # Warm-up visit: let the PWA service worker install and
            # activate, then measure the next visit (GitHub Pages case).
            try:
                page.goto(args.url, wait_until="load", timeout=args.timeout * 1000)
                page.wait_for_timeout(args.warmup_visit * 1000)
                sw = page.evaluate("navigator.serviceWorker ? navigator.serviceWorker.getRegistration()"
                                   ".then(r => r ? (r.active ? r.active.state : 'inactif') : 'aucun') : 'non supporté'")
                result["warmup"] = {"service_worker": sw, "console": list(result["console"])}
            except Exception as exc:  # noqa: BLE001
                result["warmup"] = {"erreur": str(exc)}
            result["console"].clear()
            result["errors"].clear()
            result["events"].clear()
            result["perf"].clear()
            result["network"].clear()
            result.pop("setup", None)
            result.pop("load", None)

        t0 = time.monotonic()
        try:
            page.goto(args.url, wait_until="load", timeout=args.timeout * 1000)
        except Exception as exc:  # noqa: BLE001
            result["errors"].append({"t": now(), "text": f"goto: {exc}"})

        # Wait for the first frame (sorted if the probe reports it, otherwise the 1st [perf] line).
        deadline = t0 + args.timeout
        max_wasm = 0
        while time.monotonic() < deadline and not result["crashed"]:
            ev = result["events"]
            if "first_sorted" in ev or ("first_perf" in ev and args.any_perf):
                break
            if result.get("setup", {}).get("backend") == "aucun":
                break  # no GDGS backend: no sorted frame to wait for
            page.wait_for_timeout(250)
            try:
                mem = page.evaluate(MEM_JS)
                max_wasm = max(max_wasm, mem.get("wasmBytes") or 0)
            except Exception:  # noqa: BLE001 - page reloading
                pass
        if "first_sorted" not in result["events"] and "first_perf" not in result["events"]:
            result["errors"].append({"t": now(), "text": "délai dépassé avant le premier rendu"})

        # Measurements during --duration seconds.
        t_measure = time.monotonic()
        result["events"]["measure_start"] = now()
        while time.monotonic() - t_measure < args.duration and not result["crashed"]:
            page.wait_for_timeout(1000)
            try:
                mem = page.evaluate(MEM_JS)
                max_wasm = max(max_wasm, mem.get("wasmBytes") or 0)
                result["memory"]["last"] = mem
            except Exception:  # noqa: BLE001
                pass
        result["memory"]["wasm_max_bytes"] = max_wasm or None

        # Optional wait for a console line (end of progressive loading) before the screenshot.
        if args.settle_on and not result["crashed"]:
            pattern = re.compile(args.settle_on)
            t_settle = time.monotonic()
            settled = False
            while time.monotonic() - t_settle < args.settle_timeout and not result["crashed"]:
                if any(pattern.search(c["text"]) for c in result["console"]):
                    settled = True
                    break
                page.wait_for_timeout(250)
            result["events"]["settle"] = now() if settled else None
            if not settled:
                result["errors"].append({"t": now(), "text": f"--settle-on : « {args.settle_on} » non vu"
                                                             f" en {args.settle_timeout:.0f} s"})

        if not result["crashed"]:
            try:
                result["context"] = page.evaluate(PROBE_JS)
            except Exception as exc:  # noqa: BLE001
                result["context"] = {"erreur": str(exc)}
            if args.screenshot:
                try:
                    page.screenshot(path=args.screenshot)
                    result["screenshot"] = args.screenshot
                except Exception as exc:  # noqa: BLE001
                    result["errors"].append({"t": now(), "text": f"capture: {exc}"})
        context.close()
        browser.close()

    # Summary: steady-state fps. Discard the first window after the
    # first frame (shader compilation, texture upload) and the one that
    # contains the probe's sort benchmark (run on the main thread).
    start = result["events"].get("first_sorted", result["events"].get("first_perf", 0))
    bench_t = next((c["t"] for c in result["console"]
                    if c["text"].startswith("[perf] sort_bench_ms")), None)
    window = [r for r in result["perf"] if r["t"] > start + 2.5
              and not (bench_t is not None and bench_t < r["t"] <= bench_t + 2.6)]
    first = next((r for r in result["perf"] if r["t"] > start), None)
    if first is not None:
        result["first_window_ms_max"] = first.get("ms_max")
    if window:
        fps = [r["fps"] for r in window if isinstance(r.get("fps"), float)]
        result["summary"] = {
            "samples": len(fps),
            "fps_median": round(statistics.median(fps), 1) if fps else None,
            "fps_min": round(min(fps), 1) if fps else None,
            "ms_max": max((r.get("ms_max", 0) for r in window if isinstance(r.get("ms_max"), float)), default=None),
            "sorts_per_s_median": round(statistics.median(
                [r["sorts_per_s"] for r in window if isinstance(r.get("sorts_per_s"), float)] or [0]), 2),
            "vmem_mb": window[-1].get("vmem_mb"),
            "backend": window[-1].get("backend"),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=["chromium", "firefox"], default="chromium")
    parser.add_argument("--duration", type=float, default=20.0, help="secondes de mesure après le premier rendu")
    parser.add_argument("--timeout", type=float, default=180.0, help="délai max avant le premier rendu (s)")
    parser.add_argument("--cpu-throttle", type=float, default=0, help="facteur de bridage CPU (Chromium)")
    parser.add_argument("--mobile", action="store_true", help="émulation Pixel 7 (viewport, DPR, UA, tactile)")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--screenshot", help="chemin de la capture d'écran finale")
    parser.add_argument("--json", help="écrire le résultat complet dans ce fichier JSON")
    parser.add_argument("--headless", action="store_true", help="sans fenêtre (WebGL souvent logiciel)")
    parser.add_argument("--any-perf", action="store_true",
                        help="considérer la 1re ligne [perf] comme premier rendu (pages hors sonde)")
    parser.add_argument("--warmup-visit", type=float, default=0, metavar="S",
                        help="visite préalable de S secondes (service worker installé), mesure à la visite suivante")
    parser.add_argument("--ignore-https-errors", action="store_true", help="accepter un certificat auto-signé")
    parser.add_argument("--quiet", action="store_true", help="ne pas recopier la console")
    parser.add_argument("--webgpu", action="store_true",
                        help="Chromium : activer WebGPU sous Linux (--enable-unsafe-webgpu --enable-features=Vulkan)")
    parser.add_argument("--executable", help="binaire du navigateur à lancer (ex. /snap/bin/chromium)")
    parser.add_argument("--settle-on", metavar="REGEX",
                        help="après la mesure, attendre une ligne de console correspondante avant la capture")
    parser.add_argument("--settle-timeout", type=float, default=60.0,
                        help="délai max d'attente de --settle-on (s)")
    parser.add_argument("--landscape", action="store_true", help="avec --mobile : téléphone en paysage")
    parser.add_argument("--inline-workers", action="store_true",
                        help="workers blob: exécutés sur le fil principal (bridage CDP appliqué au tri)")
    args = parser.parse_args()

    result = run(args)
    ctx = result.get("context", {})
    ev = result["events"]
    net = result["network"]
    print("\n=== Synthèse ===")
    print(f"navigateur      : {args.browser}  bridage CPU x{args.cpu_throttle or 1}  mobile={args.mobile}")
    print(f"WebGL           : {ctx.get('webglRenderer')}  (MAX_TEXTURE_SIZE {ctx.get('maxTextureSize')})")
    print(f"WebGPU          : {ctx.get('webgpu')}")
    print(f"isolation       : crossOriginIsolated={ctx.get('crossOriginIsolated')}  DPR={ctx.get('devicePixelRatio')}")
    print(f"backend         : {result.get('backend_line')}")
    for name in sorted(net):
        if name.endswith((".wasm", ".pck")):
            print(f"réseau          : {name} terminé à {net[name]['t_done']} s ({net[name].get('encoding') or 'brut'})")
    tot = result["network_total"]
    print(f"réseau (total)  : {tot['requests']} requêtes, {tot['body_bytes'] / 1e6:.1f} Mo reçus"
          f" (dernière à {tot.get('t_last')} s)")
    print(f"événements (s)  : {json.dumps(ev)}")
    print(f"chargement      : {result.get('load')}  setup={result.get('setup', {}).get('setup_ms')} ms")
    print(f"tri (bench)     : {result.get('sort_bench')}")
    print(f"perf            : {result.get('summary')}")
    mem = result["memory"]
    wasm = mem.get("wasm_max_bytes")
    js = (mem.get("last") or {}).get("jsHeapUsed")
    print(f"mémoire         : wasm max {wasm / 1e6:.0f} Mo" if wasm else "mémoire         : wasm inconnue",
          f"; tas JS {js / 1e6:.0f} Mo" if js else "")
    print(f"WebXR           : {ctx.get('xr')}")
    if "warmup" in result:
        print(f"visite préalable: service worker {result['warmup'].get('service_worker')}"
              f" ; console : {[c['text'][:90] for c in result['warmup'].get('console', [])][:4]}")
    print(f"erreurs         : {len(result['errors'])}  crash={result['crashed']}")
    for err in result["errors"][:10]:
        print(f"   - {err['t']} s : {err['text'][:200]}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, ensure_ascii=False)
        print(f"JSON            : {args.json}")
    return 1 if result["crashed"] or "summary" not in result else 0


if __name__ == "__main__":
    sys.exit(main())
