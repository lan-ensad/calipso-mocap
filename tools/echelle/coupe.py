#!/usr/bin/env python3
"""Élévation orthographique d'une tranche de décor (échelle 1), avec grille métrique.

Usage : tools/echelle/coupe.py <nom> <sortie.png> <vue> xmin xmax ymin ymax zmin zmax [cellule_m]

<vue> : direction de regard, parmi +x, -x, +z, -z (horizontale) ou -y (dessus).
Seules les gaussiennes de la boîte sont retenues ; chaque pixel prend la
couleur de la gaussienne la plus proche de l'observateur. Opacité > 0,3.
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import sog

# Pour chaque vue : (axe horizontal de l'image, signe, axe vertical, signe, axe de profondeur, signe vers l'observateur)
VIEWS = {
    "+z": (0, -1, 1, 1, 2, -1),   # regard vers +z : x vers la gauche
    "-z": (0, 1, 1, 1, 2, 1),     # regard vers -z : x vers la droite
    "+x": (2, 1, 1, 1, 0, -1),    # regard vers +x : z vers la droite
    "-x": (2, -1, 1, 1, 0, 1),    # regard vers -x : z vers la gauche
    "-y": (0, 1, 2, -1, 1, 1),    # vue de dessus : x à droite, z vers le bas
}


def render(p, rgb, view, cell):
    """Image orthographique (couleur de la gaussienne la plus proche) et étendue."""
    ha, hs, va, vs, da, ds = VIEWS[view]
    u, v, d = p[:, ha] * hs, p[:, va] * vs, p[:, da] * ds
    u0, v0 = u.min(), v.min()
    iu = ((u - u0) / cell).astype(int)
    iv = ((v - v0) / cell).astype(int)
    img = np.ones((iv.max() + 1, iu.max() + 1, 3), dtype=np.float32)
    order = np.argsort(d)  # la plus proche (d maximal) écrite en dernier
    img[iv[order], iu[order]] = rgb[order]
    return img[::-1], (u0, u0 + img.shape[1] * cell, v0, v0 + img.shape[0] * cell)


def main():
    name, out, view = sys.argv[1], sys.argv[2], sys.argv[3]
    box = list(map(float, sys.argv[4:10]))
    cell = float(sys.argv[10]) if len(sys.argv) > 10 else 0.02
    w = sog.load_world(name, min_opacity=0.3)
    p, rgb = w["p"], w["rgb"]
    lo, hi = np.array(box[0::2]), np.array(box[1::2])
    keep = np.all((p >= lo) & (p <= hi), axis=1)
    img, ext = render(p[keep], rgb[keep], view, cell)
    ha, hs, va, vs, _, _ = VIEWS[view]
    labels = "xyz"
    aspect = img.shape[1] / img.shape[0]
    fig, ax = plt.subplots(figsize=(min(18, 6 * aspect + 1), 6.5))
    ax.imshow(img, extent=ext, interpolation="nearest")
    ax.set_xlabel(("−" if hs < 0 else "") + labels[ha] + " (m)")
    ax.set_ylabel(("−" if vs < 0 else "") + labels[va] + " (m)")
    ax.set_title(f"{name} : regard {view}, boîte x[{box[0]:g},{box[1]:g}] y[{box[2]:g},{box[3]:g}] z[{box[4]:g},{box[5]:g}]")
    ax.grid(alpha=0.35)
    ax.minorticks_on()
    ax.grid(which="minor", alpha=0.12)
    fig.tight_layout()
    fig.savefig(out, dpi=80)
    print("coupe", out, keep.sum(), "gaussiennes")


if __name__ == "__main__":
    main()
