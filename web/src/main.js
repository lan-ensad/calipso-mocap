// Expérience web : mannequin MPFB animé par capture de mouvement (CALIPSO, Université Paris 8)
// dans cinq décors en gaussian splatting, rendu par PlayCanvas (WebGPU ou WebGL2), caméra
// orbitale souris / tactile, WebXR.
//
// Fichiers lus à l'exécution (chemins relatifs : site statique servi à la racine ou dans un
// sous-dossier, GitHub Pages compris) :
//   assets/splats/<décor>.align.json     alignement commun aux moteurs (section « moteurs ») et
//                                        crédits, copiés depuis ../assets/splats par
//                                        tools/sync_web_assets.sh ;
//   assets/decors/<décor>/lod-meta.json  LOD en flux (4 gros décors) ou meta.json (SOG simple) ;
//   assets/mannequins/mpfb_<prise>.glb   mannequin (identique dans les deux fichiers) et animation.
// Formule d'alignement : monde = echelle × (Rz(180°) × brut + position) ; coordonnées brutes
// gardées (pas de recentrage) ; caméra auteur donnée avant mise à l'échelle ; mannequin à
// l'échelle 1, placé en coordonnées monde.
//
// Paramètres d'URL :
//   decor=<id>                  capitoline-courtyard (défaut), small-garden, reading-room,
//                               pantheon-interior, apartment-07 (préfixe unique accepté) ;
//   trial=trial1|trial2         prise (défaut trial1 : danse debout ; trial2 : travail au sol) ;
//   cam=author                  démarrer en vue de l'auteur du décor (sinon vue du mannequin) ;
//   play=0                      démarrer en pause (lecture automatique par défaut) ;
//   fin=boucle|arret            fin de prise : boucle avec fondu enchaîné de 0,5 s (défaut), ou
//                               arrêt sur la dernière image (Lecture relance depuis le début) ;
//   device=webgpu|webgl2        API graphique (défaut : WebGPU puis WebGL2 ; WebGL2 d'office
//                               quand un casque VR est détecté sans liaison WebXR/WebGPU) ;
//   sort=cpu|gpu                tri des splats (défaut : GPU en WebGPU, worker CPU en WebGL2) ;
//   profil=ordinateur|mobile|xr appareil (défaut : détecté) : fixe le budget de splats ;
//   budget=<n>                  budget de splats hors casque (défaut : 2 M ordinateur, 1 M mobile,
//                               600 k casque) ; dans une session WebXR : 600 k ;
//   lodmin=<n>                  niveau LOD le plus fin chargé (défaut : 0, 1 sur mobile et casque) ;
//   scale=<s>                   remplacer l'échelle du décor lue dans l'alignement ;
//   src=<chemin>                autre fichier pour le décor demandé (variante à l'essai) ;
//   spin=<°/s>                  rotation automatique de la caméra autour du point visé (mesures) ;
//   dpr=<r>                     rapport de pixels maximal (défaut : min(devicePixelRatio, 2)) ;
//   ui=0                        masquer toute l'interface (captures) ;
//   hud=1                       afficher le bandeau de mesures (masqué par défaut) ;
//   gpuprof                     chronométrage GPU par passe ;
//   input=0                     ignorer souris et tactile (mesures automatisées) ;
//   mannequin=0                 masquer le mannequin.
// Raccourcis clavier : Espace lecture / pause, C caméra (mannequin / auteur), 1 à 5 décor,
// T prise. Casque : gâchette ou pincement (« select ») = lecture / pause, poignée
// (« squeeze ») = changer de prise.
//
// Journal console compatible avec tools/web_check.py : « [probe] start », « [probe] device=… »,
// « [perf] source=… », « [perf] setup_ms=… », « [perf] first_sorted_frame », « [perf] fps=… »
// (toutes les 2 s), « [perf] sort_bench_ms=… », « [xr] … » ; en plus « [decor] … » (chargement,
// premier rendu, fin du flux LOD, déchargement) et « [prise] … ».
// Pilotage des tests : window.integration (setDecor, setTrial, setView, setPlaying, etat).

