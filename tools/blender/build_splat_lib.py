"""Construction d'une bibliothèque .blend pour une scène gaussian splat.

Exécution (Blender 5.3+, sans interface) :
  blender -b --factory-startup --python tools/blender/build_splat_lib.py -- \
      <dossier_scene> <sortie.blend> <sortie.align.json>

Contenu produit :
  Collection SPLAT_<nom>
  ├── <nom>_root      empty portant l'alignement (rotation, sol à z=0, centrage)
  │   ├── <nom>_splat nuage de gaussiennes importé du .spz, données intactes
  │   └── <nom>_cam   caméra initiale définie par l'auteur (viewer.json)

Convention : les données SOG brutes suivent la convention 3DGS (Y vers le bas) ;
le lecteur SuperSplat les affiche après une rotation de 180° autour de son axe Z.
Après wm.spz_import (Y-up -> Z-up), une rotation de 180° autour de l'axe Y de
Blender redonne exactement le cadrage du lecteur SuperSplat.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

# Métadonnées des scènes (cf. docs/sources.md).
SCENES = {
    "5ab604fa": ("Capitoline Museum Courtyard", "David Fletcher (artfletch)"),
    "108dd868": ("Small Garden", "SteveB (scbenoit)"),
    "9d370db9": ("Reading Room (No Lidar, Only Photos)", "Ethan (ethan3111)"),
    "dac6e508": ("The Pantheon Interior", "David Fletcher (artfletch)"),
    "e0c6defe": ("Apartment_07_Spirula Studio", "Goce Milanoski (milanoski)"),
}
ROT_ROOT = (0.0, math.pi, 0.0)


def read_attr(data, name, width):
    """Lire un attribut de point en tableau numpy (n, width)."""
    n = len(data.points)
    buf = np.empty(n * width, dtype=np.float32)
    attr = data.attributes[name]
    # Le nom du champ dépend du type d'attribut : essayer les variantes connues.
    for key in ("vector", "value", "color"):
        try:
            attr.data.foreach_get(key, buf)
            return buf.reshape(n, width)
        except (AttributeError, TypeError):
            continue
    raise RuntimeError(f"Attribut {name} ({attr.data_type}) illisible")


def box3(a):
    """Somme glissante 3×3 (empreinte d'environ 0,75 m avec des cellules de 0,25 m)."""
    p = np.pad(a, 1)
    return sum(p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3))


def find_free_spot(p, floor, pmin, pmax, center, cell=0.25):
    """Trouver le point dégagé le plus proche du centre pour poser un personnage.

    Critères par cellule de la grille XY : sol présent (gaussiennes à ±15 cm du
    sol estimé) et peu d'obstacles entre 0,3 m et 1,9 m au-dessus. Retourne
    (x, y, nombre d'obstacles) ; le centre si aucun candidat.
    """
    xs = np.arange(pmin[0], pmax[0] + cell, cell)
    ys = np.arange(pmin[1], pmax[1] + cell, cell)
    if len(xs) < 4 or len(ys) < 4:
        return center[0], center[1], -1
    fl = p[np.abs(p[:, 2] - floor) < 0.15]
    ob = p[(p[:, 2] > floor + 0.3) & (p[:, 2] < floor + 1.9)]
    f3 = box3(np.histogram2d(fl[:, 0], fl[:, 1], bins=(xs, ys))[0])
    o3 = box3(np.histogram2d(ob[:, 0], ob[:, 1], bins=(xs, ys))[0])
    has_floor = f3 > 0.5 * np.median(f3[f3 > 0])
    if not has_floor.any():
        return center[0], center[1], -1
    free = has_floor & (o3 <= np.percentile(o3[has_floor], 10))
    gx, gy = np.meshgrid(xs[:-1] + cell / 2, ys[:-1] + cell / 2, indexing="ij")
    dist = np.hypot(gx - center[0], gy - center[1])
    i, j = np.unravel_index(np.argmin(np.where(free, dist, np.inf)), dist.shape)
    return float(gx[i, j]), float(gy[i, j]), int(o3[i, j])


