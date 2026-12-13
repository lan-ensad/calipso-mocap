// Mannequin shadow received by the decor Gaussians (PlayCanvas 2.24, WebGL2 and WebGPU).
//
// The decor is its own shadow catcher. A classic catcher (plane or mesh drawn after the
// splats) cannot tell which volumes pass in front of it: splats do not write depth.
// Here, each Gaussian is darkened BEFORE being blended into the image; the splat sort order
// then hides the shadow just as it hides the rest of the decor.
//
// Every frame:
// 1. Shadow map. An orthographic camera, placed on the sun side, renders only the mannequin
//    into a small mipmapped texture: R = depth seen from the light × coverage,
//    G = coverage. The mip levels act as blur (penumbra): one read instead of 12.
// 2. Per-Gaussian triage ("gsplatModifyVS"). Far from the shadow: nothing to do. Otherwise,
//    the mean plane of the Gaussian seen from the camera (normal Σ⁻¹·d) is passed to the fragment.
// 3. Per-fragment shadow ("gsplatModifyPS"). View ray ∩ plane = decor point; projection
//    of this point into the map; mannequin closer to the light = darkened color.
//
// Reflections: a shiny floor is often reconstructed by Gaussians placed BELOW the floor
// (mirror image). Their shadow point is brought back onto the floor plane, along the view ray.
//
// The two "gsplatModify*" chunks are the public extension point of the splat shader, unique for
// the scene: any effect on the decor colors therefore goes through here. Added to it: exposure,
// hue and the rave spotlights, driven by ambiance.mjs.
//
// Rave: four shadow maps, one per spotlight. The Gaussians hit by a beam are lit per pixel,
// at the same decor point as the shadow; a shadow only switches off its own spotlight and
// lets the color of the others show.
// Evaluation and measurements: docs/tests/ombres-decors/README.md.
import * as pc from 'playcanvas';

const PROCHE = 0.01;          // near plane of the shadow camera (m)
const NIVEAU_LARGE = 4;       // level read to estimate the occluder distance
const NIVEAU_MAX = 3.5;       // maximum blur (≈ 11 texels)
const MARGE_PENOMBRE = 14;    // penumbra spill around the silhouette (texels)
const CARTES = 4;             // sun or spotlight 0, then spotlights 1 to 3
const PENOMBRE_RAVE = 0.6;    // blur widening per meter, rave spotlights

const sortieGLSL = 'gl_FragColor = vec4(gl_FragCoord.z, 1.0, 0.0, 1.0);';
const sortieWGSL = 'output.color = vec4f(pcPosition.z, 1.0, 0.0, 1.0);';

// Rave spotlights: lights added as squares, then square root (close to Godot's sum in
// linear light). Indices of the spotlights relevant to a Gaussian: bits 0 to 3 for
// lighting, 4 to 7 for shadow, passed in the length of the plane normal.
const RAYON_FIN = 0.02;       // below this (m), Gaussian without shadow lit with a single color

// --- GLSL (WebGL2) -------------------------------------------------------------------------------
const uniformesGLSL = /* glsl */`
uniform highp sampler2D uOmbreCarte0;   // sun, or spotlight 0 during the rave
uniform highp sampler2D uOmbreCarte1;
uniform highp sampler2D uOmbreCarte2;
uniform highp sampler2D uOmbreCarte3;
uniform highp mat4 uOmbreU;      // one column per map, light space: u = dot(P, xyz) + w, in [0, 1]
uniform highp mat4 uOmbreV;
uniform highp mat4 uOmbreZ;      // depth [0, 1] along the light
uniform highp vec4 uOmbreParam;  // strength, contact blur (level), bias, levels per depth unit
uniform highp vec4 uOmbreSol;    // floor height, map width (m), size (texels), levels
uniform highp vec4 uDecorGrade;  // exposure and hue (sRGB multiplier), w = 1: rave
uniform highp vec4 uRaveFond;    // light outside the beams, squared
uniform highp mat4 uRavePos;     // one column per spotlight: position, slope of the beam edge
uniform highp mat4 uRaveDir;     // direction, cosine of the half-angle
uniform highp mat4 uRaveCol;     // (color x strength) squared

// Fraction of light received from a spotlight, squared: soft beam edge, falloff with distance.
float raveCone(int i, highp vec3 p) {
    highp vec3 v = p - uRavePos[i].xyz;
    highp float d2 = dot(v, v) + 1e-4;
    float t = clamp((dot(v, uRaveDir[i].xyz) * inversesqrt(d2) - uRaveDir[i].w) * uRavePos[i].w, 0.0, 1.0);
    float a = t * t * (3.0 - 2.0 * t) / (1.0 + 0.08 * d2);
    return a * a;
}
`;

