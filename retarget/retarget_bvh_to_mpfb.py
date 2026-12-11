"""Retargeting d'une mocap Pose2Sim (BVH OpenSim) vers un humain MPFB standard, export GLB animé.

Usage (Blender 5.3, sans interface, extensions utilisateur chargées) :

    blender -b --python retarget/retarget_bvh_to_mpfb.py -- \
        --bvh mocap/calipso/trial1/kinematics/trial1_0-249_filt_butterworth_LSTM.bvh \
        --out assets/mannequins/mpfb_trial1.glb \
        --blend blender/retarget/trial1.blend --name trial1

Produits : le GLB (humain MPFB + armature game_engine + une action), un rapport JSON
de métriques à côté du GLB (<glb>.metrics.json) et, en option, un .blend d'inspection
contenant aussi le squelette source mis à l'échelle.

Méthode
-------
Source. Le BVH écrit par Pose2Sim (osim_to_bvh) donne, pour chaque corps OpenSim, sa
rotation globale exacte (Body.getTransformInGround) ; la pose « tous canaux à zéro »
correspond donc à la pose neutre OpenSim : corps alignés sur le sol, debout, bras le
long du corps, paumes vers l'avant (vérifié sur les marqueurs de poignet augmentés).
La première ligne du BVH est l'état par défaut du modèle (bras écartés à 82°) et non
une image de la prise : elle est écartée (--skip 1), si bien que l'image 0 de l'action
correspond à la ligne 0 du .mot (alignement vérifié sur le TRC). Import par l'opérateur
BVH de Blender (Y vers le haut -> Z vers le haut), rotation de --yaw autour de la
verticale (180° : le sujet regarde -Y Blender, soit +Z glTF, avant des modèles dans les
moteurs), puis lecture, à chaque image, de la position monde et de la rotation
G(t) = rotation monde du corps relative à la pose neutre.

1. Échelle : s = longueur de jambe MPFB / longueur de jambe source (hanche-genou +
   genou-cheville au repos, jambe source la plus longue pour que les deux chevilles
   restent atteignables), appliquée par l'échelle de l'objet armature source. Les
   positions sont mises à l'échelle autour de l'origine : le sol z = 0 reste au sol.
2. Bassin : rotation monde copiée sur le bassin OpenSim ; position choisie pour que le
   milieu des têtes de cuisse MPFB coïncide avec le milieu des hanches source (meilleure
   référence que l'origine du corps pelvis OpenSim, placée différemment). Os Root fixe.
3. Tronc, tête et pieds : rotation monde W = G(t) . A . B, où B est la rotation de repos
   de l'os MPFB et A la rotation constante qui aligne le repère anatomique MPFB (avant
   -Y, gauche +X) sur celui de la source au neutre. Les poses de repos du tronc, des
   jambes et des pieds se correspondent (debout, pieds à plat).
4. Jambes : IK analytique à 2 os (thigh, calf) vers la cheville source absolue (talus),
   plan de flexion donné par l'axe de charnière du genou porté par le fémur source
   (robuste jambe tendue ; écart médian de 1,5° avec le genou source réel).
5. Bras : IK analytique à 2 os (upperarm, lowerarm) vers une cible relative à l'épaule
   MPFB : épaule cible + (poignet - épaule) source x (bras cible / bras source). Plan de
   flexion donné par la charnière du coude portée par l'humérus source (écart médian de
   5° avec le coude réel). Clavicule élevée de 0,3° par degré d'élévation du bras
   au-delà de 30° (rythme scapulo-huméral simplifié, 30° au plus) : sans elle, pli
   marqué à l'aisselle bras levés.
6. Mains : correspondance d'axes explicite (axe distal poignet -> base du majeur, axe
   radial auriculaire -> index), mesurée sur la géométrie MPFB et posée au neutre
   OpenSim (doigts vers le bas, pouce en dehors). La moitié de la torsion de la main
   (autour de l'axe de l'avant-bras) est reportée sur lowerarm, contre l'effet
   « papillote » au poignet. Contrainte de sol : la cible du poignet est relevée si une
   articulation de la main passe sous 1,5 cm (fin de prise, main au sol).
7. Doigts : repos MPFB avec une légère flexion constante (12° en moyenne).
8. Cuisson : solveur Python direct (pas de contraintes ni de nla.bake). Pour chaque
   image, matrices monde cibles -> matrices locales (base de pose) -> clés quaternion
   (et position du bassin) dans une action nommée, à la cadence du BVH (25 i/s).
9. Contact au sol, mesuré sur les sommets évalués du maillage déformé (point le plus bas
   des semelles, à chaque image). Phases d'appui et d'envol lues sur la source (la prise
   contient de petits sauts). Passe 1 : décalage vertical global, pour que la médiane du
   point le plus bas sur les appuis soit à z = 0. Passe 2 : épinglage par image (bruit
   vertical de la source : réceptions sous le sol, fin de prise) : correction amenant la
   semelle la plus basse à z = 0 sur les appuis, interpolée sur les envols, lissée
   (--no-pin pour s'en tenir au décalage global). Glissement : vitesse horizontale du
   centre de semelle, comparée à celle des pieds source.
10. Export : humain MPFB (yeux d'aide inclus dans le masque, matériau gris neutre),
    influences limitées à 4 et normalisées, modificateurs hors armature appliqués
    (géométries d'aide exclues), seule l'action active exportée ; GLB relu et vérifié.
"""

