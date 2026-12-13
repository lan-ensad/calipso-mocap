#!/usr/bin/env python3
"""Refine the AIST++ calibration by bundle adjustment: floor spots and body points.

Usage (from mocap/aist_waack):
    ajuster_calibration.py <calibration/origine/Calib_aistpp.toml> <waack/pose> <waack/videos>
        <calibration/Calib_aist.toml> [<backgrounds directory, default waack/pose/fonds>]

AIST++ calibration estimated by its authors without a calibration target, from body points.
Two families of observations here:
  - floor spots matched between views (sol.py), constrained to a single plane;
  - 2D body points (RTMPose), one frame out of 10, robust (Cauchy loss).
Unknowns: pose, focal length and k1 of each camera, 3D points, floor plane. Optical
center kept at the image center, as in AIST++; deviations from AIST++
weakly penalized (standard deviations: 20 cm, 10 %, 0.1).

Scale kept: mean distance between cameras identical before and after.
Final frame: floor plane at z = 0 (horizontal), AIST++ origin and orientation.
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import sol  # noqa: E402
from convertir_calibration import write_toml  # noqa: E402
from outils import I, read_calib, read_poses, project, triangulate  # noqa: E402

SIGMA_CORPS, SIGMA_SOL = 4.0, 1.0  # px
CORPS = [I[n] for n in ("Nose LShoulder RShoulder LElbow RElbow LWrist RWrist LHip RHip LKnee RKnee LAnkle RAnkle "
                        "LBigToe RBigToe LHeel RHeel Head Neck").split()]


def rot(r):
    """Vectorized Rodrigues: (n, 3) -> (n, 3, 3)."""
    a = np.linalg.norm(r, axis=1)[:, None, None] + 1e-12
    k = r[:, :, None] / a
    K = np.zeros((len(r), 3, 3))
    K[:, 0, 1], K[:, 0, 2], K[:, 1, 2] = -k[:, 2, 0], k[:, 1, 0], -k[:, 0, 0]
    K -= K.transpose(0, 2, 1)
    return np.cos(a) * np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * k @ k.transpose(0, 2, 1)


def project_params(cams, ic, X):
    """cams (n, 8): rotation, center, log focal length relative to 1500, k1."""
    R = rot(cams[:, :3])[ic]
    p = np.einsum("nij,nj->ni", R, X - cams[ic, 3:6])
    xy = p[:, :2] / p[:, 2:]
    r2 = (xy ** 2).sum(1)
    return xy * ((1 + cams[ic, 7] * r2) * 1500 * np.exp(cams[ic, 6]))[:, None] + CENTRE


CENTRE = np.array([960.0, 540.0])


def bundle_adjust(calib, obs_corps, obs_sol, centres_sol, plan, corps=True, taches=True):
    """Return (adjusted calib, plane, report). obs_corps: (camera, frame, point, 3)."""
    noms = list(calib)
    c0 = np.array([np.r_[r, -cv2.Rodrigues(r)[0].T @ t, np.log(K[0, 0] / 1500), d[0]] for r, t, K, d in calib.values()])
    X0, err = triangulate(calib, obs_corps)
    X0 = X0.reshape(-1, 3)
    o = obs_corps.reshape(len(noms), -1, 3)
    vu = (np.nan_to_num(o[..., 2]) >= 0.4) & np.isfinite(X0).all(1) & corps
    ic, ip = np.nonzero(vu)
    mesure, poids = o[ic, ip, :2], o[ic, ip, 2] / SIGMA_CORPS
    js = np.array([noms.index(q[0]) for q in obs_sol], int)
    ks = np.array([q[1] for q in obs_sol], int)
    us = np.array([q[2:4] for q in obs_sol], float)
    if not taches:
        js, ks, us = js[:0], ks[:0], us[:0]
    nc, nx, ng = len(noms), len(X0), len(centres_sol)
    x0 = np.r_[c0.ravel(), X0.ravel(), centres_sol.ravel(), plan]
    x0[~np.isfinite(x0)] = 0

    def unpack_params(x):
        a, b, g = x[:8 * nc].reshape(nc, 8), x[8 * nc:8 * nc + 3 * nx].reshape(-1, 3), x[8 * nc + 3 * nx:-3].reshape(-1, 2)
        return a, b, g, x[-3:]

    def residuals(x):
        a, b, g, p = unpack_params(x)
        G = np.c_[g, p[0] + g @ p[1:]]
        r1 = (project_params(a, ic, b[ip]) - mesure) * poids[:, None] if len(ic) else np.zeros((0, 2))
        r2 = (project_params(a, js, G[ks]) - us) / SIGMA_SOL if len(js) else np.zeros((0, 2))
        r = np.r_[r1, r2]
        n = np.linalg.norm(r, axis=1, keepdims=True) + 1e-12  # Cauchy on the norm, scale 1.5 sigma
        r = r / n * 1.5 * np.sqrt(np.log1p((n / 1.5) ** 2))
        d = a - c0
        return np.r_[r.ravel(), (d[:, 3:6] / 0.2).ravel(), d[:, 6] / 0.1, d[:, 7] / 0.1]

    n1, n2 = len(ic), len(js)
    J = lil_matrix((2 * (n1 + n2) + 5 * nc, len(x0)), dtype=np.int8)
    for q in range(2):
        l1, l2 = 2 * np.arange(n1) + q, 2 * n1 + 2 * np.arange(n2) + q
        for k in range(8):
            J[l1, 8 * ic + k] = 1
            J[l2, 8 * js + k] = 1
        for k in range(3):
            J[l1, 8 * nc + 3 * ip + k] = 1
            J[l2, len(x0) - 3 + k] = 1
        for k in range(2):
            J[l2, 8 * nc + 3 * nx + 2 * ks + k] = 1
    base = 2 * (n1 + n2)
    for i in range(nc):
        for k in range(3):
            J[base + 3 * i + k, 8 * i + 3 + k] = 1
        J[base + 3 * nc + i, 8 * i + 6] = 1
        J[base + 4 * nc + i, 8 * i + 7] = 1
    s = least_squares(residuals, x0, jac_sparsity=J, method="trf", x_scale="jac", max_nfev=40, ftol=1e-6, xtol=1e-9)
    a, _, g, p = unpack_params(s.x)

    # Scale: mean distance between cameras kept. Frame: floor at z = 0, horizontal.
    pairwise_dist_sum = lambda c: np.linalg.norm(c[:, None] - c[None], axis=2).sum()
    k = pairwise_dist_sum(c0[:, 3:6]) / pairwise_dist_sum(a[:, 3:6])
    n = np.array([-p[1], -p[2], 1]) / np.sqrt(1 + p[1] ** 2 + p[2] ** 2)
    axe = np.cross(n, [0, 0, 1])
    R_sol = cv2.Rodrigues(axe / max(np.linalg.norm(axe), 1e-12) * np.arcsin(np.linalg.norm(axe)))[0]
    pied = np.array([0, 0, p[0]])  # floor point directly below the AIST++ origin
    nouveau = {}
    for nom, c, (r, t, K, d) in zip(noms, a, calib.values()):
        R = cv2.Rodrigues(c[:3])[0] @ R_sol.T
        C = k * R_sol @ (c[3:6] - pied)
        f = float(1500 * np.exp(c[6]))
        nouveau[nom] = (cv2.Rodrigues(R)[0].ravel(), -R @ C, np.array([[f, 0, CENTRE[0]], [0, f, CENTRE[1]], [0, 0, 1]]),
                        np.array([c[7], 0, 0, 0, 0.0]))
    G = np.c_[g, p[0] + g @ p[1:]]
    e_sol = np.linalg.norm(project_params(a, js, G[ks]) - us, axis=1) if len(js) else np.array([np.nan])
    rapport = {"echelle": k, "plan": p, "inclinaison_deg": float(np.degrees(np.arccos(n[2]))), "e_sol_px": e_sol,
               "cameras_sol": js, "deplacement_cm": 100 * np.linalg.norm(a[:, 3:6] - c0[:, 3:6], axis=1),
               "focale_pct": 100 * (np.exp(a[:, 6] - c0[:, 6]) - 1), "k1": a[:, 7], "nfev": s.nfev, "cout": s.cost}
    return nouveau, p, rapport


def shift_floor_to_zero(calib, h):
    """Put the floor at z = 0 with no other change."""
    return {n: (r, t + cv2.Rodrigues(r)[0] @ [0, 0, h], K, d) for n, (r, t, K, d) in calib.items()}


def floor_height(calib, fond):
    """Height of the horizontal plane at which the top views agree best."""
    meilleur = (0, 0)
    for pas, zone in ((0.02, np.arange(0.4, 0.9, 0.02)), (0.005, np.arange(-0.02, 0.0201, 0.005))):
        centre = meilleur[1]
        for z in zone + centre * (pas < 0.01):
            meilleur = max(meilleur, (sol.agreement([sol.top_view(calib[n], fond[n], (z, 0, 0)) for n in calib]), float(z)))
    return meilleur[1], meilleur[0]


def reprojection(calib, obs):
    e = triangulate(calib, obs[:, :, CORPS])[1]
    return np.nanmedian(e), np.nanmean(e), [float(np.nanmedian(v)) for v in e]


def main(entree, poses, videos, sortie, cache=None):
    calib = read_calib(entree)
    obs = read_poses(poses, calib)
    fond = sol.backgrounds(videos, calib, cache or Path(poses) / "fonds")
    z, acc0 = floor_height(calib, fond)
    plan = np.array([z, 0.0, 0.0])
    print(f"sol AIST++ : z = {z:.3f} m, accord des vues de dessus {acc0:.3f}")
    # Disjoint fitting and check frames: alternating 2 s blocks
    bloc = (np.arange(obs.shape[1]) // 120) % 2
    fit = np.flatnonzero(bloc == 0)[::6]
    test = np.flatnonzero(bloc == 1)[::6]
    print("avant, images de contrôle : médiane %.2f px, moyenne %.2f px" % reprojection(calib, obs[:, test])[:2])
    nouveau, p = calib, plan
    for tour in range(3):  # spots matched again at each round, better overlapped
        taches, centres, acc = sol.match_spots(nouveau, fond, p)
        nouveau, p2, r = bundle_adjust(nouveau, obs[:, fit][:, :, CORPS], taches, centres, p)
        p = np.zeros(3)
        print(f"tour {tour + 1} : {len(taches)} taches, sol {np.nanmedian(r['e_sol_px']):.2f} px (médiane), "
              f"échelle {r['echelle']:.4f}, inclinaison corrigée {r['inclinaison_deg']:.2f}°, {r['nfev']} itérations")
        print("   déplacement (cm)", dict(zip(calib, r["deplacement_cm"].round(1).tolist())),
              "\n   focale (%)", dict(zip(calib, r["focale_pct"].round(2).tolist())), "\n   k1", dict(zip(calib, r["k1"].round(3).tolist())))
    print("après, images de contrôle : médiane %.2f px, moyenne %.2f px" % reprojection(nouveau, obs[:, test])[:2])
    print("accord des vues de dessus après : %.3f" % sol.agreement([sol.top_view(nouveau[n], fond[n], (0, 0, 0)) for n in nouveau]))
    write_toml(sortie, {n: {"size": [1920.0, 1080.0], "matrix": K.tolist(), "distortions": d.tolist(),
                             "rotation": r.tolist(), "translation": t.tolist()} for n, (r, t, K, d) in nouveau.items()},
                ajustee=True, erreur=float(round(reprojection(nouveau, obs[:, test])[0], 2)))


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        sys.exit(__doc__)
    main(*sys.argv[1:])
