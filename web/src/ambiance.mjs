// Scene mood: exposure, hue and "rave party" mode.
//
// The decor and the mannequin receive the same settings, so that they stay matched:
// - decor: color of each Gaussian multiplied in the ombre-splat.mjs shader;
// - mannequin: material color (settings) and real PlayCanvas spotlights (rave).
//
// Rave: decor plunged into darkness, four moving spotlights above the mannequin, visible beams,
// pulse on the beat. The decor has no surface: each Gaussian is lit according to its position
// in the beams, with the mannequin's shadow for each of the four spotlights, but without any
// shadow cast by the furniture.
// Lights synced to the music while it plays (musique.mjs), otherwise free-running at the same tempo.
// Safety (photosensitive epilepsy): soft pulse at 2.2 Hz, below the limit of 3 flashes per
// second (WCAG 2.3.1), no strobe; pulse removed and movements slowed down if the system
// requests reduced motion.
// Same choreography in Godot: godot/scripts/ambiance.gd (keep both in sync).
import * as pc from 'playcanvas';
import { BPM } from './musique.mjs';

const LAMPES = 4;
const HAUTEUR = 2.45;         // m above the floor, below the ceilings of both interiors
const RAYON = 1.9;            // m, circle of spotlights around the mannequin
const BALAYAGE = 1.25;        // m, amplitude of the beams on the floor
const OUVERTURE = [27, 17];   // beam half-angle (°): follow spot, sweep
const FOND = [0.15, 0.10, 0.22];   // decor outside the beams (sRGB multiplier)
const AMBIANTE = 0.04;        // fraction of the mannequin's ambient light kept
// Gaussian fragments more transparent than this threshold are skipped during the rave: per-pixel
// lighting up to twice as cheap, invisible difference (1 level out of 255 on average).
const OPACITE_MIN = { normal: 1 / 255, rave: 0.04 };

/**
 * Convert a saturated hue to RGB.
 *
 * @param {number} h - Hue (0 to 1, cyclic).
 * @returns {number[]} RGB between 0 and 1.
 */
const hueToRgb = (h) => [0, 2 / 3, 1 / 3].map((d) => pc.math.clamp(Math.abs((((h + d) % 1) + 1) % 1 * 6 - 3) - 1, 0, 1));

/**
 * Compute the sRGB multiplier for exposure and hue.
 *
 * @param {number} exposition - Stops (0 = unchanged).
 * @param {number} teinte - Hue in degrees (0 to 360).
 * @param {number} force - Hue strength (0 to 1).
 * @returns {number[]} RGB.
 */
export function gradeMultiplier(exposition, teinte, force) {
    const c = hueToRgb(teinte / 360).map((v) => 1 + (v - 1) * 0.8 * force);
    const lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    const gain = Math.pow(lum, -0.4) * Math.pow(2, exposition / 2.2);      // brightness partly compensated
    return c.map((v) => v * gain);
}

/**
 * Position, aim and color of the spotlights at a given time.
 *
 * @param {number} t - Time (s).
 * @param {boolean} calme - Reduced motion: no pulse, slow movements.
 * @returns {{kick: number, lampes: {pos: number[], vise: number[], rvb: number[], ouverture: number, force: number}[]}} State.
 */
export function choreography(t, calme) {
    const v = calme ? t * 0.3 : t;
    const temps = v * BPM / 60;
    const kick = calme ? 0 : Math.exp(-5 * (temps % 1));
    const mesure = temps / 8;
    const palier = Math.floor(mesure) + pc.math.smoothstep(0.85, 1, mesure % 1);   // colors: one step every 2 bars
    const lampes = [];
    for (let i = 0; i < LAMPES; i++) {
        const a = Math.PI / 4 + i * Math.PI / 2 + v * 0.07;
        // Spotlights 0 and 2, facing each other: follow the mannequin; 1 and 3: sweep the room.
        const suite = i % 2 === 0;
        const amplitude = suite ? 0.2 : BALAYAGE;
        lampes.push({
            pos: [Math.cos(a) * RAYON, HAUTEUR, Math.sin(a) * RAYON],
            vise: [Math.sin(v * (0.9 + 0.11 * i) + i * 1.7) * amplitude, suite ? 1.05 : 0, Math.cos(v * (0.7 + 0.13 * i) + i * 2.1) * amplitude],
            rvb: hueToRgb(0.86 + i * 0.27 + palier * 0.13),
            ouverture: OUVERTURE[suite ? 0 : 1],
            force: (suite ? 0.5 : 0.8) + 0.4 * kick
        });
    }
    return { kick, lampes };
}

