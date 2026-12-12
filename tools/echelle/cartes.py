#!/usr/bin/env python3
"""Cartes vues de dessus d'un décor aligné (échelle 1), pour repérer les objets à mesurer.

Usage : tools/echelle/cartes.py <nom> <sortie.png> [cellule_m] [xmin xmax zmin zmax]

Trois panneaux, repère monde (Y vers le haut), vue depuis +Y (x à droite,
z vers le bas de l'image) :
  1. couleur du sol (gaussiennes à moins de 15 cm du sol) ;
  2. couleur de la gaussienne la plus haute entre 0,15 m et 2,5 m (mobilier) ;
  3. hauteur maximale (gaussiennes opaques), en mètres.
La caméra auteur est marquée d'un triangle orienté vers sa cible, l'origine
d'une croix.
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import sog


def top_color(p, rgb, sel, xs, zs, key):
    """Couleur, par cellule, de la gaussienne de clé maximale parmi la sélection."""
    p, rgb, key = p[sel], rgb[sel], key[sel]
    ix = np.digitize(p[:, 0], xs) - 1
    iz = np.digitize(p[:, 2], zs) - 1
    ok = (ix >= 0) & (ix < len(xs) - 1) & (iz >= 0) & (iz < len(zs) - 1)
    ix, iz, rgb, key = ix[ok], iz[ok], rgb[ok], key[ok]
    order = np.argsort(key)  # le dernier écrit l'emporte : clé maximale
    img = np.ones((len(zs) - 1, len(xs) - 1, 3), dtype=np.float32)
    img[iz[order], ix[order]] = rgb[order]
    return img


def main():
    name, out = sys.argv[1], sys.argv[2]
    cell = float(sys.argv[3]) if len(sys.argv) > 3 else 0.05
    w = sog.load_world(name, min_opacity=0.3)
    p, rgb = w["p"], w["rgb"]
    if len(sys.argv) > 7:
        x0, x1, z0, z1 = map(float, sys.argv[4:8])
    else:
        lo, hi = np.percentile(p, 1, axis=0), np.percentile(p, 99, axis=0)
        x0, x1, z0, z1 = lo[0], hi[0], lo[2], hi[2]
    xs, zs = np.arange(x0, x1 + cell, cell), np.arange(z0, z1 + cell, cell)
    y = p[:, 1]
    floor = top_color(p, rgb, np.abs(y) < 0.15, xs, zs, -np.abs(y))
    mid = top_color(p, rgb, (y > 0.15) & (y < 2.5), xs, zs, y)
    hmax = np.full((len(zs) - 1, len(xs) - 1), np.nan)
    ix = np.digitize(p[:, 0], xs) - 1
    iz = np.digitize(p[:, 2], zs) - 1
    ok = (ix >= 0) & (ix < len(xs) - 1) & (iz >= 0) & (iz < len(zs) - 1) & (w["opacity"] > 0.6)
    np.fmax.at(hmax, (iz[ok], ix[ok]), y[ok])

    cam, tgt, _ = sog.camera_world(w["align"])
    fig, axs = plt.subplots(1, 3, figsize=(21, 7.5))
    ext = (x0, x1, z1, z0)
    for ax, im, title in zip(axs, (floor, mid, hmax),
                             ("sol (|y| < 0,15 m)", "plus haut entre 0,15 et 2,5 m", "hauteur max (m)")):
        h = ax.imshow(im, extent=ext, interpolation="nearest",
                      **({"cmap": "turbo", "vmin": 0, "vmax": np.nanpercentile(hmax, 98)} if im.ndim == 2 else {}))
        if im.ndim == 2:
            fig.colorbar(h, ax=ax, fraction=0.04)
        d = tgt - cam
        d = d / np.hypot(d[0], d[2])
        ax.plot(cam[0], cam[2], "m^", ms=10)
        ax.arrow(cam[0], cam[2], d[0] * 2, d[2] * 2, color="m", width=0.05)
        ax.plot(0, 0, "r+", ms=14, mew=2)
        ax.set_title(f"{name} : {title}")
        ax.set_xlabel("x (m)")
        ax.set_ylabel("z (m)")
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=80)
    print("carte", out)


if __name__ == "__main__":
    main()