const vsGLSL = /* glsl */`
${uniformesGLSL}
uniform vec3 view_position;
vec4 ombreRot = vec4(0.0, 0.0, 0.0, 1.0);
vec3 ombreEch = vec3(0.01);

void modifySplatCenter(inout vec3 center) {}
void modifySplatRotationScale(vec3 originalCenter, vec3 modifiedCenter, inout vec4 rotation, inout vec3 scale) {
    ombreRot = rotation;
    ombreEch = scale;
}
vec3 ombreTourne(vec4 q, vec3 v) { return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v); }

// Silhouette within r (uv) of q? Level whose texel is at least 2 r wide: 4 reads are enough.
bool ombreProche(highp sampler2D carte, int k, vec3 c, float r) {
    vec2 q = vec2(dot(c, uOmbreU[k].xyz) + uOmbreU[k].w, dot(c, uOmbreV[k].xyz) + uOmbreV[k].w);
    if (any(lessThan(q, vec2(-r))) || any(greaterThan(q, vec2(1.0 + r)))) return false;
    int l = int(clamp(ceil(log2(2.0 * (r * uOmbreSol.z + ${MARGE_PENOMBRE}.0))), 0.0, uOmbreSol.w));
    ivec2 n = textureSize(carte, l);
    ivec2 b = ivec2(floor(q * vec2(n) - 0.5));
    float s = 0.0;
    for (int i = 0; i < 4; i++) s += texelFetch(carte, clamp(b + ivec2(i & 1, i >> 1), ivec2(0), n - 1), l).g;
    return s > 0.0;
}

void modifySplatColor(vec3 center, inout vec4 color) {
    vec3 d = center - view_position;
    vec3 c = center;
    float emax = max(ombreEch.x, max(ombreEch.y, ombreEch.z));
    float r = 2.8 * emax;
    if (c.y < uOmbreSol.x && d.y < -1e-4) {
        // Reflection: footprint on the floor, stretched at grazing angles.
        float t = clamp((uOmbreSol.x - view_position.y) / d.y, 0.0, 1.0);
        c = view_position + d * t;
        r *= t * min(length(d) / -d.y, 6.0);
    }
    float uv = r / uOmbreSol.y;
    int bits = 0;
    vec3 lumiere = vec3(1.0);
    if (uDecorGrade.w < 0.5) {
        if (ombreProche(uOmbreCarte0, 0, c, uv)) bits = 1;
    } else {
        lumiere = uRaveFond.rgb;
        for (int i = 0; i < 4; i++) {
            // Gaussian outside the beam, radius included: spotlight without effect.
            vec3 v = c - uRavePos[i].xyz;
            float dist = max(length(v), 0.05);
            if (dot(v, uRaveDir[i].xyz) / dist < uRaveDir[i].w - r / dist) continue;
            bits |= 1 << i;
            lumiere += uRaveCol[i].rgb * raveCone(i, c);
        }
        if ((bits & 1) != 0 && ombreProche(uOmbreCarte0, 0, c, uv)) bits |= 16;
        if ((bits & 2) != 0 && ombreProche(uOmbreCarte1, 1, c, uv)) bits |= 32;
        if ((bits & 4) != 0 && ombreProche(uOmbreCarte2, 2, c, uv)) bits |= 64;
        if ((bits & 8) != 0 && ombreProche(uOmbreCarte3, 3, c, uv)) bits |= 128;
        if (bits < 16 && r < ${RAYON_FIN}) bits = 0;
        lumiere = bits == 0 ? sqrt(lumiere) : vec3(1.0);     // otherwise: per-pixel lighting
    }
    vec4 plan = vec4(0.0);
    if (bits != 0) {
        vec3 s = max(ombreEch, vec3(0.02 * emax + 1e-5));
        vec3 l = ombreTourne(vec4(-ombreRot.xyz, ombreRot.w), d) / (s * s);
        vec3 n = normalize(ombreTourne(ombreRot, l / max(abs(l.x), max(abs(l.y), abs(l.z)))));
        plan = vec4(n, dot(n, d)) * float(bits);
    }
    setOmbrePlan(plan);
    color.rgb *= uDecorGrade.rgb * lumiere;
}
`;

