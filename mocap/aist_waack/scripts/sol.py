"""Studio floor as a calibration target: matching of the floor spots between the 9 views.

The white floor is dotted with small spots visible from all the cameras.
Each view, with the dancer removed (dressed in black: mean of the bright
values over time), is rectified into a top view on the floor plane. The
local offset of each view relative to the others then measures the
calibration error, without relying on the body points.
"""
from pathlib import Path

import cv2
import numpy as np
from outils import project

PAS, DEMI = 0.01, 2.4  # top view: 1 cm per pixel, ± 2.4 m around the origin
AXE = np.arange(-DEMI, DEMI, PAS)
PATCH, MARGE = 22, 14  # 45 cm patches, search within ± 14 cm


def backgrounds(videos, cameras, cache):
    """Images without the dancer (mean between the 70th and 95th percentiles of 45 frames)."""
    sortie = {}
    for n in cameras:
        f = Path(cache) / f"fond_{n}.png"
        if not f.exists():
            flux, ims = cv2.VideoCapture(str(Path(videos) / f"waack_{n}.mp4")), []
            for k in range(1769):
                if not flux.grab():
                    break
                if k % 40 == 0:
                    ims.append(flux.retrieve()[1])
            a = np.sort(np.array(ims), axis=0)
            f.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(f), a[int(.7 * len(a)):int(.95 * len(a))].mean(0).round().astype(np.uint8))
        sortie[n] = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE).astype(np.float32)
    return sortie


def top_view(cam, gris, plan):
    """Rectify a view onto the plane z = a + b x + c y; keep only the fine detail, normalized."""
    gx, gy = np.meshgrid(AXE, AXE)
    uv = project(cam, np.stack([gx, gy, plan[0] + plan[1] * gx + plan[2] * gy], -1)).astype(np.float32)
    im = cv2.remap(gris, uv[..., 0], uv[..., 1], cv2.INTER_LINEAR)
    h, w = gris.shape
    ok = (uv[..., 0] > 2) & (uv[..., 0] < w - 3) & (uv[..., 1] > 2) & (uv[..., 1] < h - 3)
    blur = lambda a, s: cv2.GaussianBlur(a.astype(np.float32), (0, 0), s)
    smooth = lambda s: blur(np.where(ok, im, 0), s) / np.maximum(blur(ok, s), 1e-3)
    detail = smooth(1.0) - smooth(6)
    ok &= np.abs(smooth(6) - smooth(25)) < 12  # discard shadows, tripods, traces of the dancer
    local = np.sqrt(np.maximum(blur(np.where(ok, detail ** 2, 0), 15) / np.maximum(blur(ok, 15), 1e-3), 0.05))
    return np.clip(np.where(ok, detail / local, 0), -3, 3).astype(np.float32), ok


def agreement(vues):
    """Mean correlation between pairs of top views."""
    c = []
    vues = list(vues)
    for i, (a, ma) in enumerate(vues):
        for b, mb in vues[:i]:
            m = ma & mb
            if m.sum() > 2000:
                c.append(np.corrcoef(a[m], b[m])[0, 1])
    return float(np.mean(c))


def match_spots(calib, fond, plan, seuil=0.35, tours=3):
    """Return a list of (camera, patch index, u, v, correlation) and the patch centers."""
    noms = list(calib)
    vues = {n: top_view(calib[n], fond[n], plan) for n in noms}
    gx, gy = np.meshgrid(AXE, AXE)
    centres = [(i, j) for i in range(PATCH + MARGE, len(AXE) - PATCH - MARGE, 20)
               for j in range(PATCH + MARGE, len(AXE) - PATCH - MARGE, 20)]
    deform = {n: np.zeros((3, 2)) for n in noms}  # affine offset (constant, x, y) in top-view pixels
    for tour in range(tours):
        redressees = {}
        for n in noms:
            d = np.stack([np.ones_like(gx), gx, gy], -1) @ deform[n]
            jj, ii = np.meshgrid(np.arange(len(AXE)), np.arange(len(AXE)))
            mx, my = (jj + d[..., 0]).astype(np.float32), (ii + d[..., 1]).astype(np.float32)
            redressees[n] = (cv2.remap(vues[n][0], mx, my, cv2.INTER_LINEAR),
                             cv2.remap(vues[n][1].astype(np.float32), mx, my, cv2.INTER_LINEAR) > 0.99)
        paires = []
        for n in noms:
            autres = [redressees[m] for m in noms if m != n]
            poids = sum(o.astype(np.float32) for _, o in autres)
            ref = sum(np.where(o, v, 0) for v, o in autres) / np.maximum(poids, 1)
            im, ok = redressees[n]
            for k, (i, j) in enumerate(centres):
                zone = slice(i - PATCH, i + PATCH + 1), slice(j - PATCH, j + PATCH + 1)
                large = slice(i - PATCH - MARGE, i + PATCH + MARGE + 1), slice(j - PATCH - MARGE, j + PATCH + MARGE + 1)
                if (poids[zone] >= 3).mean() < 0.9 or ok[large].mean() < 0.9:
                    continue
                c = cv2.matchTemplate(im[large], ref[zone].astype(np.float32), cv2.TM_CCOEFF_NORMED)
                y, x = np.unravel_index(c.argmax(), c.shape)
                if c[y, x] < seuil or not (0 < x < c.shape[1] - 1 and 0 < y < c.shape[0] - 1):
                    continue
                reste = c.copy()
                reste[max(0, y - 3):y + 4, max(0, x - 3):x + 4] = -1
                if c[y, x] - reste.max() < 0.1:  # ambiguous peak
                    continue
                subpixel_offset = lambda a, b, d: 0.5 * (a - d) / min(a - 2 * b + d, -1e-6)
                dx = x - MARGE + subpixel_offset(c[y, x - 1], c[y, x], c[y, x + 1])
                dy = y - MARGE + subpixel_offset(c[y - 1, x], c[y, x], c[y + 1, x])
                d = np.array([1, AXE[j], AXE[i]]) @ deform[n] + [dx, dy]
                paires.append((n, k, d[0], d[1], c[y, x]))
        for n in noms:
            p = np.array([(AXE[centres[k][1]], AXE[centres[k][0]], a, b) for m, k, a, b, _ in paires if m == n])
            if len(p) < 8:
                continue
            A, w = np.c_[np.ones(len(p)), p[:, :2]], np.ones(len(p))
            for _ in range(10):  # robust affine fit
                s = np.linalg.lstsq(A * w[:, None], p[:, 2:] * w[:, None], rcond=None)[0]
                w = 1 / (1 + (np.linalg.norm(A @ s - p[:, 2:], axis=1) / 1.5) ** 2)
            deform[n] = s
    obs = []
    for n, k, dx, dy, c in paires:
        i, j = centres[k]
        x, y = AXE[j] + dx * PAS, AXE[i] + dy * PAS
        if np.linalg.norm([dx, dy] - np.array([1, AXE[j], AXE[i]]) @ deform[n]) > 5:
            continue
        u = project(calib[n], np.array([x, y, plan[0] + plan[1] * x + plan[2] * y]))
        obs.append((n, k, u[0], u[1], c, np.hypot(dx, dy) * PAS))
    return obs, np.array([(AXE[j], AXE[i]) for i, j in centres]), agreement(redressees.values())
