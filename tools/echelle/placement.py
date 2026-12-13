#!/usr/bin/env python3
"""Search for a mannequin position that is clear and visible from the author camera.

Usage: tools/echelle/placement.py <name> <scale> [x z]   (x z: point to evaluate, world meters)

World frame after scaling (Y up). Criteria per candidate point:
  - local floor: density peak of the low gaussians within a radius of 0.6 m;
  - clutter: opaque gaussians (> 0.3) between 0.3 and 1.9 m above the local
    floor, within a radius of 1.5 m (the dance moves by about 0.5 m);
  - visibility: point in the field of view of the author camera (feet and head), and
    number of opaque gaussians in a 10 cm tube between the camera and the
    mannequin's pelvis (occlusion);
  - yaw: rotation about +Y to face the camera (mannequin facing +Z).
Without a given point: prints the best candidates of a 0.25 m grid.
"""
import math
import sys

import numpy as np
from scipy.spatial import cKDTree

import sog

RAYON, BAS, HAUT = 1.5, 0.3, 1.9


class Scene:
    def __init__(self, name, s):
        w = sog.load_world(name, echelle=s, min_opacity=0.3)
        self.p = w["p"]
        self.tree2 = cKDTree(self.p[:, [0, 2]])
        self.tree3 = cKDTree(self.p)
        self.cam, self.tgt, self.fov = sog.camera_world(w["align"], s)
        f = self.tgt - self.cam
        self.fwd = f / np.linalg.norm(f)
        r = np.cross(self.fwd, [0, 1, 0])
        self.right = r / np.linalg.norm(r)
        self.up = np.cross(self.right, self.fwd)

    def floor(self, x, z, r=0.6):
        idx = self.tree2.query_ball_point([x, z], r)
        y = self.p[idx, 1]
        y = y[np.abs(y) < 0.5]
        if len(y) < 20:
            return None, len(y)
        h, e = np.histogram(y, bins=np.arange(-0.5, 0.52, 0.02))
        i = int(np.argmax(h))
        return float((e[i] + e[i + 1]) / 2), int(h[i])

    def clutter(self, x, z, y0):
        idx = self.tree2.query_ball_point([x, z], RAYON)
        y = self.p[idx, 1] - y0
        return int(((y > BAS) & (y < HAUT)).sum())

    def project(self, q):
        d = np.asarray(q) - self.cam
        zc = d @ self.fwd
        if zc <= 0:
            return None
        t = math.tan(math.radians(self.fov) / 2)
        return (d @ self.right) / (zc * t), (d @ self.up) / (zc * t)  # [-1, 1] = vertical edge

    def occlusion(self, q, tube=0.10, step=0.1):
        d = np.asarray(q) - self.cam
        L = np.linalg.norm(d)
        pts = self.cam + np.outer(np.arange(0.3, L - 0.6, step) / L, d)
        if len(pts) == 0:
            return 0
        hits = self.tree3.query_ball_point(pts, tube)
        return int(sum(len(h) > 0 for h in hits))

    def evaluate(self, x, z):
        y0, dens = self.floor(x, z)
        if y0 is None:
            return None
        feet, head = self.project([x, y0, z]), self.project([x, y0 + 1.66, z])
        dx, dz = self.cam[0] - x, self.cam[2] - z
        return {
            "x": x, "z": z, "sol": y0, "densite_sol": dens,
            "encombrement": self.clutter(x, z, y0),
            "pieds_ecran": feet, "tete_ecran": head,
            "occultation": self.occlusion([x, y0 + 0.9, z]),
            "distance": float(math.hypot(dx, dz)),
            "yaw_deg": float(math.degrees(math.atan2(dx, dz))),
        }


def in_frame(e, margin=0.9):
    return (e["pieds_ecran"] is not None and e["tete_ecran"] is not None
            and abs(e["pieds_ecran"][0]) < margin and abs(e["pieds_ecran"][1]) < margin
            and abs(e["tete_ecran"][1]) < margin)


def show(e):
    fe, he = e["pieds_ecran"], e["tete_ecran"]
    fs = f"({fe[0]:+.2f},{fe[1]:+.2f})" if fe else "hors champ"
    hs = f"({he[0]:+.2f},{he[1]:+.2f})" if he else "hors champ"
    print(f"  x={e['x']:+.2f} z={e['z']:+.2f} sol={e['sol']:+.3f} encombrement={e['encombrement']:5d} "
          f"occultation={e['occultation']:3d} dist={e['distance']:.1f} m yaw={e['yaw_deg']:.0f}° "
          f"pieds{fs} tête{hs}")


def main():
    name, s = sys.argv[1], float(sys.argv[2])
    sc = Scene(name, s)
    if len(sys.argv) > 4:
        show(sc.evaluate(float(sys.argv[3]), float(sys.argv[4])))
        return
    lo, hi = np.percentile(sc.p, 3, axis=0), np.percentile(sc.p, 97, axis=0)
    cands = []
    for x in np.arange(lo[0], hi[0], 0.25):
        for z in np.arange(lo[2], hi[2], 0.25):
            e = sc.evaluate(float(x), float(z))
            if e and in_frame(e) and e["densite_sol"] >= 10:
                cands.append(e)
    cands.sort(key=lambda e: (e["encombrement"] + 5 * e["occultation"], abs(e["distance"] - 5)))
    print(f"{name} : {len(cands)} candidats dans le champ ; meilleurs :")
    for e in cands[:15]:
        show(e)


if __name__ == "__main__":
    main()
