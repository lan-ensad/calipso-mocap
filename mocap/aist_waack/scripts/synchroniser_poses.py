#!/usr/bin/env python3
"""Measure the time offset of each camera and realign the 2D points.

Usage: synchroniser_poses.py <Calib.toml> <waack/pose> [<waack/pose-sync>]
       no output directory: measurement only.

Same frame count in the 9 files, but cameras not slaved to each other:
sub-frame offsets remain, invisible to Pose2Sim (integer offsets
only), while a wrist travels up to 8 cm between two frames.

Measurement: fast points triangulated without the camera under study, then the shift of its
2D points that minimizes the robust reprojection error. Cameras processed in
turn until stable; reference time = mean of the 9 cameras.
Correction: cubic interpolation (Lagrange, 4 frames) of the 2D points, written to
pose-sync/, a directory that Pose2Sim reads first.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from outils import CADENCE, I, read_calib, read_poses, project, triangulate  # noqa: E402

RAPIDES = [I[n] for n in "LWrist RWrist LElbow RElbow LAnkle RAnkle LBigToe RBigToe".split()]


def time_shift(v, d):
    """Read v (frame, ...) at time t + d: cubic Lagrange over 4 frames."""
    n = len(v)
    t = np.arange(n) + d
    i = np.floor(t).astype(int)
    a = t - i
    poids = np.stack([-a * (a - 1) * (a - 2) / 6, (a + 1) * (a - 1) * (a - 2) / 2,
                      -(a + 1) * a * (a - 2) / 2, (a + 1) * a * (a - 1) / 6])
    return sum(p.reshape(-1, *[1] * (v.ndim - 1)) * v[np.clip(i + k, 0, n - 1)] for k, p in zip((-1, 0, 1, 2), poids))


def measure_offsets(calib, obs, tours=4, images=slice(None)):
    """Offsets (in frames) such that obs[c](t + d[c]) shows time t; zero mean."""
    noms, obs = list(calib), obs[:, images][:, :, RAPIDES]
    d, essais = np.zeros(len(noms)), np.arange(-4, 4.01, 0.25)
    for _ in range(tours):
        dec = np.array([time_shift(o, k) for o, k in zip(obs, d)])
        nouveau, courbes = d.copy(), []
        for c, nom in enumerate(noms):
            X, _ = triangulate({m: calib[m] for m in noms if m != nom}, np.delete(dec, c, 0))
            uv = project(calib[nom], X)
            rapide = (np.linalg.norm(np.gradient(uv, axis=0), axis=2) > 6) & (obs[c, ..., 2] > 0.4)
            rapide[:8] = rapide[-8:] = False
            cout = np.array([np.nanmean(np.log1p((np.linalg.norm(time_shift(obs[c, ..., :2], e) - uv, axis=2)[rapide] / 8) ** 2))
                             for e in essais])
            k = int(np.clip(np.argmin(cout), 1, len(essais) - 2))
            a, b, g = cout[k - 1:k + 2]
            nouveau[c] = essais[k] + 0.125 * (a - g) / (a - 2 * b + g)
            courbes.append(cout)
        d = nouveau - nouveau.mean()
    return d, essais, np.array(courbes)


def main(toml, poses, sortie=None):
    calib = read_calib(toml)
    obs = read_poses(poses, calib)
    n = obs.shape[1]
    d, essais, courbes = measure_offsets(calib, obs)
    moities = [measure_offsets(calib, obs, images=s)[0] for s in (slice(0, n // 2), slice(n // 2, n))]
    entiers = [int(np.flatnonzero(essais == q)[0]) for q in (-2, -1, 0, 1, 2)]
    print("décalage par caméra (images ; ms), 1re et 2de moitié, coût à -2, -1, 0, +1, +2 images")
    for c, nom in enumerate(calib):
        print(f"  {nom} {d[c]:+.2f} ; {1000 * d[c] / CADENCE:+5.1f} ms ; {moities[0][c]:+.2f} {moities[1][c]:+.2f} ; "
              + " ".join(f"{courbes[c][k]:.2f}" for k in entiers))
    if not sortie:
        return
    for o, k, nom in zip(obs, d, calib):
        dossier = Path(sortie) / f"waack_{nom}_json"
        dossier.mkdir(parents=True, exist_ok=True)
        xy = time_shift(o[..., :2], k)
        # Likelihood: the lower of the two surrounding frames
        i = np.floor(np.arange(n) + k).astype(int)
        s = np.minimum(o[np.clip(i, 0, n - 1), :, 2], o[np.clip(i + 1, 0, n - 1), :, 2])
        bord = (i < 0) | (i + 1 > n - 1)
        xy[bord] = o[bord][..., :2]  # first or last frame: taken as is
        s = np.where(np.isfinite(xy).all(-1), s, 0)  # dancer not detected in one of the 4 frames: view discarded
        xy = np.nan_to_num(xy)
        for f in range(n):
            p = np.c_[xy[f], np.nan_to_num(s[f])]
            (dossier / f"waack_{nom}_{f:06d}.json").write_text(json.dumps(
                {"version": 1.3, "people": [{"person_id": [-1], "pose_keypoints_2d": p.round(3).ravel().tolist()}]}))
    (Path(toml).parent / "decalages.json").write_text(json.dumps(
        {"unite": "images à 59,94 i/s", "sens": "l'image t + d de la caméra montre l'instant t",
         "decalages": dict(zip(calib, d.round(3).tolist()))}, indent=1, ensure_ascii=False) + "\n")
    print(f"points 2D recalés : {sortie}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