import argparse
import importlib
import json
import math
import os
import struct
import sys
import time

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------
# Correspondances
# ---------------------------------------------------------------------------

# Os MPFB dont la rotation monde est copiée sur un corps OpenSim (décalage de repos A).
# Les hauteurs de repos placent spine_01 au niveau L5-L4, spine_02 au niveau L3-L2 et
# spine_03 sur le thorax : d'où lumbar4, lumbar2 et torso.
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
# Cou : moitié du chemin entre le thorax et la tête (la source n'a qu'une articulation).
NECK_BLEND = ("neck_01", "torso", "head", 0.5)
# Chaînes IK : (os 1, os 2, os de l'extrémité, corps source 1, 2, 3).
LEG_CHAINS = {
    side: (f"thigh_{side}", f"calf_{side}", f"foot_{side}", f"femur_{side}", f"tibia_{side}", f"talus_{side}")
    for side in "lr"
}
ARM_CHAINS = {
    side: (f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}", f"humerus_{side}", f"ulna_{side}", f"hand_{side}")
    for side in "lr"
}
FINGERS = ("index", "middle", "ring", "pinky")
# Répartition de la flexion des doigts par phalange (multiplie --finger-curl).
CURL_SPLIT = {"01": 0.8, "02": 1.3, "03": 0.8}


# Racine du dépôt (le script vit dans retarget/), pour des chemins relatifs dans le rapport.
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
    p.add_argument("--out", required=True, help="GLB de sortie")
    p.add_argument("--blend", default=None, help=".blend d'inspection (facultatif)")
    p.add_argument("--name", default=None, help="nom de l'action (défaut : préfixe du BVH)")
    p.add_argument("--report", default=None, help="rapport JSON (défaut : <glb sans extension>.metrics.json)")
    p.add_argument("--skip", type=int, default=1, help="lignes initiales du BVH à écarter (1 : état par défaut Pose2Sim)")
    p.add_argument("--scale", type=float, default=None, help="forcer le facteur d'échelle source")
    p.add_argument("--yaw", type=float, default=180.0,
                   help="rotation de la source autour de la verticale du labo (degrés) ; 180 : le sujet, "
                        "tourné vers +Y Blender dans le repère du labo, regarde -Y Blender = +Z glTF")
    p.add_argument("--ground", default="auto", help="décalage vertical global en m, ou 'auto'")
    p.add_argument("--forearm-twist", type=float, default=0.5, help="part de la torsion de la main reportée sur l'avant-bras")
    p.add_argument("--clavicle-gain", type=float, default=0.3, help="élévation de clavicule par degré d'élévation du bras au-delà du seuil")
    p.add_argument("--clavicle-max", type=float, default=30.0, help="élévation maximale de clavicule (degrés)")
    p.add_argument("--finger-curl", type=float, default=12.0, help="flexion des doigts au repos (degrés)")
    p.add_argument("--hand-floor", type=float, default=0.015,
                   help="hauteur minimale des articulations de la main au-dessus du sol (m) ; négatif : désactiver")
    p.add_argument("--no-pin", action="store_true",
                   help="ne pas épingler les semelles au sol image par image (décalage global seul)")
    p.add_argument("--no-eyes", action="store_true", help="ne pas inclure les yeux d'aide MPFB")
    p.add_argument("--subject-height", type=float, default=1.61, help="taille du sujet capté (m), pour le rapport")
    return p.parse_args(argv)


# ---------------------------------------------------------------------------
# Outils géométriques
# ---------------------------------------------------------------------------

def rot3(m):
    """Partie rotation (colonnes normalisées) d'une matrice 4x4 ou 3x3."""
    return m.to_3x3().normalized()


def mat4(rot, loc):
    m = rot.to_4x4()
    m.translation = loc
    return m


def ortho(v, axis):
    """Composante de v orthogonale à axis (unitaire), normalisée."""
    w = v - axis * v.dot(axis)
    return w.normalized()


def frame(y, h):
    """Repère orthonormé direct : colonnes (y, h, y x h)."""
    m = Matrix((y, h, y.cross(h))).transposed()
    return m


def two_bone_ik(root, target, l1, l2, bend_dir):
    """IK analytique à 2 os : position du joint intermédiaire et cible atteinte.

    bend_dir : direction (orthogonale à root->target) vers laquelle le joint s'écarte.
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
    """Angle de torsion (radians) du quaternion q autour de axis (unitaire)."""
    if q.w < 0.0:
        q = -q
    proj = Vector((q.x, q.y, q.z)).dot(axis)
    return 2.0 * math.atan2(proj, q.w)


# ---------------------------------------------------------------------------
# Scène
# ---------------------------------------------------------------------------

def reset_scene():
    """Vider la scène de démarrage (fichier de démarrage utilisateur chargé)."""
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
# Source BVH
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


def channelbag(ob):
    ad = ob.animation_data
    return anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)


def import_source(bvh_path, name, skip):
    """Importer le BVH et décaler l'action : ligne (skip + f) du BVH -> image f."""
    n_lines, frame_time = read_bvh_header(bvh_path)
    bpy.ops.import_anim.bvh(filepath=bvh_path, axis_forward="-Z", axis_up="Y", global_scale=1.0,
                            frame_start=1, update_scene_fps=True, use_fps_scale=False)
    src = bpy.context.object
    src.name = f"SRC_{name}"
    src.data.name = f"SRC_{name}"
    src.animation_data.action.name = f"SRC_{name}"
    # L'importeur place la ligne k à l'image k + 1.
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
    fps = round(1.0 / frame_time)
    sc = bpy.context.scene
    sc.render.fps, sc.render.fps_base = fps, 1.0
    sc.frame_start, sc.frame_end = 0, n_frames - 1
    src.data.display_type = "STICK"
    src.show_in_front = True
    return src, n_frames, fps


