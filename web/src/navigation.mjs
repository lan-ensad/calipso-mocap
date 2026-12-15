// Navigation in the decor, modeled on the superspl.at viewer
// (https://github.com/playcanvas/supersplat-viewer, MIT license: same gestures, rewritten here).
//
// Fly (button, O key, ZQSD or arrows)       Orbit (default; button, O key or double-click)
//   drag             look around in place     drag            rotate around the point
//   ZQSD, arrows     move                     click           pick the point
//   A / E            down / up                wheel           move closer, move away
//   wheel            forward, backward        ZQSD, arrows    back to fly mode
//   click            go to the aimed point
//   double-click     orbit around the point
// Right click: lateral movement. Shift: faster.
// Touch: one finger = drag, two fingers = lateral, pinch = wheel, tap = click.
//
// Keys read by physical position (event.code): ZQSD on AZERTY, WASD on QWERTY.

import * as pc from 'playcanvas';

const VITESSE = 2.5;            // keyboard movement (m/s); decors at real-world scale
const VITESSE_RAPIDE = 3;       // multiplier with Shift
const REGARD = 0.12;            // degrees per pixel, at a 75° field of view
const REGARD_TACTILE = 0.2;
const ORBITE = 0.25;            // degrees per pixel
const PAS_MOLETTE = 0.0035;     // meters per scroll unit (≈ 0.35 m per notch)
const ZOOM_MOLETTE = 0.0012;
const LISSAGE = 18;             // catch-up rate of the view direction and position (1/s)
const INERTIE = 8;              // keyboard acceleration and stop (1/s)
const SEUIL_CLIC = 6;           // maximum drag of a click (px)
const DELAI_DOUBLE = 320;       // ms
const HAUTEUR_MIN = 0.15;       // camera above the floor (m)
const HAUTEUR_YEUX = 1.5;       // height reached when going to a point on the floor
const DISTANCE = [0.4, 60];     // orbit radius (m)
const ELOIGNEMENT_MAX = 80;     // maximum distance to the mannequin (m)

const TOUCHES = {
    KeyW: [0, 0, 1], ArrowUp: [0, 0, 1], KeyS: [0, 0, -1], ArrowDown: [0, 0, -1],
    KeyD: [1, 0, 0], ArrowRight: [1, 0, 0], KeyA: [-1, 0, 0], ArrowLeft: [-1, 0, 0],
    KeyE: [0, 1, 0], KeyQ: [0, -1, 0]
};

const smoothFactor = (k, dt) => 1 - Math.exp(-k * dt);
const tourne = new pc.Quat();

/** Camera axes for a given yaw and pitch (degrees). */
const axes = (lacet, tangage) => {
    tourne.setFromEulerAngles(tangage, lacet, 0);
    return {
        avant: tourne.transformVector(pc.Vec3.FORWARD, new pc.Vec3()),
        droite: tourne.transformVector(pc.Vec3.RIGHT, new pc.Vec3()),
        haut: tourne.transformVector(pc.Vec3.UP, new pc.Vec3())
    };
};

/** Yaw and pitch (degrees) of a view from `de` towards `vers`. */
const angles = (de, vers) => {
    const d = new pc.Vec3().sub2(vers, de);
    const l = d.length();
    if (l < 1e-4) return null;
    return {
        lacet: Math.atan2(-d.x, -d.z) * pc.math.RAD_TO_DEG,
        tangage: Math.asin(pc.math.clamp(d.y / l, -1, 1)) * pc.math.RAD_TO_DEG,
        distance: l
    };
};

export class Navigation {
    /**
     * @param {object} options - Options.
     * @param {pc.AppBase} options.app - Application.
     * @param {pc.Entity} options.camera - Camera to drive.
     * @param {HTMLCanvasElement} options.canvas - Element listened to for gestures.
     * @param {Function} [options.onModeChange] - Called on each mode change.
     * @param {Function} [options.onGesture] - Called on each user gesture.
     */
    constructor({ app, camera, canvas, onModeChange, onGesture }) {
        this.app = app;
        this.camera = camera;
        this.canvas = canvas;
        this.onModeChange = onModeChange;
        this.onGesture = onGesture;
        this.mode = 'orbite';
        this._actif = true;
        this.sol = 0;
        this.centre = new pc.Vec3();

        // `point`: camera position in fly mode, center of rotation in orbit mode.
        // `but` follows the gestures without delay, `vu` catches up with it (what is displayed).
        this.but = { point: new pc.Vec3(), lacet: 0, tangage: 0, distance: 3 };
        this.vu = { point: new pc.Vec3(), lacet: 0, tangage: 0, distance: 3 };
        this.elan = new pc.Vec3();
        this.trajet = null;

        this._calme = matchMedia('(prefers-reduced-motion: reduce)');
        this._touches = new Set();
        this._rapide = false;
        this._pointeurs = new Map();
        this._bouton = -1;
        this._glisse = 0;
        this._plusieurs = false;
        this._dernierClic = { t: -1e9, x: 0, y: 0 };
        this._dernierPoint = null;
        this._demande = 0;
        this._releveur = null;
        this._addListeners();
        this.syncFromCamera();
    }

