"""Retargeting validation renders (Workbench, fast), to run on a produced .blend.

blender -b <trial1.blend> --python render_validation.py -- <output_dir> [frames...]

Outputs:
  planche/<f>_face.png, planche/<f>_profil.png  2 m x 2 m orthographic renders
  planche/joints.json                          source joints (world) for the overlay
  gros_plans/<f>_<zone>.png                    deformation close-ups
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
OUT = argv[0]

sc = bpy.context.scene
DERNIERE = sc.frame_end
# Frames of the sheet, and frames of the close-ups (six zones each, plus isolated views).
# CALIPSO by default; other takes: own frames (saut) or spread over the duration.
PLANCHE = [0, 35, 70, 106, 141, 177, 212, 248]
GROS = [106, 177]
ISOLES = [(102, "poignet_g"), (202, "poignet_d"), (0, "mains"), (141, "coude_d"), (248, "corps"), (248, "genou_d")]
if sc.name == "saut":  # rest, countermovement, takeoff, apex, landing, absorption, recovery, end
    PLANCHE = [0, 144, 184, 203, 224, 264, 312, 434]
    GROS = [144, 203]
    ISOLES = [(0, "mains"), (184, "corps"), (224, "corps"), (264, "hanche_d"), (264, "corps"), (264, "genou_d")]
elif sc.name == "waack":  # arms, support, descent, knee and hand on the ground, rise, fast arms, end
    PLANCHE = [49, 386, 480, 820, 862, 935, 1150, 1620]
    GROS = [386, 1150]
    ISOLES = [(0, "mains"), (862, "corps"), (862, "genou_d"), (935, "corps"), (935, "hanche_d"), (1150, "poignet_d")]
elif DERNIERE != 248:
    PLANCHE = [round(i * DERNIERE / 7) for i in range(8)]
    GROS = [PLANCHE[2], PLANCHE[5]]
    ISOLES = [(0, "mains"), (PLANCHE[1], "poignet_g"), (PLANCHE[3], "poignet_d"), (PLANCHE[4], "coude_d"),
              (DERNIERE, "corps"), (DERNIERE, "genou_d")]
FRAMES = [int(x) for x in argv[1:]] or PLANCHE

src = next(o for o in bpy.data.objects if o.name.startswith("SRC_"))
rig = bpy.data.objects["mannequin_rig"]
human = bpy.data.objects["mannequin"]
src.hide_render = True
rig.hide_render = True
for ob in bpy.data.objects:  # workfile helpers (ground, camera, sun) excluded from rendering
    if any(c.name == "reperes" for c in ob.users_collection):
        ob.hide_render = True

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

# Visible ground (light grey plane) to judge the contact.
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


# --- Orthographic sheet: front (camera on the +Y side, the subject faces +Y) and left profile.
os.makedirs(os.path.join(OUT, "planche"), exist_ok=True)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.0
cam.data.clip_end = 100
sc.render.resolution_x = sc.render.resolution_y = 400
sol.hide_render = True  # the sheet shows the ground as a line, like the reference sheet
joints = {}
bones = [pb.name for pb in src.pose.bones]
# Front: camera on the side the subject faces (mean of the forward axis of the MPFB pelvis).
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

# --- Deformation close-ups (perspective).
os.makedirs(os.path.join(OUT, "gros_plans"), exist_ok=True)
cam.data.type = "PERSP"
cam.data.lens = 50
sol.hide_render = False
sc.render.resolution_x = sc.render.resolution_y = 360


def wpos(b):
    return rig.matrix_world @ rig.pose.bones[b].head


def frame_axes():
    """Forward and left of the MPFB pelvis at the current frame."""
    m = rig.matrix_world @ rig.pose.bones["pelvis"].matrix
    fwd = m.to_3x3() @ Vector((0, 0, 1))  # Z axis of the pelvis bone: forward at rest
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
    "hanche_d": ("thigh_r", 0.7, (1.0, -0.5, 0.1)),
    "genou_g": ("calf_l", 0.6, (1.0, 0.5, 0.1)),
    "genou_d": ("calf_r", 0.6, (1.0, -0.5, 0.1)),
    "mains": ("pelvis", 1.3, (1.0, 0.0, 0.15)),
    "corps": ("pelvis", 2.2, (1.0, 0.7, 0.3)),
}
CLOSE = [(f, z) for f in GROS for z in ("epaule_g", "epaule_d", "coude_g", "poignet_g", "hanche_g", "genou_g")]
for f, zone in CLOSE + ISOLES:
    sc.frame_set(f)
    fwd, left = frame_axes()
    bone, dist, (kf, kl, kz) = ZONES[zone]
    target = wpos(bone)
    d = (fwd * kf + left * kl + Vector((0, 0, kz))).normalized()
    look(target + d * dist, target)
    render(os.path.join(OUT, "gros_plans", f"{f:03d}_{zone}.png"))
print("RENDUS OK", OUT)