def source_rest_lengths(src):
    """Longueurs de repos (pose neutre, échelle 1) des jambes et des bras source."""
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


def sample_source(src, n_frames):
    """Positions monde (mises à l'échelle) et rotations G(t) de chaque corps OpenSim."""
    sc = bpy.context.scene
    names = [pb.name for pb in src.pose.bones]
    rest_inv = {n: src.data.bones[n].matrix_local.to_3x3().inverted() for n in names}
    pos = {n: [] for n in names}
    rot = {n: [] for n in names}
    mw = src.matrix_world.copy()
    ro = rot3(mw)  # rotation de l'objet (--yaw), échelle exclue
    for f in range(n_frames):
        sc.frame_set(f)
        for pb in src.pose.bones:
            pos[pb.name].append(mw @ pb.head)
            rot[pb.name].append((ro @ pb.matrix.to_3x3() @ rest_inv[pb.name] @ ro.transposed()).normalized())
    return pos, rot


# ---------------------------------------------------------------------------
# Humain MPFB
# ---------------------------------------------------------------------------

def build_human(with_eyes):
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mpfb")
    HumanService = importlib.import_module("bl_ext.blender_org.mpfb.services.humanservice").HumanService
    human = HumanService.create_human(scale=0.1)  # macros par défaut, en mètres
    rig = HumanService.add_builtin_rig(human, "game_engine", import_weights=True)
    human.name, human.data.name = "mannequin", "mannequin"
    rig.name, rig.data.name = "mannequin_rig", "mannequin_rig"

    # Matériau neutre de mannequin (pas de pack de peau installé).
    mat = bpy.data.materials.new("mannequin_gris")
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.55, 0.55, 0.55, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.6
    mat.diffuse_color = (0.55, 0.55, 0.55, 1.0)
    mat.roughness = 0.6
    human.data.materials.clear()
    human.data.materials.append(mat)

    # Yeux : sans pack de ressources, les orbites sont vides. Solution minimale : garder
    # les globes d'aide MPFB (helper-l/r-eye, 72 sommets chacun, pondérés à 100 % sur head)
    # dans le masque, avec le même matériau.
    mask = next(m for m in human.modifiers if m.type == "MASK")
    if with_eyes:
        keep = {human.vertex_groups[n].index for n in ("body", "helper-l-eye", "helper-r-eye")}
        vg = human.vertex_groups.new(name="body_eyes")
        sel = [v.index for v in human.data.vertices if any(g.group in keep and g.weight > 0.5 for g in v.groups)]
        vg.add(sel, 1.0, "REPLACE")
        mask.vertex_group = vg.name

    weights = limit_weights(human, rig)
    return human, rig, weights


def limit_weights(human, rig, limit=4):
    """Limiter à 4 influences d'os par sommet puis normaliser (résultat déterministe).

    Équivalent de vertex_group_limit_total + vertex_group_normalize_all (mode
    BONE_DEFORM), écrit en Python : sans interface, sur un humain MPFB fraîchement
    généré, l'opérateur de limitation se termine sans rien modifier (0 poids retiré).
    À égalité de poids, l'ordre alphabétique des os départage.
    """
    bones = {b.name for b in rig.data.bones if b.use_deform}
    groups = {g.index: g for g in human.vertex_groups if g.name in bones}
    before = removed = 0
    for v in human.data.vertices:
        ws = sorted(((g.weight, groups[g.group].name, g.group) for g in v.groups
                     if g.group in groups and g.weight > 0.0), key=lambda t: (-t[0], t[1]))
        before = max(before, len(ws))
        for _w, _n, gi in ws[limit:]:
            groups[gi].remove([v.index])
            removed += 1
        kept = ws[:limit]
        total = sum(w for w, _n, _g in kept)
        if kept and abs(total - 1.0) > 1e-6:
            for w, _n, gi in kept:
                groups[gi].add([v.index], w / total, "REPLACE")
    worst_n, worst_sum = 0, 0.0
    for v in human.data.vertices:
        ws = [g.weight for g in v.groups if g.group in groups and g.weight > 0.0]
        worst_n = max(worst_n, len(ws))
        if ws:
            worst_sum = max(worst_sum, abs(sum(ws) - 1.0))
    log(f"influences : {before} -> {worst_n} au plus par sommet ({removed} poids retirés), "
        f"écart max de somme {worst_sum:.1e}")
    return {"max_before": before, "max_after": worst_n, "removed": removed, "max_sum_error": worst_sum}


# ---------------------------------------------------------------------------
# Solveur
# ---------------------------------------------------------------------------

