#!/usr/bin/env python3
"""Convert the AIST++ cameras (cameras.zip) to the Pose2Sim Calib .toml format.

Usage: python -I convertir_calibration.py <aistpp_cameras/cameras/> <sequence> <calibration/origine/>
       sequence, e.g.: gWA_sFM_cAll_d25_mWA5_ch06

Source: mapping.txt maps each sequence to a setting; settingN.json gives, per
camera, the matrix, the Rodrigues rotation, the translation and the distortion (OpenCV,
world -> camera). Only two conversions:
  - translations from centimeters -> meters;
  - world frame: Y up in AIST++, Z up expected in a Pose2Sim
    Calib (zup2yup then applies X = y, Y = z, Z = x). Circular permutation
    (x, y, z) = (Z, X, Y): the final .trc gets back exactly the AIST++ axes,
    Y up, Z toward the front camera c01.

Outputs: Calib_aistpp.toml and calibration_aistpp.json (original values, traceability),
in a subdirectory: Pose2Sim reads the most recent .toml of calibration/, a slot
reserved for the refined calibration (ajuster_calibration.py).
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

# Columns: x, y, z axes of the Pose2Sim frame expressed in the AIST++ frame
PERMUTATION = np.array([[0., 1., 0.], [0., 0., 1.], [1., 0., 0.]])


def write_toml(chemin, cameras, ajustee=False, erreur=0.0):
    """cameras: {name: dict(size, matrix, distortions, rotation, translation)}"""
    lignes = []
    for nom, c in cameras.items():
        lignes += [f"[{nom}]", f'name = "{nom}"', *(f"{k} = {c[k]}" for k in
                   ("size", "matrix", "distortions", "rotation", "translation")), "fisheye = false", ""]
    lignes += ["[metadata]", f"adjusted = {str(ajustee).lower()}", f"error = {erreur}", ""]
    Path(chemin).write_text("\n".join(lignes))


def main(dossier_json, sequence, sortie):
    dossier_json, sortie = Path(dossier_json), Path(sortie)
    table = dict(l.split() for l in (dossier_json / "mapping.txt").read_text().splitlines() if l.strip())
    reglage = table[sequence]
    brut = json.loads((dossier_json / f"{reglage}.json").read_text())
    cameras = {}
    for c in sorted(brut, key=lambda c: c["name"]):
        rot = cv2.Rodrigues(np.array(c["rotation"], float))[0] @ PERMUTATION
        cameras[c["name"]] = {
            "size": [float(v) for v in c["size"]],
            "matrix": c["matrix"],
            "distortions": c["distortions"],
            "rotation": cv2.Rodrigues(rot)[0].ravel().tolist(),
            "translation": (np.array(c["translation"], float) / 100).tolist(),
        }
        centre = -rot.T @ np.array(cameras[c["name"]]["translation"])
        print(f"{c['name']} : f = {c['matrix'][0][0]:.0f} px, k1 = {c['distortions'][0]:+.3f}, "
              f"à {np.hypot(*centre[:2]):.2f} m de l'origine, hauteur {centre[2]:.2f} m")
    write_toml(sortie / "Calib_aistpp.toml", cameras)
    (sortie / "calibration_aistpp.json").write_text(json.dumps(
        {"source": "AIST++ v1.0 cameras.zip (CC BY 4.0)", "sequence": sequence, "reglage": reglage,
         "unite_translation": "cm", "cameras": brut}, indent=1, ensure_ascii=False) + "\n")
    print(f"{sequence} -> {reglage}, {len(cameras)} caméras")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