const psGLSL = /* glsl */`
#ifdef PICK_PASS
// Picking of the aimed point (navigation.mjs): color unused, and variables already declared by the engine.
void modifySplatColor(vec2 gaussianUV, inout vec4 color) {}
#else
${uniformesGLSL}
uniform highp vec3 view_position;
uniform highp mat4 matrix_viewInverse;
uniform highp mat4 matrix_projection;
uniform highp vec4 viewport_size;

float ombreMasque(highp sampler2D carte, int k, highp vec3 p) {
    highp vec3 q = vec3(dot(p, uOmbreU[k].xyz) + uOmbreU[k].w, dot(p, uOmbreV[k].xyz) + uOmbreV[k].w, dot(p, uOmbreZ[k].xyz) + uOmbreZ[k].w);
    if (any(lessThan(q.xy, vec2(0.0))) || any(greaterThan(q.xy, vec2(1.0)))) return 0.0;
    vec2 large = textureLod(carte, q.xy, ${NIVEAU_LARGE}.0).rg;
    if (large.g < 0.002) return 0.0;
    float ecart = q.z - large.r / large.g;        // occluder -> decor distance: penumbra
    if (ecart < -uOmbreParam.z) return 0.0;
    vec2 m = textureLod(carte, q.xy, clamp(uOmbreParam.y + ecart * uOmbreParam.w, 0.0, ${NIVEAU_MAX.toFixed(1)})).rg;
    float z = m.g > 0.002 ? m.r / m.g : large.r / large.g;
    return uOmbreParam.x * m.g * smoothstep(0.0, uOmbreParam.z, q.z - z - 0.5 * uOmbreParam.z);
}

void modifySplatColor(vec2 gaussianUV, inout vec4 color) {
    highp vec4 plan = getOmbrePlan();
    if (plan == vec4(0.0)) return;
    // viewport_size = size of one eye in VR (side-by-side views): fract() gives back the eye coordinate.
    highp vec2 ndc = fract(gl_FragCoord.xy * viewport_size.zw) * 2.0 - 1.0;
    highp vec3 rv = vec3((ndc.x + matrix_projection[2][0]) / matrix_projection[0][0],
                         (ndc.y + matrix_projection[2][1]) / matrix_projection[1][1], -1.0);
    highp vec3 rayon = mat3(matrix_viewInverse) * rv;
    highp vec3 p = view_position + rayon * (plan.w / dot(plan.xyz, rayon));
    if (p.y < uOmbreSol.x && rayon.y < -1e-4) p = view_position + rayon * ((uOmbreSol.x - view_position.y) / rayon.y);
    if (uDecorGrade.w < 0.5) {
        color.rgb *= 1.0 - ombreMasque(uOmbreCarte0, 0, p);
        return;
    }
    // Rave: each spotlight lights, except in the shadow the mannequin casts against it.
    int bits = int(length(plan.xyz) + 0.5);
    vec3 l = uRaveFond.rgb;
    float a;
    if ((bits & 1) != 0 && (a = raveCone(0, p)) > 1e-4) {
        if ((bits & 16) != 0) a *= 1.0 - ombreMasque(uOmbreCarte0, 0, p);
        l += uRaveCol[0].rgb * a;
    }
    if ((bits & 2) != 0 && (a = raveCone(1, p)) > 1e-4) {
        if ((bits & 32) != 0) a *= 1.0 - ombreMasque(uOmbreCarte1, 1, p);
        l += uRaveCol[1].rgb * a;
    }
    if ((bits & 4) != 0 && (a = raveCone(2, p)) > 1e-4) {
        if ((bits & 64) != 0) a *= 1.0 - ombreMasque(uOmbreCarte2, 2, p);
        l += uRaveCol[2].rgb * a;
    }
    if ((bits & 8) != 0 && (a = raveCone(3, p)) > 1e-4) {
        if ((bits & 128) != 0) a *= 1.0 - ombreMasque(uOmbreCarte3, 3, p);
        l += uRaveCol[3].rgb * a;
    }
    color.rgb *= sqrt(l);
}
#endif
`;