class Retargeter:
    def __init__(self, rig, pos, rot, scale, args, src_left, src_arms):
        self.rig, self.args = rig, args
        self.pos, self.rot, self.s = pos, rot, scale
        self.B = {b.name: b.matrix_local.copy() for b in rig.data.bones}
        self.Binv = {n: m.inverted() for n, m in self.B.items()}
        self.parent = {b.name: (b.parent.name if b.parent else None) for b in rig.data.bones}
        self.order = [b.name for b in rig.data.bones]  # ordre parent avant enfant
        head = lambda n: self.B[n].translation

        # Repères anatomiques (avant, gauche, haut) au repos : MPFB et source au neutre.
        up = Vector((0, 0, 1))
        left_t = (head("thigh_l") - head("thigh_r"))
        left_t.z = 0.0
        left_t.normalize()
        self.left_s = src_left
        A_t = Matrix((left_t.cross(up), left_t, up)).transposed()
        A_s = Matrix((self.left_s.cross(up), self.left_s, up)).transposed()
        self.A = A_s @ A_t.transposed()  # repère MPFB -> repère source

        # Bassin : milieu des hanches dans le repère local du bassin.
        self.hip_local = self.Binv["pelvis"] @ ((head("thigh_l") + head("thigh_r")) * 0.5)

        # Chaînes IK : longueurs et charnières de repos.
        self.chain = {}
        for kind, chains in (("leg", LEG_CHAINS), ("arm", ARM_CHAINS)):
            for side, (b1, b2, b3, *_ignored) in chains.items():
                d1 = head(b2) - head(b1)
                d2 = head(b3) - head(b2)
                if kind == "leg":
                    hinge = d1.cross(d2)  # flexion du genou : vers la gauche du sujet
                    if hinge.length < 1e-6 or hinge.normalized().dot(left_t) < 0.8:
                        hinge = left_t.copy()
                else:
                    hinge = d2.cross(d1)  # flexion du coude : vers la gauche du sujet
                hinge.normalize()
                self.chain[(kind, side)] = dict(l1=d1.length, l2=d2.length,
                                                rest1=frame(d1.normalized(), ortho(hinge, d1.normalized())),
                                                rest2=frame(d2.normalized(), ortho(hinge, d2.normalized())))

        # Mains : repère (distal, radial) MPFB au repos et repère source au neutre.
        self.hand_align = {}
        for side in "lr":
            d_t = (head(f"middle_01_{side}") - head(f"hand_{side}")).normalized()
            a_t = ortho(head(f"index_01_{side}") - head(f"pinky_01_{side}"), d_t)
            d_s = Vector((0, 0, -1))
            a_s = self.left_s.copy() if side == "l" else -self.left_s  # pouce en dehors, paume en avant
            self.hand_align[side] = frame(d_s, a_s) @ frame(d_t, a_t).transposed()

        # Doigts : flexion constante vers la paume.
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

        # Points de contrôle de la main (articulations et bouts des doigts, flexion comprise),
        # dans le repère local de l'os hand : contrainte « main au-dessus du sol ».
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

        # Longueurs de bras source (mises à l'échelle) pour la cible relative à l'épaule.
        self.arm_ratio = {}
        for side in "lr":
            c = self.chain[("arm", side)]
            self.arm_ratio[side] = (c["l1"] + c["l2"]) / (src_arms[side] * scale)
        self.prev_twist = {"l": None, "r": None}

    # Matrice monde de l'os b si sa base de pose est l'identité.
    def rest_child(self, P, b):
        par = self.parent[b]
        if par is None:
            return self.B[b].copy()
        return P[par] @ self.Binv[par] @ self.B[b]

    def solve(self, f, dz):
        """Matrices monde cibles de l'image f ; dz : décalage vertical global de la source."""
        pos, rot, A = self.pos, self.rot, self.A
        up = Vector((0, 0, dz))
        P, info = {}, {}

        def copy_rot(b, R_src):
            base = self.rest_child(P, b)
            P[b] = mat4(R_src @ A @ rot3(self.B[b]), base.translation)

        # Racine : immobile à l'origine (pas de « root motion »).
        P["Root"] = self.B["Root"].copy()
        # Bassin : orientation source, hanches sur les hanches source.
        Rp = rot["pelvis"][f] @ A @ rot3(self.B["pelvis"])
        hips = (pos["femur_l"][f] + pos["femur_r"][f]) * 0.5 + up
        P["pelvis"] = mat4(Rp, hips - Rp @ self.hip_local)

        for b in ("spine_01", "spine_02", "spine_03"):
            copy_rot(b, rot[ROT_MAP[b]][f])
        nb, s1, s2, t = NECK_BLEND
        q = rot[s1][f].to_quaternion().slerp(rot[s2][f].to_quaternion(), t)
        copy_rot(nb, q.to_matrix())
        copy_rot("head", rot["head"][f])

        # Bras.
        for side, (b1, b2, b3, j1, j2, j3) in ARM_CHAINS.items():
            clav = f"clavicle_{side}"
            P[clav] = self.rest_child(P, clav)
            S_s, W_s = pos[j1][f], pos[j3][f]
            # Élévation du bras source par rapport au thorax (0 : bras le long du corps).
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
            # Main : correspondance d'axes explicite (orientation monde indépendante de l'IK).
            Rh = rot[j3][f] @ self.hand_align[side] @ rot3(self.B[b3])
            # Sol : relever la cible du poignet si un point de la main passe sous le sol
            # (la cible relative à l'épaule, plus basse que l'épaule source, y conduit en fin de prise).
            lift = 0.0
            if self.args.hand_floor >= 0.0:
                low = min((T + Rh @ p).z for p in self.hand_pts[side])
                lift = max(self.args.hand_floor - low, 0.0)
                T = T + Vector((0, 0, lift))
            info[f"hand_lift_{side}"] = lift
            hinge = rot[j1][f] @ self.left_s
            u = (T - S).normalized()
            bend = hinge.cross(u)  # coude vers l'arrière quand le bras pend
            bend = bend.normalized() if bend.length > 1e-6 else ortho(Vector((0, 0, 1)), u)
            c = self.chain[("arm", side)]
            E, end, clamped = two_bone_ik(S, T, c["l1"], c["l2"], bend)
            y1 = (E - S).normalized()
            y2 = (end - E).normalized()
            R1 = frame(y1, ortho(hinge, y1)) @ c["rest1"].transposed()
            R2 = frame(y2, ortho(hinge, y2)) @ c["rest2"].transposed()
            P[b1] = mat4(R1 @ rot3(self.B[b1]), S)
            P[b2] = mat4(R2 @ rot3(self.B[b2]), E)
            # Report d'une part de la torsion main / avant-bras sur l'avant-bras.
            Rh0 = rot3(P[b2]) @ rot3(self.Binv[b2] @ self.B[b3])
            tw = swing_twist_angle((Rh @ Rh0.transposed()).to_quaternion(), y2)
            prev = self.prev_twist[side]
            if prev is not None:  # continuité : éviter les sauts de 2 pi
                tw += 2.0 * math.pi * round((prev - tw) / (2.0 * math.pi))
            self.prev_twist[side] = tw
            if self.args.forearm_twist:
                Rt = Matrix.Rotation(tw * self.args.forearm_twist, 3, y2)
                P[b2] = mat4(Rt @ rot3(P[b2]), E)
            P[b3] = mat4(Rh, end)
            info[f"twist_{side}"] = math.degrees(tw)
            info[f"wrist_err_{side}"] = (end - T).length
            info[f"arm_clamped_{side}"] = clamped

        # Jambes : chevilles absolues.
        for side, (b1, b2, b3, j1, j2, j3) in LEG_CHAINS.items():
            H = self.rest_child(P, b1).translation
            T = pos[j3][f] + up
            hinge = rot[j1][f] @ self.left_s
            u = (T - H).normalized()
            bend = u.cross(hinge)  # genou vers l'avant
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

        # Os restants (clavicules déjà posées, doigts, pouces) : base de pose constante.
        for b in self.order:
            if b not in P:
                local = self.finger_local.get(b, Matrix.Identity(4))
                P[b] = self.rest_child(P, b) @ local
        return P, info

    def to_local(self, P):
        """Matrices monde -> bases de pose (espace local de repos de chaque os)."""
        L = {}
        for b in self.order:
            par = self.parent[b]
            base = self.B[b] if par is None else P[par] @ self.Binv[par] @ self.B[b]
            L[b] = base.inverted() @ P[b]
        return L


