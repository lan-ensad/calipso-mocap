"""Front / profile tracking renders of a take, with fixed framing, to compare two states.

Usage (Blender 5.3, headless), on a workfile:

    blender -b blender/animation/trial1.blend --python retarget/validation/suivi_face_profil.py -- \
        <dir> [frames...] [--centre X Y] [--largeur 3.0] [--hauteur 2.2] [--ppm 250]

Two horizontal orthographic cameras, at pelvis height (0.9 m), one facing the
subject, the other in profile (left side of the subject). The framing depends only on the take:
horizontal centre = median position of the hips of the source armature (SRC_<take>) over
the whole take, or --centre; fixed width and height; direction of the front view
derived from the mean pelvis direction over the whole take. Two successive renders
of the same take (before / after a correction) therefore overlap to the pixel.

Outputs: <dir>/<frame>_face.png and <frame>_profil.png (transparent background: the
compositing, planche_suivi.py, adds ground, grid and tint of the penetrations) and
<dir>/cadrage.json (frame of reference of the images: centre, scale, axes, rendered frames).
Default frames: eight frames spread over the take.
"""
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0]
opts = {"--centre": None, "--largeur": 3.0, "--hauteur": 2.2, "--ppm": 250.0}
frames = []
i = 1
while i < len(argv):
    a = argv[i]
    if a == "--centre":
        opts[a] = (float(argv[i + 1]), float(argv[i + 2]))
        i += 3
    elif a in opts:
        opts[a] = float(argv[i + 1])
        i += 2
    else:
        frames.append(int(a))
        i += 1

sc = bpy.context.scene
rig = next(o for o in sc.objects if o.type == "ARMATURE" and o.name.split(".")[0] == "mannequin_rig")
human = next(o for o in sc.objects if o.type == "MESH" and o.parent == rig)
src = next((o for o in bpy.data.objects if o.name.startswith("SRC_")), None)
f0, f1 = sc.frame_start, sc.frame_end
frames = frames or [round(f0 + k * (f1 - f0) / 7) for k in range(8)]

for ob in sc.objects:  # only the mannequin is rendered
    ob.hide_render = ob != human

# Framing: horizontal centre and facing direction, over the whole take.
hips, fwd = [], Vector((0.0, 0.0))
for f in range(f0, f1 + 1, 5):
    sc.frame_set(f)
    if src is not None:
        p = src.pose.bones
        hips.append(list((src.matrix_world @ ((p["femur_l"].head + p["femur_r"].head) * 0.5)).xy))
    else:
        hips.append(list((rig.matrix_world @ rig.pose.bones["pelvis"].head).xy))
    fwd += ((rig.matrix_world @ rig.pose.bones["pelvis"].matrix).to_3x3() @ Vector((0, 0, 1))).xy
cx, cy = opts["--centre"] or tuple(float(v) for v in np.median(np.array(hips), axis=0))
side = 1.0 if fwd.y > 0 else -1.0
W, H, PPM = opts["--largeur"], opts["--hauteur"], opts["--ppm"]
Z0 = -0.2  # bottom of the image: 20 cm below the ground
ZC = Z0 + H / 2.0  # height of the cameras (0.9 m by default: standing pelvis)

sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"
sh.color_type = "MATERIAL"
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.show_shadows = False
sc.display.render_aa = "8"
sc.render.film_transparent = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.render.resolution_percentage = 100
sc.render.resolution_x = int(round(W * PPM))
sc.render.resolution_y = int(round(H * PPM))

cam = bpy.data.objects.new("cam_suivi", bpy.data.cameras.new("cam_suivi"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
cam.data.ortho_scale = max(W, H)
cam.data.clip_start, cam.data.clip_end = 0.1, 100.0
VIEWS = {
    # Front: camera on the side the subject faces; profile: left side of the subject.
    "face": (Vector((cx, cy + 20.0 * side, ZC)), Vector((cx, cy, ZC))),
    "profil": (Vector((cx - 20.0 * side, cy, ZC)), Vector((cx, cy, ZC))),
}
os.makedirs(OUT, exist_ok=True)
axes = {}
for view, (loc, tgt) in VIEWS.items():
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    axes[view] = [round(v, 6) for v in cam.matrix_world.to_3x3().col[0]]
    for f in frames:
        sc.frame_set(f)
        sc.render.filepath = os.path.join(OUT, f"{f:04d}_{view}.png")
        bpy.ops.render.render(write_still=True)
fps = sc.render.fps / sc.render.fps_base
with open(os.path.join(OUT, "cadrage.json"), "w", encoding="utf-8") as fh:
    json.dump({"prise": sc.name, "fichier": bpy.data.filepath, "images": frames, "fps": fps,
               "centre_xy": [round(cx, 4), round(cy, 4)], "largeur_m": W, "hauteur_m": H, "px_par_m": PPM,
               "z_bas_m": Z0, "z_camera_m": ZC, "axe_droit_image": axes, "face_vers": "+Y" if side > 0 else "-Y"},
              fh, indent=1)
print(f"[suivi] {len(frames)} images x 2 vues -> {OUT} (centre {cx:+.3f} {cy:+.3f} m)")