import * as pc from 'playcanvas';
import { CameraControls } from 'playcanvas/scripts/esm/camera-controls.mjs';
import { ShadowCatcher } from 'playcanvas/scripts/esm/shadow-catcher.mjs';
import { XrSession } from 'playcanvas/scripts/esm/xr/xr-session.mjs';

const params = new URLSearchParams(location.search);
const tMs = () => Math.round(performance.now());
const log = (msg) => console.log(msg);

// Décors, dans l'ordre des touches 1 à 5. Tout le reste (alignement, crédits, lumière,
// mannequin) vient de assets/splats/<id>.align.json.
const DECORS = [
    { id: 'capitoline-courtyard', label: 'Capitole (Rome)', fichier: 'lod-meta.json' },
    { id: 'small-garden', label: 'Petit jardin', fichier: 'meta.json' },
    { id: 'reading-room', label: 'Salle de lecture', fichier: 'lod-meta.json' },
    { id: 'pantheon-interior', label: 'Panthéon (Rome)', fichier: 'lod-meta.json' },
    { id: 'apartment-07', label: 'Appartement', fichier: 'lod-meta.json' }
];
const TRIALS = [
    { id: 'trial1', label: 'Danse', titre: 'Danse debout', url: 'assets/mannequins/mpfb_trial1.glb' },
    { id: 'trial2', label: 'Au sol', titre: 'Travail au sol', url: 'assets/mannequins/mpfb_trial2.glb' }
];
// Valeurs par défaut des champs facultatifs de l'alignement.
const LUMIERE_DEFAUT = { elevation_deg: 55, azimut_deg: -40, force_ombre: 0.7 };
const MANNEQUIN_DEFAUT = { position: [0, 0, 0], yaw_deg: 0 };
const CREDIT_MANNEQUIN = 'Mannequin MakeHuman / MPFB (CC0) · mouvement : CALIPSO, Université Paris 8';
// Budgets de splats par profil d'appareil (LOD en flux) ; session WebXR : budget « xr ».
const BUDGETS = { ordinateur: 2000000, mobile: 1000000, xr: 600000 };
// Vue du mannequin : point visé à 0,75 m (compromis entre la prise debout et la prise au sol),
// distance de départ entre 2,5 et 3,5 m, champ vertical de 60°.
const FOCUS_HAUTEUR = 0.75;
const VUE_DISTANCE = [2.5, 3.5];
const VUE_FOV = 60;
// Vue auteur : pivot de l'orbite sur l'axe de visée, à 4 m au plus.
const AUTEUR_PIVOT_MAX = 4;
// Fondu enchaîné entre deux passages d'une prise (s).
const FONDU = 0.5;

// --- Choix lus dans l'URL --------------------------------------------------------------------
const findDecor = (name) => {
    if (!name) return null;
    if (name === 'capitoline-lod') return DECORS[0];   // nom de la sonde
    return DECORS.find((d) => d.id === name) ??
        (DECORS.filter((d) => d.id.startsWith(name)).length === 1 ? DECORS.find((d) => d.id.startsWith(name)) : null);
};
const findTrial = (name) => TRIALS.find((t) => t.id === name || t.id === `trial${name}`) ?? null;
const ua = navigator.userAgent;
const isHeadset = /OculusBrowser|Quest|Pico|Wolvic/i.test(ua);
const isMobile = !isHeadset && ((navigator.userAgentData?.mobile ?? /Android|iPhone|iPad|iPod|Mobile/i.test(ua)) ||
    (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1));
const profil = BUDGETS[params.get('profil')] ? params.get('profil') : (isHeadset ? 'xr' : isMobile ? 'mobile' : 'ordinateur');
const budget2d = params.has('budget') ? parseInt(params.get('budget'), 10) || BUDGETS[profil] : BUDGETS[profil];
const lodMin = params.has('lodmin') ? Math.max(0, parseInt(params.get('lodmin'), 10) || 0) : (profil === 'ordinateur' ? 0 : 1);
const finEnBoucle = params.get('fin') !== 'arret';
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
    prises: document.getElementById('prises'),
    cam: document.getElementById('cam'),
    camText: document.getElementById('cam-texte'),
    vr: document.getElementById('vr'),
    play: document.getElementById('play'),
    playIcon: document.getElementById('play-icon'),
    avance: document.getElementById('avance'),
    credits: document.getElementById('credits'),
    creditsDecor: document.getElementById('credits-decor')
};
if (!showUi) document.body.classList.add('noui');
if (!showHud) ui.hud.style.display = 'none';
const ANNEAU = 2 * Math.PI * 34;
ui.avance.setAttribute('stroke-dasharray', ANNEAU.toFixed(1));

