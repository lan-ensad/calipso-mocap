"""Functions shared by the check scripts: calibration, 2D points, triangulation.

Triangulation independent of Pose2Sim (reweighted least squares, all
views), vectorized: used for the checks and for the calibration adjustment,
never for the final result.
"""
import json
import tomllib
from pathlib import Path

import cv2
import numpy as np

CADENCE = 2997 / 50  # fps, read by ffprobe
NOMS = ("Nose LEye REye LEar REar LShoulder RShoulder LElbow RElbow LWrist RWrist LHip RHip LKnee RKnee "
        "LAnkle RAnkle Head Neck Hip LBigToe RBigToe LSmallToe RSmallToe LHeel RHeel").split()  # HALPE_26
I = {n: i for i, n in enumerate(NOMS)}


def read_calib(chemin):
    """Return {name: (rvec, tvec, K, distortion)} (world: Z up, meters)."""
    c = tomllib.loads(Path(chemin).read_text())
    return {n: tuple(np.array(v[k], float) for k in ("rotation", "translation", "matrix", "distortions"))
            for n, v in c.items() if n != "metadata"}


def read_poses(dossier, cameras):
    """2D points: array (camera, frame, 26, 3); person with the highest likelihood."""
    tout = []
    for n in cameras:
        fichiers = sorted((Path(dossier) / f"waack_{n}_json").glob("*.json"))
        vue = np.full((len(fichiers), 26, 3), np.nan)
        for i, f in enumerate(fichiers):
            gens = [np.array(p["pose_keypoints_2d"], float).reshape(-1, 3) for p in json.loads(f.read_text())["people"]
                    if len(p["pose_keypoints_2d"])]
            gens = [g for g in gens if np.isfinite(g).any() and g[:, 2].max() > 0]
            if gens:
                vue[i] = max(gens, key=lambda g: np.nanmean(g[:, 2]))
        tout.append(vue)
    n = min(map(len, tout))
    return np.array([v[:n] for v in tout])


def project(cam, p):
    """Project points (..., 3) with distortion."""
    p = np.asarray(p, float)
    uv = cv2.projectPoints(p.reshape(-1, 1, 3), *cam)[0].reshape(-1, 2)
    uv[~np.isfinite(p.reshape(-1, 3)).all(1)] = np.nan
    return uv.reshape(*p.shape[:-1], 2)


def triangulate(calib, obs, seuil=0.3, echelle=6.0, tours=8):
    """Triangulate obs (camera, ..., 3); return points (..., 3) and errors (camera, ...) in px."""
    forme = obs.shape[1:-1]
    o = obs.reshape(len(obs), -1, 3)
    xy, P, f = [], [], []
    for (r, t, K, d), v in zip(calib.values(), o):
        xy.append(cv2.undistortPoints(np.nan_to_num(v[:, None, :2]), K, d)[:, 0])
        P.append(np.c_[cv2.Rodrigues(r)[0], t])
        f.append(K[0, 0])
    xy, P, f = np.array(xy), np.array(P), np.array(f)
    base = np.where(o[..., 2] >= seuil, o[..., 2], 0.0)
    base[~np.isfinite(o[..., 0])] = 0
    poids = base.copy()
    for _ in range(tours):
        # Two linear equations per view, scaled to pixels
        X_prec = None if _ == 0 else X
        prof = np.ones_like(poids) if X_prec is None else np.einsum("ck,kn->cn", P[:, 2, :3], X_prec.T) + P[:, 2, 3:4]
        w = poids * f[:, None] / np.maximum(np.abs(prof), 0.1)
        A = np.stack([xy[..., k, None] * P[:, None, 2] - P[:, None, k] for k in (0, 1)], 2) * w[..., None, None]
        A = A.transpose(1, 0, 2, 3).reshape(A.shape[1], -1, 4)
        M, b = A[..., :3], -A[..., 3]
        N = np.einsum("nij,nik->njk", M, M) + 1e-9 * np.eye(3)
        X = np.linalg.solve(N, np.einsum("nij,ni->nj", M, b)[..., None])[..., 0]
        err = np.array([np.linalg.norm(project(c, X) - v[:, :2], axis=1) for c, v in zip(calib.values(), o)])
        poids = base / (1 + (np.nan_to_num(err, nan=1e3) / echelle) ** 2)
    X[(base > 0).sum(0) < 2] = np.nan
    err[base == 0] = np.nan
    return X.reshape(*forme, 3), err.reshape(len(obs), *forme)