def solve_all(rt, n_frames, dz):
    """Résoudre toutes les images ; dz : scalaire ou tableau (un décalage par image)."""
    dz = np.broadcast_to(np.asarray(dz, dtype=float), (n_frames,))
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


def write_action(rig, locs, n_frames, name):
    """Écrire une action propre : quaternions pour tous les os, position du bassin seul."""
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.scale = (1, 1, 1)
    old = bpy.data.actions.get(name)
    if old is not None:
        bpy.data.actions.remove(old)
    act = bpy.data.actions.new(name)
    act.use_fake_user = False
    rig.animation_data_create()
    rig.animation_data.action = act
    slot = rig.animation_data.action_slot
    if slot is None:
        slot = act.slots.new(id_type="OBJECT", name=rig.name)
        rig.animation_data.action_slot = slot
    cb = anim_utils.action_ensure_channelbag_for_slot(act, slot)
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
                q = -q  # continuité du signe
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
    log(f"action '{name}' : {len(cb.fcurves)} courbes, {n_frames} images "
        f"(translation résiduelle hors bassin {max_loc * 1000:.3f} mm)")
    return act


# ---------------------------------------------------------------------------
# Mesures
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


def sole_indices(human):
    """Sommets de semelle (z < 2 cm au repos) du maillage évalué, par côté."""
    rig = human.parent
    ad = rig.animation_data
    saved = ad.action if ad else None
    if ad:
        ad.action = None
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    co = evaluated_coords(human)
    if ad:
        ad.action = saved
    sole = co[:, 2] < 0.02
    height = float(co[:, 2].max() - co[:, 2].min())
    return {"l": np.where(sole & (co[:, 0] > 0))[0], "r": np.where(sole & (co[:, 0] < 0))[0]}, height, len(co)


