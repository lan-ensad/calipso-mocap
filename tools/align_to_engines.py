#!/usr/bin/env python3
"""Ajouter aux fichiers d'alignement des décors une section « moteurs » (Y vers le haut).

Usage : tools/align_to_engines.py [assets/splats/<nom>.align.json ...]
        (sans argument : tous les fichiers de assets/splats/)

Entrée : section « blender_root » et « camera_auteur » produites par
tools/blender/build_splat_lib.py (repère Blender, Z vers le haut, après la
rotation de 180° qui ramène les données 3DGS dans le repère du visualiseur).

Sortie, section « moteurs » (repère glTF / Godot / PlayCanvas, Y vers le haut) :
  rotation_deg   rotation à appliquer aux données brutes (convention 3DGS, Y vers
                 le bas) : 180° autour de Z = repère du visualiseur superspl.at ;
  position       décalage appliqué après rotation : sol à y = 0, origine sur la
                 zone dégagée ;
  echelle        facteur appliqué au décor ET à la caméra auteur (parent commun),
                 le mannequin restant à l'échelle 1 ; les reconstructions ne sont
                 pas métriques ;
  echelle_note   justification de l'échelle (mesure d'un objet de taille connue) ;
  camera_auteur  position et cible avant mise à l'échelle, FOV vertical.

Formule : monde = echelle × (R × brut + position).
Passage Blender → Y vers le haut : (x, y, z) → (x, z, −y).
Seuls « repere », « rotation_deg », « position » et « camera_auteur » sont
recalculés ; les autres champs déjà présents (echelle, echelle_note, lumiere,
mannequin…, écrits par tools/echelle/ecrire_alignements.py) sont conservés.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def to_yup(v):
    x, y, z = v
    return [round(x, 4), round(z, 4), round(-y, 4)]


def main(paths):
    if not paths:
        paths = sorted((ROOT / "assets" / "splats").glob("*.align.json"))
    for p in map(pathlib.Path, paths):
        d = json.loads(p.read_text(encoding="utf-8"))
        old = d.get("moteurs", {})
        cam = d["camera_auteur"]
        new = {
            "repere": "Y vers le haut (glTF, Godot, PlayCanvas) ; monde = echelle × (R × brut + position)",
            "rotation_deg": [0, 0, 180],
            "position": to_yup(d["blender_root"]["location"]),
            "echelle": old.get("echelle", 1.0),
            "echelle_note": old.get("echelle_note", "non estimée (1 par défaut)"),
            "camera_auteur": {
                "position": to_yup(cam["position"]),
                "cible": to_yup(cam["target"]),
                "fov_vertical_deg": cam["fov_vertical_deg"],
            },
        }
        # Conserver les champs mesurés ou saisis (lumière, mannequin…)
        d["moteurs"] = {**old, **{k: v for k, v in new.items() if k not in ("echelle", "echelle_note") or k not in old}}
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        m = d["moteurs"]
        print(f"{d['scene']:22s} position {m['position']}  échelle {m['echelle']}  caméra {m['camera_auteur']['position']}")


if __name__ == "__main__":
    main(sys.argv[1:])