// --- WGSL (WebGPU): same computations. The VS chunk runs inside a compute shader (GPU sort) ------
// Textures declared under one name per stage: under a shared name, PlayCanvas 2.24 loses the
// fragment sampler when both stages are merged (CPU sort in WebGPU).
const uniformesWGSL = /* wgsl */`
uniform uOmbreU: mat4x4f;
uniform uOmbreV: mat4x4f;
uniform uOmbreSol: vec4f;
uniform uDecorGrade: vec4f;
uniform uRaveFond: vec4f;
uniform uRavePos: mat4x4f;
uniform uRaveDir: mat4x4f;
uniform uRaveCol: mat4x4f;
`;
// One version per stage: a function with the same name is rejected when both stages are merged.
const coneWGSL = (nom) => /* wgsl */`
fn ${nom}(i: i32, p: vec3f) -> f32 {
    let v = p - uniform.uRavePos[i].xyz;
    let d2 = dot(v, v) + 1e-4;
    let t = clamp((dot(v, uniform.uRaveDir[i].xyz) * inverseSqrt(d2) - uniform.uRaveDir[i].w) * uniform.uRavePos[i].w, 0.0, 1.0);
    let a = t * t * (3.0 - 2.0 * t) / (1.0 + 0.08 * d2);
    return a * a;
}
`;

