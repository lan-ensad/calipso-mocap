"""Animation retouching tools for the mannequin (Blender 5.3).

Two uses:

- in Blender, workfile blender/animation/<take>.blend: this module is embedded there
  as the text "outils_retouche.py". Running it (text editor, "Run Script" button, or
  script auto-execution when the file opens) adds the "CALIPSO" tab to the sidebar
  (N key) of the 3D viewport;
- from the command line: imported by retarget_bvh_to_mpfb.py (nettoyage_auto layer)
  and export_animation.py (ground contact measurements).

Animation stack of the mannequin_rig armature (NLA editor, bottom to top):

    track "mocap"           action <take>_mocap       Replace   solver, locked
    track "nettoyage_auto"  action <take>_auto        Combine   ground + locked feet
    active action           <take>_retouches          Combine   manual retouches

In Combine mode, the rotations (quaternions) of a layer are multiplied on the right
of those below (result = below x layer) and locations are added: a layer holds only
corrections, the mocap stays intact underneath.

The operations (snap to the ground, lock the feet) write per-frame keys into a given
layer over the processed range, with a blend of a few frames at the edges; other
frames and other layers are left untouched.
"""

import math

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix, Vector

RIG_NAME = "mannequin_rig"
TRACK_MOCAP = "mocap"
TRACK_AUTO = "nettoyage_auto"
SIDES = ("l", "r")
SIDE_LABEL = {"l": "gauche", "r": "droit"}
LEG = {s: (f"thigh_{s}", f"calf_{s}", f"foot_{s}") for s in SIDES}
# Minimum knee flexion enforced by foot locking (degrees, 0 = straight leg):
# without it, a body moving away from the locked foot straightens the leg fully, then the
# knee folds abruptly at the end of the stance.
KNEE_MIN_DEG = 15.0
# Frame rate at which frame-count durations were tuned (CALIPSO session): see rescale_frames().
FPS_REF = 25.0
# Neutral value of a layer in Combine mode (no correction) and tolerance per property.
NEUTRAL = {"rotation_quaternion": (1.0, 0.0, 0.0, 0.0), "location": (0.0, 0.0, 0.0),
           "rotation_euler": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)}
NEUTRAL_EPS = {"rotation_quaternion": 2e-4, "location": 5e-5, "rotation_euler": 3e-4, "scale": 2e-4}
# Correction below which an operation writes nothing (degrees, metres).
MIN_CHANGE_DEG = 0.1
MIN_CHANGE_M = 0.001


# ---------------------------------------------------------------------------
# Scene and animation stack
# ---------------------------------------------------------------------------

def find_mannequin(scene=None):
    """mannequin_rig armature of the scene and the mesh it deforms."""
    scene = scene or bpy.context.scene
    rig = next((o for o in scene.objects
                if o.type == "ARMATURE" and o.name.split(".")[0] == RIG_NAME), None)
    if rig is None:
        raise RuntimeError(f"squelette {RIG_NAME} introuvable dans la scène")
    mesh = next((o for o in scene.objects if o.type == "MESH" and o.parent == rig), None)
    if mesh is None:
        raise RuntimeError(f"maillage enfant de {rig.name} introuvable")
    return rig, mesh


def slot_for(rig, action):
    """Action slot used by the armature, created if needed."""
    ad = rig.animation_data
    if ad is not None:
        if ad.action == action and ad.action_slot is not None:
            return ad.action_slot
        for track in ad.nla_tracks:
            for strip in track.strips:
                if strip.action == action and strip.action_slot is not None:
                    return strip.action_slot
    for slot in action.slots:
        if slot.target_id_type == "OBJECT":
            return slot
    return action.slots.new(id_type="OBJECT", name=rig.name)


def channelbag(rig, action):
    return anim_utils.action_ensure_channelbag_for_slot(action, slot_for(rig, action))


def clear_action(rig, action):
    """Empty the curves of an action (the data-block, referenced by the NLA, remains)."""
    bag = channelbag(rig, action)
    for fc in list(bag.fcurves):
        bag.fcurves.remove(fc)


def track_of(rig, action):
    ad = rig.animation_data
    for track in ad.nla_tracks:
        if any(strip.action == action for strip in track.strips):
            return track
    return None


class Layers:
    """Enable or mute layers for the duration of a computation; state restored on exit.

    auto: nettoyage_auto track enabled; retouches: active action (influence 1 or 0);
    mute: action whose layer is muted (takes precedence over the other two).
    """

    def __init__(self, rig, auto=None, retouches=None, mute=None):
        self.rig, self.auto, self.retouches, self.mute = rig, auto, retouches, mute

    def __enter__(self):
        ad = self.rig.animation_data
        self.saved_inf = ad.action_influence
        self.saved_mute = {t.name: t.mute for t in ad.nla_tracks}
        auto = ad.nla_tracks.get(TRACK_AUTO)
        if auto is not None and self.auto is not None:
            auto.mute = not self.auto
        if self.retouches is not None:
            ad.action_influence = 1.0 if self.retouches else 0.0
        if self.mute is not None:
            if ad.action == self.mute:
                ad.action_influence = 0.0
            else:
                tr = track_of(self.rig, self.mute)
                if tr is not None:
                    tr.mute = True
        return self

    def __exit__(self, *exc):
        ad = self.rig.animation_data
        ad.action_influence = self.saved_inf
        for t in ad.nla_tracks:
            if t.name in self.saved_mute:
                t.mute = self.saved_mute[t.name]
        return False


def rescale_frames(n, fps):
    """Duration of n frames at 25 fps, as frames at the fps rate: same duration in seconds."""
    return max(1, int(round(n * fps / FPS_REF)))


def goto(f):
    bpy.context.scene.frame_set(int(f))


def scene_range(f0=None, f1=None):
    sc = bpy.context.scene
    lo, hi = sc.frame_start, sc.frame_end
    if sc.use_preview_range and f0 is None:
        lo, hi = sc.frame_preview_start, sc.frame_preview_end
    f0 = lo if f0 is None else max(int(f0), sc.frame_start)
    f1 = hi if f1 is None else min(int(f1), sc.frame_end)
    return f0, f1


# ---------------------------------------------------------------------------
# Measurements on the deformed mesh
# ---------------------------------------------------------------------------

