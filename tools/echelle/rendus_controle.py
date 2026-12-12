#!/usr/bin/env python3
"""Rendus de contrôle (EEVEE, 8 échantillons, 640 × 640) de chaque décor mis à l'échelle.

Usage : tools/echelle/rendus_controle.py <dossier_sortie> [nom ...]
        variable BLENDER : exécutable Blender 5.3 (défaut : ~/Applications/Blender/stable/…/blender)

Pour chaque décor, deux images lues depuis les alignements écrits par
ecrire_alignements.py :
  <nom>_auteur.png     caméra auteur, mannequin à sa position et son yaw, soleil et ombre ;
  <nom>_reference.png  caméra de contrôle près de l'objet de référence.
Capitole : barres rouges de 1,66 m (main, posée sur le piédestal) et 2,60 m (tête,
posée sous le buste), à l'échelle retenue.
Les bibliothèques blender/splats/<nom>.blend sont ouvertes sans être enregistrées.
"""
import json
import math
import os
import pathlib
import subprocess
import sys

import sog
from ecrire_alignements import local_floor

BLENDER = os.environ.get("BLENDER", str(pathlib.Path.home() / "Applications/Blender/stable/"
                                        "blender-5.3.0-stable.02f0899d78e3/blender"))
# Caméras de contrôle en mètres monde (après mise à l'échelle) ; mannequin_xz = None : position retenue.
CONTROLE = {
    "capitoline-courtyard": {
        "mannequin_xz": (-8.0, -6.2),
        "camera": {"position": [-7.4, 1.7, 0.2], "cible": [-8.0, 2.4, -7.4], "fov_vertical_deg": 55},
        "reperes": [{"position": [-5.75, 1.31 * 1.15, -7.1], "hauteur": 1.66, "rayon": 0.025},
                    {"position": [-9.03, 2.18 * 1.15, -7.25], "hauteur": 2.60, "rayon": 0.025}]},
    "pantheon-interior": {"mannequin_xz": None,
                          "camera": {"position": [-4.0, 3.0, 2.5], "cible": [2.0, 1.0, -1.56], "fov_vertical_deg": 55}},
    "reading-room": {"mannequin_xz": None,
                     "camera": {"position": [2.6, 1.4, 2.8], "cible": [1.6, 0.7, 0.3], "fov_vertical_deg": 65}},
    "apartment-07": {"mannequin_xz": None,
                     "camera": {"position": [-0.6, 1.5, 1.8], "cible": [-2.6, 0.8, -1.0], "fov_vertical_deg": 65}},
    "small-garden": {"mannequin_xz": None,
                     "camera": {"position": [1.2, 1.0, 0.0], "cible": [-1.0, 0.9, 0.6], "fov_vertical_deg": 60}},
}


def main():
    out = pathlib.Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or list(CONTROLE)
    script = pathlib.Path(__file__).with_name("controle_blender.py")
    for name in names:
        c = CONTROLE[name]
        m = sog.load_align(name)["moteurs"]
        s = m["echelle"]
        man = m["mannequin"]
        lum = {k: v for k, v in m["lumiere"].items() if k != "note"}
        lum["energie"] = 3.5
        base = {"scene": name, "echelle": s, "resolution": [640, 640], "frame": 60, "echantillons": 8,
                "lumiere": lum}
        cam = c["camera"]["position"]
        if c["mannequin_xz"]:
            x, z = c["mannequin_xz"]
            y = local_floor(sog.load_world(name, echelle=s, min_opacity=0.3)["p"], x, z)
        else:
            x, y, z = man["position"]
        jobs = {
            "auteur": dict(base, camera="auteur",
                           mannequins=[{"position": man["position"], "yaw_deg": man["yaw_deg"]}]),
            "reference": dict(base, camera=c["camera"], reperes=c.get("reperes", []),
                              mannequins=[{"position": [x, y, z],
                                           "yaw_deg": math.degrees(math.atan2(cam[0] - x, cam[2] - z))}]),
        }
        for kind, params in jobs.items():
            params["sortie"] = str(out / f"{name}_{kind}.png")
            pj = out / f"{name}_{kind}.json"
            pj.write_text(json.dumps(params, indent=1, ensure_ascii=False))
            blend = sog.ROOT / "blender" / "splats" / f"{name}.blend"
            subprocess.run([BLENDER, "-b", str(blend), "--python", str(script), "--", str(pj)],
                           check=True, stdout=subprocess.DEVNULL, cwd="/tmp")
            print("rendu", params["sortie"])


if __name__ == "__main__":
    main()