const vsWGSL = /* wgsl */`
${uniformesWGSL}
uniform uOmbreCam: vec4f;
var uOmbreCarteVS0: texture_2d<f32>;
var uOmbreCarteVS1: texture_2d<f32>;
var uOmbreCarteVS2: texture_2d<f32>;
var uOmbreCarteVS3: texture_2d<f32>;
var<private> ombreRot: vec4f = vec4f(0.0, 0.0, 0.0, 1.0);
var<private> ombreEch: vec3f = vec3f(0.01);
fn modifySplatCenter(center: ptr<function, vec3f>) {}
fn modifySplatRotationScale(originalCenter: vec3f, modifiedCenter: vec3f, rotation: ptr<function, vec4f>, scale: ptr<function, vec3f>) {
    ombreRot = *rotation;
    ombreEch = *scale;
}
fn ombreTourne(q: vec4f, v: vec3f) -> vec3f { return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v); }
${coneWGSL('raveConeVS')}

fn ombreProche(carte: texture_2d<f32>, k: i32, c: vec3f, r: f32) -> bool {
    let q = vec2f(dot(c, uniform.uOmbreU[k].xyz) + uniform.uOmbreU[k].w, dot(c, uniform.uOmbreV[k].xyz) + uniform.uOmbreV[k].w);
    if (any(q < vec2f(-r)) || any(q > vec2f(1.0 + r))) { return false; }
    let l = i32(clamp(ceil(log2(2.0 * (r * uniform.uOmbreSol.z + ${MARGE_PENOMBRE}.0))), 0.0, uniform.uOmbreSol.w));
    let n = vec2i(textureDimensions(carte, l));
    let b = vec2i(floor(q * vec2f(n) - 0.5));
    var s = 0.0;
    for (var i = 0; i < 4; i++) {
        s += textureLoad(carte, clamp(b + vec2i(i & 1, i >> 1u), vec2i(0), n - 1), l).g;
    }
    return s > 0.0;
}

fn modifySplatColor(center: vec3f, color: ptr<function, vec4f>) {
    let o = uniform.uOmbreCam.xyz;
    let sol = uniform.uOmbreSol.x;
    let d = center - o;
    var c = center;
    let emax = max(ombreEch.x, max(ombreEch.y, ombreEch.z));
    var r = 2.8 * emax;
    if (c.y < sol && d.y < -1e-4) {
        let t = clamp((sol - o.y) / d.y, 0.0, 1.0);
        c = o + d * t;
        r *= t * min(length(d) / -d.y, 6.0);
    }
    let uv = r / uniform.uOmbreSol.y;
    var bits = 0;
    var lumiere = vec3f(1.0);
    if (uniform.uDecorGrade.w < 0.5) {
        if (ombreProche(uOmbreCarteVS0, 0, c, uv)) { bits = 1; }
    } else {
        lumiere = uniform.uRaveFond.rgb;
        for (var i = 0; i < 4; i++) {
            let v = c - uniform.uRavePos[i].xyz;
            let dist = max(length(v), 0.05);
            if (dot(v, uniform.uRaveDir[i].xyz) / dist < uniform.uRaveDir[i].w - r / dist) { continue; }
            bits |= 1 << u32(i);
            lumiere += uniform.uRaveCol[i].rgb * raveConeVS(i, c);
        }
        if ((bits & 1) != 0 && ombreProche(uOmbreCarteVS0, 0, c, uv)) { bits |= 16; }
        if ((bits & 2) != 0 && ombreProche(uOmbreCarteVS1, 1, c, uv)) { bits |= 32; }
        if ((bits & 4) != 0 && ombreProche(uOmbreCarteVS2, 2, c, uv)) { bits |= 64; }
        if ((bits & 8) != 0 && ombreProche(uOmbreCarteVS3, 3, c, uv)) { bits |= 128; }
        if (bits < 16 && r < ${RAYON_FIN}) { bits = 0; }
        if (bits == 0) { lumiere = sqrt(lumiere); } else { lumiere = vec3f(1.0); }
    }
    var plan = vec4f(0.0);
    if (bits != 0) {
        let s = max(ombreEch, vec3f(0.02 * emax + 1e-5));
        let l = ombreTourne(vec4f(-ombreRot.xyz, ombreRot.w), d) / (s * s);
        let n = normalize(ombreTourne(ombreRot, l / max(abs(l.x), max(abs(l.y), abs(l.z)))));
        plan = vec4f(n, dot(n, d)) * f32(bits);
    }
    setOmbrePlan(plan);
    *color = vec4f((*color).rgb * uniform.uDecorGrade.rgb * lumiere, (*color).a);
}
`;