def measure(human, soles, n_frames, fps):
    sc = bpy.context.scene
    low = {"l": np.zeros(n_frames), "r": np.zeros(n_frames)}
    cen = {"l": np.zeros((n_frames, 2)), "r": np.zeros((n_frames, 2))}
    body_min = np.zeros(n_frames)
    for f in range(n_frames):
        sc.frame_set(f)
        co = evaluated_coords(human)
        body_min[f] = co[:, 2].min()
        for s in "lr":
            c = co[soles[s]]
            low[s][f] = c[:, 2].min()
            cen[s][f] = c[:, :2].mean(axis=0)
    speed = {s: np.linalg.norm(np.gradient(cen[s], axis=0), axis=1) * fps for s in "lr"}
    return low, speed, body_min


def stats(a):
    a = np.asarray(a, dtype=float)
    return {"min": round(float(a.min()), 4), "median": round(float(np.median(a)), 4),
            "p95": round(float(np.percentile(a, 95)), 4), "max": round(float(a.max()), 4)}


def source_contacts(pos, n_frames, tol=0.03):
    """Phases d'appui d'après la source : pied au sol si son point le plus bas
    (calcanéum ou orteils OpenSim) est à moins de tol au-dessus du niveau d'appui
    (médiane, sur la prise, du plus bas des deux pieds). La prise contient de petits
    sauts (vidéo et TRC) : ces images d'envol sont exclues du critère de contact."""
    h = {s: np.array([min(pos[f"calcn_{s}"][f].z, pos[f"toes_{s}"][f].z) for f in range(n_frames)]) for s in "lr"}
    level = float(np.median(np.minimum(h["l"], h["r"])))
    foot = {s: h[s] < level + tol for s in "lr"}
    return foot["l"] | foot["r"], foot, level


def pin_offsets(sole_min, stance, sigma=1.0):
    """Correction verticale par image amenant la semelle la plus basse à z = 0 sur les
    images d'appui ; interpolation linéaire sur les envols ; lissage gaussien léger
    (sigma en images) pour ne pas injecter de tremblement."""
    idx = np.arange(len(sole_min))
    if not stance.any():
        return np.zeros(len(sole_min))
    c = np.interp(idx, idx[stance], -sole_min[stance])
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(c, r, mode="edge"), k, mode="valid")


def frame_ranges(mask):
    """Plages d'images [début, fin] où mask est vrai."""
    out, start = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append([start, i - 1])
            start = None
    return out


def contact_report(low, speed, body_min, src_speed, stance, fps, thr=0.02):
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
    for s in "lr":
        c = low[s] < thr  # pied cible posé (semelle à moins de 2 cm du sol)
        sp, ss = speed[s][c], src_speed[s][c]
        rep["slip"][s] = {
            "contact_frames": int(c.sum()),
            "speed_m_s": stats(sp) if c.any() else None,
            "slide_distance_m": round(float(sp.sum() / fps), 4) if c.any() else 0.0,
            "source_speed_m_s": stats(ss) if c.any() else None,
            "source_slide_distance_m": round(float(ss.sum() / fps), 4) if c.any() else 0.0,
        }
    return rep


# ---------------------------------------------------------------------------
# Export et vérification du GLB
# ---------------------------------------------------------------------------

def export_glb(human, rig, path, name):
    bpy.ops.object.select_all(action="DESELECT")
    human.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.context.scene.frame_set(0)
    bpy.ops.export_scene.gltf(
        filepath=path, export_format="GLB", use_selection=True,
        export_apply=True,               # masque des géométries d'aide appliqué, armature conservée
        export_yup=True, export_texcoords=True, export_normals=True,
        export_materials="EXPORT", export_cameras=False, export_lights=False, export_extras=False,
        export_skins=True, export_influence_nb=4, export_all_influences=False, export_def_bones=False,
        export_morph=False,
        # ACTIVE_ACTIONS : seule l'action active part ; en mode ACTIONS, l'action du squelette
        # source (os pelvis, head, hand_* homonymes) serait aussi exportée sur l'armature MPFB.
        export_animations=True, export_animation_mode="ACTIVE_ACTIONS", export_force_sampling=True,
        export_nla_strips_merged_animation_name=name,
        export_frame_range=False, export_anim_slide_to_zero=False, export_optimize_animation_size=True,
        export_reset_pose_bones=True, export_rest_position_armature=True,
    )