    get actif() {
        return this._actif;
    }

    set actif(valeur) {
        this._actif = valeur;
        this._releaseInputs();
        if (valeur) this.syncFromCamera();
    }

    /** Take over the current camera pose (after external control). */
    syncFromCamera(cible = null) {
        const p = this.camera.getPosition();
        const avant = this.camera.forward;
        const a = angles(p, cible ?? new pc.Vec3().add2(p, avant));
        this._setPose(p, a.lacet, a.tangage, cible ? a.distance : this.but.distance);
    }

    /**
     * Place the camera, instantly or along an animated path.
     *
     * @param {pc.Vec3} position - Position.
     * @param {pc.Vec3} cible - Point looked at; center of rotation in orbit mode.
     * @param {object} [options] - Options.
     * @param {number} [options.duree] - Path duration (s), 0: immediate.
     * @param {number} [options.fov] - Vertical field of view to reach (degrees).
     */
    goTo(position, cible, { duree = 0, fov = this.camera.camera.fov } = {}) {
        this._demande++;
        // Reduced motion requested by the system: hard cut.
        if (this._calme.matches) duree = 0;
        const a = angles(position, cible);
        if (!a) return;
        this.elan.set(0, 0, 0);
        if (duree <= 0) {
            this.trajet = null;
            this.camera.camera.fov = fov;
            this._setPose(position, a.lacet, a.tangage, a.distance);
            this._applyPose();
            return;
        }
        const de = this._position(this.vu);
        const regard = axes(this.vu.lacet, this.vu.tangage).avant.mulScalar(Math.max(this.vu.distance, 0.5)).add(de);
        this.trajet = {
            t: 0, duree, de, regard, deFov: this.camera.camera.fov,
            position: position.clone(), cible: cible.clone(), fov, a
        };
    }

    /** Switch from fly to orbit mode and back, without moving the image. */
    switchMode(mode = this.mode === 'vol' ? 'orbite' : 'vol') {
        if (mode === this.mode) return;
        this._stopTransition();
        const p = this._position(this.vu);
        const { lacet, tangage, distance } = this.vu;
        this.mode = mode;
        this._setPose(p, lacet, tangage, distance);
        this.onModeChange?.(mode);
    }

    /** Orbit around a point: the view settles on it, then the orbit takes over. */
    orbitAround(point) {
        const p = this._position(this.vu);
        if (this.mode !== 'orbite') {
            this.mode = 'orbite';
            this.onModeChange?.('orbite');
        }
        const d = p.distance(point);
        const a = angles(p, point);
        if (!a) return;
        // Too close to the point: back off along the view direction.
        const avant = axes(a.lacet, a.tangage).avant;
        const r = Math.max(d, DISTANCE[0]);
        this.goTo(new pc.Vec3().copy(avant).mulScalar(-r).add(point), point, { duree: 0.6 });
    }

    /** Go towards a point of the decor: walk there if it is on the floor, otherwise move closer. */
    _approach(point) {
        const p = this._position(this.vu);
        const a = angles(p, point);
        if (!a) return;
        let arrivee;
        let cible;
        if (point.y < this.sol + 0.25) {
            // Floor: move at eye level, looking horizontally in the walking direction.
            const cap = new pc.Vec3(point.x - p.x, 0, point.z - p.z);
            if (cap.length() < 0.3) return;
            // Stop one step short, to keep the aimed point in view.
            const avance = Math.max(cap.length() - 0.6, 0.5 * cap.length());
            cap.normalize();
            arrivee = new pc.Vec3(p.x + cap.x * avance, this.sol + HAUTEUR_YEUX, p.z + cap.z * avance);
            cible = new pc.Vec3().copy(arrivee).add(cap.mulScalar(2));
            cible.y -= 0.2;
        } else {
            const recul = pc.math.clamp(0.75 / Math.tan(this.camera.camera.fov * pc.math.DEG_TO_RAD / 2), 0.75, 4);
            const dir = new pc.Vec3().sub2(point, p).normalize();
            arrivee = new pc.Vec3().copy(dir).mulScalar(-Math.min(recul, a.distance)).add(point);
            cible = point;
        }
        this.goTo(arrivee, cible, { duree: pc.math.clamp(p.distance(arrivee) / 3.5, 0.7, 4) });
    }

