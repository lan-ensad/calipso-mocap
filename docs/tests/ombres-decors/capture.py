#!/usr/bin/env python3
"""Test bench screenshots: JSON list of views, a single page opened per variant.

Usage: capture.py PORT OUTPUT VIEWS.json [--param k=v ...] [--webgpu] [--size 960x540]
Each view: {nom, decor, trial, t, pos, cible, fov, js?}
"""
import argparse, json, pathlib, sys, time
from playwright.sync_api import sync_playwright
a = argparse.ArgumentParser()
a.add_argument('port'); a.add_argument('out'); a.add_argument('vues')
a.add_argument('--param', action='append', default=[]); a.add_argument('--webgpu', action='store_true')
a.add_argument('--size', default='960x540'); a.add_argument('--only'); a.add_argument('--headed', action='store_true')
a.add_argument('--exe')
a = a.parse_args()
w, h = map(int, a.size.split('x'))
vues = json.load(open(a.vues))
if a.only: vues = [v for v in vues if a.only in v['nom']]
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
args = ['--ignore-gpu-blocklist', '--enable-gpu-rasterization', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding'] + ([] if a.headed else ['--use-angle=gl'])
if a.webgpu: args += ['--enable-unsafe-webgpu', '--enable-features=Vulkan']
with sync_playwright() as p:
    kw = {'headless': not a.headed, 'args': args}
    if a.exe: kw['executable_path'] = a.exe
    elif not a.headed: kw['channel'] = 'chromium'
    b = p.chromium.launch(**kw)
    pg = b.new_page(viewport={'width': w, 'height': h})
    logs = []
    def cons(m):
        logs.append(m.text)
        if m.type in ('error',) or 'device=' in m.text or '[ombre]' in m.text: print('  ', m.type, m.text[:1500], flush=True)
    pg.on('console', cons); pg.on('pageerror', lambda e: print('   PAGEERROR', e, flush=True))
    dec = None
    for v in vues:
        if v['decor'] != dec:
            q = '&'.join([f"decor={v['decor']}", 'ui=0', 'input=0', 'play=0', 'dpr=1',
                          f"device={'webgpu' if a.webgpu else 'webgl2'}"] + a.param)
            logs.clear()
            pg.goto(f'http://localhost:{a.port}/?{q}')
            t0 = time.time(); simple = v['decor'] == 'small-garden'
            while time.time() - t0 < 120:
                pg.wait_for_timeout(250)
                if any(('flux_termine' in l) or (simple and '[decor] pret' in l) for l in logs): break
            else: print('   délai dépassé', logs[-3:])
            pg.wait_for_function('() => window.T && T.model', timeout=30000)
            dec = v['decor']; pg.wait_for_timeout(500)
        pg.evaluate('''async (v) => {
            await integration.setTrial(v.trial);
            await new Promise(r => setTimeout(r, 400));
            const l = T.model.anim.baseLayer; l.activeStateCurrentTime = v.t;
            T.controls.enabled = false;
            const m = T.align.mannequin.position;
            const pos = v.rel ? v.pos.map((c, i) => c + m[i]) : v.pos, c = v.rel ? v.cible.map((x, i) => x + m[i]) : v.cible;
            T.camera.camera.fov = v.fov ?? 60;
            T.camera.setPosition(...pos); T.camera.lookAt(...c);
            if (v.js) await eval(v.js);
        }''', v)
        n = len(logs); t0 = time.time(); calme = 0
        while time.time() - t0 < 20 and calme < 6:      # LOD streaming idle after the view change
            pg.wait_for_timeout(250)
            calme = calme + 1 if pg.evaluate('integration.etat.attente_lod') == 0 else 0
        pg.screenshot(path=str(out / f"{v['nom']}.png"))
        print(v['nom'], pg.evaluate('integration.etat.splats'), flush=True)
    b.close()
