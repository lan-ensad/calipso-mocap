// Expérience web : mannequin animé (CesiumMan) dans un décor en gaussian splatting,
// rendu par PlayCanvas (WebGPU ou WebGL2), caméra orbitale souris / tactile, WebXR.
//
// Paramètres d'URL :
//   device=webgpu|webgl2        API graphique (défaut : WebGPU puis WebGL2 ; WebGL2 d'office
//                               quand un casque VR est détecté sans liaison WebXR/WebGPU) ;
//   sort=cpu|gpu                tri des splats (défaut : GPU en WebGPU, worker CPU en WebGL2) ;
//   decor=small-garden|capitoline-lod
//   src=<chemin>                autre fichier pour le même décor (variante SOG ou LOD à l'essai) ;
//   budget=<n>                  budget de splats des décors LOD en flux (défaut moteur : 1 000 000) ;
//   scale=<s>                   échelle du parent « jardin » (décor + caméra auteur), 0,6 par défaut
//                               pour Small Garden ; le mannequin reste à l'échelle 1 ;
//   cam=author                  cadrage de la caméra auteur (affiche superspl.at) au lieu du mannequin ;
//   spin=<°/s>                  rotation automatique de la caméra autour du point visé (mesures) ;
//   play                        démarrer l'animation (sinon en pause) ;
//   dpr=<r>                     rapport de pixels maximal (défaut : min(devicePixelRatio, 2)) ;
//   ui=0, hud=0                 masquer toute l'interface (captures), ou le seul bandeau de mesures ;
//   gpuprof                     chronométrage GPU par passe (timestamp-query / EXT_disjoint_timer_query) ;
//   input=0                     ignorer souris et tactile (mesures automatisées) ;
//   mannequin=0                 masquer le mannequin (comparaison des couleurs du décor).
//
// Journal console compatible avec tools/web_check.py : « [probe] start », « [perf] source=… »,
// « [perf] setup_ms=… », « [perf] first_sorted_frame », « [perf] fps=… » (toutes les 2 s),
// « [perf] sort_bench_ms=… », « [xr] … ».

import * as pc from 'playcanvas';
import { CameraControls } from 'playcanvas/scripts/esm/camera-controls.mjs';
import { ShadowCatcher } from 'playcanvas/scripts/esm/shadow-catcher.mjs';
import { XrSession } from 'playcanvas/scripts/esm/xr/xr-session.mjs';

const params = new URLSearchParams(location.search);
const tMs = () => Math.round(performance.now());
const log = (msg) => console.log(msg);

// Décors : origine o = (L0, L2, −L1) tirée de blender_root.location (assets/splats/*.align.json),
// rotation de 180° autour de Z (données 3DGS Y vers le bas -> repère Y vers le haut) ;
// caméra auteur convertie de Blender (x, y, z) -> (x, z, −y).
const DECORS = {
    'small-garden': {
        url: 'assets/decors/small-garden/meta.json',
        origin: [1.1761, -6.0622, 1.1628],
        scale: 0.6,
        camera: { position: [3.998, 2.509, 3.741], target: [0.955, 1.243, 0.502], fov: 75 },
        credit: 'Small Garden — SteveB (scbenoit), CC BY 4.0',
        link: 'https://superspl.at/scene/108dd868'
    },
    'capitoline-lod': {
        url: 'assets-test/capitoline-lod/lod-meta.json',
        origin: [-1.3086, -0.7264, 1.7546],
        scale: 1,
        camera: { position: [-5.8221, 2.6885, -2.8411], target: [39.4046, 14.9146, 60.7991], fov: 86 },
        credit: 'Capitoline Courtyard — David Fletcher (artfletch), CC BY 4.0',
        link: 'https://superspl.at/scene/5ab604fa'
    }
};
const MANNEQUIN_URL = 'assets/mannequins/CesiumMan.glb';
const MANNEQUIN_CREDIT = 'CesiumMan — Cesium, CC BY 4.0';
// Point visé par l'orbite : milieu du mannequin (1,51 m).
const MANNEQUIN_FOCUS = new pc.Vec3(0, 0.8, 0);
// Distance initiale maximale de la caméra orbitale au mannequin.
const ORBIT_START_MAX = 3.5;