const psWGSL = /* wgsl */`
${uniformesWGSL}
var uOmbreCarte0: texture_2d<f32>;
var uOmbreCarte0Sampler: sampler;
var uOmbreCarte1: texture_2d<f32>;
var uOmbreCarte1Sampler: sampler;
var uOmbreCarte2: texture_2d<f32>;
var uOmbreCarte2Sampler: sampler;
var uOmbreCarte3: texture_2d<f32>;
var uOmbreCarte3Sampler: sampler;
uniform uOmbreZ: mat4x4f;
uniform uOmbreParam: vec4f;
uniform view_position: vec3f;
uniform matrix_viewInverse: mat4x4f;
uniform matrix_projection: mat4x4f;
uniform viewport_size: vec4f;
${coneWGSL('raveConePS')}

fn ombreMasque(carte: texture_2d<f32>, lecteur: sampler, k: i32, p: vec3f) -> f32 {
    let q = vec3f(dot(p, uniform.uOmbreU[k].xyz) + uniform.uOmbreU[k].w, dot(p, uniform.uOmbreV[k].xyz) + uniform.uOmbreV[k].w,
                  dot(p, uniform.uOmbreZ[k].xyz) + uniform.uOmbreZ[k].w);
    if (any(q.xy < vec2f(0.0)) || any(q.xy > vec2f(1.0))) { return 0.0; }
    let large = textureSampleLevel(carte, lecteur, q.xy, ${NIVEAU_LARGE}.0).rg;
    if (large.g < 0.002) { return 0.0; }
    let ecart = q.z - large.r / large.g;
    let biais = uniform.uOmbreParam.z;
    if (ecart < -biais) { return 0.0; }
    let niveau = clamp(uniform.uOmbreParam.y + ecart * uniform.uOmbreParam.w, 0.0, ${NIVEAU_MAX.toFixed(1)});
    let m = textureSampleLevel(carte, lecteur, q.xy, niveau).rg;
    let z = select(large.r / large.g, m.r / max(m.g, 1e-5), m.g > 0.002);
    return uniform.uOmbreParam.x * m.g * smoothstep(0.0, biais, q.z - z - 0.5 * biais);
}

fn modifySplatColor(gaussianUV: vec2f, color: ptr<function, vec4f>) {
    let plan = getOmbrePlan();
    if (all(plan == vec4f(0.0))) { return; }
    let uv = fract(pcPosition.xy * uniform.viewport_size.zw);
    let pm = uniform.matrix_projection;
    let rv = vec3f((uv.x * 2.0 - 1.0 + pm[2][0]) / pm[0][0], (1.0 - uv.y * 2.0 + pm[2][1]) / abs(pm[1][1]), -1.0);
    let vi = uniform.matrix_viewInverse;
    let rayon = mat3x3f(vi[0].xyz, vi[1].xyz, vi[2].xyz) * rv;
    let o = uniform.view_position;
    let sol = uniform.uOmbreSol.x;
    var p = o + rayon * (plan.w / dot(plan.xyz, rayon));
    if (p.y < sol && rayon.y < -1e-4) { p = o + rayon * ((sol - o.y) / rayon.y); }
    if (uniform.uDecorGrade.w < 0.5) {
        *color = vec4f((*color).rgb * (1.0 - ombreMasque(uOmbreCarte0, uOmbreCarte0Sampler, 0, p)), (*color).a);
        return;
    }
    let bits = i32(length(plan.xyz) + 0.5);
    var l = uniform.uRaveFond.rgb;
    if ((bits & 1) != 0) {
        var a = raveConePS(0, p);
        if ((bits & 16) != 0 && a > 1e-4) { a *= 1.0 - ombreMasque(uOmbreCarte0, uOmbreCarte0Sampler, 0, p); }
        l += uniform.uRaveCol[0].rgb * a;
    }
    if ((bits & 2) != 0) {
        var a = raveConePS(1, p);
        if ((bits & 32) != 0 && a > 1e-4) { a *= 1.0 - ombreMasque(uOmbreCarte1, uOmbreCarte1Sampler, 1, p); }
        l += uniform.uRaveCol[1].rgb * a;
    }
    if ((bits & 4) != 0) {
        var a = raveConePS(2, p);
        if ((bits & 64) != 0 && a > 1e-4) { a *= 1.0 - ombreMasque(uOmbreCarte2, uOmbreCarte2Sampler, 2, p); }
        l += uniform.uRaveCol[2].rgb * a;
    }
    if ((bits & 8) != 0) {
        var a = raveConePS(3, p);
        if ((bits & 128) != 0 && a > 1e-4) { a *= 1.0 - ombreMasque(uOmbreCarte3, uOmbreCarte3Sampler, 3, p); }
        l += uniform.uRaveCol[3].rgb * a;
    }
    *color = vec4f((*color).rgb * sqrt(l), (*color).a);
}
`;

