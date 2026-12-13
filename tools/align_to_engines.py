#!/usr/bin/env python3
"""Add a "moteurs" (engines) section (Y up) to the scene alignment files.

Usage: tools/align_to_engines.py [assets/splats/<name>.align.json ...]
       (no argument: every file in assets/splats/)

Input: "blender_root" and "camera_auteur" sections produced by
tools/blender/build_splat_lib.py (Blender frame, Z up, after the
180° rotation that brings the 3DGS data into the viewer frame).

Output, "moteurs" section (glTF / Godot / PlayCanvas frame, Y up):
  rotation_deg   rotation to apply to the raw data (3DGS convention, Y
                 down): 180° about Z = superspl.at viewer frame;
  position       offset applied after the rotation: floor at y = 0, origin on
                 the clear area;
  echelle        factor applied to the scene AND to the author camera (common
                 parent), the mannequin staying at scale 1; the reconstructions
                 are not metric;
  echelle_note   justification of the scale (measurement of an object of known size);
  camera_auteur  position and target before scaling, vertical FOV.

Formula: world = echelle × (R × raw + position).
Blender → Y-up conversion: (x, y, z) → (x, z, −y).
Only "repere", "rotation_deg", "position" and "camera_auteur" are
recomputed; the other existing fields (echelle, echelle_note, lumiere,
mannequin…, written by tools/echelle/ecrire_alignements.py) are kept.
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
        # Keep the measured or hand-entered fields (light, mannequin…)
        d["moteurs"] = {**old, **{k: v for k, v in new.items() if k not in ("echelle", "echelle_note") or k not in old}}
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        m = d["moteurs"]
        print(f"{d['scene']:22s} position {m['position']}  échelle {m['echelle']}  caméra {m['camera_auteur']['position']}")


if __name__ == "__main__":
    main(sys.argv[1:])
