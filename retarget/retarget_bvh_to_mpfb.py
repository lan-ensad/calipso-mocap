"""Retargeting of a Pose2Sim mocap (OpenSim BVH) onto the master MPFB mannequin.

Usage (Blender 5.3, headless; tools/retarget.sh chains this script and the export):

    blender -b --python retarget/retarget_bvh_to_mpfb.py -- \
        --bvh mocap/calipso/trial1/kinematics/trial1_0-249_filt_butterworth_LSTM.bvh \
        --blend blender/animation/trial1.blend \
        --report assets/mannequins/mpfb_trial1.metrics.json --name trial1

Outputs: the workfile of the take (blender/animation/<take>.blend) and a JSON metrics
report. The GLB is produced afterwards by export_animation.py, from the workfile
(mocap + automatic cleanup + manual retouches).

Workfile. The mannequin is linked into it from blender/mannequin.blend (library
override: weights and mesh stay in the master file, see build_mannequin.py).
The armature carries a stack of three layers (NLA editor): "mocap" track (action
<take>_mocap, output of this solver, locked), "nettoyage_auto" track (action
<take>_auto, Combine mode: body raised where it goes below the ground, feet locked
on their supports) and active action <take>_retouches (Combine mode, manual
retouches). If the file exists, it is reopened: only the first two layers, the
source armature, the "auto·" timeline markers and the embedded texts are
regenerated; the retouch action and the rest of the scene are kept.

Method
------
Source. The BVH written by Pose2Sim (osim_to_bvh) gives, for each OpenSim body, its
exact global rotation (Body.getTransformInGround); the "all channels at zero" pose
therefore matches the OpenSim neutral pose: bodies aligned with the ground, standing,
arms along the body, palms forward (checked on the augmented wrist markers).
The first line of the BVH is the default state of the model (arms spread at 82°) and not
a frame of the take: it is discarded (--skip 1), so that frame 0 of the action
matches line 0 of the .mot (alignment checked on the TRC). Import through the Blender
BVH operator (Y up -> Z up), rotation by --yaw around the
vertical (180°: the subject faces -Y Blender, i.e. +Z glTF, the model front in the
engines; "auto": same orientation, derived from the mean pelvis direction, for
sessions whose reference frame differs from CALIPSO), optional horizontal recentering
(--center), then reading, at each frame, of the world position and of the rotation
G(t) = world rotation of the body relative to the neutral pose.

Frame rate. The frame rate of the take is kept (25, 60, 85 fps...), one key per source
frame: exact duration, no resampling. It is read from the "time" column of the
.mot next to the BVH, because Pose2Sim writes into the BVH a frame rate truncated to an
integer (a 59.94 fps take carries 59 there, i.e. 0.5 s of drift over 30 s). Durations
tuned in frames at 25 fps (smoothing, blends, minimum stance) are converted: same
durations in seconds at any frame rate (outils_retouche.rescale_frames).

1. Scale: s = MPFB leg length / source leg length (hip-knee +
   knee-ankle at rest, longest source leg so that both ankles
   remain reachable), applied through the scale of the source armature object. The
   positions are scaled around the origin: the ground z = 0 stays on the ground.
2. Pelvis: world rotation copied from the OpenSim pelvis; location chosen so that the
   midpoint of the MPFB thigh heads coincides with the midpoint of the source hips (better
   reference than the origin of the OpenSim pelvis body, placed differently). Root bone fixed.
3. Torso, head and feet: world rotation W = G(t) . A . B, where B is the rest rotation
   of the MPFB bone and A the constant rotation that aligns the MPFB anatomical frame (front
   -Y, left +X) with that of the source at neutral. The rest poses of the torso, the
   legs and the feet correspond (standing, feet flat).
4. Legs: analytic 2-bone IK (thigh, calf) toward the absolute source ankle (talus),
   bend plane given by the knee hinge axis carried by the source femur
   (robust with a straight leg; median difference of 1.5° from the actual source knee).
5. Arms: analytic 2-bone IK (upperarm, lowerarm) toward a target relative to the MPFB
   shoulder: target shoulder + source (wrist - shoulder) x (target arm / source arm). Bend
   plane given by the elbow hinge carried by the source humerus (median difference of
   5° from the actual elbow). Clavicle raised by 0.3° per degree of arm elevation
   beyond 30° (simplified scapulohumeral rhythm, 30° at most): without it, a marked
   crease at the armpit with raised arms.
6. Hands: explicit axis mapping (distal axis wrist -> base of the middle finger, radial
   axis pinky -> index), measured on the MPFB geometry and set at the OpenSim neutral
   (fingers down, thumb outward). Half of the hand twist
   (around the forearm axis) is transferred to lowerarm, against the
   "candy wrapper" effect at the wrist. Ground constraint: the wrist target is raised if a
   hand joint goes below 1.5 cm (end of take, hand on the ground).
7. Fingers: MPFB rest with a slight constant flexion (12° on average).
8. Baking: direct Python solver (no constraints, no nla.bake). For each
   frame, target world matrices -> local matrices (pose basis) -> quaternion keys
   (and pelvis location) in a named action, at the frame rate of the take.
9. Ground contact, measured on the evaluated vertices of the deformed mesh (lowest point
   of the soles, at each frame). Stance and flight phases read from the source (the take
   contains small jumps). Pass 1: global vertical offset, so that the median of the
   lowest point over the stance frames is at z = 0. Pass 2: per-frame pinning (vertical
   noise of the source: landings below the ground, end of take): correction bringing the
   lowest sole to z = 0 on the stance frames, interpolated over the flights, smoothed
   (--no-pin to keep only the global offset). Above 25 fps, the stance frames
   less than 0.04 s from a flight are interpolated too: the foot is already lifting there,
   grounding them would clip the jump. Sliding: horizontal speed of the
   sole centre, compared with that of the source feet.
10. Automatic cleanup (nettoyage_auto layer, outils_retouche.py): (a) body
    raised (pelvis) on the frames where a mesh point goes below the ground (body
    lying or sitting, landings), dilation then Gaussian smoothing; (b) feet
    locked: stance phases detected on the mesh (sole less than 3 cm high,
    sole centre slower than 0.3 m/s for 0.2 s or more), sole centre
    held at its median position, offset transferred to the ankle and leg solved
    by analytic IK (knee plane preserved), 0.12 s blend at the edges.
11. Real supports (--appuis, CALIPSO takes): the 2D points triangulated by Pose2Sim (filtered
    TRC, before augmentation, lab floor at height 0) tell which body part
    touches the ground, which the OpenSim kinematics and the different thickness of the
    mannequin (loose clothes of the subject) do not convey. Support weight per frame, ramped on
    the actual height: torso (low hips or shoulders: sitting, lying), hands
    (low wrist), feet (low heel or toes and motionless foot). Pinning: weight-bearing
    torso, lowest point of the torso (buttocks, back, head) set at z = 0 instead of the
    soles; both feet planted, highest sole pinned; then upper body
    raised if it goes below the ground (elbows). Feet: ankle raised by IK where the
    sole goes below the ground, lowered where a planted foot stays above it (within the
    limit of the straight leg). Hands: wrist target lowered down to the floor of
    the hand when the actual wrist is on the ground. --deux-pieds: two-foot pinning
    without TRC, from the source.
12. Smoothing (CALIPSO takes): --lisser-mains, vertical correction of the hands (floor,
    planted hand) smoothed over time, without ever leaving the hand below the ground;
    --lisser-bras, source orientation of the humerus and of the hand smoothed (quaternions),
    against the OpenSim IK flips that make the elbow jump or the hand spin from one
    frame to the next (trial2, hand on the ground).
"""

import argparse
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outils_retouche as OR  # noqa: E402  (sibling module, shared with the Blender interface)

# ---------------------------------------------------------------------------
# Mappings
# ---------------------------------------------------------------------------

# MPFB bones whose world rotation is copied from an OpenSim body (rest offset A).
# The rest heights place spine_01 at the L5-L4 level, spine_02 at the L3-L2 level and
# spine_03 on the thorax: hence lumbar4, lumbar2 and torso.
ROT_MAP = {
    "pelvis": "pelvis",
    "spine_01": "lumbar4",
    "spine_02": "lumbar2",
    "spine_03": "torso",
    "head": "head",
    "foot_l": "calcn_l",
    "foot_r": "calcn_r",
    "ball_l": "toes_l",
    "ball_r": "toes_r",
}
# Neck: halfway between the thorax and the head (the source has only one joint).
NECK_BLEND = ("neck_01", "torso", "head", 0.5)
# IK chains: (bone 1, bone 2, end bone, source bodies 1, 2, 3).
LEG_CHAINS = {
    side: (f"thigh_{side}", f"calf_{side}", f"foot_{side}", f"femur_{side}", f"tibia_{side}", f"talus_{side}")
    for side in "lr"
}
ARM_CHAINS = {
    side: (f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}", f"humerus_{side}", f"ulna_{side}", f"hand_{side}")
    for side in "lr"
}
FINGERS = ("index", "middle", "ring", "pinky")
# Distribution of the finger flexion per phalanx (multiplies --finger-curl).
CURL_SPLIT = {"01": 0.8, "02": 1.3, "03": 0.8}