def estimate_floor(q, opacity, cx, cy, radii=(1.5, 3.0, 6.0, 1e9)):
    """Estimer la hauteur du sol au point d'origine (cx, cy), repère tourné Z-up.

    Retenir les gaussiennes opaques d'une colonne autour du point (rayon élargi
    si trop peu de points), lisser l'histogramme vertical (pas de 2 cm), puis
    prendre le pic dense (>= 50 % du maximum) le plus bas de la moitié basse.
    Le pic le plus dense seul échoue sur les intérieurs meublés (dessus de
    tables, assises) et sur les sols en pente.
    """
    p = q[opacity > 0.5]
    d2 = (p[:, 0] - cx) ** 2 + (p[:, 1] - cy) ** 2
    for radius in radii:
        z = p[d2 <= radius ** 2, 2]
        if len(z) >= 20000:
            break
    zmin, zmed = np.percentile(z, 0.5), np.median(z)
    hist, edges = np.histogram(z[(z >= zmin) & (z <= zmed)], bins=np.arange(zmin, zmed + 0.04, 0.02))
    hs = np.convolve(hist, np.ones(3) / 3, "same")
    peaks = [i for i in range(1, len(hs) - 1)
             if hs[i] >= hs[i - 1] and hs[i] >= hs[i + 1] and hs[i] >= 0.5 * hs.max()]
    i = peaks[0] if peaks else int(np.argmax(hs))
    return float((edges[i] + edges[i + 1]) / 2), int(hs[i]), int(len(z)), float(min(radius, 1e3))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    scene_dir, out_blend, out_json = Path(argv[0]), Path(argv[1]), Path(argv[2])
    sid, name = scene_dir.name.split("_", 1)
    title, author = SCENES.get(sid, (name, "inconnu"))

    # Fichier vierge, unités en mètres.
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    sc = bpy.context.scene
    sc.unit_settings.system, sc.unit_settings.scale_length = "METRIC", 1.0

    coll = bpy.data.collections.new(f"SPLAT_{name}")
    sc.collection.children.link(coll)

    # Import natif du .spz.
    before = set(bpy.data.objects)
    bpy.ops.wm.spz_import(filepath=str(scene_dir / f"{name}.spz"))
    splat = next(o for o in bpy.data.objects if o not in before)
    splat.name = splat.data.name = f"{name}_splat"
    for c in splat.users_collection:
        c.objects.unlink(splat)
    coll.objects.link(splat)

    # Positions et opacité, passées dans le repère tourné.
    p = read_attr(splat.data, "position", 3)
    base = read_attr(splat.data, "radiance:base", 4)
    opacity = base[:, 3]
    if opacity.min() < 0 or opacity.max() > 1:  # logit éventuel
        opacity = 1 / (1 + np.exp(-opacity))
    rot = np.array(Matrix.Rotation(math.pi, 3, "Y"))
    q = p @ rot.T

    opaque = q[opacity > 0.5]
    pmin, pmax = np.percentile(opaque, 2, axis=0), np.percentile(opaque, 98, axis=0)
    c0 = (float((pmin[0] + pmax[0]) / 2), float((pmin[1] + pmax[1]) / 2))
    # Sol global, puis zone libre la plus proche du centre, puis sol local à cet endroit.
    floor0 = estimate_floor(q, opacity, *c0, radii=(1e9,))[0]
    cx, cy, obstruction = find_free_spot(opaque, floor0, pmin, pmax, c0)
    floor, floor_count, central_count, floor_radius = estimate_floor(q, opacity, cx, cy)

    root = bpy.data.objects.new(f"{name}_root", None)
    root.empty_display_type, root.empty_display_size = "ARROWS", 1.0
    root.rotation_euler = ROT_ROOT
    root.location = (-cx, -cy, -floor)
    coll.objects.link(root)
    splat.parent = root
    # Recalculer matrix_world (non mis à jour automatiquement sans interface).
    bpy.context.view_layer.update()
    for k, v in {"titre": title, "auteur": author, "licence": "CC BY 4.0",
                 "source": f"https://superspl.at/scene/{sid}", "gaussiennes": len(p)}.items():
        root[k] = v

    # Caméra de l'auteur : repère du lecteur (Y-up) -> Blender (Z-up), puis alignement.
    offset = Vector(root.location)
    cam_info = None
    viewer = scene_dir / "viewer.json"
    if viewer.is_file():
        ini = json.loads(viewer.read_text())["settings"]["cameras"][0]["initial"]
        to_bl = lambda v: Vector((v[0], -v[2], v[1])) + offset
        pos, tgt = to_bl(ini["position"]), to_bl(ini["target"])
        cam = bpy.data.objects.new(f"{name}_cam", bpy.data.cameras.new(f"{name}_cam"))
        cam.data.sensor_fit = "VERTICAL"
        cam.data.angle_y = math.radians(ini.get("fov", 60))
        cam.data.clip_start, cam.data.clip_end = 0.05, 500.0
        cam.matrix_world = Matrix.Translation(pos) @ (tgt - pos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
        coll.objects.link(cam)
        cam.parent = root
        cam.matrix_parent_inverse = root.matrix_world.inverted()
        sc.camera = cam
        cam_info = {"position": [round(v, 4) for v in pos], "target": [round(v, 4) for v in tgt],
                    "fov_vertical_deg": ini.get("fov")}

    # Pas de sauvegarde .blend1 : fichiers volumineux et régénérables.
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=False)

    aligned_min = (pmin - np.array([cx, cy, floor])).round(3).tolist()
    aligned_max = (pmax - np.array([cx, cy, floor])).round(3).tolist()
    report = {
        "scene": name, "id": sid, "titre": title, "auteur": author, "licence": "CC BY 4.0",
        "source": f"https://superspl.at/scene/{sid}", "gaussiennes": len(p),
        "blender_root": {"location": [round(-cx, 4), round(-cy, 4), round(-floor, 4)],
                         "rotation_euler_deg": [0, 180, 0], "scale": 1.0},
        "sol": {"z_repere_tourne": round(floor, 4), "densite_pic": floor_count,
                "gaussiennes_colonne": central_count, "rayon_colonne_m": floor_radius,
                "methode": "pic dense le plus bas sous l'origine (estimation, à affiner à l'œil)"},
        "origine": {"methode": "zone dégagée (sol présent, 0,3-1,9 m libre) la plus proche du centre de l'emprise",
                    "decalage_depuis_centre_m": [round(cx - c0[0], 3), round(cy - c0[1], 3)],
                    "obstacles_residuels": obstruction},
        "emprise_alignee_p2_p98": {"min": aligned_min, "max": aligned_max},
        "camera_auteur": cam_info,
        "hauteur_camera_au_dessus_du_sol": round(cam_info["position"][2], 3) if cam_info else None,
    }
    out_json.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print("ALIGN:", json.dumps(report, ensure_ascii=False))


main()