    /** Point of the decor or of the mannequin under a canvas pixel, or null (sky, empty space). */
    async pickPoint(x, y) {
        const { app, camera, canvas } = this;
        const l = canvas.clientWidth;
        const h = canvas.clientHeight;
        const e = Math.min(1, 360 / l);
        const w = Math.max(2, Math.round(l * e));
        const v = Math.max(2, Math.round(h * e));
        this._releveur ??= new pc.Picker(app, w, v, true);
        this._releveur.resize(w, v);
        this._releveur.prepare(camera.camera, app.scene);
        const o = camera.getPosition().clone();
        // Median of five neighboring readings, to discard an isolated Gaussian in front of the surface.
        const lus = await Promise.all([[0, 0], [2, 0], [-2, 0], [0, 2], [0, -2]].map(([dx, dy]) =>
            this._releveur.getWorldPointAsync(pc.math.clamp(x * e + dx, 0, w - 1), pc.math.clamp(y * e + dy, 0, v - 1))));
        const points = lus.filter((p) => p && p.distance(o) > 0.3).sort((a, b) => a.distance(o) - b.distance(o));
        return points.length >= 2 ? points[Math.floor((points.length - 1) / 2)] : null;
    }

    update(dt) {
        if (!this._actif) return;
        dt = Math.min(dt, 0.1);
        const { but, vu } = this;

        const cap = new pc.Vec3();
        for (const code of this._touches) cap.add(new pc.Vec3(...TOUCHES[code]));
        if (cap.lengthSq() > 0) {
            this._stopTransition();
            if (this.mode !== 'vol') this.switchMode('vol');
            cap.normalize().mulScalar(VITESSE * (this._rapide ? VITESSE_RAPIDE : 1));
        }
        this.elan.lerp(this.elan, cap, smoothFactor(INERTIE, dt));
        if (cap.lengthSq() === 0 && this.elan.lengthSq() < 1e-5) this.elan.set(0, 0, 0);

        if (this.trajet) {
            const t = this.trajet;
            t.t = Math.min(1, t.t + dt / t.duree);
            const k = t.t * t.t * (3 - 2 * t.t);
            // View ahead of the movement: destination visible before arriving there.
            const r = Math.min(1, t.t / 0.8);
            const p = new pc.Vec3().lerp(t.de, t.position, k);
            const a = angles(p, new pc.Vec3().lerp(t.regard, t.cible, r * r * (3 - 2 * r)));
            this.camera.camera.fov = pc.math.lerp(t.deFov, t.fov, k);
            if (t.t >= 1) {
                this.trajet = null;
                this._setPose(t.position, t.a.lacet, t.a.tangage, t.a.distance);
            } else if (a) {
                this._setPose(p, a.lacet, a.tangage, t.a.distance);
            }
            this._applyPose();
            return;
        }

        if (this.mode === 'vol' && this.elan.lengthSq() > 0) {
            const { avant, droite } = axes(vu.lacet, vu.tangage);
            but.point.add(avant.mulScalar(this.elan.z * dt)).add(droite.mulScalar(this.elan.x * dt));
            but.point.y += this.elan.y * dt;
        }
        this._constrain();
        const k = smoothFactor(LISSAGE, dt);
        vu.point.lerp(vu.point, but.point, k);
        vu.lacet += (but.lacet - vu.lacet) * k;
        vu.tangage += (but.tangage - vu.tangage) * k;
        vu.distance += (but.distance - vu.distance) * k;
        this._applyPose();
    }

    destroy() {
        this._fin.abort();
        this._releveur?.destroy();
    }

    // --- Pose --------------------------------------------------------------------------------

    _position(etat) {
        if (this.mode === 'vol') return etat.point.clone();
        return axes(etat.lacet, etat.tangage).avant.mulScalar(-etat.distance).add(etat.point);
    }