// Beam: cone in which each pixel computes the distance between the view ray and the lamp axis.
// Soft edge and density towards the center, with no visible facets; additive, in display values.
const faisceauGLSL = {
    vertexGLSL: /* glsl */`
        attribute vec3 aPosition;
        uniform mat4 matrix_model;
        uniform mat4 matrix_viewProjection;
        varying vec3 vMonde;
        void main(void) {
            vec4 p = matrix_model * vec4(aPosition, 1.0);
            vMonde = p.xyz;
            gl_Position = matrix_viewProjection * p;
        }`,
    fragmentGLSL: /* glsl */`
        uniform vec3 view_position;
        uniform vec3 uSommet;
        uniform vec3 uAxe;
        uniform vec3 uCouleur;
        uniform vec4 uForme;     // tangent of the half-angle, length, opacity
        varying vec3 vMonde;
        void main(void) {
            vec3 v = normalize(vMonde - view_position);
            vec3 w = view_position - uSommet;
            float b = dot(v, uAxe);
            float k = max(1.0 - b * b, 1e-3);
            float t = max((b * dot(w, uAxe) - dot(w, v)) / k, 0.0);       // point of the ray closest to the axis
            float s = dot(w + v * t, uAxe);
            float ecart = length(w + v * t - uAxe * s) / max(s * uForme.x, 1e-3);
            float bord = 1.0 - smoothstep(0.0, 1.0, ecart);
            float l = clamp(s / uForme.y, 0.0, 1.0);
            float a = uForme.z * bord * (1.0 - l) * (0.35 + 0.65 * exp(-3.0 * l)) * step(0.0, s);
            gl_FragColor = vec4(uCouleur * a, 1.0);
        }`,
    vertexWGSL: /* wgsl */`
        attribute aPosition: vec3f;
        uniform matrix_model: mat4x4f;
        uniform matrix_viewProjection: mat4x4f;
        varying vMonde: vec3f;
        @vertex fn vertexMain(input: VertexInput) -> VertexOutput {
            var output: VertexOutput;
            let p = uniform.matrix_model * vec4f(input.aPosition, 1.0);
            output.vMonde = p.xyz;
            output.position = uniform.matrix_viewProjection * p;
            return output;
        }`,
    fragmentWGSL: /* wgsl */`
        uniform view_position: vec3f;
        uniform uSommet: vec3f;
        uniform uAxe: vec3f;
        uniform uCouleur: vec3f;
        uniform uForme: vec4f;
        varying vMonde: vec3f;
        @fragment fn fragmentMain(input: FragmentInput) -> FragmentOutput {
            var output: FragmentOutput;
            let v = normalize(input.vMonde - uniform.view_position);
            let w = uniform.view_position - uniform.uSommet;
            let b = dot(v, uniform.uAxe);
            let k = max(1.0 - b * b, 1e-3);
            let t = max((b * dot(w, uniform.uAxe) - dot(w, v)) / k, 0.0);
            let s = dot(w + v * t, uniform.uAxe);
            let ecart = length(w + v * t - uniform.uAxe * s) / max(s * uniform.uForme.x, 1e-3);
            let bord = 1.0 - smoothstep(0.0, 1.0, ecart);
            let l = clamp(s / uniform.uForme.y, 0.0, 1.0);
            let a = uniform.uForme.z * bord * (1.0 - l) * (0.35 + 0.65 * exp(-3.0 * l)) * step(0.0, s);
            output.color = vec4f(uniform.uCouleur * a, 1.0);
            return output;
        }`
};

/**
 * Build a unit cone: apex at the origin, base of radius 1 at y = −1.
 *
 * @param {pc.GraphicsDevice} device - Graphics device.
 * @returns {pc.Mesh} Mesh.
 */