const setStatus = (text, erreur = false) => {
    ui.status.hidden = !text;
    ui.status.classList.toggle('erreur', erreur);
    ui.statusText.textContent = text ?? '';
};

log(`[probe] start t_ms=${tMs()} params=${JSON.stringify(Object.fromEntries(params))}`);

/**
 * Lire un nombre fini, ou rendre la valeur par défaut.
 *
 * @param {*} value - Valeur lue.
 * @param {number} fallback - Valeur par défaut.
 * @returns {number} Nombre.
 */
const num = (value, fallback) => (Number.isFinite(Number(value)) && value !== null && value !== '' ? Number(value) : fallback);

/**
 * Lire un vecteur de 3 nombres, ou rendre la valeur par défaut.
 *
 * @param {*} value - Valeur lue.
 * @param {number[]} fallback - Valeur par défaut.
 * @returns {number[]} Vecteur.
 */
const vec3 = (value, fallback) => (Array.isArray(value) && value.length === 3 && value.every((v) => Number.isFinite(Number(v))) ?
    value.map(Number) : fallback);

const alignCache = new Map();

/**
 * Charger et normaliser l'alignement d'un décor (assets/splats/<id>.align.json).
 *
 * @param {string} id - Identifiant du décor.
 * @returns {Promise<object>} Alignement prêt à appliquer.
 */