def inspect_glb(path):
    """Relire le GLB : os, sommets, triangles, animations, durée, boîte englobante."""
    with open(path, "rb") as fh:
        data = fh.read()
    length = struct.unpack_from("<I", data, 8)[0]
    clen = struct.unpack_from("<I", data, 12)[0]
    gl = json.loads(data[20:20 + clen])
    acc = gl["accessors"]
    out = {"bytes": len(data), "declared_bytes": length, "nodes": len(gl.get("nodes", [])),
           "skins": [len(s["joints"]) for s in gl.get("skins", [])], "meshes": [], "animations": [],
           "materials": [m.get("name") for m in gl.get("materials", [])]}
    for m in gl.get("meshes", []):
        for prim in m["primitives"]:
            pa = acc[prim["attributes"]["POSITION"]]
            out["meshes"].append({
                "name": m.get("name"), "vertices": pa["count"],
                "triangles": acc[prim["indices"]]["count"] // 3 if "indices" in prim else None,
                "min": [round(x, 4) for x in pa["min"]], "max": [round(x, 4) for x in pa["max"]],
                "joints_sets": sum(1 for k in prim["attributes"] if k.startswith("JOINTS_")),
                "morph_targets": len(prim.get("targets", [])),
            })
    for a in gl.get("animations", []):
        tmax = max(acc[s["input"]]["max"][0] for s in a["samplers"])
        tmin = min(acc[s["input"]]["min"][0] for s in a["samplers"])
        out["animations"].append({"name": a.get("name"), "channels": len(a["channels"]),
                                  "t_min": round(tmin, 4), "t_max": round(tmax, 4)})
    return out


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def main():
    t0 = time.time()
    args = parse_args()
    bvh = os.path.abspath(args.bvh)
    out = os.path.abspath(args.out)
    name = args.name or os.path.basename(bvh).split("_")[0]
    report_path = args.report or os.path.splitext(out)[0] + ".metrics.json"

    reset_scene()
    src, n_frames, fps = import_source(bvh, name, args.skip)
    src.rotation_euler = (0.0, 0.0, math.radians(args.yaw))
    bpy.context.view_layer.update()
    legs_s, arms_s, src_left = source_rest_lengths(src)
    human, rig, weights = build_human(not args.no_eyes)

    B = rig.data.bones
    leg_t = {s: (B[f"calf_{s}"].head_local - B[f"thigh_{s}"].head_local).length
                + (B[f"foot_{s}"].head_local - B[f"calf_{s}"].head_local).length for s in "lr"}
    # Jambe source de référence : la plus longue, pour que les deux chevilles restent
    # atteignables jambe tendue (la moyenne laisse la jambe droite en butée sur 93 images).
    leg_target = 0.5 * (leg_t["l"] + leg_t["r"])
    leg_source = max(legs_s.values())
    scale = args.scale or leg_target / leg_source
    src.scale = (scale, scale, scale)
    src.rotation_euler = (0.0, 0.0, math.radians(args.yaw))
    bpy.context.view_layer.update()
    log(f"échelle source s = {scale:.4f} (jambe MPFB {leg_target:.4f} m / jambe source {leg_source:.4f} m, "
        f"G {legs_s['l']:.4f} D {legs_s['r']:.4f})")

    pos, rot = sample_source(src, n_frames)
    rt = Retargeter(rig, pos, rot, scale, args, src_left, arms_s)
    soles, height, n_eval = sole_indices(human)
    log(f"mannequin : hauteur {height:.3f} m, {n_eval} sommets évalués, semelles {len(soles['l'])}+{len(soles['r'])} sommets")

    # Passe 1 : sans décalage, mesure du contact ; passe 2 : décalage global choisi pour
    # que la médiane du point de semelle le plus bas, sur les images d'appui, soit à z = 0.
    stance, _stance_foot, level = source_contacts(pos, n_frames)
    log(f"appui source : {int(stance.sum())} images d'appui, {int((~stance).sum())} d'envol "
        f"(niveau d'appui source {level * 100:+.1f} cm)")
    if args.ground == "auto":
        locs, _ = solve_all(rt, n_frames, 0.0)
        write_action(rig, locs, n_frames, name)
        low, _, _ = measure(human, soles, n_frames, fps)
        dz = -float(np.median(np.minimum(low["l"], low["r"])[stance]))
        log(f"décalage vertical global : {dz * 100:+.2f} cm")
    else:
        dz = float(args.ground)
    locs, infos = solve_all(rt, n_frames, dz)
    write_action(rig, locs, n_frames, name)
    low, speed, body_min = measure(human, soles, n_frames, fps)

    # Vitesse horizontale des pieds source (milieu calcanéum-orteils), pour comparaison.
    src_speed = {}
    for s in "lr":
        mid = np.array([[(pos[f"calcn_{s}"][f] + pos[f"toes_{s}"][f]).x * 0.5,
                         (pos[f"calcn_{s}"][f] + pos[f"toes_{s}"][f]).y * 0.5] for f in range(n_frames)])
        src_speed[s] = np.linalg.norm(np.gradient(mid, axis=0), axis=1) * fps
    contact_global = contact_report(low, speed, body_min, src_speed, stance, fps)
    low_global = np.minimum(low["l"], low["r"])

    # Passe 3 : épinglage des semelles au sol sur les images d'appui (bruit vertical de la
    # source : ±2 à 4 cm, réceptions de sauts sous le sol, fin de prise à -7 cm).
    pin = np.zeros(n_frames)
    if not args.no_pin:
        pin = pin_offsets(low_global, stance)
        locs, infos = solve_all(rt, n_frames, dz + pin)
        write_action(rig, locs, n_frames, name)
        low, speed, body_min = measure(human, soles, n_frames, fps)
        log(f"épinglage au sol : correction médiane {np.median(np.abs(pin)) * 100:.1f} cm, "
            f"max {np.abs(pin).max() * 100:.1f} cm")
    contact = contact_report(low, speed, body_min, src_speed, stance, fps)

    # Export puis vérification du GLB.
    os.makedirs(os.path.dirname(out), exist_ok=True)
    export_glb(human, rig, out, name)
    glb = inspect_glb(out)
    log(f"GLB : {glb['bytes'] / 1e6:.2f} Mo, os {glb['skins']}, maillages {glb['meshes']}, animations {glb['animations']}")

    arr = lambda key: np.array([i[key] for i in infos], dtype=float)
    report = {
        "source": {"bvh": os.path.relpath(bvh, REPO), "skipped_lines": args.skip, "frames": n_frames, "fps": fps,
                   "duration_s": round(n_frames / fps, 3), "leg_length_m": {s: round(v, 4) for s, v in legs_s.items()},
                   "arm_length_m": {s: round(v, 4) for s, v in arms_s.items()}},
        "target": {"generator": "MPFB 2.0.18, humain par défaut, squelette game_engine",
                   "bones": len(rig.data.bones), "height_m": round(height, 4), "leg_length_m": round(leg_target, 4),
                   "eyes": not args.no_eyes, "weights": weights},
        "scale": round(scale, 5),
        "yaw_deg": args.yaw,
        "facing": "repère du labo tourné de yaw autour de z ; yaw 180 : sujet face à -Y Blender (+Z glTF)",
        "subject_height_m": args.subject_height,
        "subject_height_scaled_m": round(args.subject_height * scale, 3),
        "arm_ratio": {s: round(v, 4) for s, v in rt.arm_ratio.items()},
        "ground_offset_m": round(dz, 4),
        "ground_pin": {"enabled": not args.no_pin, "offset_m": stats(pin),
                       "abs_median_m": round(float(np.median(np.abs(pin))), 4)},
        "params": {"forearm_twist": args.forearm_twist, "clavicle_gain": args.clavicle_gain,
                   "hand_floor_m": args.hand_floor,
                   "clavicle_max_deg": args.clavicle_max, "finger_curl_deg": args.finger_curl},
        "mapping": {**ROT_MAP, NECK_BLEND[0]: f"slerp({NECK_BLEND[1]}, {NECK_BLEND[2]}, {NECK_BLEND[3]})",
                    "thigh/calf": "IK 2 os -> talus (charnière du fémur)",
                    "upperarm/lowerarm": "IK 2 os -> poignet relatif à l'épaule (charnière de l'humérus)",
                    "hand": "hand (correspondance d'axes distal/radial)",
                    "clavicle": "repos + élévation selon le bras", "doigts": "repos + flexion constante",
                    "Root": "immobile"},
        "ik": {
            "ankle_error_m": {s: stats(arr(f"ankle_err_{s}")) for s in "lr"},
            "leg_clamped_frames": {s: int(arr(f"leg_clamped_{s}").sum()) for s in "lr"},
            "arm_clamped_frames": {s: int(arr(f"arm_clamped_{s}").sum()) for s in "lr"},
            "forearm_twist_deg": {s: stats(arr(f"twist_{s}")) for s in "lr"},
            "clavicle_elevation_deg": {s: stats(arr(f"clav_{s}")) for s in "lr"},
            "hand_floor_lift_m": {s: stats(arr(f"hand_lift_{s}")) for s in "lr"},
            "hand_floor_lift_ranges": {s: frame_ranges(arr(f"hand_lift_{s}") > 0) for s in "lr"},
        },
        "contact": contact,
        "contact_global_offset_only": {k: v for k, v in contact_global.items() if k != "slip"},
        "glb": glb,
        "per_frame": {
            "lowest_sole_l": np.round(low["l"], 4).tolist(), "lowest_sole_r": np.round(low["r"], 4).tolist(),
            "body_min": np.round(body_min, 4).tolist(),
            "foot_speed_l": np.round(speed["l"], 4).tolist(), "foot_speed_r": np.round(speed["r"], 4).tolist(),
            "source_foot_speed_l": np.round(src_speed["l"], 4).tolist(),
            "source_foot_speed_r": np.round(src_speed["r"], 4).tolist(),
            "forearm_twist_l": np.round(arr("twist_l"), 2).tolist(),
            "forearm_twist_r": np.round(arr("twist_r"), 2).tolist(),
            "stance": stance.astype(int).tolist(),
            "pin_offset": np.round(pin, 4).tolist(),
            "lowest_sole_global_offset_only": np.round(low_global, 4).tolist(),
            "hand_lift_l": np.round(arr("hand_lift_l"), 4).tolist(),
            "hand_lift_r": np.round(arr("hand_lift_r"), 4).tolist(),
        },
        "elapsed_s": None,
    }

    if args.blend:
        blend = os.path.abspath(args.blend)
        os.makedirs(os.path.dirname(blend), exist_ok=True)
        move_to_collection(src, ensure_collection("source_bvh"))
        for ob in (human, rig):
            move_to_collection(ob, ensure_collection("mannequin"))
        src.hide_render = True
        # Inspection : squelette source relevé du décalage global, hanches source et
        # mannequin confondues (seul l'épinglage par image les sépare encore).
        src.location.z = dz
        src["decalage_sol_m"] = dz
        bpy.context.scene.frame_set(0)
        if os.path.exists(blend):
            os.remove(blend)  # pas de copie de sauvegarde .blend1 à chaque relance
        bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
        log(f".blend : {blend}")

    report["elapsed_s"] = round(time.time() - t0, 1)
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    c, cs = contact, contact["lowest_sole_stance_m"]
    log(f"contact (appui) : semelle la plus basse min {cs['min']:+.3f} médiane {cs['median']:+.3f} "
        f"p95 {cs['p95']:+.3f} m ; {c['stance_within_1cm_pct']} % à ±1 cm ; envol max "
        f"{c['lowest_sole_flight_max_m']} m ; pénétrations corps {c['penetration_ranges_body_below_minus_1cm']}")
    log(f"rapport : {report_path} ({report['elapsed_s']} s)")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
