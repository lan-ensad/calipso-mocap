#!/usr/bin/env python3
"""Carte d'espace libre pour poser le mannequin, après mise à l'échelle.

Usage : tools/echelle/espace_libre.py <nom> <echelle> <sortie.png> [x z ...]
        (x z : positions retenues à marquer, mètres monde)

Colonnes de 10 cm : occupée si au moins 3 gaussiennes opaques (> 0,3) entre
0,3 et 1,9 m au-dessus du sol local (sol = 2e centile des gaussiennes basses
de la colonne et de ses voisines, borné à ±0,5 m de y = 0). Carte = distance au plus proche obstacle,
zone hachurée = mannequin entier (pieds et tête) dans le champ de la caméra
auteur. Liste les meilleurs points : distance à l'obstacle maximale, dans le
champ, à 3–10 m de la caméra.
"""
import math
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage

import sog

CELL = 0.10


def main():
    name, s, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    marks = list(map(float, sys.argv[4:]))
    w = sog.load_world(name, echelle=s, min_opacity=0.3)
    p, rgb = w["p"], w["rgb"]
    lo, hi = np.percentile(p, 1, axis=0), np.percentile(p, 99, axis=0)
    xs = np.arange(lo[0], hi[0] + CELL, CELL)
    zs = np.arange(lo[2], hi[2] + CELL, CELL)
    ix = np.clip(((p[:, 0] - xs[0]) / CELL).astype(int), 0, len(xs) - 1)
    iz = np.clip(((p[:, 2] - zs[0]) / CELL).astype(int), 0, len(zs) - 1)
    # Sol local : bas des gaussiennes proches de y = 0, lissé sur 5×5 colonnes.
    low = np.abs(p[:, 1]) < 0.5
    floor = np.full((len(zs), len(xs)), np.nan)
    order = np.argsort(p[low, 1])
    li, lk, ly = iz[low][order], ix[low][order], p[low, 1][order]
    cnt = np.zeros_like(floor)
    np.add.at(cnt, (li, lk), 1)
    # 2e centile approché : valeur de rang 2 % dans chaque colonne (tri global puis premier rang atteint).
    rank = np.zeros_like(floor)
    for a, b, y in zip(li, lk, ly):
        rank[a, b] += 1
        if np.isnan(floor[a, b]) and rank[a, b] >= max(1, 0.02 * cnt[a, b]):
            floor[a, b] = y
    has_floor = cnt >= 3
    fl = np.where(np.isnan(floor), 0.0, floor)
    fl = ndimage.median_filter(fl, size=5)
    yrel = p[:, 1] - fl[iz, ix]
    band = (yrel > 0.3) & (yrel < 1.9)
    occ = np.zeros_like(floor)
    np.add.at(occ, (iz[band], ix[band]), 1)
    occupied = ndimage.binary_opening(occ >= 3, iterations=1) | ~ndimage.binary_dilation(has_floor, iterations=2)
    dist = ndimage.distance_transform_edt(~occupied) * CELL

    cam, tgt, fov = sog.camera_world(w["align"], s)
    fwd = (tgt - cam) / np.linalg.norm(tgt - cam)
    right = np.cross(fwd, [0, 1, 0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    t = math.tan(math.radians(fov) / 2)

    def screen(q):
        d = q - cam
        zc = d @ fwd
        return (None if zc <= 0.2 else ((d @ right) / (zc * t), (d @ up) / (zc * t)))

    gx, gz = np.meshgrid(xs + CELL / 2, zs + CELL / 2)
    vis = np.zeros_like(dist, dtype=bool)
    best = []
    for i in range(len(zs)):
        for k in range(len(xs)):
            if dist[i, k] < 0.6 or not has_floor[i, k]:
                continue
            y0 = fl[i, k]
            a = screen(np.array([gx[i, k], y0, gz[i, k]]))
            b = screen(np.array([gx[i, k], y0 + 1.66, gz[i, k]]))
            if a and b and max(abs(a[0]), abs(a[1]), abs(b[1])) < 0.9:
                vis[i, k] = True
                dcam = math.hypot(gx[i, k] - cam[0], gz[i, k] - cam[2])
                if 3 <= dcam <= 10:
                    best.append((dist[i, k], -abs(a[0]), gx[i, k], gz[i, k], y0, dcam, a, b))
    best.sort(key=lambda e: (round(e[0], 1), e[1]), reverse=True)
    print(f"{name} (échelle {s}) : meilleurs points libres dans le champ")
    for d0, _, x, z, y0, dc, a, b in best[:12]:
        yaw = math.degrees(math.atan2(cam[0] - x, cam[2] - z))
        print(f"  x={x:+.2f} z={z:+.2f} sol={y0:+.3f} libre_r={d0:.2f} m dist_cam={dc:.1f} m "
              f"yaw={yaw:.0f}° écran pieds({a[0]:+.2f},{a[1]:+.2f}) tête({b[0]:+.2f},{b[1]:+.2f})")

    for j in range(0, len(marks) - 1, 2):
        i = int((marks[j + 1] - zs[0]) / CELL)
        k = int((marks[j] - xs[0]) / CELL)
        a = screen(np.array([marks[j], fl[i, k], marks[j + 1]]))
        print(f"  point retenu x={marks[j]:+.2f} z={marks[j + 1]:+.2f} : sol={fl[i, k]:+.3f} "
              f"libre_r={dist[i, k]:.2f} m, dans le champ={bool(vis[i, k])}, écran pieds={a}")

    fig, ax = plt.subplots(figsize=(9, 9 * len(zs) / len(xs) + 0.6))
    ext = (xs[0], xs[-1] + CELL, zs[-1] + CELL, zs[0])
    base = np.ones((len(zs), len(xs), 3))
    fsel = np.abs(p[:, 1] - fl[iz, ix]) < 0.12
    base[iz[fsel], ix[fsel]] = rgb[fsel]
    ax.imshow(base, extent=ext, interpolation="nearest")
    h = ax.imshow(np.ma.masked_where(dist < 0.3, np.minimum(dist, 2.5)), extent=ext, cmap="viridis",
                  alpha=0.55, vmin=0, vmax=2.5, interpolation="nearest")
    ax.contourf(gx, gz, vis.astype(float), levels=[0.5, 1.5], hatches=["//"], colors="none")
    fig.colorbar(h, ax=ax, fraction=0.04, label="distance au plus proche obstacle 0,3–1,9 m (m)")
    ax.plot(cam[0], cam[2], "m^", ms=10)
    d = fwd[[0, 2]] / np.linalg.norm(fwd[[0, 2]])
    ax.arrow(cam[0], cam[2], d[0] * 1.5, d[1] * 1.5, color="m", width=0.04 * max(1, s))
    for j in range(0, len(marks) - 1, 2):
        ax.add_patch(plt.Circle((marks[j], marks[j + 1]), 1.5, fill=False, color="r", lw=2))
        ax.plot(marks[j], marks[j + 1], "r+", ms=14, mew=2)
    ax.set_xlabel("x (m, monde mis à l'échelle)")
    ax.set_ylabel("z (m)")
    ax.set_title(f"{name} : espace libre (échelle {s}), hachures = mannequin dans le champ auteur")
    ax.set_xlim(xs[0], xs[-1])
    ax.set_ylim(zs[-1], zs[0])
    fig.tight_layout()
    fig.savefig(out, dpi=70)
    print("carte", out)


if __name__ == "__main__":
    main()
