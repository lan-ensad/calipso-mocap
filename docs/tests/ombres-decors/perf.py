#!/usr/bin/env python3
"""Frame time of the shadow variants, vertical sync disabled, take playing.

Usage: perf.py PORT [--webgpu] [--passes 2] [--duree 6] [--mobile]"""
import argparse, re, statistics as st, time
from playwright.sync_api import sync_playwright
a = argparse.ArgumentParser(); a.add_argument('port'); a.add_argument('--webgpu', action='store_true')
a.add_argument('--passes', type=int, default=2); a.add_argument('--duree', type=float, default=6); a.add_argument('--size', default='1280x720')
a.add_argument('--variantes', default='aucune,plan,proxy,splat')
a = a.parse_args(); w, h = map(int, a.size.split('x'))
VUES = {'reading-room': ([-1.8, 2.2, 1.8], [0, .4, 0], 60), 'apartment-07': ([-1.6, 1.7, 1.3], [-.2, .1, .7], 50), 'small-garden': ([-.2, 2.3, 2.0], [-.2, .2, 0], 50)}
args = ['--ignore-gpu-blocklist', '--disable-gpu-vsync', '--disable-frame-rate-limit', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding', '--enable-webgl-developer-extensions', '--enable-webgpu-developer-features']
if a.webgpu: args += ['--enable-unsafe-webgpu', '--enable-features=Vulkan']
res = {}
with sync_playwright() as p:
    b = p.chromium.launch(headless=False, args=args)
    for k in range(a.passes):
        for d, (pos, c, fov) in VUES.items():
            for v in a.variantes.split(','):
                pg = b.new_page(viewport={'width': w, 'height': h}); logs = []
                pg.on('console', lambda m: logs.append(m.text)); pg.on('pageerror', lambda e: print('ERR', e))
                pg.goto(f"http://localhost:{a.port}/?decor={d}&ui=0&input=0&dpr=1&gpuprof&device={'webgpu' if a.webgpu else 'webgl2'}&ombre={v}")
                t0 = time.time()
                while time.time() - t0 < 90 and not any('flux_termine' in l or (d == 'small-garden' and '[decor] pret' in l) for l in logs): pg.wait_for_timeout(200)
                pg.wait_for_function('() => window.T && T.model')
                pg.evaluate('''([pos, c, fov]) => { const m = T.align.mannequin.position; T.controls.enabled = false; T.camera.camera.fov = fov;
                    T.camera.setPosition(pos[0]+m[0], pos[1]+m[1], pos[2]+m[2]); T.camera.lookAt(c[0]+m[0], c[1]+m[1], c[2]+m[2]); }''', [pos, c, fov])
                pg.wait_for_timeout(3000); n = len(logs); pg.wait_for_timeout(int(a.duree * 1000))
                L = [l for l in logs[n:] if l.startswith('[perf] fps')]
                ms = [1000 / float(re.search(r'fps=([\d.]+)', l)[1]) for l in L]; g = [float(m[1]) for l in L if (m := re.search(r'gpu_ms=([\d.]+)', l))]
                res.setdefault((d, v), []).append((st.median(ms), st.median(g) if g else float('nan')))
                pg.close()
    b.close()
print(('WebGPU' if a.webgpu else 'WebGL2'), a.size, 'ms/image (temps GPU)')
for d in VUES:
    print(f'{d:14s}', '  '.join(f"{v}: {min(x[0] for x in res[d, v]):5.2f} ({min(x[1] for x in res[d, v]):5.2f})" for v in a.variantes.split(',')))
