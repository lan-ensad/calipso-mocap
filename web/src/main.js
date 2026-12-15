// Web experience: MPFB mannequin animated by motion capture (CALIPSO, Université Paris 8)
// in five gaussian splatting decors, rendered by PlayCanvas (WebGPU or WebGL2), orbit camera
// with mouse / touch, WebXR.
//
// Files read at runtime (relative paths: static site served at the root or in a
// subfolder, GitHub Pages included):
//   assets/splats/<decor>.align.json     alignment shared by the engines ("moteurs" section) and
//                                        credits, copied from ../assets/splats by
//                                        tools/sync_web_assets.sh;
//   assets/splats/<decor>.env.png        optional: panorama of the decor seen from the mannequin,
//                                        its ambient light (tools/echelle/eclairage.py);
//   assets/decors/<decor>/lod-meta.json  streamed LOD (4 large decors) or meta.json (plain SOG);
//   assets/mannequins/mpfb_<trial>.glb   mannequin (identical in both files) and animation.
// Alignment formula: world = echelle × (Rz(180°) × raw + position); raw coordinates
// kept (no recentering); author camera given before scaling; mannequin at
// scale 1, placed in world coordinates.
//
// URL parameters:
//   decor=<id>                  capitoline-courtyard (default), small-garden, reading-room,
//                               pantheon-interior, apartment-07 (unique prefix accepted);
//   trial=trial1|trial2|saut|waack|enchainement  trial (default trial1: standing dance;
//                               trial2: floor work; saut: vertical jump; waack: rave mode
//                               dance, rave included; enchainement: trial1 then trial2, joined);
//   cam=author                  start in the decor author's view (otherwise mannequin view);
//   nav=vol                     start in free flight (default: orbit around the mannequin);
//   play=0                      start paused (autoplay by default);
//   fin=boucle|arret            end of trial: loop with a 0.5 s crossfade (default), or
//                               stop on the last frame (Play restarts from the beginning);
//   device=webgpu|webgl2        graphics API (default: WebGPU then WebGL2; WebGL2 forced
//                               when a VR headset is detected without WebXR/WebGPU binding);
//   sort=cpu|gpu                splat sorting (default: GPU in WebGPU, CPU worker in WebGL2);
//   profil=ordinateur|mobile|xr device class (default: detected): sets the splat budget;
//   budget=<n>                  splat budget outside the headset (default: 2 M desktop, 1 M mobile,
//                               600 k headset); in a WebXR session: 600 k;
//   lodmin=<n>                  finest LOD level loaded (default: 0, 1 on mobile and headset);
//   scale=<s>                   override the decor scale read from the alignment;
//   src=<path>                  other file for the requested decor (variant under test);
//   spin=<°/s>                  automatic camera rotation around the target point (measurements);
//   dpr=<r>                     maximum pixel ratio (default: min(devicePixelRatio, 2));
//   ui=0                        hide the whole interface (captures);
//   hud=1                       show the measurement banner (hidden by default);
//   gpuprof                     per-pass GPU timing;
//   input=0                     ignore mouse and touch (automated measurements);
//   mannequin=0                 hide the mannequin;
//   exposition=<EV>             scene exposure, from -3 to 3 (default: 0);
//   teinte=<°>                  scene hue, from 0 to 360, with force=<0 to 100> in % (default: 0);
//   rave=1                      rave party mode (moving spotlights, music, waack dance);
//   son=0                       rave mode without sound;
//   ombre=splat|plan|aucune     mannequin shadow: received by the decor Gaussians (default), floor
//                               plane drawn over the decor (fallback, without occlusion), or none.
// Playback bar: play / pause on the left of a frame by frame timeline (drag, or ← → once the
// timeline is selected) and the frame counter. Waack dance and rave mode go together: choosing
// one selects the other, choosing another trial leaves the rave.
// Keyboard shortcuts: Space play / pause, C camera (mannequin / author), F back to the mannequin,
// O fly or orbit, 1 to 5 decor, T trial, R rave party, M mute or unmute, P full screen; movement
// and mouse: navigation.mjs. Headset: trigger or pinch ("select") = play / pause, grip
// ("squeeze") = change trial.
//
// Console log compatible with tools/web_check.py: "[probe] start", "[probe] device=…",
// "[perf] source=…", "[perf] setup_ms=…", "[perf] first_sorted_frame", "[perf] fps=…"
// (every 2 s), "[perf] sort_bench_ms=…", "[xr] …"; in addition "[decor] …" (loading,
// first render, end of the LOD stream, unloading) and "[prise] …".
// Test control: window.integration (setDecor, setTrial, setView, setPlaying, setRave, seekFrame, etat).

import * as pc from 'playcanvas';
import { ShadowCatcher } from 'playcanvas/scripts/esm/shadow-catcher.mjs';
import { XrSession } from 'playcanvas/scripts/esm/xr/xr-session.mjs';
import { OmbreSplat } from './ombre-splat.mjs';
import { Ambiance } from './ambiance.mjs';
import { Musique, BPM } from './musique.mjs';
import { Navigation, movementKeysLabel } from './navigation.mjs';

const params = new URLSearchParams(location.search);
const tMs = () => Math.round(performance.now());
const log = (msg) => console.log(msg);

// Decors, in the order of keys 1 to 5. Everything else (alignment, credits, light,
// mannequin) comes from assets/splats/<id>.align.json.
const DECORS = [
    { id: 'capitoline-courtyard', label: 'Capitole (Rome)', fichier: 'lod-meta.json' },
    { id: 'small-garden', label: 'Petit jardin', fichier: 'meta.json' },
    { id: 'reading-room', label: 'Salle de lecture', fichier: 'lod-meta.json' },
    { id: 'pantheon-interior', label: 'Panthéon (Rome)', fichier: 'lod-meta.json' },
    { id: 'apartment-07', label: 'Appartement', fichier: 'lod-meta.json' }
];
// Trials, in the order of the "Mouvement" menu (label: "<n>. <titre>", as in Godot).
// "source": origin of the movement (credit). Danced trial: number of beats ("temps") to sync
// with the music and time of the first beat (s); the first one found becomes the rave mode dance.
const TRIALS = [
    { id: 'trial1', titre: 'calipso_trial1', url: 'assets/mannequins/mpfb_trial1.glb' },
    { id: 'trial2', titre: 'calipso_trial2', url: 'assets/mannequins/mpfb_trial2.glb' },
    { id: 'enchainement', titre: 'calipso_enchainement', url: 'assets/mannequins/mpfb_enchainement.glb' },
    {
        id: 'saut', titre: 'qualisys_saut', url: 'assets/mannequins/mpfb_saut.glb',
        source: 'données d’exemple Qualisys'
    },
    {
        id: 'waack', titre: 'aist_waack', url: 'assets/mannequins/mpfb_waack.glb',
        source: 'AIST Dance Video Database', temps: 64, premierTemps: 0
    }
];
// Default values of the optional alignment fields.
// Fixed mannequin lighting, for a decor without measured light ("directe" and
// "environnement" fields of the alignment).
const ECLAIRAGE_FIXE = { soleil: new pc.Color(1, 0.98, 0.95), intensite: 1.2, ambiante: new pc.Color(0.36, 0.4, 0.38) };
const LUMIERE_DEFAUT = { elevation_deg: 55, azimut_deg: -40, force_ombre: 0.7, penombre: 1.1 };
const MANNEQUIN_DEFAUT = { position: [0, 0, 0], yaw_deg: 0 };
const CREDIT_MANNEQUIN = 'Mannequin et tenue MakeHuman / MPFB (CC0) · mouvement : ';
const CREDIT_MOUVEMENT = 'CALIPSO, Université Paris 8';
// Splat budgets per device class (streamed LOD); WebXR session: "xr" budget.
const BUDGETS = { ordinateur: 2000000, mobile: 1000000, xr: 600000 };
// Mannequin view: target point at 0.75 m (compromise between the standing trial and the floor
// trial), starting distance between 2.5 and 3.5 m, vertical field of view of 60°.
const FOCUS_HAUTEUR = 0.75;
const VUE_DISTANCE = [2.5, 3.5];
const VUE_FOV = 60;
// Author view: orbit pivot on the line of sight, at most 4 m away.
const AUTEUR_PIVOT_MAX = 4;
// Crossfade between two passes of a trial (s).
const FONDU = 0.5;

