#!/usr/bin/env python3
"""Direction dominante de la lumière figée dans un décor, par régression de l'ombrage.

Usage : tools/echelle/lumiere.py <nom> xmin xmax ymin ymax zmin zmax [vx vy vz]

Principe : sur des gaussiennes plates (disques) d'une zone de matériau
homogène, la luminance diffuse suit approximativement L = k0 + k·n
(harmonique sphérique d'ordre 1 de l'éclairement). Le vecteur k donne la
direction d'où vient l'essentiel de la lumière, le rapport |k|/k0 son
caractère directionnel (0 : ciel couvert uniforme ; > 0,5 : lumière marquée).
Les normales sont orientées vers le point de vue (vx, vy, vz), par défaut la
caméra auteur, côté observé des surfaces.

Conventions de sortie (repère monde, Y vers le haut) : azimut 0 = lumière
venant de +Z, 90 = venant de +X ; élévation au-dessus de l'horizon.
Les comparaisons utilisent les médianes de luminance par paquet d'orientation,
moins sensibles aux variations d'albédo que la moyenne.
"""
import sys

import numpy as np

import sog


def fit(name, box, view=None, flat_max=0.35, quiet=False):
    s = sog.load_sog(name)
    a = sog.load_align(name)
    p = sog.to_world(s["pos"], a)
    normal, flat = sog.load_normals(name)
    nw = sog.normals_world(normal)
    lo, hi = np.array(box[0::2]), np.array(box[1::2])
    sel = np.all((p >= lo) & (p <= hi), axis=1) & (flat < flat_max) & (s["opacity"] > 0.5)
    if view is None:
        view = sog.camera_world(a)[0]
    v = np.asarray(view, dtype=np.float32) - p[sel]
    n = nw[sel]
    n *= np.sign((n * v).sum(1))[:, None]
    rgb = s["rgb"][sel]
    lum = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]
    # Médiane de luminance par cellule d'orientation (grille sur la sphère), puis moindres carrés.
    el = np.degrees(np.arcsin(np.clip(n[:, 1], -1, 1)))
    az = np.degrees(np.arctan2(n[:, 0], n[:, 2]))
    cells = (np.floor((el + 90) / 15).astype(int) * 100 + np.floor((az + 180) / 30).astype(int))
    rows, vals, wts = [], [], []
    for c in np.unique(cells):
        m = cells == c
        if m.sum() < 30:
            continue
        nn = n[m].mean(0)
        nn /= np.linalg.norm(nn)
        rows.append(nn)
        vals.append(np.median(lum[m]))
        wts.append(np.sqrt(m.sum()))
    rows, vals, wts = np.array(rows), np.array(vals), np.array(wts)
    A = np.c_[np.ones(len(rows)), rows] * wts[:, None]
    k = np.linalg.lstsq(A, vals * wts, rcond=None)[0]
    kv = k[1:]
    elev = float(np.degrees(np.arcsin(kv[1] / np.linalg.norm(kv))))
    azim = float(np.degrees(np.arctan2(kv[0], kv[2])))
    ratio = float(np.linalg.norm(kv) / k[0])
    if not quiet:
        print(f"{name} : {sel.sum()} gaussiennes plates, {len(rows)} paquets d'orientation")
        print(f"  k0 = {k[0]:.3f}, k = {kv.round(3)}, |k|/k0 = {ratio:.2f}")
        print(f"  lumière dominante : azimut {azim:.0f}°, élévation {elev:.0f}°")
        for lab, d in (("haut", (0, 1, 0)), ("+x", (1, 0, 0)), ("-x", (-1, 0, 0)), ("+z", (0, 0, 1)), ("-z", (0, 0, -1))):
            m = (n @ np.array(d, dtype=np.float32)) > 0.85
            if m.sum() > 30:
                print(f"  normales vers {lab:5s} : luminance médiane {np.median(lum[m]):.3f} (n={m.sum()})")
    return azim, elev, ratio


if __name__ == "__main__":
    nm = sys.argv[1]
    bx = list(map(float, sys.argv[2:8]))
    vw = list(map(float, sys.argv[8:11])) if len(sys.argv) > 10 else None
    fit(nm, bx, vw)