const decorName = DECORS[params.get('decor')] ? params.get('decor') : 'small-garden';
const decor = DECORS[decorName];
const gardenScale = params.has('scale') ? parseFloat(params.get('scale')) || decor.scale : decor.scale;
const authorView = params.get('cam') === 'author';
let spinSpeed = parseFloat(params.get('spin') ?? '0') || 0;
const startPlaying = params.has('play') && params.get('play') !== '0';
const showUi = params.get('ui') !== '0';
const showHud = showUi && params.get('hud') !== '0';

const ui = {
    status: document.getElementById('status'),
    hud: document.getElementById('hud'),
    play: document.getElementById('play'),
    playIcon: document.getElementById('play-icon'),
    vr: document.getElementById('vr'),
    credits: document.getElementById('credits')
};
if (!showUi) document.body.classList.add('noui');
if (!showHud) ui.hud.style.display = 'none';
ui.credits.innerHTML = `<a href="${decor.link}" target="_blank" rel="noopener">${decor.credit}</a><br>${MANNEQUIN_CREDIT}<br>Moteur PlayCanvas (MIT)`;

const setStatus = (text) => {
    ui.status.hidden = !text;
    ui.status.textContent = text ?? '';
};

log(`[probe] start t_ms=${tMs()} params=${JSON.stringify(Object.fromEntries(params))}`);

/**
 * Choisir la liste ordonnée des API graphiques à essayer.
 *
 * @returns {Promise<string[]>} Types de périphérique PlayCanvas.
 */
async function chooseDeviceTypes() {
    const asked = params.get('device');
    if (asked === 'webgl2') return [pc.DEVICETYPE_WEBGL2];
    if (asked === 'webgpu') return [pc.DEVICETYPE_WEBGPU, pc.DEVICETYPE_WEBGL2];
    // Casque VR sans liaison WebXR/WebGPU (cas général en 2026) : WebGL2 pour garder la VR.
    if (navigator.xr && typeof globalThis.XRGPUBinding === 'undefined') {
        try {
            if (await navigator.xr.isSessionSupported('immersive-vr')) return [pc.DEVICETYPE_WEBGL2];
        } catch {
            // Ignorer : pas de VR.
        }
    }
    return [pc.DEVICETYPE_WEBGPU, pc.DEVICETYPE_WEBGL2];
}

/**
 * Charger un asset et attendre sa ressource.
 *
 * @param {pc.AppBase} app - Application.
 * @param {string} name - Nom de l'asset.
 * @param {string} type - Type d'asset PlayCanvas.
 * @param {string} url - Adresse du fichier.
 * @returns {Promise<pc.Asset>} Asset chargé.
 */
function loadAsset(app, name, type, url) {
    return new Promise((resolve, reject) => {
        const asset = new pc.Asset(name, type, { url });
        asset.once('error', (err) => reject(new Error(`${url} : ${err}`)));
        asset.ready(() => resolve(asset));
        app.assets.add(asset);
        app.assets.load(asset);
    });
}

const RENDERER_NAMES = {
    [pc.GSPLAT_RENDERER_RASTER_CPU_SORT]: 'cpu-sort',
    [pc.GSPLAT_RENDERER_RASTER_GPU_SORT]: 'gpu-sort'
};