// --- Choices read from the URL ----------------------------------------------------------------
const findDecor = (name) => {
    if (!name) return null;
    if (name === 'capitoline-lod') return DECORS[0];   // probe name
    return DECORS.find((d) => d.id === name) ??
        (DECORS.filter((d) => d.id.startsWith(name)).length === 1 ? DECORS.find((d) => d.id.startsWith(name)) : null);
};
const DANSE = TRIALS.find((t) => t.temps);     // rave mode trial
const findTrial = (name) => TRIALS.find((t) => t.id === name || t.id === `trial${name}`) ?? null;
const ua = navigator.userAgent;
const isHeadset = /OculusBrowser|Quest|Pico|Wolvic/i.test(ua);
const isMobile = !isHeadset && ((navigator.userAgentData?.mobile ?? /Android|iPhone|iPad|iPod|Mobile/i.test(ua)) ||
    (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1));
const profil = BUDGETS[params.get('profil')] ? params.get('profil') : (isHeadset ? 'xr' : isMobile ? 'mobile' : 'ordinateur');
const budget2d = params.has('budget') ? parseInt(params.get('budget'), 10) || BUDGETS[profil] : BUDGETS[profil];
const lodMin = params.has('lodmin') ? Math.max(0, parseInt(params.get('lodmin'), 10) || 0) : (profil === 'ordinateur' ? 0 : 1);
const finEnBoucle = params.get('fin') !== 'arret';
const modeOmbre = ['plan', 'aucune'].includes(params.get('ombre')) ? params.get('ombre') : 'splat';
const showUi = params.get('ui') !== '0';
const showHud = showUi && (params.get('hud') ?? '0') !== '0';
const inputEnabled = params.get('input') !== '0';
let spinSpeed = parseFloat(params.get('spin') ?? '0') || 0;

const ui = {
    status: document.getElementById('status'),
    statusText: document.getElementById('status-texte'),
    affinage: document.getElementById('affinage'),
    hud: document.getElementById('hud'),
    decor: document.getElementById('decor'),
    prise: document.getElementById('prise'),
    cam: document.getElementById('cam'),
    camText: document.getElementById('cam-texte'),
    nav: document.getElementById('nav'),
    navText: document.getElementById('nav-texte'),
    aide: document.getElementById('aide'),
    vr: document.getElementById('vr'),
    rave: document.getElementById('rave'),
    image: document.getElementById('image'),
    reglages: document.getElementById('reglages'),
    reinit: document.getElementById('reinit'),
    son: document.getElementById('son'),
    pleinEcran: document.getElementById('plein-ecran'),
    bas: document.getElementById('bas'),
    play: document.getElementById('play'),
    playIcon: document.getElementById('play-icon'),
    timeline: document.getElementById('timeline'),
    imageNumero: document.getElementById('image-numero'),
    imageTemps: document.getElementById('image-temps'),
    credits: document.getElementById('credits'),
    creditsDecor: document.getElementById('credits-decor')
};
if (!showUi) document.body.classList.add('noui');
if (!showHud) ui.hud.style.display = 'none';
// Overlays placed above the bottom block, whatever the wrapping of the credits.
new ResizeObserver(() => document.documentElement.style.setProperty('--bas-hauteur', `${ui.bas.offsetHeight}px`))
    .observe(ui.bas);

const setStatus = (text, erreur = false) => {
    ui.status.hidden = !text;
    ui.status.classList.toggle('erreur', erreur);
    ui.statusText.textContent = text ?? '';
};

log(`[probe] start t_ms=${tMs()} params=${JSON.stringify(Object.fromEntries(params))}`);

/**
 * Read a finite number, or return the fallback value.
 *
 * @param {*} value - Value read.
 * @param {number} fallback - Fallback value.
 * @returns {number} Number.
 */
const num = (value, fallback) => (Number.isFinite(Number(value)) && value !== null && value !== '' ? Number(value) : fallback);

/**
 * Read a vector of 3 numbers, or return the fallback value.
 *
 * @param {*} value - Value read.
 * @param {number[]} fallback - Fallback value.
 * @returns {number[]} Vector.
 */
const vec3 = (value, fallback) => (Array.isArray(value) && value.length === 3 && value.every((v) => Number.isFinite(Number(v))) ?
    value.map(Number) : fallback);

const alignCache = new Map();

/**
 * Load and normalize the alignment of a decor (assets/splats/<id>.align.json).
 *
 * @param {string} id - Decor identifier.
 * @returns {Promise<object>} Alignment ready to apply.
 */
async function loadAlign(id) {
    if (alignCache.has(id)) return alignCache.get(id);
    // no-cache: revalidation on each visit (files updated by the alignment agent).
    const res = await fetch(`assets/splats/${id}.align.json`, { cache: 'no-cache' });
    if (!res.ok) throw new Error(`alignement ${id} : HTTP ${res.status}`);
    const json = await res.json();
    const m = json.moteurs ?? {};
    const cam = m.camera_auteur ?? {};
    const lum = m.lumiere ?? json.lumiere ?? {};
    const man = m.mannequin ?? json.mannequin ?? {};
    const align = {
        titre: json.titre ?? id,
        auteur: json.auteur ?? '',
        licence: json.licence ?? '',
        source: json.source ?? '',
        rotation: vec3(m.rotation_deg, [0, 0, 180]),
        position: vec3(m.position, [0, 0, 0]),
        echelle: num(m.echelle, 1),
        camera: {
            position: vec3(cam.position, [0, 1.6, 4]),
            cible: vec3(cam.cible, [0, 1, 0]),
            fov: num(cam.fov_vertical_deg, 60)
        },
        lumiere: {
            elevation: num(lum.elevation_deg, LUMIERE_DEFAUT.elevation_deg),
            azimut: num(lum.azimut_deg, LUMIERE_DEFAUT.azimut_deg),
            force: num(lum.force_ombre, LUMIERE_DEFAUT.force_ombre),
            penombre: num(lum.penombre, LUMIERE_DEFAUT.penombre),
            directe: vec3(lum.directe, null),
            environnement: typeof lum.environnement === 'string' ? `assets/splats/${lum.environnement}` : null,
            gain: num(lum.environnement_gain, 1)
        },
        mannequin: {
            position: vec3(man.position, MANNEQUIN_DEFAUT.position),
            yaw: num(man.yaw_deg, MANNEQUIN_DEFAUT.yaw_deg)
        }
    };
    alignCache.set(id, align);
    return align;
}

/**
 * Choose the ordered list of graphics APIs to try.
 *
 * @returns {Promise<string[]>} PlayCanvas device types.
 */
async function chooseDeviceTypes() {
    const asked = params.get('device');
    if (asked === 'webgl2') return [pc.DEVICETYPE_WEBGL2];
    if (asked === 'webgpu') return [pc.DEVICETYPE_WEBGPU, pc.DEVICETYPE_WEBGL2];
    // VR headset without WebXR/WebGPU binding (the general case in 2026): WebGL2 to keep VR.
    if (navigator.xr && typeof globalThis.XRGPUBinding === 'undefined') {
        try {
            if (await navigator.xr.isSessionSupported('immersive-vr')) return [pc.DEVICETYPE_WEBGL2];
        } catch {
            // Ignore: no VR.
        }
    }
    return [pc.DEVICETYPE_WEBGPU, pc.DEVICETYPE_WEBGL2];
}

/**
 * Load an asset and wait for its resource.
 *
 * @param {pc.AppBase} app - Application.
 * @param {string} name - Asset name.
 * @param {string} type - PlayCanvas asset type.
 * @param {string} url - File URL.
 * @returns {{asset: pc.Asset, promise: Promise<pc.Asset>}} Asset and loading promise.
 */
