"""Rendus de validation du retargeting (Workbench, rapide), à lancer sur un .blend produit.

blender -b <trial1.blend> --python render_validation.py -- <dossier_sortie> [images...]

Produit :
  planche/<f>_face.png, planche/<f>_profil.png  rendus orthographiques 2 m x 2 m
  planche/joints.json                          articulations source (monde) pour la surimpression
  gros_plans/<f>_<zone>.png                    gros plans de déformation
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
OUT = argv[0]
FRAMES = [int(x) for x in argv[1:]] or [0, 35, 70, 106, 141, 177, 212, 248]
CLOSE_FRAMES = [106, 177]

sc = bpy.context.scene
src = next(o for o in bpy.data.objects if o.name.startswith("SRC_"))
rig = bpy.data.objects["mannequin_rig"]
human = bpy.data.objects["mannequin"]
src.hide_render = True
rig.hide_render = True

sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"
sh.color_type = "MATERIAL"
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.show_shadows = False
sc.render.film_transparent = False
sc.world.color = (0.9, 0.9, 0.9) if sc.world else None
sc.display.render_aa = "8"
sc.render.image_settings.file_format = "PNG"

# Sol visible (plan gris clair) pour juger le contact.
me = bpy.data.meshes.new("sol")
me.from_pydata([(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [], [(0, 1, 2, 3)])
sol = bpy.data.objects.new("sol", me)
mat = bpy.data.materials.new("sol")
mat.diffuse_color = (0.8, 0.8, 0.75, 1.0)
me.materials.append(mat)
sc.collection.objects.link(sol)

cam = bpy.data.objects.new("cam_val", bpy.data.cameras.new("cam_val"))
sc.collection.objects.link(cam)
sc.camera = cam


def look(loc, target):
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def render(path):
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


# --- Planche orthographique : face (caméra côté +Y, le sujet regarde +Y) et profil gauche.
os.makedirs(os.path.join(OUT, "planche"), exist_ok=True)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.0
cam.data.clip_end = 100
sc.render.resolution_x = sc.render.resolution_y = 400
sol.hide_render = True  # la planche montre le sol par un trait, comme la planche de référence
joints = {}
bones = [pb.name for pb in src.pose.bones]
# Face : caméra du côté vers lequel regarde le sujet (moyenne de l'axe avant du bassin MPFB).
fy = 0.0
for f in FRAMES:
    sc.frame_set(f)
    fy += (rig.matrix_world @ rig.pose.bones["pelvis"].matrix).to_3x3().col[2].y
side = 1.0 if fy > 0 else -1.0
VIEWS = {"face": ((0, 10 * side, 1.0), (0, 0, 1.0)), "profil": ((-10, 0, 1.0), (0, 0, 1.0))}
right_axes = {}
for f in FRAMES:
    sc.frame_set(f)
    joints[f] = {n: list(src.matrix_world @ src.pose.bones[n].head) for n in bones}
    joints[f].update({n + "_tail": list(src.matrix_world @ src.pose.bones[n].tail) for n in ("head", "hand_l", "hand_r")})
    joints[f]["mpfb"] = {pb.name: list(rig.matrix_world @ pb.head) for pb in rig.pose.bones}
    for view, (loc, tgt) in VIEWS.items():
        look(loc, tgt)
        bpy.context.view_layer.update()
        right_axes[view] = list(cam.matrix_world.to_3x3().col[0])
        render(os.path.join(OUT, "planche", f"{f:03d}_{view}.png"))
with open(os.path.join(OUT, "planche", "joints.json"), "w") as fh:
    json.dump({"frames": joints, "right_axes": right_axes}, fh)

# --- Gros plans de déformation (perspective).
os.makedirs(os.path.join(OUT, "gros_plans"), exist_ok=True)
cam.data.type = "PERSP"
cam.data.lens = 50
sol.hide_render = False
sc.render.resolution_x = sc.render.resolution_y = 360


def wpos(b):
    return rig.matrix_world @ rig.pose.bones[b].head


def frame_axes():
    """Avant et gauche du bassin MPFB à l'image courante."""
    m = rig.matrix_world @ rig.pose.bones["pelvis"].matrix
    fwd = m.to_3x3() @ Vector((0, 0, 1))  # axe Z de l'os pelvis : vers l'avant au repos
    fwd.z = 0
    if fwd.length < 1e-6:
        fwd = Vector((0, 1, 0))
    fwd.normalize()
    left = Vector((0, 0, 1)).cross(fwd)
    return fwd, left


ZONES = {
    "epaule_g": ("upperarm_l", 0.55, (1.0, 0.6, 0.35)),
    "epaule_d": ("upperarm_r", 0.55, (1.0, -0.6, 0.35)),
    "coude_g": ("lowerarm_l", 0.5, (0.8, 0.8, 0.2)),
    "coude_d": ("lowerarm_r", 0.5, (0.8, -0.8, 0.2)),
    "poignet_g": ("hand_l", 0.4, (0.8, 0.8, 0.2)),
    "poignet_d": ("hand_r", 0.4, (0.8, -0.8, 0.2)),
    "hanche_g": ("thigh_l", 0.7, (1.0, 0.5, 0.1)),
    "genou_g": ("calf_l", 0.6, (1.0, 0.5, 0.1)),
    "genou_d": ("calf_r", 0.6, (1.0, -0.5, 0.1)),
    "mains": ("pelvis", 1.3, (1.0, 0.0, 0.15)),
    "corps": ("pelvis", 2.2, (1.0, 0.7, 0.3)),
}
CLOSE = [(f, z) for f in (106, 177) for z in ("epaule_g", "epaule_d", "coude_g", "poignet_g", "hanche_g", "genou_g")]
CLOSE += [(102, "poignet_g"), (202, "poignet_d"), (0, "mains"), (141, "coude_d"), (248, "corps"), (248, "genou_d")]
for f, zone in CLOSE:
    sc.frame_set(f)
    fwd, left = frame_axes()
    bone, dist, (kf, kl, kz) = ZONES[zone]
    target = wpos(bone)
    d = (fwd * kf + left * kl + Vector((0, 0, kz))).normalized()
    look(target + d * dist, target)
    render(os.path.join(OUT, "gros_plans", f"{f:03d}_{zone}.png"))
print("RENDUS OK", OUT)
