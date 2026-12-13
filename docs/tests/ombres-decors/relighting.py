#!/usr/bin/env python3
"""Relighting trial of the scenes (web), outside the project. Screenshots: docs/img/relighting_essai.jpg.

Usage: relighting.py OUTPUT_DIR   (OUTPUT_DIR/img must exist)
Page expected on port 8073: test bench of the evaluation note (README, "Reproduire"), with the
proxy3cm/ meshes and a copy of
web/node_modules/playcanvas/scripts/esm/gsplat/gsplat-relighting.mjs at its root.
Principle: the scene's proxy mesh receives the new lamps, shadows included; its
light, rendered separately, multiplies the splat color at each pixel.
"""
import sys,time; from playwright.sync_api import sync_playwright
S=sys.argv[1]
JS='''async (v)=>{ const pc=T.pc, app=T.app; const {GSplatRelighting}=await import('/gsplat-relighting.mjs');
 T.controls.enabled=false; const m=T.align.mannequin.position; T.camera.camera.fov=62; T.camera.setPosition(m[0]+v.pos[0],m[1]+v.pos[1],m[2]+v.pos[2]); T.camera.lookAt(m[0]+v.cible[0],m[1]+v.cible[1],m[2]+v.cible[2]);
 T.model.anim.baseLayer.activeStateCurrentTime=0.3;
 const r=T.camera.script.create(GSplatRelighting,{properties:{blend:1,brightness:2,background:v.fond}}); await new Promise(a=>setTimeout(a,300));
 const a=new pc.Asset('px','container',{url:`proxy3cm/${v.decor}.collision.glb`}); app.assets.add(a); app.assets.load(a); await new Promise(x=>a.ready(x));
 const mat=new pc.StandardMaterial(); mat.diffuse=new pc.Color(.5,.5,.5); mat.useSkybox=false; mat.gloss=0; mat.emissive=new pc.Color(...v.amb); mat.cull=pc.CULLFACE_NONE; r.configureMaterial(mat);
 const e=a.resource.instantiateRenderEntity({castShadows:true,receiveShadows:true,layers:[r.layer.id]}); for(const c of e.findComponents('render')) for(const mi of c.meshInstances) mi.material=mat;
 app.root.findByName('parent-decor').addChild(e); e.setLocalPosition(...T.align.position);
 const W=pc.LAYERID_WORLD;
 T.sun.light.enabled=false; app.scene.envAtlas=null; app.scene.ambientLight=new pc.Color(...v.ambm);
 for(const l of v.lampes){ const o=new pc.Entity(); o.addComponent('light',{type:'omni',color:new pc.Color(...l.c),intensity:l.i,range:l.r,castShadows:true,shadowResolution:1024,shadowBias:.3,normalOffsetBias:.05,layers:[r.layer.id,W]}); app.root.addChild(o); o.setPosition(m[0]+l.p[0],m[1]+l.p[1],m[2]+l.p[2]); }
 for(const c of T.model.findComponents('render')) c.layers=[...c.layers,r.layer.id]; }'''
V=[dict(nom='nuit_app',decor='apartment-07',pos=[-.5,1.5,-2.4],cible=[0,.8,0],amb=[.09,.11,.17],ambm=[.10,.12,.18],fond=.12,lampes=[dict(p=[1.0,1.7,.9],c=[1,.72,.42],i=2.2,r=6)]),
   dict(nom='couleur_lec',decor='reading-room',pos=[-1.5,1.6,-1.9],cible=[0,.8,.2],amb=[.10,.10,.14],ambm=[.10,.10,.14],fond=.15,lampes=[dict(p=[-1.2,1.6,.9],c=[1,.25,.35],i=2.0,r=5),dict(p=[.9,1.8,-.9],c=[.25,.5,1],i=2.0,r=5)])]
with sync_playwright() as p:
    b=p.chromium.launch(headless=True,channel='chromium',args=['--ignore-gpu-blocklist','--use-angle=gl','--disable-gpu-vsync','--disable-frame-rate-limit'])
    for v in V:
        pg=b.new_page(viewport={'width':960,'height':540}); L=[]; pg.on('console',lambda m:(L.append(m.text), m.type=='error' and print(m.text[:400]))); pg.on('pageerror',lambda e:print('ERR',e))
        pg.goto(f"http://localhost:8073/?decor={v['decor']}&ui=0&play=0&input=0&dpr=1&device=webgl2&ombre=aucune"); t=time.time()
        while time.time()-t<60 and not any('flux_termine' in l for l in L): pg.wait_for_timeout(200)
        pg.evaluate(JS.replace('r.layer.id]});','r.layer.id]});'),v); pg.wait_for_timeout(2500); pg.screenshot(path=f"{S}/img/relight_{v['nom']}.png"); pg.wait_for_timeout(4500); print(v['nom'],[l.split('backend')[0] for l in L if 'fps=' in l][-2:]); pg.close()
    b.close()