function loadAsset(app, name, type, url) {
    const asset = new pc.Asset(name, type, { url });
    const promise = new Promise((resolve, reject) => {
        asset.once('error', (err) => reject(new Error(`${url} : ${err}`)));
        asset.ready(() => resolve(asset));
    });
    app.assets.add(asset);
    app.assets.load(asset);
    return { asset, promise };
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
    window.addEventListener('resize', () => app.resizeCanvas());

    // Splat sorting: force CPU or GPU if requested (GPU = WebGPU only).
    const sortMode = params.get('sort');
    if (sortMode === 'cpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_CPU_SORT;
    if (sortMode === 'gpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_GPU_SORT;
    app.scene.gsplat.splatBudget = budget2d;
    const deviceName = device.isWebGPU ? 'webgpu' : 'webgl2';
    const backend = () => `${deviceName}-${RENDERER_NAMES[app.scene.gsplat.currentRenderer] ?? app.scene.gsplat.currentRenderer}`;
    if (params.has('gpuprof') && device.gpuProfiler) device.gpuProfiler.enabled = true;
    // Actual adapter: a "swiftshader" WebGPU is software rendering, to be excluded from measurements.
    const info = device.gpuAdapter?.info;
    const adapter = info ? `${info.vendor}/${info.architecture}` : (device.unmaskedRenderer || '?');
    log(`[probe] device=${deviceName} gsplat=${backend()} dpr=${device.maxPixelRatio} ` +
        `canvas=${device.width}x${device.height} profil=${profil} budget=${budget2d} lodmin=${lodMin} ` +
        `adapter=${adapter.replace(/\s+/g, '_')} t_ms=${tMs()}`);

    // --- Scene ------------------------------------------------------------------------------
    app.scene.ambientLight = ECLAIRAGE_FIXE.ambiante;

    // Common parent of the decor and the author camera: decor scale, world origin.
    const decorRoot = new pc.Entity('parent-decor');
    app.root.addChild(decorRoot);
    const authorCam = new pc.Entity('camera-auteur');
    decorRoot.addChild(authorCam);
    const authorTarget = new pc.Entity('cible-auteur');
    decorRoot.addChild(authorTarget);

    // Gaussian shader (ombre-splat.mjs): exposure, hue, rave, and mannequin shadow
    // except with "ombre=plan" (fallback below) or "ombre=aucune".
    const ombreSplat = new OmbreSplat(app);

    // Fallback: "Ombre" layer rendered after the transparent pass of the World layer, hence after
    // the splats; the (multiplicative) shadow catcher darkens the splat floor already drawn.
    const layers = app.scene.layers;
    const worldLayer = layers.getLayerById(pc.LAYERID_WORLD);
    const shadowLayer = new pc.Layer({ name: 'Ombre' });
    layers.insertTransparent(shadowLayer, layers.getTransparentIndex(worldLayer) + 1);

    // Sun: shadow direction and strength read from the alignment of each decor.
    const sun = new pc.Entity('soleil');
    sun.addComponent('light', {
        layers: [pc.LAYERID_WORLD, shadowLayer.id],
        type: 'directional',
        color: ECLAIRAGE_FIXE.soleil,
        intensity: ECLAIRAGE_FIXE.intensite,
        castShadows: modeOmbre === 'plan',
        shadowDistance: 14,
        shadowResolution: 2048,
        shadowIntensity: LUMIERE_DEFAUT.force_ombre,
        shadowBias: 0.2,
        normalOffsetBias: 0.05,
        shadowType: pc.SHADOW_PCF3_32F
    });
    app.root.addChild(sun);

    // Exposure, hue and rave mode, applied together to the decor and the mannequin.
    const ambiance = new Ambiance(app, { ombre: ombreSplat, soleil: sun, calque: shadowLayer });
    ambiance.exposition = pc.math.clamp(num(params.get('exposition'), 0), -3, 3);
    ambiance.teinte = pc.math.clamp(num(params.get('teinte'), 0), 0, 360);
    ambiance.force = pc.math.clamp(num(params.get('force'), 0) / 100, 0, 1);
    // The rave dance comes with the rave.
    const priseUrl = findTrial(params.get('trial'));
    ambiance.rave = params.get('rave') === '1' || (!!DANSE && priseUrl === DANSE);
    ambiance.applySettings();
    const musique = new Musique(log);
    musique.muet = params.get('son') === '0';

    /**
     * Orient the sun: elevation above the horizon, azimuth of the direction the light comes
     * from (0° = from +Z, 90° = from +X). A directional light shines along its local −Y.
     *
     * @param {object} lum - Decor settings ("lumiere" section of the alignment).
     */
    const setSun = (lum) => {
        const el = lum.elevation * pc.math.DEG_TO_RAD;
        const az = lum.azimut * pc.math.DEG_TO_RAD;
        const from = new pc.Vec3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).normalize();
        const up = pc.Vec3.UP;
        const axis = new pc.Vec3().cross(up, from);
        const angle = Math.acos(pc.math.clamp(up.dot(from), -1, 1)) * pc.math.RAD_TO_DEG;
        if (axis.lengthSq() < 1e-8) sun.setRotation(pc.Quat.IDENTITY);
        else sun.setRotation(new pc.Quat().setFromAxisAngle(axis.normalize(), angle));
        if (lum.directe) {
            // Measured light, in linear RGB: intensity kept ≥ 1 (below that, PlayCanvas
            // treats it as a gamma value). Self-shadowing of the body enabled.
            const k = Math.max(1, ...lum.directe);
            sun.light.color = new pc.Color(...lum.directe.map((v) => v / k)).gamma();
            sun.light.intensity = k;
        } else {
            sun.light.color = ECLAIRAGE_FIXE.soleil;
            sun.light.intensity = ECLAIRAGE_FIXE.intensite;
        }
        if (modeOmbre !== 'plan') sun.light.castShadows = !!lum.directe;
        sun.light.shadowIntensity = modeOmbre === 'plan' ? pc.math.clamp(lum.force, 0, 1) : 1;
        ombreSplat.configure(from, modeOmbre === 'splat' ? lum.force : 0, lum.penombre);
    };

    /**
     * Light the mannequin with the decor: panorama seen from its spot, converted into ambient
     * light (diffuse and reflections). Without a panorama: fixed ambient light.
     *
     * @param {string|null} url - Equirectangular panorama (center = +Z, edges = −Z).
     * @param {number} gain - Intensity represented by the panorama white.
     * @param {Function} actuel - True as long as the requested decor has not changed.
     */
    const setEnvironment = async (url, gain, actuel) => {
        let atlas = null;
        if (url) {
            try {
                const asset = new pc.Asset(url, 'texture', { url }, { srgb: true, mipmaps: false });
                const pret = new Promise((resolve, reject) => {
                    asset.once('error', (err) => reject(new Error(err)));
                    asset.ready(() => resolve(asset.resource));
                });
                app.assets.add(asset);
                app.assets.load(asset);
                const panorama = await pret;
                if (actuel()) {
                    panorama.projection = pc.TEXTUREPROJECTION_EQUIRECT;
                    const source = pc.EnvLighting.generateLightingSource(panorama);
                    atlas = pc.EnvLighting.generateAtlas(source);
                    source.destroy();
                }
                app.assets.remove(asset);
                asset.unload();
            } catch (err) {
                console.error(`[lumiere] panorama illisible : ${url} (${err.message})`);
            }
        }
        if (!actuel()) return;
        const ancien = app.scene.envAtlas;
        app.scene.envAtlas = atlas;
        ambiance.setAmbient(atlas ? pc.Color.BLACK : ECLAIRAGE_FIXE.ambiante, atlas ? gain : 1);
        ancien?.destroy();
        log(`[lumiere] ambiante=${atlas ? url : 'fixe'}`);
    };

    // Fallback: shadow catcher on the floor under the mannequin. Splats do not write
    // depth: this shadow also darkens the furniture and plants placed in front of it.
    const catcher = new pc.Entity('attrapeur-ombre');
    const catcherPlane = new pc.Entity('attrapeur-plan');
    catcherPlane.addComponent('render', {
        type: 'plane', castShadows: false, receiveShadows: true, layers: [shadowLayer.id]
    });
    catcher.addComponent('script').create(ShadowCatcher, {
        properties: { scale: new pc.Vec3(8, 1, 8), geometry: catcherPlane }
    });
    app.root.addChild(catcher);
    catcher.enabled = modeOmbre === 'plan';

    // Camera: child of a rig (XR origin on the floor, managed by XrSession).
    const rig = new pc.Entity('support-camera');
    app.root.addChild(rig);
    const camera = new pc.Entity('camera');
    camera.addComponent('camera', {
        clearColor: new pc.Color(0.02, 0.02, 0.02),
        fov: VUE_FOV,
        nearClip: 0.05,
        farClip: 300,
        toneMapping: pc.TONEMAP_NONE
    });
    // Lighting panorama never shown as background: skybox layer removed.
    camera.camera.layers = [...camera.camera.layers.filter((id) => id !== pc.LAYERID_SKYBOX), shadowLayer.id];
    rig.addChild(camera);
    rig.addComponent('script').create(XrSession);
    camera.setPosition(0, 1.5, 3.5);

    // superspl.at-style navigation: orbit around the mannequin by default, free flight on
    // demand (navigation.mjs).
    const nav = new Navigation({
        app, camera, canvas,
        onModeChange: () => updateNavUi(),
        onGesture: () => hideHelp()
    });
    nav.mode = params.get('nav') === 'vol' ? 'vol' : 'orbite';
    // input=0 or automatic rotation: camera driven by the script only.
    if (spinSpeed !== 0 || !inputEnabled) nav.actif = false;
    app.on('update', (dt) => nav.update(dt));

    // --- State --------------------------------------------------------------------------------
    const state = {
        decor: findDecor(params.get('decor')) ?? DECORS[0],
        align: null,
        trial: ambiance.rave && DANSE ? DANSE : priseUrl ?? TRIALS[0],
        view: ['author', 'auteur'].includes(params.get('cam')) ? 'auteur' : 'mannequin',
        playing: params.get('play') !== '0',
        ended: false
    };
    // Trial from before the rave, restored on exit.
    let priseAvant = ambiance.rave && priseUrl !== DANSE ? priseUrl : null;
    const focus = new pc.Vec3();
    const spin = { angle: 0, radius: 0, height: 0 };

    /**
     * Compute the requested view for the current decor.
     *
     * @param {string} view - "mannequin" or "auteur".
     * @returns {{position: pc.Vec3, focus: pc.Vec3, fov: number}} View.
     */
    const computeView = (view) => {
        const al = state.align;
        const authorPos = authorCam.getPosition().clone();
        const authorAim = authorTarget.getPosition().clone();
        if (view === 'auteur') {
            const dir = new pc.Vec3().sub2(authorAim, authorPos);
            const dist = Math.min(dir.length(), AUTEUR_PIVOT_MAX);
            dir.normalize();
            const pivot = authorPos.clone().add(dir.clone().mulScalar(dist));
            return {
                position: authorPos, focus: pivot, fov: al.camera.fov
            };
        }
        // Mannequin view: on the mannequin -> author camera segment (clear space),
        // at a distance of 2.5 to 3.5 m.
        const [mx, my, mz] = al.mannequin.position;
        const target = new pc.Vec3(mx, my + FOCUS_HAUTEUR, mz);
        const offset = new pc.Vec3().sub2(authorPos, target);
        let len = offset.length();
        if (len < 1e-3) {
            offset.set(0, 0.3, 1);
            len = offset.length();
        }
        offset.mulScalar(pc.math.clamp(len, VUE_DISTANCE[0], VUE_DISTANCE[1]) / len);
        // Never below the floor, nor directly above the mannequin.
        if (target.y + offset.y < 0.3) offset.y = 0.3 - target.y;
        return {
            position: target.clone().add(offset), focus: target, fov: VUE_FOV
        };
    };

    /**
     * Apply a view: hard cut (decor change) or smooth transition (C key).
     *
     * @param {string} view - "mannequin" or "auteur".
     * @param {boolean} smooth - Animated transition.
     */
    const setView = (view, smooth = false) => {
        state.view = view;
        ui.camText.textContent = view === 'auteur' ? 'Mannequin' : 'Auteur';
        ui.cam.setAttribute('aria-label', view === 'auteur' ? 'Vue du mannequin' : 'Vue de l\'auteur du décor');
        if (!state.align || app.xr?.active) return;
        const v = computeView(view);
        focus.copy(v.focus);
        const [mx, my, mz] = state.align.mannequin.position;
        nav.sol = my;
        nav.centre.set(mx, my + FOCUS_HAUTEUR, mz);
        nav.goTo(v.position, v.focus, { fov: v.fov, duree: smooth && nav.actif ? 1 : 0 });
        spin.angle = Math.atan2(v.position.z - v.focus.z, v.position.x - v.focus.x);
        spin.radius = Math.hypot(v.position.x - v.focus.x, v.position.z - v.focus.z);
        spin.height = v.position.y - v.focus.y;
    };

    const stopSpin = () => {
        if (spinSpeed === 0) return;
        spinSpeed = 0;
        if (inputEnabled) {
            nav.actif = true;
            nav.syncFromCamera(focus);
        }
    };
    if (spinSpeed !== 0 && inputEnabled) {
        canvas.addEventListener('pointerdown', stopSpin);
        canvas.addEventListener('wheel', stopSpin, { passive: true });
    }
    // Report any real input during a measurement (window open on a desktop in use).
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

    // --- Decors -------------------------------------------------------------------------------
    // A single decor loaded at a time; a token discards loads that have become obsolete.
    let decorToken = 0;
    let current = null;          // { id, entity, asset, url, token, readyAt }
    let firstDecorFrame = false; // first sorted render of the page (line for web_check.py)
    let waiting = null;          // decor awaited at the first render
    let streamWatch = null;      // LOD stream monitoring (refinement)

    const decorUrl = (d) => (params.get('src') && d === findDecor(params.get('decor')) ?
        params.get('src') : `assets/decors/${d.id}/${d.fichier}`);

    /** Remove the current decor and free its memory (CPU, GPU, LOD chunks). */
    const unloadDecor = () => {
        if (!current) return;
        const old = current;
        current = null;
        waiting = null;
        streamWatch = null;
        ui.affinage.hidden = true;
        old.entity.destroy();
        // Free the resource two frames later: the unified splat manager
        // removes the instance on the next frame.
        let frames = 0;
        const release = () => {
            if (++frames < 2) return;
            app.off('frameend', release);
            app.assets.remove(old.asset);
            old.asset.unload();
            log(`[decor] decharge id=${old.id} t_ms=${tMs()}`);
        };
        app.on('frameend', release);
    };

    /**
     * Update the credits of the active decor.
     *
     * @param {object} al - Decor alignment.
     */
    const setCredits = (al) => {
        const link = document.createElement('a');
        link.href = al.source || '#';
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = al.titre;
        ui.creditsDecor.replaceChildren('Décor : ', link, ` — ${al.auteur}${al.licence ? `, ${al.licence}` : ''}`);
    };

    /** Update the mannequin credits according to the origin of the movement. */
    const setTrialCredits = () => {
        const man = document.createElement('div');
        man.textContent = CREDIT_MANNEQUIN + (state.trial.source ?? CREDIT_MOUVEMENT);
        const eng = document.createElement('div');
        eng.textContent = 'Rendu PlayCanvas (MIT)';
        ui.credits.replaceChildren(man, eng);
    };
    setTrialCredits();

    /**
     * Load a decor: alignment, light, camera, then splat file.
     *
     * @param {object|string} which - Decor (DECORS entry) or identifier.
     * @returns {Promise<void>} End of the file load (first render afterwards).
     */
    const setDecor = async (which) => {
        const d = typeof which === 'string' ? findDecor(which) : which;
        if (!d) return;
        const token = ++decorToken;
        state.decor = d;
        ui.decor.value = d.id;
        updateUrl();
        setStatus(`Chargement : ${d.label}…`);
        unloadDecor();
        let al;
        try {
            al = await loadAlign(d.id);
        } catch (err) {
            console.error(`[decor] alignement introuvable : ${err.message}`);
            if (token === decorToken) setStatus(`Alignement introuvable : ${d.id}`, true);
            return;
        }
        if (token !== decorToken) return;
        state.align = al;
        const scale = params.has('scale') ? num(params.get('scale'), al.echelle) : al.echelle;
        decorRoot.setLocalScale(scale, scale, scale);
        authorCam.setLocalPosition(...al.camera.position);
        authorTarget.setLocalPosition(...al.camera.cible);
        const [mx, my, mz] = al.mannequin.position;
        mannequin.setPosition(mx, my, mz);
        mannequin.setEulerAngles(0, al.mannequin.yaw, 0);
        catcher.setPosition(mx, my + 0.003, mz);
        setSun(al.lumiere);
        setEnvironment(al.lumiere.environnement, al.lumiere.gain, () => token === decorToken);
        setCredits(al);
        setView(state.view);
        log(`[decor] align id=${d.id} echelle=${scale} position=${al.position.join(',')} ` +
            `lumiere=${al.lumiere.elevation},${al.lumiere.azimut},${al.lumiere.force} ` +
            `mannequin=${al.mannequin.position.join(',')},${al.mannequin.yaw} t_ms=${tMs()}`);

        const entity = new pc.Entity(`decor-${d.id}`);
        entity.setLocalPosition(...al.position);
        entity.setLocalEulerAngles(...al.rotation);
        decorRoot.addChild(entity);
        const url = decorUrl(d);
        const tLoad = performance.now();
        const { asset, promise } = loadAsset(app, `decor-${d.id}`, 'gsplat', url);
        current = { id: d.id, entity, asset, url, token, readyAt: 0 };
        try {
            await promise;
        } catch (err) {
            if (token !== decorToken) return;
            console.error(`[decor] fichier introuvable : ${err.message}`);
            setStatus(`Décor introuvable : ${url}`, true);
            return;
        }
        if (token !== decorToken) {
            // Decor abandoned during loading: free the resource that arrived afterwards.
            app.assets.remove(asset);
            asset.unload();
            return;
        }
        const loadMs = performance.now() - tLoad;
        const tSetup = performance.now();
        entity.addComponent('gsplat', { asset, castShadows: false });
        if (d.fichier === 'lod-meta.json') entity.gsplat.lodRangeMin = lodMin;
        const res = asset.resource;
        const count = res?.gsplatData?.numSplats ?? res?.numSplats ?? 0;
        if (!firstDecorFrame) {
            log(`[perf] source=${url} load_ms=${loadMs.toFixed(0)} t_ms=${tMs()}`);
            log(`[perf] setup_ms=${(performance.now() - tSetup + loadMs).toFixed(0)} backend=${backend()} ` +
                `splats=${count} t_ms=${tMs()}`);
        }
        log(`[decor] charge id=${d.id} url=${url} load_ms=${loadMs.toFixed(0)} t_ms=${tMs()}`);
        waiting = { token, start: performance.now() };
    };

    // --- Mannequin ---------------------------------------------------------------------------
    const mannequin = new pc.Entity('mannequin');
    app.root.addChild(mannequin);
    if (params.get('mannequin') === '0') mannequin.enabled = false;
    let model = null;
    const tracks = new Map();      // trial -> AnimTrack
    const trialLoads = new Map();  // trial -> promise
    // Two states per trial ("_a", "_b"): the loop crossfades from one to the other.
    const states = (trial) => [`${trial.id}_a`, `${trial.id}_b`];

    /**
     * Restart the current trial from the beginning, switching to the inactive twin state (a
     * transition from a state to itself is not handled by the animation controller).
     *
     * @param {number} blend - Crossfade duration (s).
     */
    const restartTrial = (blend) => {
        const layer = model.anim.baseLayer;
        const [a, b] = states(state.trial);
        layer.transition(layer.activeState === a ? b : a, blend, 0);
    };

    // Playback bar. Frames of the trial shown: key times of its densest curve (mocap sampling: 25, 60 or
    // 85 frames per second depending on the trial), duration of one frame, frame displayed.
    const lecture = { track: null, images: 0, pas: 0, image: -1, coupe: false };
    // Timeline being dragged, and playback to resume at the end of the drag.
    const scrub = { actif: false, reprise: false };

    const setPlaying = (value) => {
        state.playing = value;
        if (value) lecture.coupe = false;
        if (model?.anim) {
            if (value && state.ended) {
                // End of trial reached ("arret" mode): restart from the beginning.
                state.ended = false;
                restartTrial(0);
            }
            model.anim.speed = value ? 1 : 0;
        }
        ui.play.setAttribute('aria-label', value ? 'Pause' : 'Lecture');
        ui.playIcon.setAttribute('d', value ? 'M6 4h4v16H6zM14 4h4v16h-4z' : 'M7 4v16l13-8z');
    };
    setPlaying(state.playing);

    /**
     * Load the file of a trial (only once).
     *
     * @param {object} trial - Trial.
     * @returns {Promise<pc.AnimTrack>} Animation of the trial.
     */
    const loadTrial = (trial) => {
        if (!trialLoads.has(trial.id)) {
            const p = loadAsset(app, `mannequin-${trial.id}`, 'container', trial.url).promise.then((asset) => {
                const container = asset.resource;
                if (!model) {
                    // First file loaded: instantiate the mannequin (mesh shared by the trials).
                    model = container.instantiateRenderEntity({ castShadows: true, receiveShadows: modeOmbre !== 'plan' });
                    mannequin.addChild(model);
                    model.addComponent('anim', { activate: true });
                    model.anim.speed = state.playing ? 1 : 0;
                    if (mannequin.enabled && modeOmbre === 'splat') ombreSplat.attach(model);
                    ambiance.attach(model);
                    measureMannequin();
                } else {
                    // Next trial: only its animation is used. Textures of the dressed mannequin
                    // freed (≈ 17 MB of graphics memory per file, never displayed).
                    for (const tex of container.textures ?? []) {
                        app.assets.remove(tex);
                        tex.unload();
                    }
                }
                const track = container.animations[0]?.resource;
                if (!track) throw new Error(`${trial.url} : aucune animation`);
                tracks.set(trial.id, track);
                for (const s of states(trial)) model.anim.assignAnimation(s, track, undefined, 1, false);
                log(`[prise] chargee id=${trial.id} duree_s=${track.duration.toFixed(2)} t_ms=${tMs()}`);
                return track;
            });
            p.catch((err) => console.error(`[prise] fichier introuvable : ${err.message}`));
            trialLoads.set(trial.id, p);
        }
        return trialLoads.get(trial.id);
    };

    /**
     * Choose the trial played: start from the beginning, with a crossfade if playback is running.
     *
     * @param {object|string} which - Trial or identifier.
     */
    const setTrial = async (which) => {
        const trial = typeof which === 'string' ? findTrial(which) : which;
        if (!trial) return;
        // The rave dance starts the rave; another trial during the rave ends it (lights and music).
        if (trial === DANSE && !ambiance.rave) return setRave(true);
        if (trial !== DANSE && ambiance.rave) return setRave(false, trial);
        state.trial = trial;
        updateTrialButtons();
        setTrialCredits();
        updateUrl();
        try {
            await loadTrial(trial);
        } catch {
            return;
        }
        if (state.trial !== trial || !model?.anim) return;
        state.ended = false;
        restartTrial(state.playing ? 0.3 : 0);
        log(`[prise] active id=${trial.id} t_ms=${tMs()}`);
    };

    // Mannequin measured after two frames (skinned mesh AABBs up to date), without realignment:
    // the GLB already has its feet on the floor.
    const measureMannequin = () => {
        let frames = 0;
        const measure = () => {
            if (++frames < 3) return;
            app.off('update', measure);
            const aabb = new pc.BoundingBox();
            let first = true;
            for (const render of model.findComponents('render')) {
                for (const mi of render.meshInstances) {
                    if (first) aabb.copy(mi.aabb); else aabb.add(mi.aabb);
                    first = false;
                }
            }
            const min = aabb.getMin();
            const max = aabb.getMax();
            log(`[mannequin] hauteur=${(max.y - min.y).toFixed(3)} m min_y=${min.y.toFixed(3)} m prise=${state.trial.id}`);
        };
        app.on('update', measure);
    };

    // Shadow map centered on the pelvis, re-fitted every frame after the animation.
    const centreOmbre = new pc.Vec3();
    let bassin = null;
    app.on('update', (dt) => ambiance.update(dt, mannequin.getPosition(), musique.musicalTime()));
    app.on('prerender', () => {
        const pied = mannequin.getPosition();
        bassin ??= model?.findByName('pelvis');
        const b = bassin?.getPosition() ?? pied;
        ombreSplat.update(centreOmbre.set(b.x, pied.y + 0.6, b.z), pied.y, camera.getPosition());
    });
    log(`[ombre] mode=${modeOmbre}`);

    /**
     * Sync a danced trial with the rave music (trials with "temps" and "premierTemps").
     *
     * @param {object} layer - Animation layer.
     * @param {number} time - Position in the trial (s).
     * @param {number} duration - Trial duration (s).
     * @returns {boolean} True if the trial is synced: the ordinary loop does not apply.
     */
    const syncToMusic = (layer, time, duration) => {
        const { temps, premierTemps = 0 } = state.trial;
        const musical = temps && ambiance.rave ? musique.musicalTime() : null;
        if (musical === null) {
            model.anim.speed = 1;
            return false;
        }
        const [a, b] = states(state.trial);
        const autre = layer.activeState === a ? b : a;
        const tour = temps * 60 / BPM;
        const cible = (musical % tour + tour) % tour;
        // End of the cycle: restart from the first beat, with a short crossfade.
        if (time - premierTemps >= tour - 0.02 || time >= duration - 0.02) {
            layer.transition(autre, 0.25, (premierTemps + (cible < tour / 2 ? cible : 0)) / duration);
            return true;
        }
        // Trial slightly shorter than the cycle: last second stretched, to end on the first beat.
        const fin = duration - premierTemps;
        const etire = fin < tour && cible > fin - 1;
        const allure = etire ? 1 / (1 + tour - fin) : 1;
        let ecart = (etire ? fin - 1 + (cible - fin + 1) * allure : cible) - (time - premierTemps);
        ecart -= Math.round(ecart / tour) * tour;
        if (Math.abs(ecart) > 0.4) layer.transition(autre, 0.3, (premierTemps + cible) / duration);
        else model.anim.speed = pc.math.clamp(allure + ecart, 0.85, 1.1);
        return true;
    };

    // End of trial: loop with a crossfade to the twin state, or stop on the last frame.
    app.on('update', () => {
        const layer = model?.anim?.baseLayer;
        if (!layer || !state.playing || layer.transitioning) return;
        const duration = layer.activeStateDuration;
        const time = layer.activeStateCurrentTime;
        if (!duration) return;
        if (syncToMusic(layer, time, duration)) return;
        if (finEnBoucle && time >= duration - FONDU) {
            const [a, b] = states(state.trial);
            layer.transition(layer.activeState === a ? b : a, FONDU, 0);
        } else if (!finEnBoucle && time >= duration) {
            state.ended = true;
            setPlaying(false);
            log(`[prise] fin id=${state.trial.id} t_ms=${tMs()}`);
        }
    });

    // --- Playback bar: frame by frame timeline -------------------------------------------------

    /**
     * Show a frame number on the timeline and in the counter.
     *
     * @param {number} image - Frame, from 0 to lecture.images - 1.
     */
    const showFrame = (image) => {
        lecture.image = image;
        const derniere = lecture.images - 1;
        const temps = (image * lecture.pas).toFixed(2).replace('.', ',');
        if (!scrub.actif) ui.timeline.value = String(image);
        ui.timeline.style.setProperty('--avance', `${(100 * image / Math.max(derniere, 1)).toFixed(2)}%`);
        ui.timeline.setAttribute('aria-valuetext', `image ${image} sur ${derniere}, ${temps} s`);
        ui.imageNumero.textContent = `image ${image} / ${derniere}`;
        ui.imageTemps.textContent = ` · ${temps} s`;
    };

    /**
     * Adopt the animation of the trial shown: number of frames, timeline bounds.
     *
     * @param {pc.AnimTrack} track - Animation of the trial.
     */
    const setTimelineTrack = (track) => {
        lecture.track = track;
        lecture.images = Math.max(2, ...track.inputs.map((input) => input.data.length));
        lecture.pas = track.duration / (lecture.images - 1);
        lecture.image = -1;
        ui.timeline.max = String(lecture.images - 1);
        ui.timeline.disabled = false;
    };

    /**
     * Show one frame of the current trial, paused (timeline, tests). A crossfade in progress is
     * cut first (zero-time transition to the twin state): the pose is exactly that frame.
     *
     * @param {number} image - Frame, from 0 to the last one.
     */
    const seekFrame = (image) => {
        const layer = model?.anim?.baseLayer;
        const track = tracks.get(state.trial.id);
        if (!layer || !track) return;
        if (track !== lecture.track) setTimelineTrack(track);
        if (state.playing) setPlaying(false);
        state.ended = false;
        const t = pc.math.clamp(Math.round(image), 0, lecture.images - 1) * lecture.pas;
        const [a, b] = states(state.trial);
        if ((layer.transitioning && !lecture.coupe) || ![a, b].includes(layer.activeState)) {
            // Normalized offset, strictly below 1 (1 would restart from the beginning).
            layer.transition(layer.activeState === a ? b : a, 0, Math.min(t / lecture.track.duration, 1 - 1e-6));
            lecture.coupe = true;
        } else {
            layer.activeStateCurrentTime = t;
        }
        showFrame(Math.round(t / lecture.pas));
    };

    // --- Interface ------------------------------------------------------------------------------
    const updateUrl = () => {
        const p = new URLSearchParams(location.search);
        p.set('decor', state.decor.id);
        p.set('trial', state.trial.id);
        // Image settings: only if they differ from the original decor.
        const image = {
            exposition: ambiance.exposition, teinte: ambiance.force ? ambiance.teinte : 0,
            force: Math.round(ambiance.force * 100), rave: ambiance.rave ? 1 : 0
        };
        for (const [k, v] of Object.entries(image)) {
            if (v) p.set(k, v);
            else p.delete(k);
        }
        history.replaceState(null, '', `${location.pathname}?${p}${location.hash}`);
    };
    for (const d of DECORS) {
        const opt = document.createElement('option');
        opt.value = d.id;
        opt.textContent = `${DECORS.indexOf(d) + 1}. ${d.label}`;
        ui.decor.append(opt);
    }
    ui.decor.addEventListener('change', () => {
        setDecor(ui.decor.value);
        ui.decor.blur();
    });
    for (const t of TRIALS) {
        const opt = document.createElement('option');
        opt.value = t.id;
        opt.textContent = `${TRIALS.indexOf(t) + 1}. ${t.titre}`;
        ui.prise.append(opt);
    }
    ui.prise.addEventListener('change', () => {
        setTrial(findTrial(ui.prise.value));
        ui.prise.blur();
    });
    const updateTrialButtons = () => {
        ui.prise.value = state.trial.id;
    };
    updateTrialButtons();
    // "Image" panel: exposure, hue, hue strength; rave mode.
    const curseurs = {
        exposition: { format: (v) => `${v > 0 ? '+' : ''}${v.toFixed(1).replace('.', ',')} EV`, read: () => ambiance.exposition, write: (v) => { ambiance.exposition = v; } },
        teinte: { format: (v) => `${Math.round(v)}°`, read: () => ambiance.teinte, write: (v) => { ambiance.teinte = v; } },
        force: { format: (v) => `${Math.round(v)} %`, read: () => ambiance.force * 100, write: (v) => { ambiance.force = v / 100; } }
    };
    for (const [nom, c] of Object.entries(curseurs)) {
        c.champ = document.getElementById(`regler-${nom}`);
        c.valeur = document.getElementById(`valeur-${nom}`);
    }
    const updateSettingsUi = () => {
        for (const c of Object.values(curseurs)) {
            c.champ.value = c.read();
            c.valeur.textContent = c.format(c.read());
        }
        const touche = ambiance.exposition !== 0 || ambiance.force !== 0;
        ui.reinit.disabled = !touche;
        ui.rave.setAttribute('aria-pressed', String(ambiance.rave));
    };
    for (const [nom, c] of Object.entries(curseurs)) {
        c.champ.addEventListener('input', () => {
            c.write(Number(c.champ.value));
            // Choosing a hue with zero strength would show nothing: start from a medium strength.
            if (nom === 'teinte' && ambiance.force === 0) ambiance.force = 0.5;
            ambiance.applySettings();
            updateSettingsUi();
        });
        c.champ.addEventListener('change', () => updateUrl());
    }
    ui.reinit.addEventListener('click', () => {
        ambiance.exposition = ambiance.teinte = ambiance.force = 0;
        ambiance.applySettings();
        updateSettingsUi();
        updateUrl();
        ui.reinit.blur();
    });
    ui.image.addEventListener('click', () => {
        ui.reglages.hidden = !ui.reglages.hidden;
        ui.image.setAttribute('aria-expanded', String(!ui.reglages.hidden));
        ui.image.blur();
    });
    // Rave: lights, music and danced trial together, played. Exit: "suite" (trial chosen during
    // the rave), otherwise back to the trial from before the rave, or the first one without music.
    const setRave = (actif, suite = null) => {
        ambiance.rave = actif;
        ambiance.applySettings();
        let chargement;
        if (actif) {
            musique.start().then(() => updateSoundUi());
            if (DANSE && state.trial !== DANSE) {
                priseAvant = state.trial;
                chargement = setTrial(DANSE);
            }
            setPlaying(true);
        } else {
            musique.stop();
            const prochaine = suite ?? (state.trial === DANSE ? priseAvant ?? TRIALS.find((t) => t !== DANSE) : null);
            priseAvant = null;
            if (prochaine) chargement = setTrial(prochaine);
        }
        // Back to the decor light.
        if (!actif && state.align) setSun(state.align.lumiere);
        updateSettingsUi();
        updateSoundUi();
        updateUrl();
        log(`[rave] actif=${actif} calme=${ambiance.calme}`);
        return chargement;
    };
    ui.rave.addEventListener('click', () => {
        setRave(!ambiance.rave);
        ui.rave.blur();
    });
    const updateSoundUi = () => {
        const muet = musique.muet;
        ui.son.hidden = !ambiance.rave;
        ui.son.setAttribute('aria-pressed', String(muet));
        ui.son.setAttribute('aria-label', muet ? 'Remettre le son' : 'Couper le son');
        ui.son.title = `${muet ? 'Remettre' : 'Couper'} le son (touche M)${musique.titre ? ` : ${musique.titre}` : ''}`;
    };
    const toggleMute = () => {
        musique.muet = !musique.muet;
        updateSoundUi();
    };
    ui.son.addEventListener('click', () => {
        toggleMute();
        ui.son.blur();
    });
    updateSoundUi();
    updateSettingsUi();
    // Rave requested by the URL: sound at the first gesture (autoplay forbidden before that).
    if (ambiance.rave) {
        const startOnGesture = () => {
            window.removeEventListener('pointerdown', startOnGesture);
            window.removeEventListener('keydown', startOnGesture);
            if (ambiance.rave && !musique.active) setRave(true);
        };
        window.addEventListener('pointerdown', startOnGesture);
        window.addEventListener('keydown', startOnGesture);
    }
    const toggleTrial = () => setTrial(TRIALS[(TRIALS.indexOf(state.trial) + 1) % TRIALS.length]);
    const toggleView = () => {
        stopSpin();
        setView(state.view === 'auteur' ? 'mannequin' : 'auteur', true);
    };
    ui.cam.addEventListener('click', () => {
        toggleView();
        ui.cam.blur();
    });
    // Fly or orbit: button, O key; gesture reminder at startup and on each change.
    const tactile = matchMedia('(pointer: coarse)').matches;
    let touches = 'ZQSD';
    movementKeysLabel().then((nom) => {
        touches = nom;
        updateNavUi();
    });
    const gestureHelp = () => {
        if (nav.mode === 'orbite') {
            return tactile ? 'Glisser : tourner · Pincer : zoomer · Toucher : changer de point' :
                `Glisser : tourner · Molette : zoomer · Clic : changer de point · ${touches} : repartir en vol`;
        }
        return tactile ? 'Glisser : regarder · Toucher : avancer · Deux doigts : se décaler · Double toucher : tourner autour' :
            `Glisser : regarder · ${touches} : se déplacer · Clic : avancer · Double-clic : tourner autour`;
    };
    let finAide = 0;
    const hideHelp = () => {
        clearTimeout(finAide);
        ui.aide.classList.remove('visible');
    };
    const showHelp = () => {
        if (!inputEnabled || app.xr?.active) return;
        clearTimeout(finAide);
        ui.aide.textContent = gestureHelp();
        ui.aide.classList.add('visible');
        finAide = setTimeout(hideHelp, 9000);
    };
    const updateNavUi = () => {
        const orbite = nav.mode === 'orbite';
        ui.navText.textContent = orbite ? 'Orbite' : 'Vol';
        ui.nav.setAttribute('aria-pressed', String(orbite));
        ui.nav.title = `Navigation : ${orbite ? 'orbite' : 'vol libre'} (touche O). ${gestureHelp()} · F : recadrer le mannequin`;
        ui.aide.textContent = gestureHelp();
    };
    const toggleNav = () => {
        stopSpin();
        if (nav.mode === 'vol') nav.orbitAround(nav.centre);
        else nav.switchMode('vol');
        showHelp();
    };
    ui.nav.addEventListener('click', () => {
        toggleNav();
        ui.nav.blur();
    });
    updateNavUi();
    showHelp();
    ui.play.addEventListener('click', () => {
        setPlaying(!state.playing);
        ui.play.blur();
    });
    // Timeline: pressing it pauses the trial on the frame under the finger, releasing it resumes
    // playback if it was running; ← → (native to the focused range input) step one frame, paused.
    ui.timeline.addEventListener('pointerdown', () => {
        scrub.actif = true;
        scrub.reprise = state.playing;
    });
    const endScrub = () => {
        if (!scrub.actif) return;
        scrub.actif = false;
        if (scrub.reprise) setPlaying(true);
    };
    window.addEventListener('pointerup', endScrub);
    window.addEventListener('pointercancel', endScrub);
    ui.timeline.addEventListener('input', () => seekFrame(Number(ui.timeline.value)));

    // Full screen: button and P key; button hidden where the page cannot go full screen (iPhone).
    const racine = document.documentElement;
    const pleinEcranActif = () => !!(document.fullscreenElement ?? document.webkitFullscreenElement);
    const togglePleinEcran = () => {
        const demande = pleinEcranActif() ?
            (document.exitFullscreen ?? document.webkitExitFullscreen)?.call(document) :
            (racine.requestFullscreen ?? racine.webkitRequestFullscreen)?.call(racine, { navigationUI: 'hide' });
        demande?.catch?.((err) => log(`[ecran] plein écran refusé : ${err.message}`));
    };
    const updatePleinEcranUi = () => {
        const actif = pleinEcranActif();
        ui.pleinEcran.setAttribute('aria-pressed', String(actif));
        ui.pleinEcran.setAttribute('aria-label', actif ? 'Quitter le plein écran' : 'Plein écran');
        ui.pleinEcran.title = actif ? 'Quitter le plein écran (touche P ou Échap)' : 'Plein écran (touche P)';
    };
    ui.pleinEcran.hidden = !(document.fullscreenEnabled || document.webkitFullscreenEnabled);
    document.addEventListener('fullscreenchange', updatePleinEcranUi);
    document.addEventListener('webkitfullscreenchange', updatePleinEcranUi);
    ui.pleinEcran.addEventListener('click', () => {
        togglePleinEcran();
        ui.pleinEcran.blur();
    });
    updatePleinEcranUi();
    window.addEventListener('keydown', (event) => {
        if (event.ctrlKey || event.metaKey || event.altKey) return;
        const key = event.key.toLowerCase();
        if (event.code === 'Space') {
            event.preventDefault();
            if (!event.repeat) setPlaying(!state.playing);
        } else if (event.repeat) {
            // Ignore auto-repeat of the other keys.
        } else if (key === 'c') {
            toggleView();
        } else if (key === 'o') {
            toggleNav();
        } else if (key === 'f') {
            stopSpin();
            setView('mannequin', true);
        } else if (key === 't') {
            toggleTrial();
        } else if (key === 'r') {
            setRave(!ambiance.rave);
        } else if (key === 'm' && ambiance.rave) {
            toggleMute();
        } else if (key === 'p' && !ui.pleinEcran.hidden) {
            togglePleinEcran();
        } else if (/^(Digit|Numpad)[1-9]$/.test(event.code) && DECORS[Number(event.code.at(-1)) - 1]) {
            // Physical position: digits reachable without Shift on an AZERTY keyboard.
            event.preventDefault();
            setDecor(DECORS[Number(event.code.at(-1)) - 1]);
        }
    });

    // WebXR: button visible only if immersive-vr is available (with this device).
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
    let navAvantXr = true;
    app.xr?.on('start', () => {
        // Headset: reduced budget (stereo rendering, CPU sort in WebGL2), camera driven by the headset.
        app.scene.gsplat.splatBudget = BUDGETS.xr;
        navAvantXr = nav.actif;
        nav.actif = false;
        log(`[xr] session_started reference_space=${pc.XRSPACE_LOCALFLOOR} budget=${BUDGETS.xr}`);
    });
    app.xr?.on('end', () => {
        app.scene.gsplat.splatBudget = budget2d;
        nav.actif = navAvantXr;
        setView(state.view);
        log('[xr] session_ended');
    });
    app.xr?.on('error', (err) => console.error(`[xr] session_failed ${err?.message ?? err}`));
    // In the headset: trigger or pinch = play / pause; grip = change trial.
    app.xr?.input.on('select', () => setPlaying(!state.playing));
    app.xr?.input.on('squeeze', () => toggleTrial());
    setTimeout(updateVr, 1500);

    // --- Measurements ----------------------------------------------------------------------------
    const perf = { frames: 0, start: performance.now(), last: performance.now(), max: 0, sorts: 0, sortMs: [] };
    // Sort durations kept only until the "sort_bench" summary (bounded memory).
    const sortTimes = [];
    let firstFrameAt = 0;
    let benchDone = false;
    let bytesLogged = 0;
    app.scene.on('gsplat:sorted', (ms) => {
        perf.sorts++;
        perf.sortMs.push(ms);
        if (!benchDone) sortTimes.push(ms);
    });
    // LOD decor: several hundred files, beyond the default Resource Timing buffer.
    performance.setResourceTimingBufferSize?.(5000);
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
    // Pending LOD files (engine loader queue; internal fields, read with caution).
    const pendingLod = () => {
        const loader = current?.asset?.resource?.octree?.assetLoader;
        if (!loader) return 0;
        return (loader._currentlyLoading?.size ?? 0) + (loader._loadQueue?.size ?? 0);
    };

    app.on('update', (dt) => {
        if (spinSpeed !== 0 && !app.xr?.active) {
            spin.angle += spinSpeed * pc.math.DEG_TO_RAD * Math.min(dt, 0.1);
            camera.setPosition(focus.x + Math.cos(spin.angle) * spin.radius, focus.y + spin.height,
                focus.z + Math.sin(spin.angle) * spin.radius);
            camera.lookAt(focus);
        }
        // Playback bar: timeline and counter follow the trial shown.
        const track = tracks.get(state.trial.id);
        if (track && track !== lecture.track) setTimelineTrack(track);
        const layer = model?.anim?.baseLayer;
        if (lecture.track && layer && states(state.trial).includes(layer.activeState)) {
            const t = pc.math.clamp(layer.activeStateCurrentTime, 0, lecture.track.duration);
            const image = Math.round(t / lecture.pas);
            if (image !== lecture.image) showFrame(image);
        }
    });

    app.on('frameend', () => {
        const now = performance.now();
        const dtMs = now - perf.last;
        perf.last = now;
        perf.frames++;
        perf.max = Math.max(perf.max, dtMs);
        const splats = app.stats.frame.gsplats ?? 0;
        // First render of the requested decor.
        if (waiting && current && waiting.token === current.token && splats > 0) {
            current.readyAt = now;
            log(`[decor] pret id=${current.id} t_ms=${tMs()} splats=${splats} ` +
                `attente_ms=${(now - waiting.start).toFixed(0)}`);
            waiting = null;
            setStatus(null);
            if (current.url.endsWith('lod-meta.json')) streamWatch = { idleFrames: 0, start: now };
            if (!firstDecorFrame) {
                firstDecorFrame = true;
                firstFrameAt = now;
                log(`[perf] first_sorted_frame t_ms=${tMs()} splats=${splats}`);
                logBytes('first_frame');
                // Next trial loaded in the background (instant switch afterwards).
                for (const t of TRIALS) loadTrial(t);
            }
        }
        // LOD stream: "affinage" indicator as long as chunks keep arriving; end reported after
        // one second without any pending file.
        if (streamWatch) {
            const pending = pendingLod();
            streamWatch.idleFrames = pending > 0 ? 0 : streamWatch.idleFrames + 1;
            ui.affinage.hidden = pending === 0;
            if (pending === 0 && streamWatch.idleFrames > 60 && now - streamWatch.start > 1000) {
                log(`[decor] flux_termine id=${current.id} splats=${splats} ` +
                    `duree_ms=${(now - streamWatch.start).toFixed(0)} t_ms=${tMs()}`);
                streamWatch = null;
                ui.affinage.hidden = true;
            }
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
                `decor=${state.decor.id} prise=${state.trial.id} ` +
                `xr=${!!app.xr?.active} w=${device.width} h=${device.height} t_ms=${tMs()}`);
            if (showHud) {
                ui.hud.textContent = `${fps.toFixed(0)} i/s  ${backend()}\n` +
                    `${(splats / 1e6).toFixed(2)} / ${(app.scene.gsplat.splatBudget / 1e6).toFixed(2)} M splats  ${profil}\n` +
                    `${device.width}×${device.height}  ${vmem.toFixed(0)} Mo GPU`;
            }
            perf.frames = 0;
            perf.start = now;
            perf.max = 0;
            perf.sorts = 0;
            perf.sortMs.length = 0;
        }
    });

    // Expose the application and a few commands for debugging and automated tests.
    window.app = app;
    window.integration = {
        setDecor, setTrial, setView, setPlaying, setRave, seekFrame,
        get etat() {
            return {
                decor: state.decor.id, prise: state.trial.id, vue: state.view, lecture: state.playing,
                rave: ambiance.rave, image: lecture.image, images: lecture.images,
                pret: !!current?.readyAt, flux: !!streamWatch, attente_lod: pendingLod(),
                splats: app.stats.frame.gsplats ?? 0, vmem_mb: Math.round((app.stats.vram?.totalUsed ?? 0) / 1048576)
            };
        }
    };
    app.start();
    // First trial file: the animation starts by itself (START -> "_a" state transition).
    loadTrial(state.trial).catch(() => {});
    await setDecor(state.decor);
}

main().catch((err) => {
    console.error(`[probe] échec : ${err?.message ?? err}`);
    setStatus(`Échec du démarrage : ${err?.message ?? err}`, true);
});