export class OmbreSplat {
    /**
     * @param {pc.AppBase} app - Application; decors as unified gsplat (PlayCanvas 2.24 default).
     * @param {object} [options] - Map settings.
     * @param {number} [options.taille] - Map side (texels, power of 2).
     * @param {number} [options.largeur] - Side of the square covered around the mannequin (m).
     * @param {number} [options.portee] - Depth covered along the light (m).
     * @param {number} [options.biais] - Minimum gap between occluder and decor (m).
     * @param {number} [options.contact] - Blur at floor contact (map level).
     */
    constructor(app, { taille = 512, largeur = 3, portee = 8, biais = 0.05, contact = 0.6 } = {}) {
        Object.assign(this, { app, taille, largeur, portee, biais, contact });
        this.force = 0;
        this.penombre = 1.1;
        this.direction = new pc.Vec3(0, 1, 0);
        this.maillages = [];
        // Set by ambiance.mjs.
        this.etalonnage = [1, 1, 1];
        this.rave = false;
        this.projecteurs = { pos: new Float32Array(16), dir: new Float32Array(16), col: new Float32Array(16), fond: [0, 0, 0], directions: [] };
        const device = app.graphicsDevice;

        this.layer = new pc.Layer({ name: 'Ombreur' });
        app.scene.layers.push(this.layer);
        // One map for the sun; three more for the spotlights, rendered during the rave only.
        this.cartes = Array.from({ length: CARTES }, (_, i) => {
            const texture = new pc.Texture(device, {
                name: `ombre-mannequin-${i}`, width: taille, height: taille, mipmaps: true, format: pc.PIXELFORMAT_RGBA16F,
                minFilter: pc.FILTER_LINEAR_MIPMAP_LINEAR, magFilter: pc.FILTER_LINEAR,
                addressU: pc.ADDRESS_CLAMP_TO_EDGE, addressV: pc.ADDRESS_CLAMP_TO_EDGE
            });
            const camera = new pc.Entity(`camera-ombre-${i}`);
            camera.addComponent('camera', {
                layers: [this.layer.id], priority: -10, projection: pc.PROJECTION_ORTHOGRAPHIC, orthoHeight: largeur / 2,
                aspectRatioMode: pc.ASPECT_MANUAL, aspectRatio: 1, nearClip: PROCHE, farClip: portee,
                clearColor: new pc.Color(0, 0, 0, 0), toneMapping: pc.TONEMAP_NONE, gammaCorrection: pc.GAMMA_NONE,
                renderTarget: new pc.RenderTarget({ name: `ombre-mannequin-${i}`, colorBuffer: texture, depth: true })
            });
            camera.enabled = i === 0;
            app.root.addChild(camera);
            return { texture, camera };
        });
        this.reperes = { u: new Float32Array(16), v: new Float32Array(16), z: new Float32Array(16), pos: new Float32Array(16), col: new Float32Array(16) };

        const m = this.material = new pc.StandardMaterial();
        m.useLighting = m.useSkybox = m.useFog = m.useTonemap = false;
        m.cull = pc.CULLFACE_NONE;
        m.getShaderChunks(pc.SHADERLANGUAGE_GLSL).set('outputPS', sortieGLSL);
        m.getShaderChunks(pc.SHADERLANGUAGE_WGSL).set('outputPS', sortieWGSL);
        m.shaderChunksVersion = '2.8';
        m.update();

        const gsplat = app.scene.gsplat;
        gsplat.varyings.add([{ name: 'ombrePlan', type: pc.TYPE_FLOAT32, components: 4 }]);
        const chunks = gsplat.material.getShaderChunks(device.isWebGPU ? pc.SHADERLANGUAGE_WGSL : pc.SHADERLANGUAGE_GLSL);
        chunks.set('gsplatModifyVS', device.isWebGPU ? vsWGSL : vsGLSL);
        chunks.set('gsplatModifyPS', device.isWebGPU ? psWGSL : psGLSL);
        gsplat.material.update();
        this.update(pc.Vec3.ZERO, 0, pc.Vec3.UP);
    }

    /**
     * Set up the shadow of a decor.
     *
     * @param {pc.Vec3} direction - Unit direction from the floor towards the light.
     * @param {number} force - Darkening at the core of the shadow (0 to 1).
     * @param {number} penombre - Blur widening per meter between the body and the decor (levels).
     */
    configure(direction, force, penombre) {
        this.direction.copy(direction).normalize();
        this.force = pc.math.clamp(force, 0, 1);
        this.penombre = Math.max(0, penombre);
    }