async function main() {
    const canvas = document.getElementById('app');
    const deviceTypes = await chooseDeviceTypes();
    const device = await pc.createGraphicsDevice(canvas, {
        deviceTypes,
        antialias: false,
        powerPreference: 'high-performance'
    });
    device.maxPixelRatio = params.has('dpr') ?
        parseFloat(params.get('dpr')) || 1 : Math.min(window.devicePixelRatio || 1, 2);

    const options = new pc.AppOptions();
    options.graphicsDevice = device;
    options.mouse = new pc.Mouse(canvas);
    options.touch = new pc.TouchDevice(canvas);
    options.keyboard = new pc.Keyboard(window);
    options.xr = pc.XrManager;
    options.componentSystems = [
        pc.RenderComponentSystem, pc.CameraComponentSystem, pc.LightComponentSystem,
        pc.ScriptComponentSystem, pc.GSplatComponentSystem, pc.AnimComponentSystem
    ];
    options.resourceHandlers = [
        pc.TextureHandler, pc.ContainerHandler, pc.ScriptHandler, pc.GSplatHandler,
        pc.AnimClipHandler, pc.AnimStateGraphHandler
    ];

    const app = new pc.AppBase(canvas);
    app.init(options);
    app.setCanvasFillMode(pc.FILLMODE_FILL_WINDOW);
    app.setCanvasResolution(pc.RESOLUTION_AUTO);
    const onResize = () => app.resizeCanvas();
    window.addEventListener('resize', onResize);

    // Tri des splats : forcer CPU ou GPU si demandé (GPU = WebGPU seulement).
    const sortMode = params.get('sort');
    if (sortMode === 'cpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_CPU_SORT;
    if (sortMode === 'gpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_GPU_SORT;
    if (params.has('budget')) app.scene.gsplat.splatBudget = parseInt(params.get('budget'), 10);
    const deviceName = device.isWebGPU ? 'webgpu' : 'webgl2';
    const backend = () => `${deviceName}-${RENDERER_NAMES[app.scene.gsplat.currentRenderer] ?? app.scene.gsplat.currentRenderer}`;
    if (params.has('gpuprof') && device.gpuProfiler) device.gpuProfiler.enabled = true;
    // Adaptateur réel : un WebGPU « swiftshader » est un rendu logiciel, à écarter des mesures.
    const info = device.gpuAdapter?.info;
    const adapter = info ? `${info.vendor}/${info.architecture}` : (device.unmaskedRenderer || '?');
    log(`[probe] device=${deviceName} gsplat=${backend()} dpr=${device.maxPixelRatio} ` +
        `canvas=${device.width}x${device.height} decor=${decorName} scale=${gardenScale} ` +
        `adapter=${adapter.replace(/\s+/g, '_')} t_ms=${tMs()}`);

    // --- Scène --------------------------------------------------------------------------
    app.scene.ambientLight = new pc.Color(0.36, 0.4, 0.38);

    // Parent « jardin » : décor et caméra auteur à l'échelle réglable, centrés sur l'origine.
    const garden = new pc.Entity('jardin');
    garden.setLocalScale(gardenScale, gardenScale, gardenScale);
    app.root.addChild(garden);

    const decorEntity = new pc.Entity('decor');
    decorEntity.setLocalPosition(...decor.origin);
    decorEntity.setLocalEulerAngles(0, 0, 180);
    garden.addChild(decorEntity);

    const authorCam = new pc.Entity('camera-auteur');
    authorCam.setLocalPosition(...decor.camera.position);
    garden.addChild(authorCam);
    const authorTarget = new pc.Entity('cible-auteur');
    authorTarget.setLocalPosition(...decor.camera.target);
    garden.addChild(authorTarget);

    // Calque « Ombre » rendu après la passe transparente du calque World, donc après les
    // splats : l'attrapeur d'ombre (multiplicatif) assombrit le sol splat déjà dessiné.
    const layers = app.scene.layers;
    const worldLayer = layers.getLayerById(pc.LAYERID_WORLD);
    const shadowLayer = new pc.Layer({ name: 'Ombre' });
    layers.insertTransparent(shadowLayer, layers.getTransparentIndex(worldLayer) + 1);

    // Soleil : même direction que la scène Godot (−Z du DirectionalLight3D), ombres actives.
    const sun = new pc.Entity('soleil');
    sun.addComponent('light', {
        layers: [pc.LAYERID_WORLD, shadowLayer.id],
        type: 'directional',
        color: new pc.Color(1, 0.98, 0.95),
        intensity: 1.2,
        castShadows: true,
        shadowDistance: 12,
        shadowResolution: 2048,
        shadowIntensity: 0.7,
        shadowBias: 0.2,
        normalOffsetBias: 0.05,
        shadowType: pc.SHADOW_PCF3_32F
    });
    const down = new pc.Vec3(0, -1, 0);
    const lightDir = new pc.Vec3(0.368688, -0.819152, -0.439385).normalize();
    const axis = new pc.Vec3().cross(down, lightDir).normalize();
    sun.setRotation(new pc.Quat().setFromAxisAngle(axis, Math.acos(down.dot(lightDir)) * pc.math.RAD_TO_DEG));
    app.root.addChild(sun);

    // Attrapeur d'ombre au sol (y = 0) : ombre du mannequin seul, les splats n'en projettent pas.
    // Les splats n'écrivent pas la profondeur : l'ombre assombrit aussi la végétation placée
    // devant elle (même limite que la scène Godot).
    const catcher = new pc.Entity('attrapeur-ombre');
    catcher.setLocalPosition(0, 0.003, 0);
    const catcherPlane = new pc.Entity('attrapeur-plan');
    catcherPlane.addComponent('render', {
        type: 'plane', castShadows: false, receiveShadows: true, layers: [shadowLayer.id]
    });
    catcher.addComponent('script').create(ShadowCatcher, {
        properties: { scale: new pc.Vec3(8, 1, 8), geometry: catcherPlane }
    });
    app.root.addChild(catcher);

    // Caméra : enfant d'un support (origine XR au sol, géré par XrSession).
    const rig = new pc.Entity('support-camera');
    app.root.addChild(rig);
    const camera = new pc.Entity('camera');
    camera.addComponent('camera', {
        clearColor: new pc.Color(0.02, 0.02, 0.02),
        fov: decor.camera.fov,
        nearClip: 0.05,
        farClip: 300,
        toneMapping: pc.TONEMAP_NONE
    });
    camera.camera.layers = [...camera.camera.layers, shadowLayer.id];
    rig.addChild(camera);
    rig.addComponent('script').create(XrSession);

    // Cadrage initial : caméra auteur, ou orbite autour du mannequin depuis la direction auteur.
    const authorPos = authorCam.getPosition().clone();
    const focus = authorView ? authorTarget.getPosition().clone() : MANNEQUIN_FOCUS.clone();
    const startPos = authorPos.clone();
    if (!authorView) {
        const offset = new pc.Vec3().sub2(authorPos, focus);
        if (offset.length() > ORBIT_START_MAX) offset.normalize().mulScalar(ORBIT_START_MAX);
        startPos.add2(focus, offset);
    }
    camera.setPosition(startPos);
    camera.lookAt(focus);

    // Contrôles orbitaux (souris, tactile) ; jamais sous le sol : tangage limité à 5° vers le
    // haut et distance bornée (y caméra >= y visé − d·sin 5° > 0).
    const startDist = startPos.distance(focus);
    const controls = camera.addComponent('script').create(CameraControls, {
        properties: {
            enableFly: false,
            enablePan: false,
            focusPoint: focus,
            pitchRange: new pc.Vec2(-88, 5),
            zoomRange: new pc.Vec2(0.6, Math.max(5, startDist * 1.5)),
            rotateSpeed: 0.25
        }
    });

    // Rotation automatique (mesures) : orbite horizontale à hauteur constante, comme la sonde Godot.
    const spin = {
        angle: Math.atan2(startPos.z - focus.z, startPos.x - focus.x),
        radius: Math.hypot(startPos.x - focus.x, startPos.z - focus.z),
        height: startPos.y - focus.y
    };
    const stopSpin = () => {
        if (spinSpeed === 0) return;
        spinSpeed = 0;
        controls.enabled = true;
        controls.focusPoint = focus;
    };
    // input=0 (mesures) : caméra pilotée par la seule rotation automatique, entrées ignorées.
    const inputEnabled = params.get('input') !== '0';
    if (spinSpeed !== 0 || !inputEnabled) {
        controls.enabled = false;
    }
    if (spinSpeed !== 0 && inputEnabled) {
        canvas.addEventListener('pointerdown', stopSpin);
        canvas.addEventListener('wheel', stopSpin, { passive: true });
    }
    // Signaler toute entrée réelle pendant une mesure (fenêtre ouverte sur un bureau en service).
    let lastInputLog = 0;
    for (const type of ['pointerdown', 'wheel', 'touchstart']) {
        canvas.addEventListener(type, (event) => {
            const now = performance.now();
            if (now - lastInputLog > 1000) {
                lastInputLog = now;
                log(`[probe] user_input type=${event.type} pointer=${event.pointerType ?? ''} t_ms=${tMs()}`);
            }
        }, { passive: true });
    }

    // --- Décor gsplat ---------------------------------------------------------------------
    setStatus('Chargement du décor…');
    const tLoad = performance.now();
    const decorUrl = params.get('src') || decor.url;
    const decorPromise = loadAsset(app, 'decor', 'gsplat', decorUrl).then((asset) => {
        const loadMs = performance.now() - tLoad;
        log(`[perf] source=${decorUrl} load_ms=${loadMs.toFixed(0)} t_ms=${tMs()}`);
        const tSetup = performance.now();
        decorEntity.addComponent('gsplat', { asset, castShadows: false });
        const res = asset.resource;
        const count = res?.gsplatData?.numSplats ?? res?.numSplats ?? 0;
        log(`[perf] setup_ms=${(performance.now() - tSetup + loadMs).toFixed(0)} backend=${backend()} ` +
            `splats=${count} t_ms=${tMs()}`);
        return asset;
    }).catch((err) => {
        console.error(`[probe] décor introuvable : ${err.message}`);
        setStatus(`Décor introuvable : ${decorUrl}`);
    });

    // --- Mannequin ----------------------------------------------------------------------
    const mannequin = new pc.Entity('mannequin');
    app.root.addChild(mannequin);
    let model = null;
    let playing = startPlaying;
    const setPlaying = (value) => {
        playing = value;
        if (model?.anim) model.anim.speed = playing ? 1 : 0;
        ui.play.setAttribute('aria-label', playing ? 'Pause' : 'Lecture');
        ui.playIcon.setAttribute('d', playing ? 'M6 4h4v16H6zM14 4h4v16h-4z' : 'M7 4v16l13-8z');
    };
    setPlaying(startPlaying);
    // mannequin=0 : décor seul (comparaison des couleurs avec l'affiche).
    if (params.get('mannequin') === '0') mannequin.enabled = false;
    loadAsset(app, 'mannequin', 'container', MANNEQUIN_URL).then((asset) => {
        model = asset.resource.instantiateRenderEntity({ castShadows: true, receiveShadows: false });
        mannequin.addChild(model);
        const anims = asset.resource.animations;
        if (anims.length) {
            // Lecture en boucle ; la pause fige la pose courante (vitesse nulle).
            model.addComponent('anim', { activate: true });
            model.anim.assignAnimation('marche', anims[0].resource, undefined, 1, true);
            setPlaying(playing);
        }
        // Mise au sol après deux images (AABB des maillages skinnés à jour).
        let frames = 0;
        const ground = () => {
            if (++frames < 3) return;
            app.off('update', ground);
            const aabb = new pc.BoundingBox();
            let first = true;
            for (const render of model.findComponents('render')) {
                for (const mi of render.meshInstances) {
                    if (first) aabb.copy(mi.aabb); else aabb.add(mi.aabb);
                    first = false;
                }
            }
            const min = aabb.getMin();
            const height = aabb.getMax().y - min.y;
            model.setLocalPosition(0, model.getLocalPosition().y - min.y, 0);
            log(`[mannequin] hauteur=${height.toFixed(3)} m decalage=${(-min.y).toFixed(3)} m`);
        };
        app.on('update', ground);
    }).catch((err) => console.error(`[probe] mannequin introuvable : ${err.message}`));

    // --- Interface ----------------------------------------------------------------------
    ui.play.addEventListener('click', () => {
        setPlaying(!playing);
        ui.play.blur();
    });
    window.addEventListener('keydown', (event) => {
        if (event.code === 'Space' && !event.repeat) {
            event.preventDefault();
            setPlaying(!playing);
        }
    });

    // WebXR : bouton visible seulement si immersive-vr est disponible (avec ce périphérique).
    log(`[xr] interface=${navigator.xr ? 'webxr' : 'absente'} xrgpubinding=${typeof globalThis.XRGPUBinding !== 'undefined'}`);
    const updateVr = () => {
        const available = !!app.xr?.isAvailable(pc.XRTYPE_VR);
        ui.vr.hidden = !available;
        log(`[xr] session_supported mode=immersive-vr supported=${available} device=${deviceName}`);
    };
    app.xr?.on(`available:${pc.XRTYPE_VR}`, updateVr);
    ui.vr.addEventListener('click', () => {
        stopSpin();
        app.fire('vr:start', pc.XRSPACE_LOCALFLOOR);
    });
    app.xr?.on('start', () => log(`[xr] session_started reference_space=${pc.XRSPACE_LOCALFLOOR}`));
    app.xr?.on('end', () => log('[xr] session_ended'));
    app.xr?.on('error', (err) => console.error(`[xr] session_failed ${err?.message ?? err}`));
    // Dans le casque : gâchette ou pincement (événement « select ») = lecture / pause.
    app.xr?.input.on('select', () => setPlaying(!playing));
    setTimeout(updateVr, 1500);

    // --- Mesures --------------------------------------------------------------------------
    const perf = { frames: 0, start: performance.now(), last: performance.now(), max: 0, sorts: 0, sortMs: [] };
    // Durées de tri gardées jusqu'au bilan « sort_bench » seulement (mémoire bornée).
    const sortTimes = [];
    let firstFrameAt = 0;
    let benchDone = false;
    let bytesLogged = 0;
    app.scene.on('gsplat:sorted', (ms) => {
        perf.sorts++;
        perf.sortMs.push(ms);
        if (!benchDone) sortTimes.push(ms);
    });
    // Décor LOD : plus de 150 fichiers, au-delà du tampon Resource Timing par défaut (250).
    performance.setResourceTimingBufferSize?.(2000);
    const logBytes = (label) => {
        const entries = performance.getEntriesByType('resource');
        const nav = performance.getEntriesByType('navigation')[0];
        let transfer = nav?.transferSize ?? 0;
        let encoded = nav?.encodedBodySize ?? 0;
        let decoded = nav?.decodedBodySize ?? 0;
        for (const e of entries) {
            transfer += e.transferSize;
            encoded += e.encodedBodySize;
            decoded += e.decodedBodySize;
        }
        log(`[perf] bytes when=${label} files=${entries.length + 1} transfer_mb=${(transfer / 1e6).toFixed(2)} ` +
            `encoded_mb=${(encoded / 1e6).toFixed(2)} decoded_mb=${(decoded / 1e6).toFixed(2)} t_ms=${tMs()}`);
    };
    const median = (values) => {
        const s = [...values].sort((a, b) => a - b);
        return s.length ? s[Math.floor(s.length / 2)] : NaN;
    };

    app.on('update', (dt) => {
        if (spinSpeed !== 0 && !app.xr?.active) {
            spin.angle += spinSpeed * pc.math.DEG_TO_RAD * Math.min(dt, 0.1);
            camera.setPosition(focus.x + Math.cos(spin.angle) * spin.radius, focus.y + spin.height,
                focus.z + Math.sin(spin.angle) * spin.radius);
            camera.lookAt(focus);
        }
    });

    app.on('frameend', () => {
        const now = performance.now();
        const dtMs = now - perf.last;
        perf.last = now;
        perf.frames++;
        perf.max = Math.max(perf.max, dtMs);
        const splats = app.stats.frame.gsplats ?? 0;
        if (!firstFrameAt && splats > 0) {
            firstFrameAt = now;
            log(`[perf] first_sorted_frame t_ms=${tMs()} splats=${splats}`);
            setStatus(null);
            logBytes('first_frame');
        }
        if (firstFrameAt && !benchDone && now - firstFrameAt > 6000) {
            benchDone = true;
            const prof = device.gpuProfiler;
            const passes = prof?.enabled ? [...prof.passTimings.entries()] : [];
            const sortPasses = passes.filter(([n]) => /sort|radix|onesweep|gsplat/i.test(n));
            const gpuSort = sortPasses.reduce((acc, [, ms]) => acc + ms, 0);
            if (sortTimes.length) {
                log(`[perf] sort_bench_ms=${median(sortTimes).toFixed(1)} splats=${splats} kind=cpu-worker n=${sortTimes.length}`);
            } else if (sortPasses.length) {
                log(`[perf] sort_bench_ms=${gpuSort.toFixed(2)} splats=${splats} kind=gpu-passes`);
            }
            if (passes.length) {
                log(`[perf] gpu_passes ${passes.map(([n, ms]) => `${n}=${ms.toFixed(2)}`).join(' ')}`);
            }
        }
        if (firstFrameAt && bytesLogged === 0 && now - firstFrameAt > 10000) {
            bytesLogged = 1;
            logBytes('t+10s');
        }
        const win = now - perf.start;
        if (win >= 2000) {
            const fps = perf.frames * 1000 / win;
            const sortsPerS = perf.sorts * 1000 / win;
            const sortMs = perf.sortMs.length ? median(perf.sortMs) : 0;
            const vmem = (app.stats.vram?.totalUsed ?? 0) / 1048576;
            const gpuMs = device.gpuProfiler?.frameTime;
            log(`[perf] fps=${fps.toFixed(1)} backend=${backend()} ms_avg=${(win / perf.frames).toFixed(1)} ` +
                `ms_max=${perf.max.toFixed(1)} sorts_per_s=${sortsPerS.toFixed(2)} sort_ms=${sortMs.toFixed(1)} ` +
                `splats=${splats} vmem_mb=${vmem.toFixed(0)}` +
                `${gpuMs !== undefined ? ` gpu_ms=${gpuMs.toFixed(2)}` : ''} ` +
                `xr=${!!app.xr?.active} w=${device.width} h=${device.height} t_ms=${tMs()}`);
            if (showHud) {
                ui.hud.textContent = `${fps.toFixed(0)} i/s  ${backend()}\n` +
                    `${(splats / 1e6).toFixed(2)} M splats  ${device.width}×${device.height}`;
            }
            perf.frames = 0;
            perf.start = now;
            perf.max = 0;
            perf.sorts = 0;
            perf.sortMs.length = 0;
        }
    });

    // Exposer l'application pour le débogage et les tests automatisés.
    window.app = app;
    app.start();
    await decorPromise;
}

main().catch((err) => {
    console.error(`[probe] échec : ${err?.message ?? err}`);
    setStatus(`Échec du démarrage : ${err?.message ?? err}`);
});