# Repository root (the script lives in retarget/), for relative paths in the report.
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(*args):
    print("[retarget]", *args, flush=True)


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Retargeting BVH Pose2Sim -> humain MPFB, export GLB")
    p.add_argument("--bvh", required=True, help="BVH exporté par Pose2Sim")
    p.add_argument("--blend", required=True,
                   help="fichier de travail de la prise (créé, ou rouvert et mis à jour : retouches conservées)")
    p.add_argument("--mannequin", default=os.path.join(REPO, "blender", "mannequin.blend"),
                   help="mannequin maître (build_mannequin.py)")
    p.add_argument("--report", required=True, help="rapport JSON de métriques")
    p.add_argument("--name", default=None, help="nom de la prise (défaut : préfixe du BVH)")
    p.add_argument("--skip", type=int, default=1, help="lignes initiales du BVH à écarter (1 : état par défaut Pose2Sim)")
    p.add_argument("--scale", type=float, default=None, help="forcer le facteur d'échelle source")
    p.add_argument("--yaw", type=lambda v: v if v == "auto" else float(v), default=180.0,
                   help="rotation de la source autour de la verticale du labo (degrés) ; 180 : le sujet, "
                        "tourné vers +Y Blender dans le repère du labo, regarde -Y Blender = +Z glTF ; "
                        "auto : calculée pour que la direction moyenne du bassin soit -Y Blender")
    p.add_argument("--center", action=argparse.BooleanOptionalAction, default=False,
                   help="ramener la position horizontale médiane des hanches à l'origine")
    p.add_argument("--ground", default="auto", help="décalage vertical global en m, ou 'auto'")
    p.add_argument("--forearm-twist", type=float, default=0.5, help="part de la torsion de la main reportée sur l'avant-bras")
    p.add_argument("--clavicle-gain", type=float, default=0.3, help="élévation de clavicule par degré d'élévation du bras au-delà du seuil")
    p.add_argument("--clavicle-max", type=float, default=30.0, help="élévation maximale de clavicule (degrés)")
    p.add_argument("--finger-curl", type=float, default=12.0, help="flexion des doigts au repos (degrés)")
    p.add_argument("--hand-floor", type=float, default=0.015,
                   help="hauteur minimale des articulations de la main au-dessus du sol (m) ; négatif : désactiver")
    p.add_argument("--no-pin", action="store_true",
                   help="ne pas épingler les semelles au sol image par image (décalage global seul)")
    p.add_argument("--appuis", default=None, metavar="TRC",
                   help="points triangulés par Pose2Sim (TRC filtré, sans augmentation ; sol du labo à hauteur 0) : "
                        "appuis réels du tronc et des mains. Tronc au sol (assise, allongé) : corps posé par son "
                        "point le plus bas du tronc au lieu des semelles ; poignet au sol : main posée au sol")
    p.add_argument("--lisser-mains", type=float, default=0.0, metavar="IMAGES",
                   help="lisser dans le temps la correction verticale des mains (plancher, main posée) : écart "
                        "type en images à 25 i/s (0 : correction image par image, qui saute quand l'orientation "
                        "de la main source bascule)")
    p.add_argument("--lisser-bras", type=float, default=0.0, metavar="IMAGES",
                   help="lisser dans le temps l'orientation source de l'humérus (plan du coude) et de la main : "
                        "écart type en images à 25 i/s (0 : aucun lissage). Contre les bascules de l'IK OpenSim "
                        "(rotation du bras, pronation) qui font sauter le coude ou tourner la main d'un coup")
    p.add_argument("--deux-pieds", action="store_true",
                   help="deux pieds posés : épingler la semelle la plus haute et relever l'autre par IK de jambe "
                        "(par défaut : la plus basse, l'autre pied reste en l'air de l'écart)")
    p.add_argument("--no-auto", action="store_true",
                   help="couche nettoyage_auto laissée vide (ni corps relevé ni pieds verrouillés)")
    p.add_argument("--no-foot-lock", action="store_true", help="ne pas verrouiller les pieds sur leurs appuis")
    p.add_argument("--knee-min", type=float, default=OR.KNEE_MIN_DEG,
                   help="pieds verrouillés : flexion minimale du genou (degrés), au-delà le pied cède un peu")
    p.add_argument("--reset-retouches", action="store_true",
                   help="vider la couche <prise>_retouches d'un fichier de travail existant (travail manuel perdu)")
    p.add_argument("--subject-height", type=float, default=None,
                   help="taille du sujet capté (m), pour le rapport (tools/retarget.sh la lit dans le journal Pose2Sim)")
    return p.parse_args(argv)


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def rot3(m):
    """Rotation part (normalised columns) of a 4x4 or 3x3 matrix."""
    return m.to_3x3().normalized()


def mat4(rot, loc):
    m = rot.to_4x4()
    m.translation = loc
    return m


def ortho(v, axis):
    """Component of v orthogonal to axis (unit vector), normalised."""
    w = v - axis * v.dot(axis)
    return w.normalized()


def frame(y, h):
    """Right-handed orthonormal frame: columns (y, h, y x h)."""
    m = Matrix((y, h, y.cross(h))).transposed()
    return m


def two_bone_ik(root, target, l1, l2, bend_dir):
    """Analytic 2-bone IK: position of the middle joint and reached target.

    bend_dir: direction (orthogonal to root->target) toward which the joint moves out.
    """
    v = target - root
    d = v.length
    dmax = (l1 + l2) * 0.9995
    dmin = abs(l1 - l2) + 1e-4
    clamped = d > dmax or d < dmin
    d = min(max(d, dmin), dmax)
    u = v.normalized()
    a = (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    mid = root + u * a + bend_dir * h
    end = root + u * d
    return mid, end, clamped


def swing_twist_angle(q, axis):
    """Twist angle (radians) of the quaternion q around axis (unit vector)."""
    if q.w < 0.0:
        q = -q
    proj = Vector((q.x, q.y, q.z)).dot(axis)
    return 2.0 * math.atan2(proj, q.w)


# ---------------------------------------------------------------------------
# Scene
# ---------------------------------------------------------------------------

def reset_scene():
    """Empty the startup scene (user startup file loaded)."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.actions,
                 bpy.data.cameras, bpy.data.lights):
        for item in list(coll):
            if item.users == 0:
                coll.remove(item)
    for coll in list(bpy.data.collections):
        if not coll.all_objects:
            bpy.data.collections.remove(coll)


def ensure_collection(name):
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if coll.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(coll)
    return coll


def move_to_collection(ob, coll):
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    coll.objects.link(ob)


# ---------------------------------------------------------------------------
# BVH source
# ---------------------------------------------------------------------------

def read_bvh_header(path):
    frames, frame_time = None, None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("Frames:"):
                frames = int(line.split()[1])
            elif line.startswith("Frame Time:"):
                frame_time = float(line.split()[2])
                break
    return frames, frame_time


def source_fps(bvh_path, frame_time, n_poses):
    """Exact frame rate of the take, read from the neighbouring .mot (time column). The BVH one is
    truncated to an integer by Pose2Sim (59 for 59.94 fps): fallback only."""
    mot = os.path.splitext(bvh_path)[0] + ".mot"
    if not os.path.exists(mot):
        log(f"attention : {os.path.basename(mot)} absent, cadence lue dans le BVH (tronquée à l'entier par Pose2Sim)")
        return round(1.0 / frame_time)
    with open(mot, encoding="utf-8") as fh:
        rows = fh.read().split("endheader", 1)[1].split("\n")[2:]
    times = [float(r.split()[0]) for r in rows if r.strip()]
    if len(times) != n_poses:
        raise RuntimeError(f"{len(times)} lignes dans {os.path.basename(mot)}, {n_poses} poses dans le BVH : fichiers dépareillés")
    fps = (len(times) - 1) / (times[-1] - times[0])
    return round(fps) if abs(fps - round(fps)) < 1e-3 else round(fps, 4)


def set_scene_fps(fps):
    """Scene frame rate: integer, or integer divided by fps_base (59.94 = 60 / 1.001)."""
    r = bpy.context.scene.render
    r.fps, r.fps_base = round(fps), round(fps) / fps


def channelbag(ob):
    ad = ob.animation_data
    return anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)


def import_source(bvh_path, name, skip):
    """Import the BVH and shift the action: BVH line (skip + f) -> frame f."""
    n_lines, frame_time = read_bvh_header(bvh_path)
    bpy.ops.import_anim.bvh(filepath=bvh_path, axis_forward="-Z", axis_up="Y", global_scale=1.0,
                            frame_start=1, update_scene_fps=True, use_fps_scale=False)
    src = bpy.context.object
    src.name = f"SRC_{name}"
    src.data.name = f"SRC_{name}"
    src.animation_data.action.name = f"SRC_{name}"
    # The importer places line k at frame k + 1.
    offset = -(1 + skip)
    for fc in channelbag(src).fcurves:
        kps = fc.keyframe_points
        for attr in ("co", "handle_left", "handle_right"):
            buf = np.empty(2 * len(kps))
            kps.foreach_get(attr, buf)
            buf[0::2] += offset
            kps.foreach_set(attr, buf)
        while len(kps) and kps[0].co.x < -0.5:
            kps.remove(kps[0], fast=True)
        fc.update()
    n_frames = n_lines - skip
    fps = source_fps(bvh_path, frame_time, n_lines - 1)
    sc = bpy.context.scene
    set_scene_fps(fps)
    sc.frame_start, sc.frame_end = 0, n_frames - 1
    src.data.display_type = "STICK"
    src.show_in_front = True
    return src, n_frames, fps


def source_rest_lengths(src):
    """Rest lengths (neutral pose, scale 1) of the source legs and arms."""
    b = src.data.bones
    head = lambda n: b[n].head_local
    legs = {s: (head(f"tibia_{s}") - head(f"femur_{s}")).length + (head(f"talus_{s}") - head(f"tibia_{s}")).length
            for s in "lr"}
    arms = {s: (head(f"ulna_{s}") - head(f"humerus_{s}")).length + (head(f"hand_{s}") - head(f"ulna_{s}")).length
            for s in "lr"}
    ro = rot3(src.matrix_world)
    left = ro @ (head("femur_l") - head("femur_r"))
    left.z = 0.0
    return legs, arms, left.normalized()


def auto_yaw(src, n_frames, fps, src_left):
    """Rotation (degrees) bringing the mean pelvis direction onto -Y Blender, and constancy
    of that direction (1: subject always facing the same way, 0: no dominant direction).
    src_left: left of the subject at neutral, source object not rotated."""
    bone = src.data.bones["pelvis"].matrix_local.to_3x3().inverted()
    ro = rot3(src.matrix_world)
    fwd = src_left.cross(Vector((0, 0, 1)))
    total, n = Vector((0.0, 0.0)), 0
    for f in range(0, n_frames, OR.rescale_frames(2, fps)):
        bpy.context.scene.frame_set(f)
        total += (ro @ src.pose.bones["pelvis"].matrix.to_3x3() @ bone @ ro.transposed() @ fwd).xy
        n += 1
    return math.degrees(-math.pi / 2 - math.atan2(total.y, total.x)) % 360.0, total.length / n


def center_source(src, n_frames, fps):
    """Move the source so that the median horizontal position of the hips is the origin."""
    xy = []
    for f in range(0, n_frames, OR.rescale_frames(2, fps)):
        bpy.context.scene.frame_set(f)
        p = src.pose.bones
        xy.append((src.matrix_world @ ((p["femur_l"].head + p["femur_r"].head) * 0.5)).xy)
    src.location.x, src.location.y = (-np.median(np.array(xy), axis=0)).tolist()
    bpy.context.view_layer.update()


def smooth_rotations(rot, names, sigma):
    """Gaussian smoothing over time of the rotations of the bodies in names (sign-continuous
    quaternions, normalised after smoothing); returns, per body, the maximum deviation
    introduced (degrees) and the frame where it occurs."""
    worst = {}
    for n in names:
        qs, prev = [], None
        for m in rot[n]:
            q = m.to_quaternion()
            if prev is not None and q.dot(prev) < 0.0:
                q = -q
            qs.append(q)
            prev = q
        arr = np.array([[q.w, q.x, q.y, q.z] for q in qs])
        sm = np.stack([OR.smooth(arr[:, k], sigma) for k in range(4)], axis=1)
        sm /= np.linalg.norm(sm, axis=1, keepdims=True)
        dev = [OR.quat_angle_deg(q0, q1) for q0, q1 in zip(arr, sm)]
        worst[n] = (round(max(dev), 1), int(np.argmax(dev)))
        rot[n] = [Quaternion(q1).to_matrix() for q1 in sm]
    return worst


def sample_source(src, n_frames):
    """World positions (scaled) and rotations G(t) of each OpenSim body."""
    sc = bpy.context.scene
    names = [pb.name for pb in src.pose.bones]
    rest_inv = {n: src.data.bones[n].matrix_local.to_3x3().inverted() for n in names}
    pos = {n: [] for n in names}
    rot = {n: [] for n in names}
    mw = src.matrix_world.copy()
    ro = rot3(mw)  # rotation of the object (--yaw), scale excluded
    for f in range(n_frames):
        sc.frame_set(f)
        for pb in src.pose.bones:
            pos[pb.name].append(mw @ pb.head)
            rot[pb.name].append((ro @ pb.matrix.to_3x3() @ rest_inv[pb.name] @ ro.transposed()).normalized())
    return pos, rot


# ---------------------------------------------------------------------------
# Workfile: linked mannequin and animation stack
# ---------------------------------------------------------------------------

LISEZMOI = """FICHIER DE TRAVAIL D'UNE PRISE (CALIPSO) : RETOUCHE DE L'ANIMATION
=================================================================

Régénéré en partie par tools/retarget.sh <prise> : couches « mocap » et
« nettoyage_auto », squelette source, repères « auto· », textes. Tout le reste
est conservé, en particulier l'action <prise>_retouches. Fermer le fichier
dans Blender avant de relancer le script.

Pile d'animation (éditeur NLA, de bas en haut)
----------------------------------------------
  mocap            <prise>_mocap      Remplacer  solveur (ne pas modifier)
  nettoyage_auto   <prise>_auto       Combiner   corps relevé, pieds verrouillés
  action active    <prise>_retouches  Combiner   VOS RETOUCHES
Combiner : une retouche s'ajoute à ce qui est dessous (rotation composée,
position ajoutée). Couper une couche (case de la piste) pour comparer.