    /**
     * Register the mannequin: copies of its meshes (same skeleton) with the depth material.
     *
     * @param {pc.Entity} entity - Instantiated and enabled model.
     */
    attach(entity) {
        this.detach();
        for (const render of entity.findComponents('render')) {
            for (const mi of render.meshInstances) {
                const copie = new pc.MeshInstance(mi.mesh, this.material, mi.node);
                copie.skinInstance = mi.skinInstance;
                copie.morphInstance = mi.morphInstance;
                copie.cull = false;
                this.maillages.push(copie);
            }
        }
        this.layer.addMeshInstances(this.maillages);
    }

    /** Remove the mannequin; required before disabling it (PlayCanvas then frees its skin). */
    detach() {
        this.layer.removeMeshInstances(this.maillages);
        this.maillages = [];
    }

    /**
     * Follow the mannequin; call every frame, before rendering.
     *
     * @param {pc.Vec3} centre - Center of the covered area (world).
     * @param {number} sol - Floor height under the mannequin (m).
     * @param {pc.Vec3} oeil - Position of the main camera.
     */
    update(centre, sol, oeil) {
        const { portee, largeur, cartes, reperes, projecteurs, rave } = this;
        const k = 1 / largeur;
        const { isWebGPU } = this.app.graphicsDevice;
        const kv = isWebGPU ? -k : k;     // texture origin at the top in WebGPU
        const e = 1 / (portee - PROCHE);
        const mat = this.app.scene.gsplat.material;
        cartes.forEach(({ texture, camera }, i) => {
            camera.enabled = i === 0 || rave;
            const d = (rave && projecteurs.directions[i]) || this.direction;
            camera.setPosition(centre.x + d.x * portee / 2, centre.y + d.y * portee / 2, centre.z + d.z * portee / 2);
            camera.lookAt(centre, Math.abs(d.y) > 0.99 ? pc.Vec3.BACK : pc.Vec3.UP);
            const m = camera.getWorldTransform();
            const x = m.getX(), y = m.getY(), z = m.getZ(), p = camera.getPosition();
            reperes.u.set([x.x * k, x.y * k, x.z * k, 0.5 - x.dot(p) * k], i * 4);
            reperes.v.set([y.x * kv, y.y * kv, y.z * kv, 0.5 - y.dot(p) * kv], i * 4);
            reperes.z.set([-z.x * e, -z.y * e, -z.z * e, (z.dot(p) - PROCHE) * e], i * 4);
            mat.setParameter(`uOmbreCarte${i}`, texture);
            if (isWebGPU) mat.setParameter(`uOmbreCarteVS${i}`, texture);
        });
        mat.setParameter('uOmbreU', reperes.u);
        mat.setParameter('uOmbreV', reperes.v);
        mat.setParameter('uOmbreZ', reperes.z);
        // Rave: a masked spotlight no longer lights at all, the remaining light comes from the others.
        const force = rave ? 1 : this.force;
        mat.setParameter('uOmbreParam', [force, this.contact, this.biais * e, (rave ? PENOMBRE_RAVE : this.penombre) / e]);
        mat.setParameter('uOmbreSol', [sol, largeur, this.taille, Math.log2(this.taille)]);
        mat.setParameter('uOmbreCam', [oeil.x, oeil.y, oeil.z, 0]);
        const { pos, dir, col, fond } = projecteurs;
        mat.setParameter('uDecorGrade', [...this.etalonnage, this.rave ? 1 : 0]);
        mat.setParameter('uRaveFond', [...fond.map((v) => v * v), 0]);
        // Values prepared for the shader: edge slope, (color x strength) squared.
        for (let i = 0; i < CARTES; i++) {
            const c = i * 4, f = 1.5 * pos[c + 3];
            for (let j = 0; j < 3; j++) reperes.col[c + j] = (col[c + j] * f) ** 2;
            reperes.pos.set([pos[c], pos[c + 1], pos[c + 2], 1 / (0.6 * Math.max(1 - dir[c + 3], 1e-4))], c);
        }
        mat.setParameter('uRavePos', reperes.pos);
        mat.setParameter('uRaveDir', dir);
        mat.setParameter('uRaveCol', reperes.col);
        mat.update();
    }
}
