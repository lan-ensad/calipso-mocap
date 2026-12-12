"""Rendu de contrôle : mannequin MPFB à l'échelle 1 dans un décor mis à l'échelle.

Exécution (Blender 5.3, sans interface ; la bibliothèque n'est jamais enregistrée) :
  blender -b blender/splats/<nom>.blend --python tools/echelle/controle_blender.py -- <params.json>

params.json :
  {"scene": "<nom>", "echelle": 1.12, "sortie": "/chemin/rendu.png",
   "resolution": [720, 720], "frame": 60, "echantillons": 8,
   "mannequins": [{"position": [x, y, z], "yaw_deg": 0}],     (repère monde Y vers le haut)
   "lumiere": {"elevation_deg": 50, "azimut_deg": 30, "energie": 3.0},
   "camera": "auteur" | {"position": [x, y, z], "cible": [x, y, z], "fov_vertical_deg": 50},
   "reperes": [{"position": [x, y, z], "hauteur": 2.6, "rayon": 0.02}]}   (barres verticales)

Conventions (Y vers le haut) : azimut 0 = lumière venant de +Z, 90 = de +X ;
yaw autour de +Y, mannequin regardant vers +Z à yaw 0.
Passage Y vers le haut → Blender : (x, y, z) → (x, −z, y).
"""
import json
import math
import pathlib
import sys

import bpy
from mathutils import Vector

ROOT = pathlib.Path(__file__).resolve().parents[2]
GLB = ROOT / "assets" / "mannequins" / "mpfb_trial1.glb"


def yup_to_bl(v):
    x, y, z = v
    return Vector((x, -z, y))


def look_at(obj, pos, tgt):
    obj.location = pos
    obj.rotation_euler = (tgt - pos).to_track_quat("-Z", "Y").to_euler()


def main():
    params = json.loads(pathlib.Path(sys.argv[sys.argv.index("--") + 1]).read_text())
    name, s = params["scene"], float(params["echelle"])
    sc = bpy.context.scene
    root = bpy.data.objects[f"{name}_root"]

    # Parent commun mis à l'échelle autour de l'origine monde : décor et caméra auteur.
    pivot = bpy.data.objects.new("ECHELLE", None)
    sc.collection.objects.link(pivot)
    root.parent = pivot
    pivot.scale = (s, s, s)
    bpy.context.view_layer.update()

    # Mannequins : import glTF, armature placée sous un empty (position, yaw).
    for i, m in enumerate(params.get("mannequins", [])):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(GLB))
        new = [o for o in bpy.data.objects if o not in before]
        holder = bpy.data.objects.new(f"MANNEQUIN_{i}", None)
        sc.collection.objects.link(holder)
        holder.location = yup_to_bl(m["position"])
        holder.rotation_euler = (0, 0, math.radians(m.get("yaw_deg", 0)))
        for o in new:
            if o.parent is None:
                o.parent = holder
    # Matériau neutre lisible (gris clair) pour le mannequin.
    mat = bpy.data.materials.new("mannequin_gris")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.75, 0.72, 0.68, 1)
    bsdf.inputs["Roughness"].default_value = 0.6
    for o in bpy.data.objects:
        if o.type == "MESH" and o.find_armature() is not None:
            o.data.materials.clear()
            o.data.materials.append(mat)

    # Repères verticaux (barres de hauteur connue).
    for i, r in enumerate(params.get("reperes", [])):
        h = r["hauteur"]
        bpy.ops.mesh.primitive_cylinder_add(radius=r.get("rayon", 0.02), depth=h,
                                            location=yup_to_bl(r["position"]) + Vector((0, 0, h / 2)))
        bar = bpy.context.active_object
        bar.name = f"REPERE_{i}"
        rm = bpy.data.materials.new(f"repere_{i}")
        rm.use_nodes = True
        rm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.9, 0.1, 0.1, 1)
        rm.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (0.9, 0.1, 0.1, 1)
        rm.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 1.0
        bar.data.materials.append(rm)

    # Les gaussiennes (dont la coquille de ciel) ne doivent pas faire d'ombre au mannequin.
    bpy.data.objects[f"{name}_splat"].visible_shadow = False

    # Lumière d'ambiance faible pour déboucher les ombres du mannequin.
    ambient = float(params.get("ambiance", 0.6))
    if sc.world is None:
        sc.world = bpy.data.worlds.new("monde")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.35, 0.37, 0.4, 1)
        bg.inputs["Strength"].default_value = ambient

    # Soleil : direction d'où vient la lumière, convertie en repère Blender.
    lum = params.get("lumiere")
    if lum:
        el, az = math.radians(lum["elevation_deg"]), math.radians(lum["azimut_deg"])
        to_light = yup_to_bl((math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)))
        energy = float(lum.get("energie", 3.0))
        sun = bpy.data.objects.new("SOLEIL", bpy.data.lights.new("SOLEIL", "SUN"))
        sun.data.energy = energy
        sun.data.angle = math.radians(2.0)
        sun.rotation_euler = to_light.to_track_quat("Z", "Y").to_euler()
        sc.collection.objects.link(sun)
        # Capteurs d'ombre : plans horizontaux sous chaque mannequin, utilisés seulement en seconde passe.
        for i, m in enumerate(params.get("mannequins", [])):
            bpy.ops.mesh.primitive_plane_add(size=float(lum.get("taille_capteur", 8.0)),
                                             location=yup_to_bl(m["position"]) + Vector((0, 0, 0.01)))
            plane = bpy.context.active_object
            plane.name = f"CAPTEUR_OMBRE_{i}"
            plane.visible_shadow = False
            plane.hide_render = True
            pm = bpy.data.materials.new(f"capteur_ombre_{i}")
            pm.use_nodes = True
            pm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (1, 1, 1, 1)
            pm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
            plane.data.materials.append(pm)

    # Caméra.
    cam_spec = params.get("camera", "auteur")
    if cam_spec != "auteur":
        cam = bpy.data.objects.new("CAM_CONTROLE", bpy.data.cameras.new("CAM_CONTROLE"))
        sc.collection.objects.link(cam)
        cam.data.sensor_fit = "VERTICAL"
        cam.data.angle_y = math.radians(cam_spec.get("fov_vertical_deg", 50))
        cam.data.clip_start, cam.data.clip_end = 0.05, 500
        look_at(cam, yup_to_bl(cam_spec["position"]), yup_to_bl(cam_spec["cible"]))
        sc.camera = cam
    sc.camera.data.sensor_fit = "VERTICAL"

    sc.frame_set(int(params.get("frame", 60)))
    sc.render.engine = "BLENDER_EEVEE"
    try:
        sc.eevee.taa_render_samples = int(params.get("echantillons", 8))
    except AttributeError:
        pass
    sc.render.resolution_x, sc.render.resolution_y = params.get("resolution", [720, 720])
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.render.filepath = params["sortie"]
    bpy.ops.render.render(write_still=True)
    if lum and params.get("mannequins"):
        composite_shadow(sc, name, params["sortie"], float(lum.get("force_ombre", 0.6)))
    print("RENDU", params["sortie"])


