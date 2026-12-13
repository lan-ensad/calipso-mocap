#!/usr/bin/env python3
"""Measure the error of the extracted calibration, without relying on the subject.

Usage: verifier_calibration.py "<take>.c3d" <Calib_qualisys.toml> <videos/>

Principle: the four corners of each force plate are written in the
.c3d, in the laboratory frame. Projection of their edges into the mean image
of each camera, then search for the real contour (maximum gradient) along
the normal to each edge, within ± 6 px. Zero deviation = perfect calibration. Positions
entered by hand in QTM and gaps between plates are included in the measurement.
"""
import struct
import sys
import tomllib
from pathlib import Path

import cv2
import numpy as np


def platform_corners(c3d):
    """Read FORCE_PLATFORM:CORNERS (x, y, z in mm; 4 corners per plate)."""
    d = Path(c3d).read_bytes()
    i = d.index(b"CORNERS") + 7
    genre, nb_dim = d[i + 2], d[i + 3]
    dims = d[i + 4:i + 4 + nb_dim]
    assert genre == 4 and list(dims[:2]) == [3, 4], "paramètre CORNERS inattendu"
    v = struct.unpack_from(f"<{12 * dims[2]}f", d, i + 4 + nb_dim)
    return np.array(v).reshape(dims[2], 4, 3) / 1000


def mean_image(video, n=40):
    flux, somme = cv2.VideoCapture(str(video)), 0.0
    for _ in range(n):
        somme = somme + cv2.cvtColor(flux.read()[1], cv2.COLOR_BGR2GRAY).astype(np.float32)
    return somme / n


def main(c3d, toml, videos):
    plaques = platform_corners(c3d)
    calib = tomllib.loads(Path(toml).read_text())
    pas = np.arange(-6, 6.01, 0.25)
    tous = []
    for serie, c in calib.items():
        if serie == "metadata":
            continue
        gris = cv2.GaussianBlur(mean_image(next(Path(videos).glob(f"*_{serie}.avi"))), (0, 0), 0.8)
        h, w = gris.shape
        param = [np.array(c[k]) for k in ("rotation", "translation", "matrix", "distortions")]
        proj = lambda p: cv2.projectPoints(p.reshape(-1, 1, 3), *param)[0].reshape(-1, 2)
        ecarts = []
        for coins in plaques:
            for a, b in zip(coins, np.roll(coins, -1, axis=0)):
                t = np.linspace(0.08, 0.92, 60)[:, None]
                p = proj(a + t * (b - a))
                tang = np.gradient(p, axis=0)
                norm = np.c_[-tang[:, 1], tang[:, 0]] / np.linalg.norm(tang, axis=1)[:, None]
                pts = p[:, None] + pas[None, :, None] * norm[:, None]
                dans = (pts[..., 0].min(1) > 1) & (pts[..., 1].min(1) > 1) & (pts[..., 0].max(1) < w - 2) & (pts[..., 1].max(1) < h - 2)
                if dans.sum() < 20:
                    continue
                prof = cv2.remap(gris, pts[dans].astype(np.float32), None, cv2.INTER_LINEAR)
                grad = np.abs(np.gradient(prof, axis=1))
                # Edge kept if the contour is sharp; median per edge to discard the feet.
                net = grad.max(1) > 2
                if net.sum() >= 20:
                    ecarts.append(np.median(pas[grad.argmax(1)[net]]))
        ecarts = np.abs(ecarts)
        tous += ecarts.tolist()
        print(f"caméra {serie} : {len(ecarts)} bords, écart médian {np.median(ecarts):.2f} px, maximal {ecarts.max():.2f} px"
              if len(ecarts) else f"caméra {serie} : plateformes hors champ")
    print(f"ensemble : {len(tous)} bords, écart médian {np.median(tous):.2f} px, 95e centile {np.percentile(tous, 95):.2f} px")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