    _setPose(position, lacet, tangage, distance) {
        // Same revolution as the displayed yaw, so as never to spin a full turn.
        lacet += 360 * Math.round((this.vu.lacet - lacet) / 360);
        const point = position.clone();
        if (this.mode === 'orbite') point.add(axes(lacet, tangage).avant.mulScalar(distance));
        for (const etat of [this.but, this.vu]) {
            etat.point.copy(point);
            Object.assign(etat, { lacet, tangage, distance });
        }
    }

    _applyPose() {
        const p = this._position(this.vu);
        p.y = Math.max(p.y, this.sol + HAUTEUR_MIN);
        this.camera.setPosition(p);
        this.camera.setEulerAngles(this.vu.tangage, this.vu.lacet, 0);
    }

    /** Keep the camera above the floor and within reach of the decor. */
    _constrain() {
        const { but } = this;
        but.tangage = pc.math.clamp(but.tangage, -89, 89);
        but.distance = pc.math.clamp(but.distance, ...DISTANCE);
        but.point.y = Math.max(but.point.y, this.sol + (this.mode === 'vol' ? HAUTEUR_MIN : 0));
        const ecart = new pc.Vec3().sub2(but.point, this.centre);
        if (ecart.length() > ELOIGNEMENT_MAX) but.point.copy(ecart.normalize().mulScalar(ELOIGNEMENT_MAX).add(this.centre));
        if (this.mode === 'orbite') {
            const sin = (but.point.y - this.sol - HAUTEUR_MIN) / but.distance;
            if (sin < 1) but.tangage = Math.min(but.tangage, Math.asin(Math.max(sin, -1)) * pc.math.RAD_TO_DEG);
        }
    }

    _stopTransition() {
        this._demande++;
        if (!this.trajet) return;
        this.trajet = null;
        const p = this.camera.getPosition();
        this._setPose(p, this.vu.lacet, this.vu.tangage, this.vu.distance);
    }

    // --- Gestures ----------------------------------------------------------------------------

    _rotate(dx, dy, tactile) {
        const { but } = this;
        // In fly mode, the mouse steers the view; the finger drags the image, like a photo.
        const champ = this.camera.camera.fov / 75;
        const k = this.mode === 'orbite' ? ORBITE : (tactile ? -REGARD_TACTILE : REGARD) * champ;
        but.lacet -= dx * k;
        but.tangage -= dy * k;
    }

    _pan(dx, dy) {
        const { but, vu } = this;
        const d = Math.max(this.mode === 'orbite' ? vu.distance : Math.min(vu.distance, 6), 1);
        const k = 2 * d * Math.tan(this.camera.camera.fov * pc.math.DEG_TO_RAD / 2) / this.canvas.clientHeight;
        const { droite, haut } = axes(vu.lacet, vu.tangage);
        but.point.add(droite.mulScalar(-dx * k)).add(haut.mulScalar(dy * k));
    }

    _dolly(metres, facteur) {
        const { but, vu } = this;
        if (this.mode === 'orbite') but.distance *= facteur;
        else but.point.add(axes(vu.lacet, vu.tangage).avant.mulScalar(metres));
    }

    async _handleClick(x, y) {
        const t = performance.now();
        const avant = this._dernierClic;
        const double = t - avant.t < DELAI_DOUBLE && Math.hypot(x - avant.x, y - avant.y) < 12;
        this._dernierClic = double ? { t: -1e9, x, y } : { t, x, y };
        if (double) {
            // Point of the first click: the camera may have started moving since.
            const point = await this._dernierPoint;
            if (point && this._actif) this.orbitAround(point);
            return;
        }
        const demande = ++this._demande;
        this._dernierPoint = this.pickPoint(x, y).catch(() => null);
        const point = await this._dernierPoint;
        if (!point || !this._actif || demande !== this._demande) return;
        if (this.mode === 'orbite') this.orbitAround(point);
        else this._approach(point);
    }

    _releaseInputs() {
        this._touches.clear();
        this._pointeurs.clear();
        this._rapide = false;
        this._bouton = -1;
        this.elan.set(0, 0, 0);
    }