Retoucher une pose
------------------
Sélectionner mannequin_rig, mode Pose, choisir l'image, tourner l'os, insérer
une clé (I). La clé va dans <prise>_retouches ; Blender la calcule pour que la
pose vue soit la pose obtenue. Pour une correction étalée, poser une clé à 0
avant et après (ou partir d'une pose de repos : Alt+R puis I).

Onglet CALIPSO (barre latérale N de la vue 3D)
----------------------------------------------
Exécuter une fois le texte « outils_retouche.py » (éditeur de texte, Exécuter)
si l'onglet est absent. Les outils agissent sur la plage d'aperçu (Ctrl+Alt+P
dans la timeline) ou, à défaut, sur toute la scène, et écrivent dans la couche
de retouches, seulement là où il y a quelque chose à corriger :
- Mesurer : semelle la plus basse, corps sous le sol, glissement des pieds ;
- Semelles au sol : semelle la plus basse posée à z = 0 quand les pieds portent
  le corps (sauts et appuis sur genou, main, assise laissés tels quels) ;
- Rien sous le sol : corps relevé là où il traverse le sol ;
- Verrouiller les pieds : pieds immobilisés sur leurs appuis (IK de jambe,
  genou plié d'au moins 15°) ;
- pinceau : retirer les clés neutres de la couche (résultat inchangé) ;
- flèche : réglages par défaut.
La couche nettoyage_auto a déjà traité la prise : sur la prise entière, les
outils répondent souvent « rien à corriger ». Ils servent surtout après une
pose retouchée à la main. Les réglages s'appliquent au prochain clic (déplacer
un curseur ne change rien à l'écran). Résultat affiché en bas du panneau.
Fondu et lissage sont en images de la prise : 3 et 1 conviennent à 25 i/s ; pour les
mêmes durées, 7 et 2,4 à 60 i/s, 10 et 3,4 à 85 i/s.
Annulation : Ctrl+Z.

Poids et déformations
---------------------
Le maillage est lié : les poids se peignent dans blender/mannequin.blend (voir
son texte LISEZMOI), puis Outliner > Fichier Blender > clic droit sur
mannequin.blend > Recharger.

Exporter
--------
Enregistrer, puis : tools/export_animation.sh <prise>
(GLB dans assets/mannequins/, puis tools/sync_godot_assets.sh et
tools/sync_web_assets.sh pour les moteurs).
"""


def link_mannequin(path):
    """Link the "mannequin" collection of the master file and turn it into an override:
    armature editable (animation, constraints), mesh and weights remaining linked."""
    if not os.path.exists(path):
        raise RuntimeError(f"mannequin maître introuvable : {path} (lancer retarget/build_mannequin.py)")
    with bpy.data.libraries.load(path, link=True, relative=True) as (_src, dst):
        dst.collections = ["mannequin"]
    coll = dst.collections[0]
    if coll is None:
        raise RuntimeError(f"collection « mannequin » absente de {path}")
    sc = bpy.context.scene
    sc.collection.children.link(coll)
    ov = coll.override_hierarchy_create(sc, bpy.context.view_layer, do_fully_editable=False)
    if ov is None:
        ov = next(c for c in bpy.data.collections
                  if c.override_library is not None and c.override_library.reference == coll)
    if any(c == coll for c in sc.collection.children):
        sc.collection.children.unlink(coll)
    rig, human = OR.find_mannequin(sc)
    rig.override_library.is_system_override = False
    return rig, human


def ensure_stack(rig, name, n_frames):
    """Actions and tracks of the stack; returns (mocap, auto, retouches)."""
    ad = rig.animation_data or rig.animation_data_create()
    acts = []
    for suffix in ("mocap", "auto", "retouches"):
        act = bpy.data.actions.get(f"{name}_{suffix}")
        if act is None or act.library is not None:
            act = bpy.data.actions.new(f"{name}_{suffix}")
        act.use_fake_user = True
        act.use_frame_range = True
        act.frame_start, act.frame_end = 0, n_frames - 1
        acts.append(act)
    for tname in (OR.TRACK_MOCAP, OR.TRACK_AUTO):
        if ad.nla_tracks.get(tname) is None:
            tops = list(ad.nla_tracks)
            tr = ad.nla_tracks.new(prev=tops[-1] if tops else None)
            tr.name = tname
    return acts


def set_strip(rig, track_name, action, blend_type):
    """Recreate the single strip of the track over the whole action (up-to-date length)."""
    tr = rig.animation_data.nla_tracks[track_name]
    tr.lock = False
    for st in list(tr.strips):
        tr.strips.remove(st)
    st = tr.strips.new(action.name, int(action.frame_start), action)
    if st.action_slot is None:
        st.action_slot = OR.slot_for(rig, action)
    st.blend_type = blend_type
    st.extrapolation = "HOLD" if blend_type == "REPLACE" else "NOTHING"
    tr.lock = True
    return st


def attach_retouch_layer(rig, act, blend="COMBINE", influence=1.0):
    ad = rig.animation_data
    ad.action = act
    if ad.action_slot is None:
        ad.action_slot = OR.slot_for(rig, act)
    ad.action_blend_type = blend
    ad.action_influence = influence
    ad.use_nla = True


def remove_previous_source(name):
    for ob in [o for o in bpy.data.objects if o.name.startswith(f"SRC_{name}")]:
        arm = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if arm is not None and arm.users == 0:
            bpy.data.armatures.remove(arm)
    for act in [a for a in bpy.data.actions if a.name.startswith(f"SRC_{name}")]:
        bpy.data.actions.remove(act)


def setup_scene(name, n_frames, fps):
    """Work helpers (created only once): ground, sun, front camera."""
    sc = bpy.context.scene
    sc.name = name  # the export (SCENE mode) names the animation after the scene
    sc.frame_start, sc.frame_end = 0, n_frames - 1
    set_scene_fps(fps)
    coll = ensure_collection("reperes")
    if bpy.data.objects.get("sol") is None:
        me = bpy.data.meshes.new("sol")
        h = 4.0
        me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
        mat = bpy.data.materials.new("sol")
        mat.diffuse_color = (0.18, 0.18, 0.2, 1.0)
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.2, 1.0)
        me.materials.append(mat)
        ob = bpy.data.objects.new("sol", me)
        coll.objects.link(ob)
        ob.hide_select = True
    if bpy.data.objects.get("soleil") is None:
        sun = bpy.data.objects.new("soleil", bpy.data.lights.new("soleil", "SUN"))
        sun.data.energy = 3.0
        sun.rotation_euler = (math.radians(40), 0.0, math.radians(30))
        coll.objects.link(sun)
    if bpy.data.objects.get("camera_face") is None:
        cam = bpy.data.objects.new("camera_face", bpy.data.cameras.new("camera_face"))
        cam.data.lens = 35
        cam.location = (2.4, -4.6, 1.5)
        cam.rotation_euler = (Vector((0.0, 0.0, 0.85)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        coll.objects.link(cam)
        sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = 1280, 720


def set_markers(groups):
    """"auto·" timeline markers (markers placed by hand are kept)."""
    sc = bpy.context.scene
    for m in [m for m in sc.timeline_markers if m.name.startswith("auto·")]:
        sc.timeline_markers.remove(m)
    for label, ranges in groups:
        for a, b in ranges:
            sc.timeline_markers.new(f"auto· {label} {a}-{b}" if b > a else f"auto· {label} {a}", frame=a)


def embed_texts():
    for tname, content in (("LISEZMOI", LISEZMOI),
                           ("outils_retouche.py", open(OR.__file__, encoding="utf-8").read())):
        txt = bpy.data.texts.get(tname) or bpy.data.texts.new(tname)
        txt.from_string(content)
    bpy.data.texts["outils_retouche.py"].use_module = True  # registered on open if scripts are allowed


def influence_stats(human, rig):
    """Bone influences per vertex of the (linked) mesh: maximum and vertices above 4."""
    deform = {b.name for b in rig.data.bones if b.use_deform}
    idx = {g.index for g in human.vertex_groups if g.name in deform}
    counts = np.array([sum(1 for g in v.groups if g.group in idx and g.weight > 0.0) for v in human.data.vertices])
    return {"max": int(counts.max()), "vertices_over_4": int((counts > 4).sum())}


# ---------------------------------------------------------------------------
# Solver
# ---------------------------------------------------------------------------

class Retargeter:
    def __init__(self, rig, pos, rot, scale, args, src_left, src_arms):
        self.rig, self.args = rig, args
        self.pos, self.rot, self.s = pos, rot, scale
        self.B = {b.name: b.matrix_local.copy() for b in rig.data.bones}
        self.Binv = {n: m.inverted() for n, m in self.B.items()}
        self.parent = {b.name: (b.parent.name if b.parent else None) for b in rig.data.bones}
        self.order = [b.name for b in rig.data.bones]  # parent-before-child order
        head = lambda n: self.B[n].translation

        # Anatomical frames (front, left, up) at rest: MPFB, and source at neutral.
        up = Vector((0, 0, 1))
        left_t = (head("thigh_l") - head("thigh_r"))
        left_t.z = 0.0
        left_t.normalize()
        self.left_s = src_left
        A_t = Matrix((left_t.cross(up), left_t, up)).transposed()
        A_s = Matrix((self.left_s.cross(up), self.left_s, up)).transposed()
        self.A = A_s @ A_t.transposed()  # MPFB frame -> source frame

        # Pelvis: midpoint of the hips in the local frame of the pelvis.
        self.hip_local = self.Binv["pelvis"] @ ((head("thigh_l") + head("thigh_r")) * 0.5)

        # IK chains: rest lengths and hinges.
        self.chain = {}
        for kind, chains in (("leg", LEG_CHAINS), ("arm", ARM_CHAINS)):
            for side, (b1, b2, b3, *_ignored) in chains.items():
                d1 = head(b2) - head(b1)
                d2 = head(b3) - head(b2)
                if kind == "leg":
                    hinge = d1.cross(d2)  # knee flexion: toward the left of the subject
                    if hinge.length < 1e-6 or hinge.normalized().dot(left_t) < 0.8:
                        hinge = left_t.copy()
                else:
                    hinge = d2.cross(d1)  # elbow flexion: toward the left of the subject
                hinge.normalize()
                self.chain[(kind, side)] = dict(l1=d1.length, l2=d2.length,
                                                rest1=frame(d1.normalized(), ortho(hinge, d1.normalized())),
                                                rest2=frame(d2.normalized(), ortho(hinge, d2.normalized())))

        # Hands: MPFB (distal, radial) frame at rest and source frame at neutral.
        self.hand_align = {}
        for side in "lr":
            d_t = (head(f"middle_01_{side}") - head(f"hand_{side}")).normalized()
            a_t = ortho(head(f"index_01_{side}") - head(f"pinky_01_{side}"), d_t)
            d_s = Vector((0, 0, -1))
            a_s = self.left_s.copy() if side == "l" else -self.left_s  # thumb outward, palm forward
            self.hand_align[side] = frame(d_s, a_s) @ frame(d_t, a_t).transposed()

        # Fingers: constant flexion toward the palm.
        self.finger_local = {}
        for side in "lr":
            d_t = (head(f"middle_01_{side}") - head(f"hand_{side}")).normalized()
            a_t = ortho(head(f"index_01_{side}") - head(f"pinky_01_{side}"), d_t)
            palmar = d_t.cross(a_t) * (1.0 if side == "l" else -1.0)
            for fname in FINGERS:
                for seg, k in CURL_SPLIT.items():
                    bn = f"{fname}_{seg}_{side}"
                    zaxis = self.B[bn].col[2].xyz
                    sign = 1.0 if zaxis.dot(palmar) >= 0 else -1.0
                    ang = math.radians(args.finger_curl * k) * sign
                    self.finger_local[bn] = Matrix.Rotation(ang, 4, "X")

        # Control points of the hand (joints and fingertips, flexion included),
        # in the local frame of the hand bone: "hand above the ground" constraint.
        self.hand_pts = {}
        for side in "lr":
            hand = f"hand_{side}"
            to_local = self.Binv[hand]
            pts = []
            for fname in FINGERS + ("thumb",):
                Pp = self.B[hand]
                prev = hand
                for seg in ("01", "02", "03"):
                    bn = f"{fname}_{seg}_{side}"
                    Pp = Pp @ self.Binv[prev] @ self.B[bn] @ self.finger_local.get(bn, Matrix.Identity(4))
                    pts.append(to_local @ Pp.translation)
                    prev = bn
                pts.append(to_local @ (Pp @ Vector((0, rig.data.bones[prev].length, 0))))
            self.hand_pts[side] = pts

        # Source arm lengths (scaled) for the target relative to the shoulder.
        self.arm_ratio = {}
        for side in "lr":
            c = self.chain[("arm", side)]
            self.arm_ratio[side] = (c["l1"] + c["l2"]) / (src_arms[side] * scale)
        self.prev_twist = {"l": None, "r": None}
        # Real supports (--appuis): per-frame weight (0 to 1) of the hand planted on the ground, per side;
        # per-frame vertical raise of the ankle (m), per side (feet below the ground).
        self.hand_w = None
        self.foot_dz = None
        # Vertical correction of the hands imposed per frame (smoothed, see solve_all), or None.
        self.hand_lift_fixed = None

    # World matrix of bone b if its pose basis is the identity.
    def rest_child(self, P, b):
        par = self.parent[b]
        if par is None:
            return self.B[b].copy()
        return P[par] @ self.Binv[par] @ self.B[b]

    def solve(self, f, dz):
        """Target world matrices of frame f; dz: global vertical offset of the source."""
        pos, rot, A = self.pos, self.rot, self.A
        up = Vector((0, 0, dz))
        P, info = {}, {}

        def copy_rot(b, R_src):
            base = self.rest_child(P, b)
            P[b] = mat4(R_src @ A @ rot3(self.B[b]), base.translation)

        # Root: fixed at the origin (no "root motion").
        P["Root"] = self.B["Root"].copy()
        # Pelvis: source orientation, hips on the source hips.
        Rp = rot["pelvis"][f] @ A @ rot3(self.B["pelvis"])
        hips = (pos["femur_l"][f] + pos["femur_r"][f]) * 0.5 + up
        P["pelvis"] = mat4(Rp, hips - Rp @ self.hip_local)

        for b in ("spine_01", "spine_02", "spine_03"):
            copy_rot(b, rot[ROT_MAP[b]][f])
        nb, s1, s2, t = NECK_BLEND
        q = rot[s1][f].to_quaternion().slerp(rot[s2][f].to_quaternion(), t)
        copy_rot(nb, q.to_matrix())
        copy_rot("head", rot["head"][f])

        # Arms.
        for side, (b1, b2, b3, j1, j2, j3) in ARM_CHAINS.items():
            clav = f"clavicle_{side}"
            P[clav] = self.rest_child(P, clav)
            S_s, W_s = pos[j1][f], pos[j3][f]
            # Elevation of the source arm relative to the thorax (0: arm along the body).
            down_torso = rot["torso"][f] @ Vector((0, 0, -1))
            elev = math.degrees((pos[j2][f] - S_s).angle(down_torso, 0.0))
            beta = min(max(elev - 30.0, 0.0) * self.args.clavicle_gain, self.args.clavicle_max)
            if beta > 0.0:
                cdir = (P[clav] @ Vector((0, 1, 0)) - P[clav].translation).normalized()
                up_torso = rot["torso"][f] @ Vector((0, 0, 1))
                axis = cdir.cross(up_torso)
                if axis.length > 1e-6:
                    R = Matrix.Rotation(math.radians(beta), 3, axis.normalized())
                    P[clav] = mat4(R @ rot3(P[clav]), P[clav].translation)
            info[f"clav_{side}"] = beta
            S = self.rest_child(P, b1).translation
            T = S + (W_s - S_s) * self.arm_ratio[side]
            # Hand: explicit axis mapping (world orientation independent of the IK).
            Rh = rot[j3][f] @ self.hand_align[side] @ rot3(self.B[b3])
            # Ground: raise the wrist target if a point of the hand goes below the ground
            # (the target relative to the shoulder, lower than the source shoulder, leads there at the end of the take).
            lift = 0.0
            if self.hand_lift_fixed is not None:
                lift = float(self.hand_lift_fixed[side][f])
                T = T + Vector((0, 0, lift))
            elif self.args.hand_floor >= 0.0:
                low = min((T + Rh @ p).z for p in self.hand_pts[side])
                lift = max(self.args.hand_floor - low, 0.0)
                if self.hand_w is not None and lift == 0.0:
                    # Actual wrist on the ground: hand lowered down to the ground (same minimum height).
                    lift = (self.args.hand_floor - low) * float(self.hand_w[side][f])
                T = T + Vector((0, 0, lift))
            info[f"hand_lift_{side}"] = lift
            hinge = rot[j1][f] @ self.left_s
            u = (T - S).normalized()
            bend = hinge.cross(u)  # elbow backward when the arm hangs
            bend = bend.normalized() if bend.length > 1e-6 else ortho(Vector((0, 0, 1)), u)
            c = self.chain[("arm", side)]
            E, end, clamped = two_bone_ik(S, T, c["l1"], c["l2"], bend)
            y1 = (E - S).normalized()
            y2 = (end - E).normalized()
            R1 = frame(y1, ortho(hinge, y1)) @ c["rest1"].transposed()
            R2 = frame(y2, ortho(hinge, y2)) @ c["rest2"].transposed()
            P[b1] = mat4(R1 @ rot3(self.B[b1]), S)
            P[b2] = mat4(R2 @ rot3(self.B[b2]), E)
            # Transfer part of the hand / forearm twist to the forearm.
            Rh0 = rot3(P[b2]) @ rot3(self.Binv[b2] @ self.B[b3])
            tw = swing_twist_angle((Rh @ Rh0.transposed()).to_quaternion(), y2)
            prev = self.prev_twist[side]
            if prev is not None:  # continuity: avoid 2 pi jumps
                tw += 2.0 * math.pi * round((prev - tw) / (2.0 * math.pi))
            self.prev_twist[side] = tw
            if self.args.forearm_twist:
                Rt = Matrix.Rotation(tw * self.args.forearm_twist, 3, y2)
                P[b2] = mat4(Rt @ rot3(P[b2]), E)
            P[b3] = mat4(Rh, end)
            info[f"twist_{side}"] = math.degrees(tw)
            info[f"wrist_err_{side}"] = (end - T).length
            info[f"arm_clamped_{side}"] = clamped

        # Legs: absolute ankles.
        for side, (b1, b2, b3, j1, j2, j3) in LEG_CHAINS.items():
            H = self.rest_child(P, b1).translation
            T = pos[j3][f] + up
            if self.foot_dz is not None:
                T = T + Vector((0, 0, float(self.foot_dz[side][f])))
            hinge = rot[j1][f] @ self.left_s
            u = (T - H).normalized()
            bend = u.cross(hinge)  # knee forward
            bend = bend.normalized() if bend.length > 1e-6 else ortho(Vector((0, -1, 0)), u)
            c = self.chain[("leg", side)]
            K, end, clamped = two_bone_ik(H, T, c["l1"], c["l2"], bend)
            y1 = (K - H).normalized()
            y2 = (end - K).normalized()
            R1 = frame(y1, ortho(hinge, y1)) @ c["rest1"].transposed()
            R2 = frame(y2, ortho(hinge, y2)) @ c["rest2"].transposed()
            P[b1] = mat4(R1 @ rot3(self.B[b1]), H)
            P[b2] = mat4(R2 @ rot3(self.B[b2]), K)
            copy_rot(b3, rot[ROT_MAP[b3]][f])
            copy_rot(f"ball_{side}", rot[ROT_MAP[f"ball_{side}"]][f])
            info[f"ankle_err_{side}"] = (P[b3].translation - T).length
            info[f"leg_clamped_{side}"] = clamped

        # Remaining bones (clavicles already set, fingers, thumbs): constant pose basis.
        for b in self.order:
            if b not in P:
                local = self.finger_local.get(b, Matrix.Identity(4))
                P[b] = self.rest_child(P, b) @ local
        return P, info

    def to_local(self, P):
        """World matrices -> pose bases (local rest space of each bone)."""
        L = {}
        for b in self.order:
            par = self.parent[b]
            base = self.B[b] if par is None else P[par] @ self.Binv[par] @ self.B[b]
            L[b] = base.inverted() @ P[b]
        return L


def solve_all(rt, n_frames, dz, fps=OR.FPS_REF):
    """Solve all frames; dz: scalar or array (one offset per frame).

    --lisser-mains: a first pass measures the vertical correction of each hand
    (floor, planted hand), then smoothed over time (never less than the required
    raise: no hand below the ground), then imposed on the final pass."""
    dz = np.broadcast_to(np.asarray(dz, dtype=float), (n_frames,))
    rt.hand_lift_fixed = None
    if rt.args.lisser_mains > 0.0:
        rt.prev_twist = {"l": None, "r": None}
        raw = {s: np.zeros(n_frames) for s in "lr"}
        for f in range(n_frames):
            _P, info = rt.solve(f, float(dz[f]))
            for s in "lr":
                raw[s][f] = info[f"hand_lift_{s}"]
        sigma = rt.args.lisser_mains * fps / OR.FPS_REF
        half = int(math.ceil(sigma))
        fixed = {}
        for s in "lr":
            # Smoothed curve; where it drops below the required raise (hand below the
            # floor), the shortfall is widened by one sigma on each side (sliding maximum)
            # then smoothed and added: the hand rises a little before it needs to instead of jumping.
            sm = OR.smooth(raw[s], sigma)
            deficit = np.where(raw[s] > 0.0, np.maximum(raw[s] - sm, 0.0), 0.0)
            wide = np.array([deficit[max(0, f - half):f + half + 1].max() for f in range(n_frames)])
            out = sm + OR.smooth(wide, sigma)
            fixed[s] = np.where(raw[s] > 0.0, np.maximum(out, raw[s]), out)
        rt.hand_lift_fixed = fixed
    rt.prev_twist = {"l": None, "r": None}
    locs = {b: [] for b in rt.order}
    infos = []
    for f in range(n_frames):
        P, info = rt.solve(f, float(dz[f]))
        L = rt.to_local(P)
        for b in rt.order:
            locs[b].append(L[b])
        infos.append(info)
    return locs, infos


def write_mocap(rig, locs, n_frames, act):
    """Rewrite the mocap action (quaternions of all bones, pelvis location only)
    and recreate its NLA strip."""
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    OR.clear_action(rig, act)
    cb = OR.channelbag(rig, act)
    frames = np.arange(n_frames, dtype=np.float64)
    max_loc = 0.0

    def add_curve(path, index, values, group):
        fc = cb.fcurves.new(path, index=index, group_name=group)
        fc.keyframe_points.add(n_frames)
        co = np.empty(2 * n_frames)
        co[0::2], co[1::2] = frames, values
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", [1] * n_frames)  # 1 = LINEAR
        fc.update()

    for b, mats in locs.items():
        quats, prev = [], None
        for m in mats:
            q = m.to_quaternion().normalized()
            if prev is not None and q.dot(prev) < 0.0:
                q = -q  # sign continuity
            quats.append(q)
            prev = q
            if b != "pelvis":
                max_loc = max(max_loc, m.translation.length)
        qa = np.array([[q.w, q.x, q.y, q.z] for q in quats])
        for i in range(4):
            add_curve(f'pose.bones["{b}"].rotation_quaternion', i, qa[:, i], b)
        if b == "pelvis":
            la = np.array([list(m.translation) for m in mats])
            for i in range(3):
                add_curve(f'pose.bones["{b}"].location', i, la[:, i], b)
    act.frame_start, act.frame_end = 0, n_frames - 1
    set_strip(rig, OR.TRACK_MOCAP, act, "REPLACE")
    log(f"action '{act.name}' : {len(cb.fcurves)} courbes, {n_frames} images "
        f"(translation résiduelle hors bassin {max_loc * 1000:.3f} mm)")
    return act


# ---------------------------------------------------------------------------
# Source supports and pinning
# ---------------------------------------------------------------------------

def source_contacts(pos, n_frames, tol=0.03):
    """Stance phases from the source: foot on the ground if its lowest point
    (OpenSim calcaneus or toes) is less than tol above the support level
    (median, over the take, of the lower of the two feet). The take contains small
    jumps (video and TRC): these flight frames are excluded from the contact criterion."""
    h = {s: np.array([min(pos[f"calcn_{s}"][f].z, pos[f"toes_{s}"][f].z) for f in range(n_frames)]) for s in "lr"}
    level = float(np.median(np.minimum(h["l"], h["r"])))
    foot = {s: h[s] < level + tol for s in "lr"}
    return foot["l"] | foot["r"], foot, level


def pin_offsets(sole_min, stance, sigma=1.0, margin=0):
    """Per-frame vertical correction bringing the lowest sole to z = 0 on the stance
    frames; linear interpolation over the flights; light Gaussian smoothing
    (sigma in frames) so as not to inject jitter.

    margin: stance frames next to a flight treated as the flight. At a high frame rate,
    the sole takes several frames to cross the stance threshold (3 cm): grounding them
    would delay the takeoff, and lower the whole jump through interpolation."""
    idx = np.arange(len(sole_min))
    if margin:
        flight = np.convolve(~stance, np.ones(2 * margin + 1), mode="same") > 0
        stance = ~flight if (~flight).any() else stance
    if not stance.any():
        return np.zeros(len(sole_min))
    c = np.interp(idx, idx[stance], -sole_min[stance])
    return OR.smooth(c, sigma)


# Real supports, from the triangulated 2D points (height above the lab floor, m):
# weight 1 below the second value, 0 above the first, ramp in between.
# Sitting on the ground: hips (HALPE points, higher than the joint centre) around 5 to 10 cm,
# versus 22 cm at the lowest of a squat; lying on the back: shoulders around 8 to 10 cm;
# planted hand: wrist around 3 to 6 cm. Wide ramps: the correction sets in while the
# body or the hand approaches the ground, instead of jumping when it reaches it.
SUPPORT_HIPS = (0.18, 0.09)
SUPPORT_SHOULDERS = (0.20, 0.12)
# Sitting on the buttocks, knees bent (sit-up, seated with the feet planted): hips at 15 to 21 cm,
# above SUPPORT_HIPS, but 30 to 60 cm behind the heels (along the feet): the feet cannot carry
# the body, only the buttocks can. Squatting: hips as low (14 to 26 cm), but 6 to 17 cm behind
# the heels (CALIPSO takes, checked on the videos). Weight: low hips x hips behind the heels.
SUPPORT_SIT_HIPS = (0.28, 0.22)
SUPPORT_SIT_BEHIND = (0.18, 0.28)
SUPPORT_WRIST = (0.16, 0.07)
# Planted foot: lowest point of the foot (heel, big toe, small toe) around 1.5 to 3.5 cm
# standing, beyond 6 cm with the foot raised; and motionless foot (mean horizontal speed of the heel and
# of the big toe, m/s): a foot that sweeps the ground or skims it is not a support.
SUPPORT_FOOT = (0.06, 0.045)
SUPPORT_FOOT_SPEED = (0.5, 0.3)
# Two feet planted: height gap between the soles (m) and speed of the source feet (m/s).
TWO_FEET_GAP = (0.035, 0.02)
TWO_FEET_SPEED = (0.35, 0.2)


def ramp_below(y, a, b):
    """1 below b, 0 above a, linear in between."""
    return np.clip((a - np.asarray(y, dtype=float)) / (a - b), 0.0, 1.0)


def read_trc(path):
    """TRC file: frame numbers and positions (frames, 3) per point."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    names = [n for n in lines[3].split("\t")[2:] if n.strip()]
    rows = [r.split("\t") for r in lines[5:] if r.strip()]
    frames = np.array([int(float(r[0])) for r in rows])
    data = np.array([[float(x) if x.strip() else np.nan for x in r[2:2 + 3 * len(names)]] for r in rows])
    return frames, {n: data[:, 3 * i:3 * i + 3] for i, n in enumerate(names)}


def real_supports(path, n_frames, fps):
    """Real per-frame support weights: torso on the ground (sitting or lying) and hands on the ground.
    Height = Y coordinate of the TRC (OpenSim frame, lab floor at 0); frame f of the take =
    frame f of the TRC (same trimming as the .mot of the kinematics)."""
    frames, mk = read_trc(path)
    idx = np.arange(n_frames)

    def coord(name, k):
        y = np.full(n_frames, np.nan)
        ok = (frames >= 0) & (frames < n_frames) & np.isfinite(mk[name][:, k])
        y[frames[ok]] = mk[name][ok, k]
        good = np.isfinite(y)
        return np.interp(idx, idx[good], y[good])

    def height(name):
        return coord(name, 1)

    def speed(names):
        """Mean horizontal speed (X-Z plane of the TRC) of points, smoothed over 0.12 s."""
        v = np.mean([np.hypot(np.gradient(coord(n, 0)), np.gradient(coord(n, 2))) * fps for n in names], axis=0)
        return OR.smooth(v, sigma)

    sigma = 2.0 * fps / OR.FPS_REF
    hips = 0.5 * (height("LHip") + height("RHip"))
    shoulders = 0.5 * (height("LShoulder") + height("RShoulder"))
    torso = np.maximum(ramp_below(hips, *SUPPORT_HIPS), ramp_below(shoulders, *SUPPORT_SHOULDERS))
    # Sitting: distance of the hips behind the heels, along the heel -> big toe direction (X-Z plane).
    mid = lambda a, b, k: 0.5 * (coord(a, k) + coord(b, k))
    fwd = np.stack([mid("LBigToe", "RBigToe", k) - mid("LHeel", "RHeel", k) for k in (0, 2)], axis=1)
    fwd /= np.maximum(np.linalg.norm(fwd, axis=1, keepdims=True), 1e-6)
    rel = np.stack([mid("LHip", "RHip", k) - mid("LHeel", "RHeel", k) for k in (0, 2)], axis=1)
    behind = -np.sum(rel * fwd, axis=1)
    sit = ramp_below(hips, *SUPPORT_SIT_HIPS) * (1.0 - ramp_below(behind, SUPPORT_SIT_BEHIND[1], SUPPORT_SIT_BEHIND[0]))
    torso = np.maximum(torso, sit)
    hands = {s: np.clip(OR.smooth(ramp_below(height(f"{S}Wrist"), *SUPPORT_WRIST), sigma), 0.0, 1.0)
             for s, S in (("l", "L"), ("r", "R"))}
    feet = {}
    for s, S in (("l", "L"), ("r", "R")):
        low = np.minimum.reduce([height(f"{S}Heel"), height(f"{S}BigToe"), height(f"{S}SmallToe")])
        w = ramp_below(low, *SUPPORT_FOOT) * ramp_below(speed([f"{S}Heel", f"{S}BigToe"]), *SUPPORT_FOOT_SPEED)
        feet[s] = np.clip(OR.smooth(w, sigma), 0.0, 1.0)
    return {"torso": np.clip(OR.smooth(torso, sigma), 0.0, 1.0), "hand": hands, "foot": feet}


def two_feet_low(low, src_speed):
    """Sole to pin: the lowest, or the highest when both feet are planted
    (small gap, slow source feet); the other foot is then raised by IK."""
    lo = np.minimum(low["l"], low["r"])
    hi = np.maximum(low["l"], low["r"])
    w = ramp_below(hi - lo, *TWO_FEET_GAP) * ramp_below(np.maximum(src_speed["l"], src_speed["r"]), *TWO_FEET_SPEED)
    return lo + w * (hi - lo), w


# ---------------------------------------------------------------------------
# Main program
# ---------------------------------------------------------------------------

def main():
    t0 = time.time()
    args = parse_args()
    bvh = os.path.abspath(args.bvh)
    blend = os.path.abspath(args.blend)
    name = args.name or os.path.basename(bvh).split("_")[0]
    report_path = os.path.abspath(args.report)

    existed = os.path.exists(blend)
    if existed:
        bpy.ops.wm.open_mainfile(filepath=blend)
        rig, human = OR.find_mannequin()
        log(f"fichier de travail rouvert : {os.path.relpath(blend, REPO)} (retouches conservées)")
    else:
        reset_scene()
        rig, human = link_mannequin(os.path.abspath(args.mannequin))
        log(f"fichier de travail créé : {os.path.relpath(blend, REPO)} "
            f"(mannequin lié : {os.path.relpath(os.path.abspath(args.mannequin), REPO)})")
    remove_previous_source(name)
    ad = rig.animation_data or rig.animation_data_create()
    ret_name = f"{name}_retouches"
    keep_blend, keep_inf = ("COMBINE", 1.0)
    if ad.action is not None and ad.action.name == ret_name:
        keep_blend, keep_inf = ad.action_blend_type, ad.action_influence

    src, n_frames, fps = import_source(bvh, name, args.skip)
    log(f"source : {n_frames} images à {fps:g} i/s, {(n_frames - 1) / fps:.3f} s")
    yaw, facing_constancy = args.yaw, None
    if yaw == "auto":
        bpy.context.view_layer.update()
        yaw, facing_constancy = auto_yaw(src, n_frames, fps, source_rest_lengths(src)[2])
        log(f"orientation automatique : {yaw:.1f}° (constance de la direction du bassin {facing_constancy:.2f})")
    src.rotation_euler = (0.0, 0.0, math.radians(yaw))
    bpy.context.view_layer.update()
    legs_s, arms_s, src_left = source_rest_lengths(src)

    B = rig.data.bones
    leg_t = {s: (B[f"calf_{s}"].head_local - B[f"thigh_{s}"].head_local).length
                + (B[f"foot_{s}"].head_local - B[f"calf_{s}"].head_local).length for s in "lr"}
    # Reference source leg: the longest, so that both ankles remain
    # reachable with a straight leg (the mean leaves the right leg clamped on 93 frames).
    leg_target = 0.5 * (leg_t["l"] + leg_t["r"])
    leg_source = max(legs_s.values())
    scale = args.scale or leg_target / leg_source
    src.scale = (scale, scale, scale)
    src.rotation_euler = (0.0, 0.0, math.radians(yaw))
    bpy.context.view_layer.update()
    log(f"échelle source s = {scale:.4f} (jambe MPFB {leg_target:.4f} m / jambe source {leg_source:.4f} m, "
        f"G {legs_s['l']:.4f} D {legs_s['r']:.4f})")
    if args.center:
        center_source(src, n_frames, fps)
        log(f"recentrage horizontal : {src.location.x:+.3f}, {src.location.y:+.3f} m")

    pos, rot = sample_source(src, n_frames)
    arm_smoothing_deg = None
    if args.lisser_bras > 0.0:
        arm_smoothing_deg = smooth_rotations(rot, ("humerus_l", "humerus_r", "hand_l", "hand_r"),
                                             args.lisser_bras * fps / OR.FPS_REF)
        log("bras lissés : écart max à la source (degrés, image) " +
            ", ".join(f"{n} {d} ({f})" for n, (d, f) in arm_smoothing_deg.items()))
    rt = Retargeter(rig, pos, rot, scale, args, src_left, arms_s)

    # Stack: during the solver computation, mocap only (retouches detached, auto muted).
    mocap, auto, retouches = ensure_stack(rig, name, n_frames)
    if args.reset_retouches:
        n_old = len(OR.channelbag(rig, retouches).fcurves)
        OR.clear_action(rig, retouches)
        log(f"couche de retouches vidée ({n_old} courbes retirées, --reset-retouches)")
    ad.action = None
    auto_track = ad.nla_tracks[OR.TRACK_AUTO]
    auto_track.mute = True
    soles, height, n_eval = OR.sole_indices(rig, human)
    log(f"mannequin : hauteur {height:.3f} m, {n_eval} sommets évalués, semelles {len(soles['l'])}+{len(soles['r'])} sommets")
    frames = list(range(n_frames))

    # Pass 1: no offset, contact measurement; pass 2: global offset chosen so
    # that the median of the lowest sole point, over the stance frames, is at z = 0.
    stance, _stance_foot, level = source_contacts(pos, n_frames)
    log(f"appui source : {int(stance.sum())} images d'appui, {int((~stance).sum())} d'envol "
        f"(niveau d'appui source {level * 100:+.1f} cm)")
    # Real supports (--appuis): torso and hands on the ground from the triangulated points.
    supports, regions, appuis_info = None, None, {"enabled": bool(args.appuis), "two_feet": args.deux_pieds}
    if args.appuis:
        supports = real_supports(os.path.abspath(args.appuis), n_frames, fps)
        rt.hand_w = supports["hand"]
        # Upper body: torso, arms and hands (everything except the legs, which the IK repositions).
        upper = OR.TORSO_BONES + tuple(b.name for b in rig.data.bones if b.use_deform and b.name.split("_")[0] in
                                       ("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky"))
        regions = {"tronc": OR.torso_indices(rig, human), "haut": OR.torso_indices(rig, human, upper)}
        appuis_info.update({
            "trc": os.path.relpath(os.path.abspath(args.appuis), REPO),
            "torso_frames": OR.frame_ranges(supports["torso"] > 0.5),
            "hand_frames": {s: OR.frame_ranges(supports["hand"][s] > 0.5) for s in "lr"},
            "foot_frames": {s: OR.frame_ranges(supports["foot"][s] > 0.5) for s in "lr"},
            "torso_vertices": int(len(regions["tronc"]))})
        log(f"appuis réels : tronc au sol {OR.ranges_text(appuis_info['torso_frames'], 6)} ; mains au sol "
            f"G {OR.ranges_text(appuis_info['hand_frames']['l'], 6)} D {OR.ranges_text(appuis_info['hand_frames']['r'], 6)}")
    if args.ground == "auto":
        locs, _ = solve_all(rt, n_frames, 0.0, fps)
        write_mocap(rig, locs, n_frames, mocap)
        m = OR.measure(human, soles, frames, fps)
        dz = -float(np.median(np.minimum(m["low"]["l"], m["low"]["r"])[stance]))
        log(f"décalage vertical global : {dz * 100:+.2f} cm")
    else:
        dz = float(args.ground)
    locs, infos = solve_all(rt, n_frames, dz, fps)
    write_mocap(rig, locs, n_frames, mocap)
    m = OR.measure(human, soles, frames, fps, regions)

    # Horizontal speed of the source feet (calcaneus-toes midpoint), for comparison.
    src_speed = {}
    for s in "lr":
        mid = np.array([[(pos[f"calcn_{s}"][f] + pos[f"toes_{s}"][f]).x * 0.5,
                         (pos[f"calcn_{s}"][f] + pos[f"toes_{s}"][f]).y * 0.5] for f in range(n_frames)])
        src_speed[s] = np.linalg.norm(np.gradient(mid, axis=0), axis=1) * fps
    contact_global = OR.contact_report(m, stance, fps, src_speed)
    low_global = np.minimum(m["low"]["l"], m["low"]["r"])

    # Pass 3: pinning of the soles to the ground on the stance frames (vertical noise of the
    # source: ±2 to 4 cm, jump landings below the ground, end of take at -7 cm).
    pin = np.zeros(n_frames)
    sigma = fps / OR.FPS_REF
    if not args.no_pin:
        pin_low = low_global
        if supports is not None:
            # Two feet planted (real supports): highest sole pinned, the other one raised.
            lo, hi = np.minimum(m["low"]["l"], m["low"]["r"]), np.maximum(m["low"]["l"], m["low"]["r"])
            w2 = supports["foot"]["l"] * supports["foot"]["r"]
            pin_low = lo + w2 * (hi - lo)
            appuis_info["two_feet_frames"] = OR.frame_ranges(w2 > 0.5)
        elif args.deux_pieds:
            pin_low, w2 = two_feet_low(m["low"], src_speed)
            appuis_info["two_feet_frames"] = OR.frame_ranges(w2 > 0.5)
        # 0.04 s on each side of the flights, minus the frame bordering them: 0 at 25 fps.
        pin = pin_offsets(pin_low, stance, sigma=sigma, margin=math.ceil(fps / OR.FPS_REF) - 1)
        if supports is not None:
            # Torso on the ground: lowest point of the torso (buttocks, back, head) set at z = 0; the
            # limbs then adapt to it (feet raised by IK, hands planted).
            w = supports["torso"]
            pin = w * OR.smooth(-m["regions"]["tronc"], sigma) + (1.0 - w) * pin
            locs, infos = solve_all(rt, n_frames, dz + pin, fps)
            write_mocap(rig, locs, n_frames, mocap)
            m = OR.measure(human, soles, frames, fps, regions)
            # Upper body gone below the ground (elbow of a lying body, lower than the back):
            # body raised by that amount here, before repositioning the feet (otherwise the
            # nettoyage_auto layer would raise it afterwards, feet included).
            need = np.maximum(-m["regions"]["haut"] - 0.002, 0.0)
            lift = np.maximum(need, OR.smooth(need, sigma))
            appuis_info["upper_body_lift_m"] = OR.stats(lift)
            pin = pin + lift
        locs, infos = solve_all(rt, n_frames, dz + pin, fps)
        write_mocap(rig, locs, n_frames, mocap)
        m = OR.measure(human, soles, frames, fps)
        log(f"épinglage au sol : correction médiane {np.median(np.abs(pin)) * 100:.1f} cm, "
            f"max {np.abs(pin).max() * 100:.1f} cm")
        if supports is not None or args.deux_pieds:
            # Feet gone below the ground (other foot of a two-foot support, legs of a body
            # set down by the torso): ankle raised by that amount, leg solved by IK. With the
            # real supports, a planted foot left above the ground is also lowered to it (within the
            # limit of the straight leg).
            raise_ = {}
            for s in "lr":
                d = -m["low"][s]
                d[np.abs(d) < OR.MIN_CHANGE_M] = 0.0
                up_only = np.maximum(d, 0.0)
                want = up_only + (np.minimum(d, 0.0) * supports["foot"][s] if supports is not None else 0.0)
                want = OR.smooth(want, sigma)
                raise_[s] = np.where(up_only > 0.0, np.maximum(want, up_only), want)
            if max(np.abs(r).max() for r in raise_.values()) > 0.0:
                rt.foot_dz = raise_
                locs, infos = solve_all(rt, n_frames, dz + pin, fps)
                write_mocap(rig, locs, n_frames, mocap)
                m = OR.measure(human, soles, frames, fps)
            appuis_info["foot_raise_m"] = {s: OR.stats(raise_[s]) for s in "lr"}
            appuis_info["foot_raise_frames"] = {s: OR.frame_ranges(np.abs(raise_[s]) >= 0.005) for s in "lr"}
            log("pieds ramenés au sol : relevés de {:.1f} / {:.1f} cm au plus, descendus de {:.1f} / {:.1f} cm au plus "
                "(G / D)".format(raise_["l"].max() * 100, raise_["r"].max() * 100,
                                 -raise_["l"].min() * 100, -raise_["r"].min() * 100))
    contact_mocap = OR.contact_report(m, stance, fps, src_speed)

    # nettoyage_auto layer: body raised where it crosses the ground, feet locked.
    OR.clear_action(rig, auto)
    set_strip(rig, OR.TRACK_AUTO, auto, "COMBINE")
    auto_track.mute = False
    auto_info = {"enabled": not args.no_auto, "foot_lock_enabled": not (args.no_auto or args.no_foot_lock)}
    if not args.no_auto:
        auto_info["body_floor"] = OR.ground(rig, human, auto, 0, n_frames - 1, "corps", blend=OR.rescale_frames(3, fps),
                                            sigma=fps / OR.FPS_REF, soles=soles)
        log(f"corps relevé au-dessus du sol : correction max {auto_info['body_floor'].get('dz_max_m', 0) * 100:.1f} cm")
        if not args.no_foot_lock:
            auto_info["foot_lock"] = OR.lock_feet(rig, human, auto, 0, n_frames - 1, soles=soles, fps=fps,
                                                  knee_min=args.knee_min)
            log("pieds verrouillés : " + OR.plant_summary(auto_info["foot_lock"]))
        m = OR.measure(human, soles, frames, fps)
    contact = OR.contact_report(m, stance, fps, src_speed)

    # Work scene: source, helpers, texts, retouches reattached.
    move_to_collection(src, ensure_collection("source_bvh"))
    src.hide_render = True
    # Inspection: source armature raised by the global offset, source hips and
    # mannequin coincident (only the per-frame pinning and the auto layer separate them).
    src.location.z = dz
    src["decalage_sol_m"] = dz
    setup_scene(name, n_frames, fps)
    skipped = (auto_info.get("foot_lock") or {}).get("skipped", {})
    set_markers([("saut", contact["flight_ranges"]),
                 ("corps sous le sol", contact["penetration_ranges_body_below_minus_1cm"]),
                 ("pied G non verrouillé", [p["frames"] for p in skipped.get("l", [])]),
                 ("pied D non verrouillé", [p["frames"] for p in skipped.get("r", [])])])
    embed_texts()
    attach_retouch_layer(rig, retouches, keep_blend, keep_inf)
    n_ret = len(OR.channelbag(rig, retouches).fcurves)
    bpy.context.scene.frame_set(0)
    os.makedirs(os.path.dirname(blend), exist_ok=True)
    if existed:
        bpy.ops.wm.save_mainfile(compress=True)  # .blend1 backup copy kept
    else:
        bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True, relative_remap=True)
    log(f".blend : {os.path.relpath(blend, REPO)} (couche de retouches : {n_ret} courbes conservées)")

    arr = lambda key: np.array([i[key] for i in infos], dtype=float)
    report = {
        "source": {"bvh": os.path.relpath(bvh, REPO), "skipped_lines": args.skip, "frames": n_frames, "fps": fps,
                   "duration_s": round(n_frames / fps, 3), "leg_length_m": {s: round(v, 4) for s, v in legs_s.items()},
                   "arm_length_m": {s: round(v, 4) for s, v in arms_s.items()}},
        "target": {"generator": "MPFB 2.0.18, humain par défaut, squelette game_engine (blender/mannequin.blend)",
                   "bones": len(rig.data.bones), "height_m": round(height, 4), "leg_length_m": round(leg_target, 4),
                   "influences": influence_stats(human, rig)},
        "workfile": {"blend": os.path.relpath(blend, REPO), "created": not existed,
                     "layers": [f"{OR.TRACK_MOCAP}: {mocap.name}", f"{OR.TRACK_AUTO}: {auto.name}",
                                f"active: {retouches.name}"],
                     "retouch_fcurves": n_ret},
        "scale": round(scale, 5),
        "yaw_deg": round(yaw, 3),
        "facing": "repère du labo tourné de yaw autour de z ; yaw 180 : sujet face à -Y Blender (+Z glTF)",
        "subject_height_m": args.subject_height,
        "subject_height_scaled_m": round(args.subject_height * scale, 3) if args.subject_height else None,
        "arm_ratio": {s: round(v, 4) for s, v in rt.arm_ratio.items()},
        "ground_offset_m": round(dz, 4),
        **({"facing_constancy": round(facing_constancy, 3)} if facing_constancy is not None else {}),
        **({"recentering_m": [round(v, 4) for v in src.location.xy]} if args.center else {}),
        "ground_pin": {"enabled": not args.no_pin, "offset_m": OR.stats(pin),
                       "abs_median_m": round(float(np.median(np.abs(pin))), 4)},
        "params": {"forearm_twist": args.forearm_twist, "clavicle_gain": args.clavicle_gain,
                   "hand_floor_m": args.hand_floor,
                   "clavicle_max_deg": args.clavicle_max, "finger_curl_deg": args.finger_curl,
                   "knee_min_deg": args.knee_min, "hand_smoothing_frames_25fps": args.lisser_mains,
                   "arm_smoothing_frames_25fps": args.lisser_bras,
                   "arm_smoothing_max_deg_frame": arm_smoothing_deg},
        "mapping": {**ROT_MAP, NECK_BLEND[0]: f"slerp({NECK_BLEND[1]}, {NECK_BLEND[2]}, {NECK_BLEND[3]})",
                    "thigh/calf": "IK 2 os -> talus (charnière du fémur)",
                    "upperarm/lowerarm": "IK 2 os -> poignet relatif à l'épaule (charnière de l'humérus)",
                    "hand": "hand (correspondance d'axes distal/radial)",
                    "clavicle": "repos + élévation selon le bras", "doigts": "repos + flexion constante",
                    "Root": "immobile"},
        "ik": {
            "ankle_error_m": {s: OR.stats(arr(f"ankle_err_{s}")) for s in "lr"},
            "leg_clamped_frames": {s: int(arr(f"leg_clamped_{s}").sum()) for s in "lr"},
            "arm_clamped_frames": {s: int(arr(f"arm_clamped_{s}").sum()) for s in "lr"},
            "forearm_twist_deg": {s: OR.stats(arr(f"twist_{s}")) for s in "lr"},
            "clavicle_elevation_deg": {s: OR.stats(arr(f"clav_{s}")) for s in "lr"},
            "hand_floor_lift_m": {s: OR.stats(arr(f"hand_lift_{s}")) for s in "lr"},
            "hand_floor_lift_ranges": {s: OR.frame_ranges(arr(f"hand_lift_{s}") > 0) for s in "lr"},
        },
        "auto_cleanup": auto_info,
        "appuis": appuis_info,
        # contact: all layers computed here (mocap + nettoyage_auto); the export
        # replaces it with the measurement on the exported animation (retouches included).
        "contact": contact,
        "contact_mocap_layer": contact_mocap,
        "contact_auto_layers": contact,
        "contact_global_offset_only": {k: v for k, v in contact_global.items() if k != "slip"},
        "per_frame": {
            "lowest_sole_l": np.round(m["low"]["l"], 4).tolist(), "lowest_sole_r": np.round(m["low"]["r"], 4).tolist(),
            "body_min": np.round(m["body_min"], 4).tolist(),
            "foot_speed_l": np.round(m["speed"]["l"], 4).tolist(), "foot_speed_r": np.round(m["speed"]["r"], 4).tolist(),
            "source_foot_speed_l": np.round(src_speed["l"], 4).tolist(),
            "source_foot_speed_r": np.round(src_speed["r"], 4).tolist(),
            "forearm_twist_l": np.round(arr("twist_l"), 2).tolist(),
            "forearm_twist_r": np.round(arr("twist_r"), 2).tolist(),
            "stance": stance.astype(int).tolist(),
            "pin_offset": np.round(pin, 4).tolist(),
            "lowest_sole_global_offset_only": np.round(low_global, 4).tolist(),
            "hand_lift_l": np.round(arr("hand_lift_l"), 4).tolist(),
            "hand_lift_r": np.round(arr("hand_lift_r"), 4).tolist(),
            **({"support_torso": np.round(supports["torso"], 3).tolist(),
                "support_foot_l": np.round(supports["foot"]["l"], 3).tolist(),
                "support_foot_r": np.round(supports["foot"]["r"], 3).tolist(),
                "support_hand_l": np.round(supports["hand"]["l"], 3).tolist(),
                "support_hand_r": np.round(supports["hand"]["r"], 3).tolist()} if supports is not None else {}),
            **({"foot_raise_l": np.round(rt.foot_dz["l"], 4).tolist(),
                "foot_raise_r": np.round(rt.foot_dz["r"], 4).tolist()} if rt.foot_dz is not None else {}),
        },
        "elapsed_s": round(time.time() - t0, 1),
    }
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    for label, c in (("mocap", contact_mocap), ("mocap + auto", contact)):
        cs = c["lowest_sole_stance_m"]
        log(f"contact ({label}) : semelle la plus basse médiane {cs['median']:+.3f} m, {c['stance_within_1cm_pct']} % "
            f"à ±1 cm ; glissement G {c['slip']['l']['slide_distance_m']} m D {c['slip']['r']['slide_distance_m']} m ; "
            f"corps sous -1 cm {c['penetration_ranges_body_below_minus_1cm']}")
    log(f"rapport : {os.path.relpath(report_path, REPO)} ({report['elapsed_s']} s)")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