def composite_shadow(sc, name, path, force):
    """Seconde passe : ombre portée du mannequin sur un plan blanc, puis assombrissement du rendu.

    Passe d'ombre : décor masqué, monde noir, mannequin en matériau de retenue
    (alpha nul, il reste opaque pour le premier rendu), plans blancs visibles.
    Masque = 1 − éclairement relatif du plan ; rendu final = rendu × (1 − force × masque).
    Approximation de contrôle : l'ombre est posée sur le plan du sol, sans tenir
    compte des gaussiennes qui la masqueraient.
    """
    import numpy as np
    bpy.data.objects[f"{name}_splat"].hide_render = True
    for o in bpy.data.objects:
        if o.name.startswith("CAPTEUR_OMBRE_"):
            o.hide_render = False
        if o.name.startswith("REPERE_"):
            o.hide_render = True
    hold = bpy.data.materials.new("retenue")
    hold.use_nodes = True
    nt = hold.node_tree
    nt.nodes.clear()
    nt.links.new(nt.nodes.new("ShaderNodeHoldout").outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs[0])
    for o in bpy.data.objects:
        if o.type == "MESH" and o.find_armature() is not None:
            o.data.materials.clear()
            o.data.materials.append(hold)
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Strength"].default_value = 0.0
    sc.view_settings.view_transform = "Standard"
    sc.render.film_transparent = True
    tmp = path[:-4] + "_ombre.png"
    sc.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    a = bpy.data.images.load(path)
    b = bpy.data.images.load(tmp)
    w, h = a.size
    pa = np.array(a.pixels[:], dtype=np.float32).reshape(h, w, 4)
    pb = np.array(b.pixels[:], dtype=np.float32).reshape(h, w, 4)
    on = pb[..., 3] > 0.5
    if on.any():
        lit = np.percentile(pb[..., 0][on], 98)
        mask = np.where(on, 1.0 - np.clip(pb[..., 0] / max(lit, 1e-4), 0, 1), 0.0)
        pa[..., :3] *= (1.0 - force * mask)[..., None]
    a.pixels[:] = pa.ravel()
    a.filepath_raw = path
    a.file_format = "PNG"
    a.save()
    pathlib.Path(tmp).unlink(missing_ok=True)


main()
