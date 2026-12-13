#!/usr/bin/env python3
"""Check sheet: 3D points of the filtered .trc (green) reprojected into three views,
at five instants of the dance. Face blurred.

Usage (from mocap/aist_waack): planche.py <output.jpg> [<s1,s2,s3,s4,s5>]
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from evaluer import read_trc, to_calib_frame  # noqa: E402
from outils import CADENCE, read_calib, project  # noqa: E402

OS = [("Hip", "Neck"), ("Neck", "Head"), ("RShoulder", "LShoulder"), ("RHip", "LHip")]
for c in "RL":
    OS += [(c + a, c + b) for a, b in (("Shoulder", "Elbow"), ("Elbow", "Wrist"), ("Hip", "Knee"), ("Knee", "Ankle"),
                                       ("Ankle", "Heel"), ("Heel", "BigToe"), ("Ankle", "BigToe"))]
VUES = ("c01", "c03", "c06")
INSTANTS = (2.0, 8.0, 14.7, 20.0, 27.0)


def main(sortie, instants=INSTANTS):
    t, p = read_trc(next(f for f in Path("waack/pose-3d").glob("*_filt_*.trc") if "LSTM" not in f.name))
    calib = read_calib("calibration/Calib_aist.toml")
    decalage = json.loads(Path("calibration/decalages.json").read_text())["decalages"]
    rangees = []
    for nom in VUES:
        cam = calib[nom]
        flux, vignettes = cv2.VideoCapture(f"waack/videos/waack_{nom}.mp4"), []
        for s in instants:
            i = int(round(s * CADENCE + decalage[nom]))
            flux.set(cv2.CAP_PROP_POS_FRAMES, i)
            im = flux.read()[1]
            reel = (i - decalage[nom]) / CADENCE  # exact time of this frame, realigned camera
            uv = {n: project(cam, to_calib_frame(np.array([np.interp(reel, t, q[:, k]) for k in range(3)]))) for n, q in p.items()}
            hanche = np.array([np.interp(reel, t, p["Hip"][:, k]) for k in range(3)])
            echelle = cam[2][0, 0] / (cv2.Rodrigues(cam[0])[0] @ to_calib_frame(hanche) + cam[1])[2]  # px per meter
            masque = np.zeros(im.shape[:2], np.uint8)
            cv2.circle(masque, tuple(((uv["Head"] + uv["Nose"]) / 2).round().astype(int).tolist()), int(0.15 * echelle), 255, -1)
            im = np.where(masque[..., None] > 0, cv2.GaussianBlur(im, (0, 0), 0.05 * echelle), im)
            for a, b in OS:
                cv2.line(im, *(tuple((uv[n] * 8).round().astype(int).tolist()) for n in (a, b)), (60, 220, 60), 2, cv2.LINE_AA, 3)
            # 2 x 2.3 m window centered on the dancer
            centre = project(cam, to_calib_frame(np.array([hanche[0], 0.95, hanche[2]])))
            demi = np.array([1.0, 1.15]) * echelle
            x0, y0 = np.clip(centre - demi, 0, np.array(im.shape[1::-1]) - 2 * demi).astype(int)
            v = cv2.resize(im[y0:y0 + int(2 * demi[1]), x0:x0 + int(2 * demi[0])], (340, 391), interpolation=cv2.INTER_AREA)
            cv2.putText(v, f"{nom}  {reel:.2f} s", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 60, 0), 2, cv2.LINE_AA)
            vignettes.append(v)
        rangees.append(np.hstack(vignettes))
    cv2.imwrite(sortie, np.vstack(rangees), [cv2.IMWRITE_JPEG_QUALITY, 85])


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(sys.argv[1], *([tuple(map(float, sys.argv[2].split(",")))] if len(sys.argv) == 3 else []))
