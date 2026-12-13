#!/usr/bin/env python3
"""Check sheet: 3D points of the .trc (green) and PRISMA joint centers
of the .c3d (red) reprojected into three views, at five instants of the jump.

Usage: planche.py "<take>.c3d" <take.trc> <Calib_qualisys.toml> <videos/> <output.jpg>
"""
import sys
import tomllib
from pathlib import Path

import cv2
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from evaluer import PAIRES, read_c3d, read_trc  # noqa: E402

OS = [("Hip", "Neck"), ("Neck", "Head"), ("RShoulder", "LShoulder"), ("RHip", "LHip")]
for c in "RL":
    OS += [(c + a, c + b) for a, b in (("Shoulder", "Elbow"), ("Elbow", "Wrist"), ("Hip", "Knee"), ("Knee", "Ankle"),
                                       ("Ankle", "Heel"), ("Heel", "BigToe"), ("Ankle", "BigToe"))]
VUES, INSTANTS = ("26362", "31783", "22673"), (("repos", 0), ("creux", 144), ("envol", 184), ("sommet", 203), ("retour au sol", 238))


def main(c3d, trc, toml, videos, sortie):
    _, ref, _, _ = read_c3d(c3d)
    _, _, pts = read_trc(trc)
    calib = tomllib.loads(Path(toml).read_text())
    rangees = []
    for serie in VUES:
        c = calib[serie]
        param = [np.array(c[k]) for k in ("rotation", "translation", "matrix", "distortions")]
        proj = lambda p: cv2.projectPoints(np.asarray(p, float).reshape(-1, 1, 3), *param)[0].reshape(-1, 2)
        flux = cv2.VideoCapture(str(next(Path(videos).glob(f"*_{serie}.avi"))))
        # 1.6 x 2.45 m window around the subject at rest, at the scale of each view
        hanche = pts["Hip"][0]
        profondeur = (cv2.Rodrigues(param[0])[0] @ hanche + param[1])[2]
        centre, demi = proj(hanche + [0, 0, 0.15])[0], np.array([0.8, 1.225]) * param[2][0, 0] / profondeur
        vignettes = []
        for nom, i in INSTANTS:
            flux.set(cv2.CAP_PROP_POS_FRAMES, i)
            im = flux.read()[1]
            uv = {n: proj(p[i])[0] for n, p in pts.items()}
            # Blurred face: person identifiable in the original videos
            masque = np.zeros(im.shape[:2], np.uint8)
            c_tete, rayon = (uv["Head"] + uv["Nose"]) / 2, 0.15 * param[2][0, 0] / profondeur
            cv2.circle(masque, tuple(c_tete.round().astype(int).tolist()), int(rayon), 255, -1)
            im = np.where(masque[..., None] > 0, cv2.GaussianBlur(im, (0, 0), rayon / 4), im)
            for a, b in OS:
                cv2.line(im, *(tuple((uv[n] * 8).round().astype(int).tolist()) for n in (a, b)), (60, 220, 60), 2, cv2.LINE_AA, 3)
            for s in PAIRES.values():
                for cote in ("Left", "Right"):
                    cv2.circle(im, tuple(proj(ref[cote + s][i])[0].round().astype(int).tolist()), 4, (40, 40, 255), -1, cv2.LINE_AA)
            h, w = im.shape[:2]
            x0, y0 = (np.clip(centre - demi, 0, [w, h] - 2 * demi)).astype(int)
            v = cv2.resize(im[y0:y0 + int(2 * demi[1]), x0:x0 + int(2 * demi[0])], (320, 490), interpolation=cv2.INTER_AREA)
            cv2.putText(v, f"{nom} {i / 85:.2f} s", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2, cv2.LINE_AA)
            vignettes.append(v)
        rangees.append(np.hstack(vignettes))
    cv2.imwrite(sortie, np.vstack(rangees), [cv2.IMWRITE_JPEG_QUALITY, 85])


if __name__ == "__main__":
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    main(*sys.argv[1:])