    _addListeners() {
        const { canvas } = this;
        this._fin = new AbortController();
        const listen = (cible, type, f, o = {}) => cible.addEventListener(type, f, { signal: this._fin.signal, ...o });
        const local = (e) => {
            const r = canvas.getBoundingClientRect();
            return [e.clientX - r.left, e.clientY - r.top];
        };

        listen(canvas, 'contextmenu', (e) => e.preventDefault());
        // Middle click: no browser autoscroll.
        listen(canvas, 'mousedown', (e) => e.button === 1 && e.preventDefault());

        listen(canvas, 'pointerdown', (e) => {
            if (!this._actif) return;
            // Decor list still focused: take the keyboard away from it.
            if (document.activeElement !== document.body) document.activeElement?.blur();
            if (this._pointeurs.size === 0) {
                this._glisse = 0;
                this._plusieurs = false;
                this._bouton = e.pointerType === 'touch' ? 0 : e.button;
            }
            this._pointeurs.set(e.pointerId, { x: e.clientX, y: e.clientY });
            this._plusieurs ||= this._pointeurs.size > 1;
            canvas.setPointerCapture(e.pointerId);
            this.onGesture?.();
        });
        listen(canvas, 'pointermove', (e) => {
            const p = this._pointeurs.get(e.pointerId);
            if (!p || !this._actif) return;
            const dx = e.clientX - p.x;
            const dy = e.clientY - p.y;
            const avant = this._pinchDistance();
            p.x = e.clientX;
            p.y = e.clientY;
            const debut = this._glisse < SEUIL_CLIC;
            this._glisse += Math.abs(dx) + Math.abs(dy);
            if (this._glisse < SEUIL_CLIC) return;
            if (debut) this._stopTransition();
            const tactile = e.pointerType === 'touch';
            if (this._pointeurs.size > 1) {
                // Two fingers: each one counts for half of the common movement.
                const n = this._pointeurs.size;
                this._pan(dx / n, dy / n);
                const apres = this._pinchDistance();
                if (avant > 1 && apres > 1) this._dolly((apres - avant) * 0.008, avant / apres);
            } else if (this._plusieurs) {
                // Finger left after a two-finger gesture: ignored, avoids a jump of the view.
            } else if (this._bouton === 0) {
                this._rotate(dx, dy, tactile);
            } else {
                this._pan(dx, dy);
            }
        });
        const onPointerEnd = (e) => {
            if (!this._pointeurs.delete(e.pointerId) || this._pointeurs.size > 0) return;
            const clic = e.type === 'pointerup' && this._bouton === 0 && !this._plusieurs && this._glisse < SEUIL_CLIC;
            this._bouton = -1;
            if (clic && this._actif) this._handleClick(...local(e));
        };
        listen(canvas, 'pointerup', onPointerEnd);
        listen(canvas, 'pointercancel', onPointerEnd);

        listen(canvas, 'wheel', (e) => {
            e.preventDefault();
            if (!this._actif) return;
            this._stopTransition();
            // Units: pixels, lines or pages; touchpad pinch reported through ctrlKey.
            const u = e.deltaY * [1, 33, 300][e.deltaMode] * (e.ctrlKey ? 6 : 1);
            const d = pc.math.clamp(u, -300, 300);
            this._dolly(-d * PAS_MOLETTE, Math.exp(d * ZOOM_MOLETTE));
            this.onGesture?.();
        }, { passive: false });

        listen(window, 'keydown', (e) => {
            this._rapide = e.shiftKey;
            if (!this._actif || e.ctrlKey || e.metaKey || e.altKey || !(e.code in TOUCHES)) return;
            // Arrows left to the focused slider; the whole keyboard to the decor list.
            if (e.target.closest?.(e.code.startsWith('Arrow') ? 'input, select' : 'select')) return;
            e.preventDefault();
            this._touches.add(e.code);
            this.onGesture?.();
        });
        listen(window, 'keyup', (e) => {
            this._rapide = e.shiftKey;
            this._touches.delete(e.code);
            // macOS: letter key releases not reported while Cmd is held.
            if (e.key === 'Meta') this._touches.clear();
        });
        listen(window, 'blur', () => this._releaseInputs());
    }

    /** Distance between the first two fingers (px). */
    _pinchDistance() {
        const [a, b] = this._pointeurs.values();
        return b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
    }
}

/** Label of the movement keys for the keyboard layout: ZQSD, WASD… */
export const movementKeysLabel = async () => {
    try {
        const carte = await navigator.keyboard.getLayoutMap();
        return ['KeyW', 'KeyA', 'KeyS', 'KeyD'].map((c) => (carte.get(c) ?? '').toUpperCase()).join('') || 'ZQSD';
    } catch {
        // Unknown layout (Firefox, Safari): page in French, AZERTY keyboard assumed.
        return 'ZQSD';
    }
};