async function loadAlign(id) {
    if (alignCache.has(id)) return alignCache.get(id);
    // no-cache : revalidation à chaque visite (fichiers mis à jour par l'agent d'alignement).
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
            force: num(lum.force_ombre, LUMIERE_DEFAUT.force_ombre)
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
 * @returns {{asset: pc.Asset, promise: Promise<pc.Asset>}} Asset et promesse de chargement.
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

    // Tri des splats : forcer CPU ou GPU si demandé (GPU = WebGPU seulement).
    const sortMode = params.get('sort');
    if (sortMode === 'cpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_CPU_SORT;
    if (sortMode === 'gpu') app.scene.gsplat.renderer = pc.GSPLAT_RENDERER_RASTER_GPU_SORT;
    app.scene.gsplat.splatBudget = budget2d;
    const deviceName = device.isWebGPU ? 'webgpu' : 'webgl2';
    const backend = () => `${deviceName}-${RENDERER_NAMES[app.scene.gsplat.currentRenderer] ?? app.scene.gsplat.currentRenderer}`;
    if (params.has('gpuprof') && device.gpuProfiler) device.gpuProfiler.enabled = true;
    // Adaptateur réel : un WebGPU « swiftshader » est un rendu logiciel, à écarter des mesures.
    const info = device.gpuAdapter?.info;
    const adapter = info ? `${info.vendor}/${info.architecture}` : (device.unmaskedRenderer || '?');
    log(`[probe] device=${deviceName} gsplat=${backend()} dpr=${device.maxPixelRatio} ` +
        `canvas=${device.width}x${device.height} profil=${profil} budget=${budget2d} lodmin=${lodMin} ` +
        `adapter=${adapter.replace(/\s+/g, '_')} t_ms=${tMs()}`);

    // --- Scène ------------------------------------------------------------------------------
    app.scene.ambientLight = new pc.Color(0.36, 0.4, 0.38);

    // Parent commun au décor et à la caméra auteur : échelle du décor, origine du monde.
    const decorRoot = new pc.Entity('parent-decor');
    app.root.addChild(decorRoot);
    const authorCam = new pc.Entity('camera-auteur');
    decorRoot.addChild(authorCam);
    const authorTarget = new pc.Entity('cible-auteur');
    decorRoot.addChild(authorTarget);

    // Calque « Ombre » rendu après la passe transparente du calque World, donc après les
    // splats : l'attrapeur d'ombre (multiplicatif) assombrit le sol splat déjà dessiné.
    const layers = app.scene.layers;
    const worldLayer = layers.getLayerById(pc.LAYERID_WORLD);
    const shadowLayer = new pc.Layer({ name: 'Ombre' });
    layers.insertTransparent(shadowLayer, layers.getTransparentIndex(worldLayer) + 1);

    // Soleil : direction et force de l'ombre lues dans l'alignement de chaque décor.
    const sun = new pc.Entity('soleil');
    sun.addComponent('light', {
        layers: [pc.LAYERID_WORLD, shadowLayer.id],
        type: 'directional',
        color: new pc.Color(1, 0.98, 0.95),
        intensity: 1.2,
        castShadows: true,
        shadowDistance: 14,
        shadowResolution: 2048,
        shadowIntensity: LUMIERE_DEFAUT.force_ombre,
        shadowBias: 0.2,
        normalOffsetBias: 0.05,
        shadowType: pc.SHADOW_PCF3_32F
    });
    app.root.addChild(sun);

    /**
     * Orienter le soleil : élévation au-dessus de l'horizon, azimut de la direction d'où vient
     * la lumière (0° = de +Z, 90° = de +X). Une lumière directionnelle éclaire selon son −Y local.
     *
     * @param {{elevation: number, azimut: number, force: number}} lum - Réglages du décor.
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
        sun.light.shadowIntensity = pc.math.clamp(lum.force, 0, 1);
    };

    // Attrapeur d'ombre au sol (y = 0) sous le mannequin : ombre du mannequin seul, les splats
    // n'en projettent pas. Les splats n'écrivent pas la profondeur : l'ombre assombrit aussi la
    // végétation placée devant elle (même limite que la scène Godot).
    const catcher = new pc.Entity('attrapeur-ombre');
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
        fov: VUE_FOV,
        nearClip: 0.05,
        farClip: 300,
        toneMapping: pc.TONEMAP_NONE
    });
    camera.camera.layers = [...camera.camera.layers, shadowLayer.id];
    rig.addChild(camera);
    rig.addComponent('script').create(XrSession);
    camera.setPosition(0, 1.5, 3.5);

    // Contrôles orbitaux (souris, tactile), sans panoramique ; bornes fixées par vue.
    const controls = camera.addComponent('script').create(CameraControls, {
        properties: {
            enableFly: false,
            enablePan: false,
            focusPoint: new pc.Vec3(0, FOCUS_HAUTEUR, 0),
            pitchRange: new pc.Vec2(-88, 5),
            zoomRange: new pc.Vec2(0.8, 10),
            rotateSpeed: 0.25
        }
    });
    // input=0 ou rotation automatique : caméra pilotée par le seul script.
    if (spinSpeed !== 0 || !inputEnabled) controls.enabled = false;

    // --- État ---------------------------------------------------------------------------------
    const state = {
        decor: findDecor(params.get('decor')) ?? DECORS[0],
        align: null,
        trial: findTrial(params.get('trial')) ?? TRIALS[0],
        view: ['author', 'auteur'].includes(params.get('cam')) ? 'auteur' : 'mannequin',
        playing: params.get('play') !== '0',
        ended: false
    };
    const focus = new pc.Vec3();
    const spin = { angle: 0, radius: 0, height: 0 };

    /**
     * Calculer la vue demandée pour le décor courant.
     *
     * @param {string} view - « mannequin » ou « auteur ».
     * @returns {{position: pc.Vec3, focus: pc.Vec3, fov: number, zoom: pc.Vec2, pitch: pc.Vec2}} Vue.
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
            const pitch = Math.asin(pc.math.clamp(dir.y, -1, 1)) * pc.math.RAD_TO_DEG;
            return {
                position: authorPos, focus: pivot, fov: al.camera.fov,
                zoom: new pc.Vec2(0.3, Math.max(6, dist * 2)),
                pitch: new pc.Vec2(-88, Math.min(85, Math.max(5, pitch + 15)))
            };
        }
        // Vue du mannequin : sur le segment mannequin -> caméra auteur (espace dégagé),
        // à une distance de 2,5 à 3,5 m.
        const [mx, my, mz] = al.mannequin.position;
        const target = new pc.Vec3(mx, my + FOCUS_HAUTEUR, mz);
        const offset = new pc.Vec3().sub2(authorPos, target);
        let len = offset.length();
        if (len < 1e-3) {
            offset.set(0, 0.3, 1);
            len = offset.length();
        }
        offset.mulScalar(pc.math.clamp(len, VUE_DISTANCE[0], VUE_DISTANCE[1]) / len);
        // Jamais sous le sol, ni à la verticale du mannequin.
        if (target.y + offset.y < 0.3) offset.y = 0.3 - target.y;
        return {
            position: target.clone().add(offset), focus: target, fov: VUE_FOV,
            zoom: new pc.Vec2(0.8, 10), pitch: new pc.Vec2(-88, 5)
        };
    };

    /**
     * Appliquer une vue : coupe franche (changement de décor) ou transition douce (touche C).
     *
     * @param {string} view - « mannequin » ou « auteur ».
     * @param {boolean} smooth - Transition animée.
     */
    const setView = (view, smooth = false) => {
        state.view = view;
        ui.camText.textContent = view === 'auteur' ? 'Mannequin' : 'Auteur';
        ui.cam.setAttribute('aria-label', view === 'auteur' ? 'Vue du mannequin' : 'Vue de l\'auteur du décor');
        if (!state.align || app.xr?.active) return;
        const v = computeView(view);
        camera.camera.fov = v.fov;
        controls.zoomRange = v.zoom;
        controls.pitchRange = v.pitch;
        focus.copy(v.focus);
        if (smooth && controls.enabled) {
            controls.reset(v.focus, v.position);
        } else {
            camera.setPosition(v.position);
            camera.lookAt(v.focus);
            controls.focusPoint = v.focus;
        }
        spin.angle = Math.atan2(v.position.z - v.focus.z, v.position.x - v.focus.x);
        spin.radius = Math.hypot(v.position.x - v.focus.x, v.position.z - v.focus.z);
        spin.height = v.position.y - v.focus.y;
    };

    const stopSpin = () => {
        if (spinSpeed === 0) return;
        spinSpeed = 0;
        if (inputEnabled) {
            controls.enabled = true;
            controls.focusPoint = focus;
        }
    };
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

    // --- Décors -------------------------------------------------------------------------------
    // Un seul décor chargé à la fois ; un jeton écarte les chargements devenus obsolètes.
    let decorToken = 0;
    let current = null;          // { id, entity, asset, url, token, readyAt }
    let firstDecorFrame = false; // premier rendu trié de la page (ligne pour web_check.py)
    let waiting = null;          // décor attendu au premier rendu
    let streamWatch = null;      // surveillance du flux LOD (affinage)

    const decorUrl = (d) => (params.get('src') && d === findDecor(params.get('decor')) ?
        params.get('src') : `assets/decors/${d.id}/${d.fichier}`);

    /** Retirer le décor courant et libérer sa mémoire (CPU, GPU, blocs LOD). */
    const unloadDecor = () => {
        if (!current) return;
        const old = current;
        current = null;
        waiting = null;
        streamWatch = null;
        ui.affinage.hidden = true;
        old.entity.destroy();
        // Libérer la ressource deux images plus tard : le gestionnaire de splats unifié
        // retire l'instance à l'image suivante.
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
     * Mettre à jour les crédits du décor actif.
     *
     * @param {object} al - Alignement du décor.
     */
    const setCredits = (al) => {
        const link = document.createElement('a');
        link.href = al.source || '#';
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = al.titre;
        ui.creditsDecor.replaceChildren('Décor : ', link, ` — ${al.auteur}${al.licence ? `, ${al.licence}` : ''}`);
        const man = document.createElement('div');
        man.textContent = CREDIT_MANNEQUIN;
        const eng = document.createElement('div');
        eng.textContent = 'Rendu PlayCanvas (MIT)';
        ui.credits.replaceChildren(man, eng);
    };

    /**
     * Charger un décor : alignement, lumière, caméra, puis fichier splat.
     *
     * @param {object|string} which - Décor (entrée de DECORS) ou identifiant.
     * @returns {Promise<void>} Fin du chargement du fichier (premier rendu ensuite).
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
            // Décor abandonné pendant le chargement : libérer la ressource arrivée après coup.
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
    const tracks = new Map();      // prise -> AnimTrack
    const trialLoads = new Map();  // prise -> promesse
    // Deux états par prise (« _a », « _b ») : la boucle passe de l'un à l'autre en fondu.
    const states = (trial) => [`${trial.id}_a`, `${trial.id}_b`];

    /**
     * Repartir du début de la prise courante, en passant à l'état jumeau inactif (une
     * transition d'un état vers lui-même n'est pas gérée par le contrôleur d'animation).
     *
     * @param {number} blend - Durée du fondu (s).
     */
    const restartTrial = (blend) => {
        const layer = model.anim.baseLayer;
        const [a, b] = states(state.trial);
        layer.transition(layer.activeState === a ? b : a, blend, 0);
    };

    const setPlaying = (value) => {
        state.playing = value;
        if (model?.anim) {
            if (value && state.ended) {
                // Fin de prise atteinte (mode « arret ») : relancer depuis le début.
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
     * Charger le fichier d'une prise (une seule fois).
     *
     * @param {object} trial - Prise.
     * @returns {Promise<pc.AnimTrack>} Animation de la prise.
     */
    const loadTrial = (trial) => {
        if (!trialLoads.has(trial.id)) {
            const p = loadAsset(app, `mannequin-${trial.id}`, 'container', trial.url).promise.then((asset) => {
                const container = asset.resource;
                if (!model) {
                    // Premier fichier chargé : instancier le mannequin (maillage commun aux prises).
                    model = container.instantiateRenderEntity({ castShadows: true, receiveShadows: false });
                    mannequin.addChild(model);
                    model.addComponent('anim', { activate: true });
                    model.anim.speed = state.playing ? 1 : 0;
                    measureMannequin();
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
     * Choisir la prise jouée : départ au début, en fondu si la lecture est en cours.
     *
     * @param {object|string} which - Prise ou identifiant.
     */
    const setTrial = async (which) => {
        const trial = typeof which === 'string' ? findTrial(which) : which;
        if (!trial) return;
        state.trial = trial;
        updateTrialButtons();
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

    // Mesure du mannequin après deux images (AABB des maillages skinnés à jour), sans recalage :
    // le GLB a déjà les pieds au sol.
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

    // Fin de prise : boucle en fondu enchaîné vers l'état jumeau, ou arrêt sur la dernière image.
    app.on('update', () => {
        const layer = model?.anim?.baseLayer;
        if (!layer || !state.playing || layer.transitioning) return;
        const duration = layer.activeStateDuration;
        const time = layer.activeStateCurrentTime;
        if (!duration) return;
        if (finEnBoucle && time >= duration - FONDU) {
            const [a, b] = states(state.trial);
            layer.transition(layer.activeState === a ? b : a, FONDU, 0);
        } else if (!finEnBoucle && time >= duration) {
            state.ended = true;
            setPlaying(false);
            log(`[prise] fin id=${state.trial.id} t_ms=${tMs()}`);
        }
    });

    // --- Interface ------------------------------------------------------------------------------
    const updateUrl = () => {
        const p = new URLSearchParams(location.search);
        p.set('decor', state.decor.id);
        p.set('trial', state.trial.id);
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
    const trialButtons = TRIALS.map((t) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = t.label;
        b.title = `${t.titre} (touche T)`;
        b.addEventListener('click', () => {
            setTrial(t);
            b.blur();
        });
        ui.prises.append(b);
        return b;
    });
    const updateTrialButtons = () => {
        trialButtons.forEach((b, i) => b.setAttribute('aria-pressed', String(TRIALS[i] === state.trial)));
    };
    updateTrialButtons();
    const toggleTrial = () => setTrial(TRIALS[(TRIALS.indexOf(state.trial) + 1) % TRIALS.length]);
    const toggleView = () => {
        stopSpin();
        setView(state.view === 'auteur' ? 'mannequin' : 'auteur', true);
    };
    ui.cam.addEventListener('click', () => {
        toggleView();
        ui.cam.blur();
    });
    ui.play.addEventListener('click', () => {
        setPlaying(!state.playing);
        ui.play.blur();
    });
    window.addEventListener('keydown', (event) => {
        if (event.ctrlKey || event.metaKey || event.altKey) return;
        const key = event.key.toLowerCase();
        if (event.code === 'Space') {
            event.preventDefault();
            if (!event.repeat) setPlaying(!state.playing);
        } else if (event.repeat) {
            // Ignorer la répétition automatique des autres touches.
        } else if (key === 'c') {
            toggleView();
        } else if (key === 't') {
            toggleTrial();
        } else if (/^[1-9]$/.test(event.key) && DECORS[Number(event.key) - 1]) {
            event.preventDefault();
            setDecor(DECORS[Number(event.key) - 1]);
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
    let controlsBeforeXr = true;
    app.xr?.on('start', () => {
        // Casque : budget réduit (rendu stéréo, tri CPU en WebGL2), caméra pilotée par le casque.
        app.scene.gsplat.splatBudget = BUDGETS.xr;
        controlsBeforeXr = controls.enabled;
        controls.enabled = false;
        log(`[xr] session_started reference_space=${pc.XRSPACE_LOCALFLOOR} budget=${BUDGETS.xr}`);
    });
    app.xr?.on('end', () => {
        app.scene.gsplat.splatBudget = budget2d;
        controls.enabled = controlsBeforeXr;
        setView(state.view);
        log('[xr] session_ended');
    });
    app.xr?.on('error', (err) => console.error(`[xr] session_failed ${err?.message ?? err}`));
    // Dans le casque : gâchette ou pincement = lecture / pause ; poignée = changer de prise.
    app.xr?.input.on('select', () => setPlaying(!state.playing));
    app.xr?.input.on('squeeze', () => toggleTrial());
    setTimeout(updateVr, 1500);

    // --- Mesures ---------------------------------------------------------------------------------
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
    // Décor LOD : plusieurs centaines de fichiers, au-delà du tampon Resource Timing par défaut.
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
    // Fichiers LOD en attente (file du chargeur du moteur ; champs internes, lus avec prudence).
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
        // Anneau d'avancement de la prise.
        const layer = model?.anim?.baseLayer;
        const duration = layer?.activeStateDuration;
        const progress = duration ? pc.math.clamp(layer.activeStateCurrentTime / duration, 0, 1) : 0;
        ui.avance.setAttribute('stroke-dashoffset', (ANNEAU * (1 - progress)).toFixed(1));
    });

    app.on('frameend', () => {
        const now = performance.now();
        const dtMs = now - perf.last;
        perf.last = now;
        perf.frames++;
        perf.max = Math.max(perf.max, dtMs);
        const splats = app.stats.frame.gsplats ?? 0;
        // Premier rendu du décor demandé.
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
                // Prise suivante chargée en tâche de fond (changement instantané ensuite).
                for (const t of TRIALS) loadTrial(t);
            }
        }
        // Flux LOD : indicateur « affinage » tant que des blocs arrivent ; fin signalée après
        // une seconde sans fichier en attente.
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

    // Exposer l'application et quelques commandes pour le débogage et les tests automatisés.
    window.app = app;
    window.integration = {
        setDecor, setTrial, setView, setPlaying,
        get etat() {
            return {
                decor: state.decor.id, prise: state.trial.id, vue: state.view, lecture: state.playing,
                pret: !!current?.readyAt, flux: !!streamWatch, attente_lod: pendingLod(),
                splats: app.stats.frame.gsplats ?? 0, vmem_mb: Math.round((app.stats.vram?.totalUsed ?? 0) / 1048576)
            };
        }
    };
    app.start();
    // Premier fichier de prise : l'animation démarre d'elle-même (transition START -> état « _a »).
    loadTrial(state.trial).catch(() => {});
    await setDecor(state.decor);
}

main().catch((err) => {
    console.error(`[probe] échec : ${err?.message ?? err}`);
    setStatus(`Échec du démarrage : ${err?.message ?? err}`, true);
});