function createBeamCone(device) {
    const N = 32, pos = [0, 0, 0], ind = [];
    for (let i = 0; i <= N; i++) {
        const a = i / N * 2 * Math.PI;
        pos.push(Math.cos(a), -1, Math.sin(a));
        if (i < N) ind.push(0, i + 2, i + 1, 1, i + 1, i + 2);      // side, then base
    }
    const mesh = new pc.Mesh(device);
    mesh.setPositions(pos);
    mesh.setIndices(ind);
    mesh.update();
    return mesh;
}

export class Ambiance {
    /**
     * @param {pc.AppBase} app - Application.
     * @param {object} o - Controlled objects.
     * @param {import('./ombre-splat.mjs').OmbreSplat} o.ombre - Gaussian shader.
     * @param {pc.Entity} o.soleil - Direct light source of the mannequin.
     * @param {pc.Layer} o.calque - Layer rendered after the splats (beams).
     */
    constructor(app, { ombre, soleil, calque }) {
        Object.assign(this, { app, ombre, soleil, calque });
        this.exposition = 0;
        this.teinte = 0;
        this.force = 0;
        this.rave = false;
        this.calme = !!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        this.temps = 0;
        this.ambiante = { couleur: new pc.Color(0, 0, 0), gain: 1 };
        this.materiaux = new Map();       // mannequin material -> original color
        this.lampes = [];
        this.centre = new pc.Vec3();
        this.applySettings();
    }

    /**
     * Register the mannequin, whose color follows the settings.
     *
     * @param {pc.Entity} modele - Instantiated model.
     */
    attach(modele) {
        for (const render of modele.findComponents('render')) {
            for (const mi of render.meshInstances) this.materiaux.set(mi.material, mi.material.diffuse.clone());
        }
        this.applySettings();
    }

    /**
     * Store the ambient light of the decor (reduced during the rave).
     *
     * @param {pc.Color} couleur - Fixed ambient color.
     * @param {number} gain - Intensity of the lighting panorama.
     */
    setAmbient(couleur, gain) {
        this.ambiante = { couleur, gain };
        this.applySettings();
    }

    /** Apply the settings to the decor, the mannequin and the lighting. */
    applySettings() {
        const g = gradeMultiplier(this.exposition, this.teinte, this.force);
        this.ombre.etalonnage = g;
        this.ombre.rave = this.rave;
        for (const [m, base] of this.materiaux) {
            m.diffuse = new pc.Color(base.r * g[0], base.g * g[1], base.b * g[2]);
            m.useMetalnessSpecularColor = true;       // reflections tinted like the rest
            m.specular = new pc.Color(...g);
            m.update();
        }
        const part = this.rave ? AMBIANTE : 1;
        const { couleur, gain } = this.ambiante;
        this.app.scene.ambientLight = new pc.Color(couleur.r * Math.pow(part, 1 / 2.2), couleur.g * Math.pow(part, 1 / 2.2), couleur.b * Math.pow(part, 1 / 2.2));
        this.app.scene.skyboxIntensity = gain * part;
        this.app.scene.gsplat.alphaClipForward = OPACITE_MIN[this.rave ? 'rave' : 'normal'];
        this.soleil.enabled = !this.rave;
        if (this.rave && !this.lampes.length) this._createLamps();
        for (const l of this.lampes) l.racine.enabled = l.faisceau.enabled = this.rave;
    }