def evaluated_coords(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    mw = np.array(ob.matrix_world)
    return co @ mw[:3, :3].T + mw[:3, 3]


def sole_indices(rig, mesh, height=0.02):
    """Sole vertices (z < 2 cm at rest) of the evaluated mesh, per side; rest height."""
    co = rest_coords(rig, mesh)
    sole = co[:, 2] < height
    soles = {"l": np.where(sole & (co[:, 0] > 0))[0], "r": np.where(sole & (co[:, 0] < 0))[0]}
    return soles, float(co[:, 2].max() - co[:, 2].min()), len(co)


# Torso: bones whose nearest vertices form the torso, plus the top of the thighs
# (buttocks) above this rest height. Arms excluded: with the body lying down, the elbow of the
# mannequin goes lower than the back (5 cm difference on trial2) and would set the torso too high.
TORSO_BONES = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r")
BUTTOCK_MIN_Z = 0.68


def torso_indices(rig, mesh, bones=TORSO_BONES):
    """Torso, head and buttock vertices of the evaluated mesh (bones: bones kept): nearest
    deform bone at rest (head-tail segment). The evaluated mesh (modifiers) does not
    necessarily have the vertices of the base mesh: its vertex groups are not
    usable."""
    co = rest_coords(rig, mesh)
    mw = rig.matrix_world
    segs = [(b.name, np.array(mw @ b.head_local), np.array(mw @ b.tail_local)) for b in rig.data.bones if b.use_deform]
    dist = np.empty((len(co), len(segs)))
    for j, (_n, a, b) in enumerate(segs):
        ab = b - a
        t = np.clip(((co - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
        dist[:, j] = np.linalg.norm(co - (a + t[:, None] * ab), axis=1)
    near = np.array([segs[j][0] for j in dist.argmin(axis=1)])
    thigh = (near == "thigh_l") | (near == "thigh_r")
    return np.where(np.isin(near, bones) | (thigh & (co[:, 2] > BUTTOCK_MIN_Z)))[0]


def rest_coords(rig, mesh):
    """Vertices of the evaluated mesh, armature in rest pose (animation stack disabled)."""
    ad = rig.animation_data
    saved = None
    if ad is not None:
        saved = (ad.use_nla, ad.action, ad.action_slot)
        ad.use_nla = False
        ad.action = None
    basis = {pb.name: pb.matrix_basis.copy() for pb in rig.pose.bones}
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    co = evaluated_coords(mesh)
    for pb in rig.pose.bones:
        pb.matrix_basis = basis[pb.name]
    if saved is not None:
        ad.use_nla = saved[0]
        ad.action = saved[1]
        if saved[1] is not None and saved[2] is not None:
            ad.action_slot = saved[2]
    bpy.context.view_layer.update()
    return co


def measure(mesh, soles, frames, fps, regions=None):
    """Lowest point of each sole, horizontal centre of the soles, horizontal speed of
    that centre and lowest point of the body, frame by frame; regions (name -> vertex
    indices): additionally, lowest point of each region."""
    n = len(frames)
    low = {s: np.zeros(n) for s in SIDES}
    cen = {s: np.zeros((n, 2)) for s in SIDES}
    body_min = np.zeros(n)
    reg = {k: np.zeros(n) for k in (regions or {})}
    for i, f in enumerate(frames):
        goto(f)
        co = evaluated_coords(mesh)
        body_min[i] = co[:, 2].min()
        for s in SIDES:
            c = co[soles[s]]
            low[s][i] = c[:, 2].min()
            cen[s][i] = c[:, :2].mean(axis=0)
        for k, ids in (regions or {}).items():
            reg[k][i] = co[ids, 2].min()
    speed = {s: (np.linalg.norm(np.gradient(cen[s], axis=0), axis=1) * fps if n > 1 else np.zeros(n))
             for s in SIDES}
    return {"low": low, "cen": cen, "speed": speed, "body_min": body_min, "regions": reg}


def stats(a):
    a = np.asarray(a, dtype=float)
    if a.size == 0:
        return None
    return {"min": round(float(a.min()), 4), "median": round(float(np.median(a)), 4),
            "p95": round(float(np.percentile(a, 95)), 4), "max": round(float(a.max()), 4)}


def frame_ranges(mask, offset=0):
    """Frame ranges [start, end] where mask is true."""
    out, start = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append([start + offset, i - 1 + offset])
            start = None
    return out


def contact_report(m, stance, fps, src_speed=None, thr=0.02):
    """Ground contact report (stance: stance frames of the source)."""
    low, speed, body_min = m["low"], m["speed"], m["body_min"]
    sole_min = np.minimum(low["l"], low["r"])
    sel = sole_min[stance]
    rep = {
        "stance_frames": int(stance.sum()),
        "flight_frames": int((~stance).sum()),
        "flight_ranges": frame_ranges(~stance),
        "lowest_sole_stance_m": stats(sel),
        "stance_within_1cm_pct": round(100.0 * float(np.mean(np.abs(sel) <= 0.01)), 1),
        "stance_within_2cm_pct": round(100.0 * float(np.mean(np.abs(sel) <= 0.02)), 1),
        "lowest_sole_all_m": stats(sole_min),
        "lowest_sole_flight_max_m": round(float(sole_min[~stance].max()), 4) if (~stance).any() else None,
        "body_min_m": stats(body_min),
        "penetration_ranges_body_below_minus_1cm": frame_ranges(body_min < -0.01),
        "penetration_ranges_sole_below_minus_1cm": frame_ranges(sole_min < -0.01),
        "slip_contact_threshold_m": thr,
        "slip": {},
    }
    for s in SIDES:
        c = low[s] < thr  # foot planted: sole less than 2 cm above the ground
        sp = speed[s][c]
        entry = {"contact_frames": int(c.sum()),
                 "speed_m_s": stats(sp) if c.any() else None,
                 "slide_distance_m": round(float(sp.sum() / fps), 4) if c.any() else 0.0}
        if src_speed is not None:
            ss = src_speed[s][c]
            entry["source_speed_m_s"] = stats(ss) if c.any() else None
            entry["source_slide_distance_m"] = round(float(ss.sum() / fps), 4) if c.any() else 0.0
        rep["slip"][s] = entry
    return rep


# ---------------------------------------------------------------------------
# Pose: matrices and local bases
# ---------------------------------------------------------------------------

def pose_mats(rig):
    """Evaluated pose matrices (armature space) of all bones, at the current frame."""
    return {pb.name: pb.matrix.copy() for pb in rig.pose.bones}


def basis_from_pose(rig, P, names):
    """Pose bases (local rest space) of the bones in names, from pose matrices P."""
    bones = rig.data.bones
    out = {}
    for n in names:
        b = bones[n]
        if b.parent is None:
            base = b.matrix_local
        else:
            base = P[b.parent.name] @ b.parent.matrix_local.inverted() @ b.matrix_local
        out[n] = base.inverted() @ P[n]
    return out


def two_bone_ik(root, target, l1, l2, bend_dir):
    """Analytic 2-bone IK: position of the middle joint, reached end point, clamping."""
    v = target - root
    d = v.length
    dmax = (l1 + l2) * 0.9995
    dmin = abs(l1 - l2) + 1e-4
    clamped = d > dmax or d < dmin
    d = min(max(d, dmin), dmax)
    u = v.normalized()
    a = (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    return root + u * a + bend_dir * h, root + u * d, clamped


def ramp_weights(frames, a, b, blend):
    """Weight 1 on [a, b], smoothed ramp (smoothstep) over blend frames on each side, 0 beyond."""
    w = np.zeros(len(frames))
    for i, f in enumerate(frames):
        if a <= f <= b:
            w[i] = 1.0
        else:
            dist = (a - f) if f < a else (f - b)
            t = max(0.0, 1.0 - dist / (blend + 1.0))
            w[i] = t * t * (3.0 - 2.0 * t)
    return w


def smooth(values, sigma):
    if sigma <= 0 or len(values) < 3:
        return np.asarray(values, dtype=float)
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(np.asarray(values, dtype=float), r, mode="edge"), k, mode="valid")


def write_keys(rig, action, path, index, group, frames, values):
    """Per-frame keys (replacement) in the action, linear interpolation."""
    bag = channelbag(rig, action)
    fc = bag.fcurves.find(path, index=index)
    if fc is None:
        fc = bag.fcurves.new(path, index=index, group_name=group)
    kps = fc.keyframe_points
    for f, v in zip(frames, values):
        kps.insert(float(f), float(v), options={"FAST"})  # REPLACE: replace only, add nothing
    fc.update()
    lo, hi = float(min(frames)) - 0.5, float(max(frames)) + 0.5
    for k in kps:
        if lo <= k.co.x <= hi:
            k.interpolation = "LINEAR"
    return fc


def curve_value(rig, action, path, index, f, default):
    bag = channelbag(rig, action)
    fc = bag.fcurves.find(path, index=index)
    return fc.evaluate(f) if fc is not None else default


def ensure_quaternion(rig, names):
    for n in names:
        rig.pose.bones[n].rotation_mode = "QUATERNION"


def _bone_prop(fc):
    """(bone, property) of a pose curve, (None, None) otherwise."""
    if not fc.data_path.startswith('pose.bones["'):
        return None, None
    return fc.data_path.split('"')[1], fc.data_path.rsplit(".", 1)[-1]


def layer_summary(rig, action):
    """Animated bones and key count of a layer (read-only: usable in a panel)."""
    ad = rig.animation_data
    slot = ad.action_slot if ad is not None and ad.action == action else None
    bones, keys = set(), 0
    for layer in action.layers:
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", ()):
                if slot is not None and bag.slot != slot:
                    continue
                for fc in bag.fcurves:
                    bones.add(_bone_prop(fc)[0])
                    keys += len(fc.keyframe_points)
    return len(bones - {None}), keys


def prune_neutral(rig, action, bones=None):
    """Remove keys without effect from a layer, without changing the result.

    A neutral key (zero rotation, zero offset) surrounded by neutral keys, with linear
    or constant interpolation, carries no correction: removing it leaves the curve
    identical. A fully neutral property loses its curves (all four components of a
    quaternion together: NLA combination requires all of them).
    """
    bag = channelbag(rig, action)
    groups = {}
    for fc in bag.fcurves:
        bone, prop = _bone_prop(fc)
        if prop in NEUTRAL and fc.array_index < len(NEUTRAL[prop]) and (bones is None or bone in bones):
            groups.setdefault((bone, prop), []).append(fc)
    keys = curves = 0
    for (bone, prop), fcs in groups.items():
        eps = NEUTRAL_EPS[prop]

        def neutral(fc, v):
            return abs(v - NEUTRAL[prop][fc.array_index]) <= eps

        if all(neutral(fc, k.co.y) for fc in fcs for k in fc.keyframe_points):
            for fc in fcs:
                keys += len(fc.keyframe_points)
                curves += 1
                bag.fcurves.remove(fc)
            continue
        for fc in fcs:
            kps = fc.keyframe_points
            vals = [(neutral(fc, k.co.y), k.interpolation in ("LINEAR", "CONSTANT")) for k in kps]
            n = len(vals)
            edges = fc.extrapolation == "CONSTANT"
            drop = []
            for i, (neu, lin) in enumerate(vals):
                if not neu:
                    continue
                if i == 0:
                    ok = edges and n > 1 and vals[1][0]
                elif i == n - 1:
                    ok = edges and vals[i - 1][0]
                else:
                    ok = vals[i - 1][0] and vals[i + 1][0] and vals[i - 1][1] and lin
                if ok:
                    drop.append(i)
            if len(drop) == n:
                drop = drop[1:]
            for i in reversed(drop):
                kps.remove(kps[i], fast=True)
            fc.update()
            keys += len(drop)
    return {"keys_removed": keys, "curves_removed": curves}


def quat_angle_deg(a, b):
    """Angle (degrees) between two rotations given as quaternions (w, x, y, z)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d = abs(float(np.dot(a / np.linalg.norm(a), b / np.linalg.norm(b))))
    return math.degrees(2.0 * math.acos(min(1.0, d)))


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------

def ground(rig, mesh, action, f0, f1, mode="semelles", blend=3, sigma=1.0, soles=None, tol=0.002,
           flight=None):
    """Snap the mannequin vertically to the ground (pelvis location) in the action layer.

    mode "semelles": the lowest sole is set at z = 0 on each frame of [f0, f1] where the
    feet carry the body; flight (m): frames where the lowest sole is higher (jumps) keep
    their height; likewise for frames where another body part is lower than the soles
    (knee, hand, sitting): the correction there is interpolated between the neighbouring
    supports. The body is never lowered below the ground;
    mode "corps": raise only the frames where a point of the body goes below the
    ground (by more than tol), by the penetration depth (body lying or sitting).
    """
    if soles is None:
        soles = sole_indices(rig, mesh)[0]
    both = np.concatenate([soles["l"], soles["r"]])
    sc = bpy.context.scene
    lo, hi = max(sc.frame_start, f0 - blend - 1), min(sc.frame_end, f1 + blend + 1)
    frames = list(range(lo, hi + 1))
    z_sole, z_body = np.zeros(len(frames)), np.zeros(len(frames))
    for i, f in enumerate(frames):
        goto(f)
        co = evaluated_coords(mesh)
        z_sole[i], z_body[i] = co[both, 2].min(), co[:, 2].min()
    in_range = np.array([f0 <= f <= f1 for f in frames])
    airborne = np.zeros(len(frames), dtype=bool)
    support = np.zeros(len(frames), dtype=bool)
    if mode == "semelles":
        need = -z_sole
        if flight is not None:
            airborne = z_sole > flight
        # Support on another body part (knee, hand, sitting, lying): soles
        # left in the air, otherwise grounding them would push the rest of the body into the ground.
        support = z_body < z_sole - 0.01
    else:
        need = np.where(z_body < -tol, -z_body, 0.0)
    inside = in_range & ~airborne & ~support
    if not inside.any():
        return {"frames": [f0, f1], "applied": False, "dz_max_m": 0.0,
                "airborne_frames": int((airborne & in_range).sum()), "support_frames": int((support & in_range).sum())}
    # Edges: value of the first / last frame of the range, faded by the ramp.
    idx = np.arange(len(frames))
    need = np.interp(idx, idx[inside], need[inside])
    if mode == "corps":
        # Full correction on the faulty frames, smoothed transition around them (smoothing
        # alone would clip the peaks, a dilation would lift the soles of the neighbouring frames).
        shaped = np.maximum(need, smooth(need, sigma))
    else:
        shaped = smooth(need, sigma)
    dz = shaped * ramp_weights(frames, f0, f1, blend)
    # Never lower the body below the ground (a frame already below the ground is not lowered).
    floor = np.minimum(0.0, -z_body)
    floor_limited = int((dz < floor - 1e-6).sum())
    dz = np.maximum(dz, floor)
    dz_max = float(np.abs(dz).max())
    counts = {"airborne_frames": int((airborne & in_range).sum()), "support_frames": int((support & in_range).sum()),
              "floor_limited_frames": floor_limited}
    if dz_max < MIN_CHANGE_M:
        # Already in place: no key written (the layer stays hand-editable).
        return {"frames": [f0, f1], "mode": mode, "applied": False, "dz_max_m": round(dz_max, 4),
                "changed_frames": [], **counts}
    # Vertical world offset -> local pelvis location (pose basis of the parent).
    goto(f0)
    P = pose_mats(rig)
    pb = rig.data.bones["pelvis"]
    base = P[pb.parent.name] @ pb.parent.matrix_local.inverted() @ pb.matrix_local if pb.parent else pb.matrix_local
    R = (rig.matrix_world.to_3x3().normalized() @ base.to_3x3().normalized()).inverted()
    up = R @ Vector((0.0, 0.0, 1.0))
    path = 'pose.bones["pelvis"].location'
    for i in range(3):
        vals = [curve_value(rig, action, path, i, f, 0.0) + dz[k] * up[i] for k, f in enumerate(frames)]
        write_keys(rig, action, path, i, "pelvis", frames, vals)
    prune_neutral(rig, action, ("pelvis",))
    return {"frames": [f0, f1], "mode": mode, "applied": True, **counts,
            "dz_max_m": round(dz_max, 4),
            "dz_median_inside_m": round(float(np.median(np.abs(dz[inside]))), 4),
            "changed_frames": frame_ranges(np.abs(dz) >= MIN_CHANGE_M, frames[0])}


def detect_plants(low, speed, frames, h_max=0.03, v_max=0.3, min_len=5, gap=2, half=1):
    """Stance phases of a foot: sole less than h_max above the ground and sole centre
    slower than v_max (speed smoothed over 2 half + 1 frames) for at least min_len
    frames; gaps of at most gap frames filled."""
    width = 2 * half + 1
    sp = np.convolve(np.pad(speed, half, mode="edge"), np.ones(width) / width, mode="valid")
    mask = (low < h_max) & (sp < v_max)
    for a, b in frame_ranges(~mask):
        if 0 < a and b < len(mask) - 1 and b - a + 1 <= gap:
            mask[a:b + 1] = True
    return [[frames[a], frames[b]] for a, b in frame_ranges(mask) if b - a + 1 >= min_len]


def lock_feet(rig, mesh, action, f0, f1, sides=SIDES, blend=None, h_max=0.03, v_max=0.3,
              min_len=None, max_shift=0.15, soles=None, fps=None, knee_min=KNEE_MIN_DEG):
    """Lock the feet horizontally over their stance phases (anti-sliding).

    For each foot and each stance phase detected in [f0, f1]: the sole centre is held
    at its median position over the phase. The horizontal offset is transferred to the
    ankle, the leg is solved by analytic 2-bone IK (knee plane preserved), the foot keeps
    its world orientation. The result is written into the action layer as a correction
    (thigh, calf, foot quaternions): layer = below^-1 x wanted.

    Limited reach: the knee stays bent by at least knee_min degrees (or as much as in
    the layers below, if they bend it less). When the body moves too far from the
    locked foot, the foot gives way a little instead of fully straightening the leg and
    then folding it abruptly at the end of the stance.

    A phase whose centre moves more than max_shift away from its median (actual
    displacement, not sliding) is left as is and reported; an already motionless phase
    (correction below MIN_CHANGE_DEG) is not rewritten.

    Default durations, at any frame rate: 0.12 s blend, stance of at least 0.2 s, gaps of
    0.08 s filled, speed smoothed over 0.12 s (3, 5, 2 and 3 frames at 25 fps).
    """
    sc = bpy.context.scene
    fps = fps or sc.render.fps / sc.render.fps_base
    blend = rescale_frames(3, fps) if blend is None else blend
    min_len = rescale_frames(5, fps) if min_len is None else min_len
    gap, half = rescale_frames(2, fps), int(round((3 * fps / FPS_REF - 1) / 2))
    if soles is None:
        soles = sole_indices(rig, mesh)[0]
    names = [n for s in sides for n in LEG[s]]
    ensure_quaternion(rig, names)
    frames = list(range(f0, f1 + 1))
    m = measure(mesh, soles, frames, fps)
    mw = rig.matrix_world
    to_arm = mw.to_3x3().normalized().inverted()
    cos_min = math.cos(math.radians(knee_min))
    report = {"phases": {}, "skipped": {}, "unchanged": {}, "ik_clamped_frames": 0, "knee_limited_frames": 0,
              "knee_min_deg": knee_min, "max_ankle_error_m": 0.0, "max_change_deg": 0.0}
    changed = set()
    for s in sides:
        thigh, calf, foot = LEG[s]
        report["phases"][s], report["skipped"][s], report["unchanged"][s] = [], [], []
        for a, b in detect_plants(m["low"][s], m["speed"][s], frames, h_max, v_max, min_len, gap, half):
            lo, hi = max(sc.frame_start, a - blend - 1), min(sc.frame_end, b + blend + 1)
            win = list(range(lo, hi + 1))
            mm = measure(mesh, soles, win, fps)
            cen = mm["cen"][s]
            inside = np.array([a <= f <= b for f in win])
            lock = np.median(cen[inside], axis=0)
            shift = float(np.linalg.norm(cen[inside] - lock, axis=1).max())
            if shift > max_shift:
                report["skipped"][s].append({"frames": [a, b], "shift_m": round(shift, 3)})
                continue
            idx = np.arange(len(win))
            off = lock - cen
            off = np.stack([np.interp(idx, idx[inside], off[inside, k]) for k in range(2)], axis=1)
            off *= ramp_weights(win, a, b, blend)[:, None]
            quats = {n: [] for n in (thigh, calf, foot)}
            limited = 0
            for i, f in enumerate(win):
                goto(f)
                P = pose_mats(rig)
                with Layers(rig, mute=action):
                    goto(f)
                    P_low = pose_mats(rig)
                goto(f)
                H, K, A = P[thigh].translation, P[calf].translation, P[foot].translation
                l1, l2 = (K - H).length, (A - K).length
                T = A + to_arm @ Vector((off[i, 0], off[i, 1], 0.0))
                # Maximum reach: knee bent by knee_min, or the leg below if straighter.
                d_low = (P_low[foot].translation - P_low[thigh].translation).length
                reach = max(d_low, math.sqrt(l1 * l1 + l2 * l2 + 2.0 * l1 * l2 * cos_min))
                if (T - H).length > reach + 1e-6:
                    # Target pulled back toward the ankle below (carried by the current hip).
                    U = H + (P_low[foot].translation - P_low[thigh].translation)
                    D, w = T - U, U - H
                    qa, qb, qc = D.dot(D), 2.0 * w.dot(D), w.dot(w) - reach * reach
                    t = (-qb + math.sqrt(max(qb * qb - 4.0 * qa * qc, 0.0))) / (2.0 * qa) if qa > 1e-12 else 0.0
                    T = U + D * min(max(t, 0.0), 1.0)
                    limited += 1
                bend = (K - H) - (T - H).normalized() * (K - H).dot((T - H).normalized())
                bend = bend.normalized() if bend.length > 1e-6 else (K - H).normalized()
                K2, E, clamped = two_bone_ik(H, T, l1, l2, bend)
                report["ik_clamped_frames"] += int(clamped)
                report["max_ankle_error_m"] = max(report["max_ankle_error_m"], (E - T).length)
                q1 = (K - H).rotation_difference(K2 - H).to_matrix()
                d2 = q1 @ (A - K)
                q2 = d2.rotation_difference(E - K2).to_matrix()
                Pn = dict(P)
                Pn[thigh] = (q1 @ P[thigh].to_3x3()).to_4x4()
                Pn[thigh].translation = H
                Pn[calf] = (q2 @ q1 @ P[calf].to_3x3()).to_4x4()
                Pn[calf].translation = K2
                Pn[foot] = P[foot].to_3x3().to_4x4()
                Pn[foot].translation = E
                want = basis_from_pose(rig, Pn, (thigh, calf, foot))
                below = basis_from_pose(rig, P_low, (thigh, calf, foot))
                for n in (thigh, calf, foot):
                    q = below[n].to_quaternion().inverted() @ want[n].to_quaternion()
                    q.normalize()
                    prev = quats[n][-1] if quats[n] else None
                    if prev is not None and q.dot(prev) < 0.0:
                        q = -q
                    quats[n].append(q)
            # Difference from the existing layer: nothing is written if the phase is already in place.
            arrs, change = {}, np.zeros(len(win))
            for n, qs in quats.items():
                path = f'pose.bones["{n}"].rotation_quaternion'
                arr = np.array([[q.w, q.x, q.y, q.z] for q in qs])
                old = np.array([[curve_value(rig, action, path, k, f, 1.0 if k == 0 else 0.0) for k in range(4)]
                                for f in win])
                change = np.maximum(change, [quat_angle_deg(x, y) for x, y in zip(arr, old)])
                arrs[n] = arr
            entry = {"frames": [a, b], "shift_m": round(shift, 3), "knee_limited_frames": limited,
                     "max_change_deg": round(float(change.max()), 2)}
            if change.max() < MIN_CHANGE_DEG:
                report["unchanged"][s].append(entry)
                continue
            for n, arr in arrs.items():
                path = f'pose.bones["{n}"].rotation_quaternion'
                # Sign continuity with the layer value just before the range.
                before = [curve_value(rig, action, path, k, win[0] - 1, 1.0 if k == 0 else 0.0) for k in range(4)]
                if np.dot(arr[0], before) < 0.0:
                    arr = -arr
                for k in range(4):
                    write_keys(rig, action, path, k, n, win, arr[:, k])
            changed.update(f for f, c in zip(win, change) if c >= 0.5)
            report["knee_limited_frames"] += limited
            report["max_change_deg"] = max(report["max_change_deg"], round(float(change.max()), 2))
            report["phases"][s].append(entry)
    prune_neutral(rig, action, names)
    report["max_ankle_error_m"] = round(report["max_ankle_error_m"], 4)
    all_frames = range(sc.frame_start, sc.frame_end + 1)
    report["changed_frames"] = frame_ranges([f in changed for f in all_frames], sc.frame_start)
    return report


def plant_counts(report):
    """Stance phases (L, R): corrected, already in place, left (actual displacement)."""
    return tuple({s: len(report.get(key, {}).get(s, [])) for s in SIDES}
                 for key in ("phases", "unchanged", "skipped"))


def plant_summary(report):
    n, u, k = plant_counts(report)
    out = (f"phases corrigées G {n['l']} D {n['r']}, déjà en place G {u['l']} D {u['r']}, "
           f"laissées G {k['l']} D {k['r']}")
    if n["l"] + n["r"]:
        out += (f" ; rotation max {report.get('max_change_deg', 0):.1f}°, genou limité "
                f"{report.get('knee_limited_frames', 0)} images, butée IK {report['ik_clamped_frames']} images")
    return out


def ranges_text(ranges, limit=4):
    """Frame ranges as short text: 73-85, 177-189 (...)."""
    txt = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in ranges[:limit])
    return txt + (" ..." if len(ranges) > limit else "")


# ---------------------------------------------------------------------------
# Planted hand: locked hand, smoothed elbow swivel
# ---------------------------------------------------------------------------

ARM = {s: (f"clavicle_{s}", f"upperarm_{s}", f"lowerarm_{s}", f"hand_{s}") for s in SIDES}
HAND_FLOOR_M = 0.015     # lowest hand joint above the ground (solver: --hand-floor)
FOREARM_TWIST = 0.5      # share of the hand twist carried by the forearm (solver: --forearm-twist)


def _frame(y, h):
    """Right-handed orthonormal frame: columns (y, h, y x h), as in the solver."""
    return Matrix((y, h, y.cross(h))).transposed()


def _ortho(v, axis):
    w = v - axis * v.dot(axis)
    return w.normalized()


def _twist_angle(q, axis):
    """Twist angle (radians) of the quaternion q around axis (unit vector)."""
    if q.w < 0.0:
        q = -q
    return 2.0 * math.atan2(Vector((q.x, q.y, q.z)).dot(axis), q.w)


def _swivel(C, S, E, W, ref):
    """Angle (degrees) of the elbow around the shoulder-wrist axis, in the clavicle frame C."""
    ax = (C.transposed() @ (W - S)).normalized()
    r = _ortho(ref, ax)
    v = _ortho(C.transposed() @ (E - S), ax)
    return math.degrees(math.atan2(r.cross(v).dot(ax), r.dot(v)))


def lock_hand(rig, action, side, f0, f1, blend=None, hand_floor=HAND_FLOOR_M, reach_max=0.995,
              heading=None, fps=None):
    """Planted hand: hand locked on the ground over [f0, f1], elbow swivel smoothed.

    Against the OpenSim IK flips on a hand on the ground: near the Euler singularity of
    the shoulder, or with a straight elbow, the rotation of the arm and the pronation are
    undefined, so the elbow swings around the shoulder-wrist axis and the hand spins.
    Over [f0 - blend - 1, f1 + blend + 1], as changes of the current pose (none at the edges):

    - hand: held at its median horizontal position over [f0, f1], palm toward the ground,
      fingers pointing away from the pelvis (or toward heading, degrees, armature space),
      wrist lowered until the lowest hand joint is at hand_floor. Out of reach (shoulder
      too high for the arm): wrist at reach_max of the arm length, hand pitched fingers
      down until the fingertips touch the ground;
    - elbow: swivel (rotation around the shoulder-wrist axis, clavicle frame) turning at a
      constant rate over [f0, f1], between its values at the edges of the range; the
      whole arm turns around that axis, then reaches the wrist target by minimal rotations;
    - forearm: share FOREARM_TWIST of the change of hand twist, as in the solver.

    Blend of `blend` frames at the edges. Written into the action layer as a correction:
    layer = below^-1 x wanted (upperarm, lowerarm, hand quaternions).
    """
    sc = bpy.context.scene
    fps = fps or sc.render.fps / sc.render.fps_base
    blend = rescale_frames(3, fps) if blend is None else blend
    clav, upper, lower, hand = ARM[side]
    names = (upper, lower, hand)
    ensure_quaternion(rig, names)
    bones = rig.data.bones
    B_hand = bones[hand].matrix_local.to_3x3().normalized()
    # Distal (wrist -> middle finger) and radial (pinky -> index) axes of the hand at rest.
    d_t = (bones[f"middle_01_{side}"].head_local - bones[hand].head_local).normalized()
    a_t = _ortho(bones[f"index_01_{side}"].head_local - bones[f"pinky_01_{side}"].head_local, d_t)

    # One more frame on each side: ramp_weights reaches 0 at blend + 1 frames from [f0, f1].
    lo, hi = max(sc.frame_start, f0 - blend - 1), min(sc.frame_end, f1 + blend + 1)
    win = list(range(lo, hi + 1))
    P, P_low = {}, {}
    for f in win:
        goto(f)
        P[f] = pose_mats(rig)
        with Layers(rig, mute=action):
            goto(f)
            P_low[f] = pose_mats(rig)
    goto(lo)

    # Hand joints and fingertips in the frame of the hand bone (current finger flexion).
    inv = P[lo][hand].inverted()
    pts = [Vector((0.0, 0.0, 0.0))]
    for b in bones[hand].children_recursive:
        m = P[lo][b.name]
        pts += [(inv @ m.translation), (inv @ (m @ Vector((0.0, b.length, 0.0))))]

    def lowest(R):
        return min((R @ p).z for p in pts)

    # Lock: median wrist position, heading away from the pelvis, palm down.
    core = [f for f in win if f0 <= f <= f1]
    lock = Vector(np.median([list(P[f][hand].translation) for f in core], axis=0))
    if heading is None:
        pel = Vector(np.mean([list(P[f]["pelvis"].translation) for f in core], axis=0))
        d = Vector((lock.x - pel.x, lock.y - pel.y, 0.0)).normalized()
    else:
        d = Vector((math.cos(math.radians(heading)), math.sin(math.radians(heading)), 0.0))
    up = Vector((0.0, 0.0, 1.0))
    a = up.cross(d) if side == "r" else d.cross(up)
    H_flat = _frame(d, a) @ _frame(d_t, a_t).transposed() @ B_hand
    pitch_axis = d.cross(-up).normalized()
    z_flat = hand_floor - lowest(H_flat)

    # Swivel of the current pose, unwrapped; constant rate over the range (shortest turn).
    C0 = P[lo][clav].to_3x3().normalized()
    ref = (C0.transposed() @ (P[lo][hand].translation - P[lo][upper].translation)).normalized().orthogonal()
    phi, prev = {}, None
    for f in win:
        Pf = P[f]
        v = _swivel(Pf[clav].to_3x3().normalized(), Pf[upper].translation, Pf[lower].translation,
                    Pf[hand].translation, ref)
        if prev is not None:
            v += 360.0 * round((prev - v) / 360.0)
        phi[f] = prev = v
    n_seg = hi - lo
    p0, p1 = phi[lo], phi[hi] - 360.0 * round((phi[hi] - phi[lo]) / 360.0)
    weights = ramp_weights(win, f0, f1, blend)

    report = {"side": side, "frames": [f0, f1], "range": [lo, hi], "lock_m": [round(x, 3) for x in lock],
              "heading_deg": round(math.degrees(math.atan2(d.y, d.x)), 1), "pitched_frames": 0,
              "max_pitch_deg": 0.0, "hovering_frames": 0, "ik_clamped_frames": 0,
              "max_swivel_change_deg": 0.0, "max_change_deg": 0.0, "max_wrist_error_m": 0.0}
    geo, prev_tau = [], None
    for i, f in enumerate(win):
        Pf, w = P[f], float(weights[i])
        S, E, W = Pf[upper].translation, Pf[lower].translation, Pf[hand].translation
        Ho = Pf[hand].to_3x3().normalized()
        # Hand target: flat on the ground, or pitched when the ground is out of reach.
        T, H_t = Vector((lock.x, lock.y, z_flat)), H_flat
        r = reach_max * ((E - S).length + (W - E).length)
        if (T - S).length > r:
            dxy = math.hypot(T.x - S.x, T.y - S.y)
            T = (Vector((T.x, T.y, S.z - math.sqrt(r * r - dxy * dxy))) if dxy < r
                 else S + (T - S).normalized() * r)
            if T.z + lowest(H_flat) > hand_floor:
                t_above, t_below = 0.0, math.radians(80.0)  # pitch: hand above / touching the ground
                for _ in range(30):
                    mid = 0.5 * (t_above + t_below)
                    if T.z + lowest(Matrix.Rotation(mid, 3, pitch_axis) @ H_flat) > hand_floor:
                        t_above = mid
                    else:
                        t_below = mid
                H_t = Matrix.Rotation(t_below, 3, pitch_axis) @ H_flat
                if w > 0.5:
                    report["pitched_frames"] += 1
                    report["max_pitch_deg"] = max(report["max_pitch_deg"], round(math.degrees(t_below), 1))
                    if T.z + lowest(H_t) > hand_floor + 0.005:
                        report["hovering_frames"] += 1
        Tw = W.lerp(T, w)
        Hw = Ho.to_quaternion().slerp(H_t.to_quaternion(), w).to_matrix()
        # Blends: wrist raised if a hand joint goes below hand_floor (hand turning near the ground).
        if w < 1.0:
            Tw.z = max(Tw.z, min(W.z, hand_floor - lowest(Hw)))
        # Elbow: whole arm turned around the shoulder-wrist axis by the swivel change.
        lin = p0 + (p1 - p0) * ((f - lo) / n_seg if n_seg else 0.0)
        dphi = (w * (lin - phi[f]) + 180.0) % 360.0 - 180.0
        report["max_swivel_change_deg"] = max(report["max_swivel_change_deg"], round(abs(dphi), 1))
        R_sw = Matrix.Rotation(math.radians(dphi), 3, (W - S).normalized())
        # Arm carried from the shoulder-wrist axis to the shoulder-target axis by a minimal
        # rotation (elbow plane transported, not projected: stable with a straight arm).
        R_ax = (W - S).rotation_difference(Tw - S).to_matrix() @ R_sw
        E1 = S + R_ax @ (E - S)
        # Wrist toward its target: elbow flexion only (2-bone IK in the carried plane).
        l1, l2 = (E - S).length, (W - E).length
        u = (Tw - S).normalized()
        bend = (E1 - S) - u * (E1 - S).dot(u)
        bend = bend.normalized() if bend.length > 1e-6 else (E1 - S).normalized()
        E2, end, clamped = two_bone_ik(S, Tw, l1, l2, bend)
        report["ik_clamped_frames"] += int(clamped)
        q1 = (E1 - S).rotation_difference(E2 - S).to_matrix() @ R_ax
        q2 = (q1 @ (W - E)).rotation_difference(end - E2).to_matrix() @ q1
        U = q1 @ Pf[upper].to_3x3().normalized()
        L = q2 @ Pf[lower].to_3x3().normalized()
        # Change of hand twist around the forearm, against the hand carried rigidly (unwrapped).
        y2 = (end - E2).normalized()
        tau = _twist_angle((Hw @ (q2 @ Ho).transposed()).to_quaternion(), y2)
        if prev_tau is not None:
            tau += 2.0 * math.pi * round((prev_tau - tau) / (2.0 * math.pi))
        prev_tau = tau
        geo.append((f, S, U, L, E2, end, Hw, y2, tau))

    # Edges: no change (tau = 0 modulo 2 pi). A full turn of the hand accumulated by the source
    # over the range is unwound by the forearm over the range.
    tau_hi = geo[-1][8]
    report["forearm_unwound_deg"] = round(math.degrees(tau_hi * FOREARM_TWIST), 1)
    quats = {n: [] for n in names}
    targets = {}
    for i, (f, S, U, L, E2, end, Hw, y2, tau) in enumerate(geo):
        t = i / (len(geo) - 1) if len(geo) > 1 else 0.0
        L = Matrix.Rotation((tau - tau_hi * t) * FOREARM_TWIST, 3, y2) @ L
        Pn = dict(P[f])
        Pn[upper], Pn[lower], Pn[hand] = U.to_4x4(), L.to_4x4(), Hw.to_4x4()
        Pn[upper].translation, Pn[lower].translation, Pn[hand].translation = S, E2, end
        targets[f] = end
        want = basis_from_pose(rig, Pn, names)
        below = basis_from_pose(rig, P_low[f], names)
        for n in names:
            q = below[n].to_quaternion().inverted() @ want[n].to_quaternion()
            q.normalize()
            if quats[n] and q.dot(quats[n][-1]) < 0.0:
                q = -q
            quats[n].append(q)
    for n, qs in quats.items():
        path = f'pose.bones["{n}"].rotation_quaternion'
        arr = np.array([[q.w, q.x, q.y, q.z] for q in qs])
        old = np.array([[curve_value(rig, action, path, k, f, 1.0 if k == 0 else 0.0) for k in range(4)]
                        for f in win])
        report["max_change_deg"] = max(report["max_change_deg"],
                                       round(max(quat_angle_deg(x, y) for x, y in zip(arr, old)), 1))
        before = [curve_value(rig, action, path, k, lo - 1, 1.0 if k == 0 else 0.0) for k in range(4)]
        if np.dot(arr[0], before) < 0.0:
            arr = -arr
        for k in range(4):
            write_keys(rig, action, path, k, n, win, arr[:, k])
    prune_neutral(rig, action, names)
    # Check: evaluated stack against the wrist targets; layer at the edges of the range.
    for f, end in targets.items():
        goto(f)
        report["max_wrist_error_m"] = max(report["max_wrist_error_m"],
                                          round((rig.pose.bones[hand].head - end).length, 4))
    report["edge_layer_deg"] = round(max(
        quat_angle_deg([curve_value(rig, action, f'pose.bones["{n}"].rotation_quaternion', k, f,
                                    1.0 if k == 0 else 0.0) for k in range(4)], (1.0, 0.0, 0.0, 0.0))
        for n in names for f in (lo, hi)), 2)
    return report


# ---------------------------------------------------------------------------
# Interface (CALIPSO tab of the 3D viewport sidebar)
# ---------------------------------------------------------------------------

def _context_target(context):
    rig, mesh = find_mannequin(context.scene)
    ad = rig.animation_data
    if ad is None or ad.action is None:
        raise RuntimeError("aucune action active sur mannequin_rig : couche de retouches absente")
    return rig, mesh, ad.action


def _range(context):
    return scene_range()


class CALIPSO_PG_reglages(bpy.types.PropertyGroup):
    fondu: bpy.props.IntProperty(name="Fondu (images)", default=3, min=0, max=25,
                                 description="Images de transition de part et d'autre de la plage")
    lissage: bpy.props.FloatProperty(name="Lissage (images)", default=1.0, min=0.0, max=10.0,
                                     description="Écart type du lissage gaussien des corrections")
    hauteur: bpy.props.FloatProperty(name="Hauteur d'appui (m)", default=0.03, min=0.005, max=0.2, precision=3,
                                     description="Semelle à moins de cette hauteur : pied posé")
    vitesse: bpy.props.FloatProperty(name="Vitesse d'appui (m/s)", default=0.3, min=0.02, max=2.0,
                                     description="Centre de semelle plus lent : pied posé")
    ecart_max: bpy.props.FloatProperty(name="Écart max (m)", default=0.15, min=0.0, max=1.0,
                                       description="Phase laissée telle quelle si le pied s'écarte plus de sa position médiane")
    envols: bpy.props.BoolProperty(name="Ignorer les envols", default=True,
                                   description="Semelles au sol : laisser en l'air les images de saut")
    hauteur_envol: bpy.props.FloatProperty(name="Envol au-delà de (m)", default=0.04, min=0.01, max=1.0, precision=3,
                                           description="Semelle plus haute : image considérée comme un saut")
    genou_min: bpy.props.FloatProperty(name="Genou plié au moins (°)", default=KNEE_MIN_DEG, min=0.0, max=60.0,
                                       description="Pied verrouillé : flexion minimale du genou ; au-delà, le pied "
                                                   "cède un peu plutôt que la jambe se tendre à fond")
    cote: bpy.props.EnumProperty(name="Pieds", items=(("LR", "Les deux", ""), ("l", "Gauche", ""), ("r", "Droit", "")))
    resultat: bpy.props.StringProperty(name="Dernier résultat", default="")


class _CalipsoOp:
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            msg = self.run(context, context.scene.calipso_retouche)
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        context.scene.calipso_retouche.resultat = msg
        self.report({"INFO"}, msg)
        return {"FINISHED"}


class CALIPSO_OT_mesurer(_CalipsoOp, bpy.types.Operator):
    """Measure ground contact over the range (soles, body, foot sliding)"""
    bl_idname = "calipso.mesurer"
    bl_label = "Mesurer"
    bl_description = "Mesurer le contact au sol sur la plage (semelles, corps, glissement des pieds)"

    def run(self, context, p):
        rig, mesh = find_mannequin(context.scene)
        f0, f1 = _range(context)
        fps = context.scene.render.fps / context.scene.render.fps_base
        cur = context.scene.frame_current
        m = measure(mesh, sole_indices(rig, mesh)[0], list(range(f0, f1 + 1)), fps)
        goto(cur)
        sole = np.minimum(m["low"]["l"], m["low"]["r"])
        slip = {s: float(m["speed"][s][m["low"][s] < 0.02].sum() / fps) for s in SIDES}
        under = frame_ranges(m["body_min"] < -0.01, f0)
        return (f"[{f0}-{f1}] semelle la plus basse : min {sole.min() * 100:+.1f} cm, médiane "
                f"{np.median(sole) * 100:+.1f} cm ; corps sous -1 cm : {under or 'aucune image'} ; "
                f"glissement au sol G {slip['l']:.2f} m, D {slip['r']:.2f} m")


class CALIPSO_OT_sol_semelles(_CalipsoOp, bpy.types.Operator):
    """Set the lowest sole on the ground on each frame of the range (active layer)"""
    bl_idname = "calipso.sol_semelles"
    bl_label = "Semelles au sol"
    bl_description = "Poser la semelle la plus basse au sol sur chaque image de la plage (couche active)"

    def run(self, context, p):
        rig, mesh, act = _context_target(context)
        f0, f1 = _range(context)
        cur = context.scene.frame_current
        r = ground(rig, mesh, act, f0, f1, "semelles", p.fondu, p.lissage,
                   flight=p.hauteur_envol if p.envols else None)
        goto(cur)
        kept = f"laissées : {r['airborne_frames']} images d'envol, {r['support_frames']} d'appui hors pieds"
        if "mode" not in r:
            return f"[{f0}-{f1}] aucune image d'appui sur les pieds dans la plage ({kept}) : rien modifié"
        if not r["applied"]:
            return (f"[{f0}-{f1}] rien à corriger : semelles déjà au sol "
                    f"(écart max {r['dz_max_m'] * 1000:.1f} mm ; {kept})")
        return (f"[{f0}-{f1}] semelles au sol : bassin déplacé de {r['dz_max_m'] * 100:.1f} cm au plus, "
                f"images {ranges_text(r['changed_frames'])} ; {kept} ({act.name})")


class CALIPSO_OT_sol_corps(_CalipsoOp, bpy.types.Operator):
    """Raise the body where it goes below the ground, over the range (active layer)"""
    bl_idname = "calipso.sol_corps"
    bl_label = "Rien sous le sol"
    bl_description = "Relever le corps là où il passe sous le sol, sur la plage (couche active)"

    def run(self, context, p):
        rig, mesh, act = _context_target(context)
        f0, f1 = _range(context)
        cur = context.scene.frame_current
        r = ground(rig, mesh, act, f0, f1, "corps", p.fondu, p.lissage)
        goto(cur)
        if not r["applied"]:
            return f"[{f0}-{f1}] rien à corriger : aucun point du corps sous le sol"
        return (f"[{f0}-{f1}] corps relevé de {r['dz_max_m'] * 100:.1f} cm au plus, "
                f"images {ranges_text(r['changed_frames'])} ({act.name})")


class CALIPSO_OT_verrouiller(_CalipsoOp, bpy.types.Operator):
    """Lock the feet over their stance phases detected in the range (active layer)"""
    bl_idname = "calipso.verrouiller_pieds"
    bl_label = "Verrouiller les pieds"
    bl_description = "Verrouiller les pieds sur leurs phases d'appui détectées dans la plage (couche active)"

    def run(self, context, p):
        rig, mesh, act = _context_target(context)
        f0, f1 = _range(context)
        cur = context.scene.frame_current
        sides = SIDES if p.cote == "LR" else (p.cote,)
        r = lock_feet(rig, mesh, act, f0, f1, sides, blend=p.fondu, h_max=p.hauteur, v_max=p.vitesse,
                      max_shift=p.ecart_max, knee_min=p.genou_min)
        goto(cur)
        n, u, k = (sum(c.values()) for c in plant_counts(r))
        if n + u + k == 0:
            return (f"[{f0}-{f1}] aucun appui détecté avec ces réglages (hauteur {p.hauteur * 100:.1f} cm, "
                    f"vitesse {p.vitesse:.2f} m/s) : rien modifié")
        left = f", {k} laissées (déplacement réel, écart max {p.ecart_max:.2f} m)" if k else ""
        if not r["changed_frames"]:
            return f"[{f0}-{f1}] rien à corriger : {u} phases d'appui déjà immobiles{left}"
        return (f"[{f0}-{f1}] images {ranges_text(r['changed_frames'])} : {n} phases corrigées "
                f"(rotation max {r['max_change_deg']:.1f}°, genou limité {r['knee_limited_frames']} images), "
                f"{u} déjà en place{left} ({act.name})")


class CALIPSO_OT_reglages_defaut(_CalipsoOp, bpy.types.Operator):
    """Reset the CALIPSO tab settings to their default values"""
    bl_idname = "calipso.reglages_defaut"
    bl_label = "Réglages par défaut"
    bl_description = "Remettre les réglages de l'onglet CALIPSO à leurs valeurs par défaut"

    def run(self, context, p):
        for name in p.bl_rna.properties.keys():
            if name not in ("rna_type", "name", "resultat"):
                p.property_unset(name)
        return "réglages par défaut rétablis"


class CALIPSO_OT_nettoyer(_CalipsoOp, bpy.types.Operator):
    """Remove keys without effect (zero rotation, zero offset) from the active layer; the result does not change"""
    bl_idname = "calipso.nettoyer"
    bl_label = "Retirer les clés neutres"
    bl_description = ("Retirer de la couche active les clés sans effet (rotation nulle, décalage nul) ; "
                      "le résultat ne change pas")

    def run(self, context, p):
        rig, _mesh, act = _context_target(context)
        r = prune_neutral(rig, act)
        bones, keys = layer_summary(rig, act)
        return (f"{r['keys_removed']} clés neutres retirées ({r['curves_removed']} courbes) ; "
                f"reste {keys} clés sur {bones} os ({act.name})")


class CALIPSO_PT_retouche(bpy.types.Panel):
    bl_label = "Retouche mocap"
    bl_idname = "CALIPSO_PT_retouche"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CALIPSO"

    def draw(self, context):
        lay = self.layout
        p = context.scene.calipso_retouche
        try:
            rig, _mesh = find_mannequin(context.scene)
        except RuntimeError as exc:
            lay.label(text=str(exc), icon="ERROR")
            return
        ad = rig.animation_data
        f0, f1 = scene_range()
        sc = context.scene
        box = lay.box()
        box.label(text="Couches (bas -> haut)", icon="NLA")
        for name in (TRACK_MOCAP, TRACK_AUTO):
            tr = ad.nla_tracks.get(name) if ad else None
            if tr is not None:
                row = box.row()
                row.prop(tr, "mute", text="", icon="HIDE_ON" if tr.mute else "HIDE_OFF", emboss=False)
                row.label(text=f"{name} : {tr.strips[0].action.name if tr.strips else '-'}")
        if ad and ad.action:
            row = box.row()
            row.prop(ad, "action_influence", text=f"{ad.action.name}")
            bones, keys = layer_summary(rig, ad.action)
            row = box.row()
            row.label(text=f"retouches : {keys} clés sur {bones} os", icon="KEYFRAME")
            row.operator("calipso.nettoyer", text="", icon="BRUSH_DATA")
        col = lay.column(align=True)
        col.label(text=f"Plage : {f0}-{f1}" + (" (aperçu)" if sc.use_preview_range else " (scène)"),
                  icon="PREVIEW_RANGE")
        col.prop(sc, "use_preview_range", text="Plage d'aperçu (Ctrl+Alt+P)")
        lay.operator("calipso.mesurer", icon="DRIVER_DISTANCE")
        box = lay.box()
        box.label(text="Sol", icon="IMPORT")
        row = box.row(align=True)
        row.prop(p, "envols")
        row.prop(p, "hauteur_envol", text="")
        box.operator("calipso.sol_semelles", icon="SNAP_FACE")
        box.operator("calipso.sol_corps", icon="TRIA_UP")
        box = lay.box()
        box.label(text="Glissement des pieds", icon="CON_FOLLOWPATH")
        box.prop(p, "cote", expand=True)
        box.prop(p, "hauteur")
        box.prop(p, "vitesse")
        box.prop(p, "ecart_max")
        box.prop(p, "genou_min")
        box.operator("calipso.verrouiller_pieds", icon="LOCKED")
        col = lay.column(align=True)
        col.prop(p, "fondu")
        col.prop(p, "lissage")
        row = lay.row()
        row.label(text="Réglages appliqués au prochain clic", icon="INFO")
        row.operator("calipso.reglages_defaut", text="", icon="LOOP_BACK")
        if p.resultat:
            box = lay.box()
            for i in range(0, len(p.resultat), 48):
                box.label(text=p.resultat[i:i + 48])


CLASSES = (CALIPSO_PG_reglages, CALIPSO_OT_mesurer, CALIPSO_OT_sol_semelles, CALIPSO_OT_sol_corps,
           CALIPSO_OT_verrouiller, CALIPSO_OT_nettoyer, CALIPSO_OT_reglages_defaut, CALIPSO_PT_retouche)


def register():
    unregister()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.calipso_retouche = bpy.props.PointerProperty(type=CALIPSO_PG_reglages)


def unregister():
    """Unregister the classes, including those of a previous version of the module
    (text reloaded in a running Blender: same class names but different objects)."""
    old = {}
    prop = bpy.types.Scene.__dict__.get("calipso_retouche")
    if prop is not None:
        pg = getattr(prop, "keywords", {}).get("type")
        if pg is not None:
            old[pg.__name__] = pg
        del bpy.types.Scene.calipso_retouche
    for cls in reversed(CLASSES):
        for registered in (getattr(bpy.types, cls.__name__, None), old.get(cls.__name__), cls):
            if registered is not None and getattr(registered, "is_registered", False):
                bpy.utils.unregister_class(registered)
                break


if __name__ == "__main__":
    register()