    _createLamps() {
        const mesh = createBeamCone(this.app.graphicsDevice);
        for (let i = 0; i < LAMPES; i++) {
            const racine = new pc.Entity(`projecteur-${i}`);
            racine.addComponent('light', {
                type: 'spot', range: 14,
                falloffMode: pc.LIGHTFALLOFF_LINEAR, castShadows: i % 2 === 0, shadowResolution: 512,
                shadowBias: 0.2, normalOffsetBias: 0.05
            });
            const m = new pc.ShaderMaterial({
                uniqueName: 'FaisceauRave', ...faisceauGLSL, attributes: { aPosition: pc.SEMANTIC_POSITION }
            });
            m.blendType = pc.BLEND_ADDITIVE;
            m.depthWrite = false;
            m.cull = pc.CULLFACE_FRONT;       // back faces: beam also visible from inside
            m.update();
            const faisceau = new pc.Entity(`faisceau-${i}`);
            const cone = new pc.MeshInstance(mesh, m);
            cone.pick = false;                // light, not a surface: ignored by clicks in the decor
            faisceau.addComponent('render', {
                meshInstances: [cone], layers: [this.calque.id], castShadows: false, receiveShadows: false
            });
            this.app.root.addChild(faisceau);
            this.app.root.addChild(racine);
            this.lampes.push({ racine, faisceau, materiau: m });
        }
    }

    /**
     * Animate the spotlights; call every frame.
     *
     * @param {number} dt - Frame duration (s).
     * @param {pc.Vec3} pied - Position of the mannequin on the floor.
     * @param {number|null} musique - Musical position (s since a first beat), or null.
     */
    update(dt, pied, musique = null) {
        if (!this.rave) return;
        this.temps += Math.min(dt, 0.1);
        if (musique !== null && !this.calme) {
            // Smoothly catch up with the offset to the nearest beat: movements without jolts,
            // even when the track starts over.
            const ecart = (musique - this.temps) * BPM / 60;
            this.temps += (ecart - Math.round(ecart)) * 60 / BPM * Math.min(1, dt * 4);
        }
        const { kick, lampes } = choreography(this.temps, this.calme);
        const pos = new Float32Array(16), dir = new Float32Array(16), col = new Float32Array(16);
        lampes.forEach((l, i) => {
            const p = new pc.Vec3(...l.pos).add(pied);
            const d = new pc.Vec3(...l.vise).add(pied).sub(p);
            const longueur = d.length();
            d.normalize();
            pos.set([p.x, p.y, p.z, l.force], i * 4);
            dir.set([d.x, d.y, d.z, Math.cos(l.ouverture * pc.math.DEG_TO_RAD)], i * 4);
            col.set([...l.rvb.map((v) => 0.12 + 0.88 * v), 0], i * 4);
            const { racine, faisceau, materiau } = this.lampes[i];
            // Spotlight and cone: local −Y axis pointing at the target.
            const axe = new pc.Vec3().cross(pc.Vec3.DOWN, d);
            const q = axe.lengthSq() < 1e-8 ? new pc.Quat() :
                new pc.Quat().setFromAxisAngle(axe.normalize(), Math.acos(pc.math.clamp(-d.y, -1, 1)) * pc.math.RAD_TO_DEG);
            racine.setPosition(p);
            racine.setRotation(q);
            racine.light.color = new pc.Color(...l.rvb.map((v) => 0.12 + 0.88 * v));
            racine.light.innerConeAngle = l.ouverture * 0.5;
            racine.light.outerConeAngle = l.ouverture;
            racine.light.intensity = 2.6 * l.force;
            // Cone slightly wider and longer than the beam, whose edge is computed per pixel.
            const portee = longueur * 1.25;
            const tangente = Math.tan(l.ouverture * 0.85 * pc.math.DEG_TO_RAD);
            faisceau.setPosition(p);
            faisceau.setRotation(q);
            faisceau.setLocalScale(tangente * portee * 1.05, portee, tangente * portee * 1.05);
            materiau.setParameter('uSommet', [p.x, p.y, p.z]);
            materiau.setParameter('uAxe', [d.x, d.y, d.z]);
            materiau.setParameter('uCouleur', l.rvb.map((v) => 0.1 + 0.9 * v));
            materiau.setParameter('uForme', [tangente, portee, (l.ouverture > 20 ? 0.35 : 0.6) + 0.3 * kick, 0]);
        });
        this.ombre.projecteurs = {
            pos, dir, col, fond: FOND.map((v) => v * (1 + 0.5 * kick)),
            // Mannequin shadows on the decor, one per spotlight, seen from body height.
            directions: lampes.map((l) => new pc.Vec3(...l.pos).sub(new pc.Vec3(0, 0.9, 0)).normalize())
        };
    }
}
