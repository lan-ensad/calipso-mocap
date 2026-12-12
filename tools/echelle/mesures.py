#!/usr/bin/env python3
"""Mesures d'objets de taille connue dans les décors alignés (échelle 1) et échelles déduites.

Usage : tools/echelle/mesures.py [dossier_figures]

Toutes les hauteurs sont lues dans le repère aligné non mis à l'échelle
(Y vers le haut, sol à y ≈ 0), gaussiennes d'opacité > 0,3.
  - sommet : centile élevé (99,5 %) des gaussiennes d'une boîte serrée sur l'objet ;
  - surface : pic de l'histogramme des hauteurs (pas de 5 mm, lissé sur 3 classes)
    dans une boîte posée sur un plateau, une assise ou un sol ;
  - base lue : limite lue sur un profil de largeur par tranches (rupture entre
    socle et fragment, corniche de piédestal), valeur notée en clair avec sa
    justification ;
  - Panthéon : cercle ajusté (moindres carrés, rejet itératif) sur les parois
    de la rotonde par tranches de hauteur, et hauteur du bord de l'oculus.
Échelle d'une référence = taille réelle / taille mesurée.
Avec un dossier en argument, écrire aussi les figures de mesure (JPG).
"""
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

import coupe
import sog

CACHE = {}


def world(name):
    if name not in CACHE:
        CACHE[name] = sog.load_world(name, min_opacity=0.3)
    return CACHE[name]


def in_box(p, b):
    """b = (xmin, xmax, ymin, ymax, zmin, zmax)."""
    lo, hi = np.array(b[0::2]), np.array(b[1::2])
    return np.all((p >= lo) & (p <= hi), axis=1)


def sommet(name, b, q=99.5):
    p = world(name)["p"]
    return float(np.percentile(p[in_box(p, b), 1], q))


def surface(name, b, step=0.005):
    p = world(name)["p"]
    y = p[in_box(p, b), 1]
    h, e = np.histogram(y, bins=np.arange(b[2], b[3] + step, step))
    hs = np.convolve(h, np.ones(3) / 3, "same")
    i = int(np.argmax(hs))
    return float((e[i] + e[i + 1]) / 2)


def cercle(name, y0, y1, rmin):
    """Ajuster un cercle horizontal (x, z) aux gaussiennes de la tranche [y0, y1]."""
    p = world(name)["p"]
    s = (p[:, 1] > y0) & (p[:, 1] < y1) & (np.hypot(p[:, 0], p[:, 2]) > rmin)
    x, z = p[s, 0].astype(float), p[s, 2].astype(float)
    for _ in range(5):
        A = np.c_[2 * x, 2 * z, np.ones(len(x))]
        c = np.linalg.lstsq(A, x * x + z * z, rcond=None)[0]
        r = np.sqrt(c[2] + c[0] ** 2 + c[1] ** 2)
        d = np.hypot(x - c[0], z - c[1]) - r
        k = np.abs(d) < max(0.3, 2 * np.median(np.abs(d)))
        x, z = x[k], z[k]
    return float(c[0]), float(c[1]), float(r)


# Références : (scène, libellé, valeur réelle en m, source, mesure en m à l'échelle 1, détail).
def references():
    refs = []
    cap = "capitoline-courtyard"
    main_haut = sommet(cap, (-5.6, -5.3, 2.3, 2.85, -6.5, -6.3))  # index levé seul, mur exclu
    main_bas = 1.31  # dessus du piédestal : rupture de largeur entre y = 1,29 et 1,32
    refs.append((cap, "main droite du colosse de Constantin (MC 786)", 1.66, "Musei Capitolini, H. 166 cm",
                 main_haut - main_bas, f"index {main_haut:.2f} − dessus du piédestal {main_bas:.2f}"))
    for zz, lab in (((-4.4, -3.0), "nord"), ((6.9, 8.2), "sud")):
        # Sommet de la tête : premier creux de densité au-dessus du buste (≈ 3,85–3,90), la niche commence à 4,0.
        haut = sommet(cap, (-16.2, -14.6, 2.8, 3.95, *zz), 99.0)
        bas = 1.19  # corniche du piédestal : pic de densité à 1,16, chute à 1,19
        refs.append((cap, f"roi barbare prisonnier, portique du fond ({lab})", 3.15, "Musei Capitolini MC 773, 315 cm",
                     haut - bas, f"tête {haut:.2f} − corniche {bas:.2f}"))
    tete_haut = sommet(cap, (-9.4, -7.6, 4.3, 5.0, -6.5, -5.6))
    tete_bas = 2.18  # bas du buste : plinthe étroite 2,10–2,17 dessous, buste évasé au-dessus de 2,20
    refs.append((cap, "tête du colosse de Constantin (scu 757)", 2.60, "Musei Capitolini, H. 260 cm",
                 tete_haut - tete_bas, f"sommet {tete_haut:.2f} − bas du buste {tete_bas:.2f}"))
    refs.append((cap, "dalle de province, Hadrianeum (3 dalles)", 2.0, "≈ 2 m (judaism-and-rome.org)",
                 1.80, "dalles lues 1,77 / 1,77 / 1,87 m (coupes cap_rel*), moyenne"))

    pan = "pantheon-interior"
    rs = [cercle(pan, a, b, 8.0)[2] for a, b in ((2, 4), (5, 7), (8, 9), (9, 10), (10, 11))]
    cx, cz, _ = cercle(pan, 9, 10, 8.0)
    refs.append((pan, "diamètre intérieur de la rotonde", 43.3, "valeur de référence de l'exercice",
                 2 * float(np.median(rs)), "cercles ajustés à 5 tranches 2–11 m : rayons "
                 + " / ".join(f"{r:.2f}" for r in rs)))
    p = world(pan)["p"]
    r = np.hypot(p[:, 0] - cx, p[:, 2] - cz)
    # Bord inférieur de l'oculus : médiane des gaussiennes de la coupole à 2,3–2,8 m de l'axe.
    # Réel : sphère de rayon 21,65 m coupée à r ≈ 4,5 m, soit 43,3 − 0,47 ≈ 42,8 m.
    rim = float(np.median(p[(r > 2.3) & (r < 2.8) & (p[:, 1] > 20), 1]))
    refs.append((pan, "hauteur sol – bord intérieur de l'oculus", 42.8, "43,3 m au sommet de la sphère − 0,47 m",
                 rim, f"médiane des gaussiennes à 2,3–2,8 m de l'axe (centre {cx:.2f}, {cz:.2f})"))
    foule = float(np.percentile(p[(r > 3) & (r < 9) & (p[:, 1] > 0.08) & (p[:, 1] < 1.6), 1], 98))
    refs.append((pan, "sommet de la foule (contrôle)", 1.72, "taille moyenne d'un adulte ≈ 1,65–1,75 m",
                 foule, "centile 98 des gaussiennes de la foule (anneau 3–9 m)"))

    rr = "reading-room"
    for lab, tb, fb in (("table 1", (0.7, 1.9, 1.3, 2.0, 0.8, 2.8), (-0.5, 0.1, -0.2, 0.2, 0.5, 3.0)),
                        ("table 2", (4.0, 8.2, 1.3, 2.0, 4.6, 6.6), (4.0, 8.2, -0.2, 0.2, 3.2, 3.6))):
        t, f = surface(rr, tb), surface(rr, fb)
        refs.append((rr, f"hauteur de {lab}", 0.74, "norme 0,72–0,76 m", t - f, f"plateau {t:.3f} − sol {f:.3f}"))
    a = np.mean([surface(rr, b) for b in ((4.4, 5.1, 1.0, 1.15, 4.9, 5.3), (5.4, 6.2, 1.0, 1.15, 4.9, 5.3),
                                          (0.45, 1.15, 1.0, 1.15, 0.95, 1.6))])
    refs.append((rr, "assise de chaise (3 chaises)", 0.45, "norme 0,43–0,47 m", a - 0.045,
                 f"assise {a:.3f} − sol 0,045"))
    plaf = surface(rr, (5.0, 9.0, 5.5, 7.0, 4.0, 8.0))
    refs.append((rr, "hauteur sous plafond (contrôle)", 2.70, "logement / bureau 2,5–3,0 m", plaf,
                 "pic du plafond au-dessus de la table 2"))

    ap = "apartment-07"
    sol = surface(ap, (-2.4, -1.6, -0.15, 0.15, -2.6, -1.4))
    refs.append((ap, "table de salle à manger", 0.75, "norme 0,72–0,76 m",
                 surface(ap, (-1.05, -0.55, 0.7, 0.8, -2.6, -1.4)) - sol, "plateau − sol"))
    refs.append((ap, "plan de travail de cuisine", 0.91, "norme 0,90–0,92 m",
                 surface(ap, (-4.8, -3.4, 0.85, 1.0, -3.3, -3.0)) - sol, "plan − sol"))
    refs.append((ap, "assise du canapé", 0.43, "0,40–0,45 m",
                 surface(ap, (-3.0, -1.0, 0.38, 0.47, 1.9, 2.3)) - sol, "assise − sol"))
    porte = 1.95  # traverse haute du bâti de porte (coupe apt_porte, x 1,43–2,17)
    refs.append((ap, "passage de porte intérieure", 2.04, "porte standard 2,00–2,10 m", porte - sol,
                 f"traverse {porte:.2f} − sol {sol:.3f}"))

    sg = "small-garden"
    treille = sommet(sg, (-2.5, -1.0, 3.0, 4.8, -0.5, 4.5), 99.0)
    refs.append((sg, "treillage en fer forgé", 2.0, "treillage décoratif courant 1,8–2,4 m",
                 treille - 0.35, f"fleurons {treille:.2f} − sol au pied 0,35"))
    refs.append((sg, "fleur de capucine (diamètre)", 0.055, "Tropaeolum majus, 5–6 cm",
                 0.13, "amas orange isolés : 0,09–0,16 m, médiane ≈ 0,13 m"))
    refs.append((sg, "fleur de lis orangé (diamètre)", 0.11, "lis asiatique / lis tigré 9–13 cm",
                 0.22, "deux amas orange à 2,1 m : 0,20–0,25 m"))
    return refs


def figures(out):
    """Planches de mesure légères (JPG) pour la note de synthèse."""
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def elev(ax, name, view, b, cell, lines, title):
        p, rgb = world(name)["p"], world(name)["rgb"]
        k = in_box(p, b)
        img, ext = coupe.render(p[k], rgb[k], view, cell)
        ax.imshow(img, extent=ext, interpolation="nearest")
        for y, lab, col in lines:
            ax.axhline(y, color=col, lw=1.2, ls="--")
            ax.text(ext[0], y, f" {lab}", color=col, fontsize=8, va="bottom",
                    bbox=dict(fc="white", alpha=0.6, lw=0))
        ax.set_title(title, fontsize=9)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.25)

    def save(fig, path):
        tmp = path.with_suffix(".png")
        fig.savefig(tmp, dpi=90)
        plt.close(fig)
        Image.open(tmp).convert("RGB").save(path, quality=82, optimize=True)
        tmp.unlink()
        print("figure", path, path.stat().st_size // 1024, "Ko")

    cap = "capitoline-courtyard"
    fig, axs = plt.subplots(1, 3, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.1, 0.8, 0.9]})
    elev(axs[0], cap, "-z", (-10.0, -7.0, 1.5, 4.9, -7.0, -4.5), 0.012,
         [(4.62, "sommet 4,62", "r"), (2.18, "bas du buste 2,18", "r")], "Tête (scu 757) : 2,44 m → éch. 1,07")
    elev(axs[1], cap, "-z", (-6.0, -4.9, 0.9, 2.9, -7.0, -4.5), 0.008,
         [(2.71, "index 2,71", "r"), (1.31, "piédestal 1,31", "r")], "Main (MC 786) : 1,40 m → éch. 1,19")
    elev(axs[2], cap, "-x", (-16.5, -14.3, 0.6, 4.4, -4.9, -2.5), 0.01,
         [(3.90, "tête 3,90", "r"), (1.19, "corniche 1,19", "r")], "Roi barbare (MC 773) : 2,71 m → éch. 1,16")
    for ax in axs:
        ax.set_xlabel("m (échelle 1)", fontsize=7)
    fig.suptitle("Cour du Capitole : mesures à l'échelle 1 (élévations orthographiques)", fontsize=10)
    fig.tight_layout()
    save(fig, out / "capitole_mesures.jpg")

    pan = "pantheon-interior"
    p, rgb = world(pan)["p"], world(pan)["rgb"]
    cx, cz, rr = cercle(pan, 9, 10, 8.0)
    fig, axs = plt.subplots(1, 2, figsize=(12, 5.5))
    s = (p[:, 1] > 2) & (p[:, 1] < 11)
    sub = np.random.default_rng(0).choice(np.flatnonzero(s), 200000, replace=False)
    axs[0].scatter(p[sub, 0], p[sub, 2], s=0.2, c=rgb[sub])
    t = np.linspace(0, 2 * np.pi, 400)
    axs[0].plot(cx + rr * np.cos(t), cz + rr * np.sin(t), "r-", lw=1)
    axs[0].set_aspect("equal")
    axs[0].set_xlim(cx - 16, cx + 16)
    axs[0].set_ylim(cz + 16, cz - 16)
    axs[0].set_title(f"Tranche 2–11 m vue de dessus, cercle ajusté R = {rr:.2f} m (D = {2 * rr:.2f})", fontsize=9)
    r = np.hypot(p[:, 0] - cx, p[:, 2] - cz)
    s = (np.abs(p[:, 0] - cx) < 0.6) | (np.abs(p[:, 2] - cz) < 0.6)
    sub = np.flatnonzero(s & (p[:, 1] > -0.5))
    sub = np.random.default_rng(1).choice(sub, min(len(sub), 250000), replace=False)
    signed = np.where(np.abs(p[sub, 0] - cx) < 0.6, p[sub, 2] - cz, p[sub, 0] - cx)
    axs[1].scatter(signed, p[sub, 1], s=0.2, c=rgb[sub])
    axs[1].axhline(23.8, color="r", ls="--", lw=1)
    axs[1].text(-12, 24.3, "bord de l'oculus ≈ 23,8", color="r", fontsize=8)
    axs[1].axvline(-rr, color="r", lw=0.8)
    axs[1].axvline(rr, color="r", lw=0.8)
    axs[1].set_aspect("equal")
    axs[1].set_xlim(-16, 16)
    axs[1].set_ylim(-1, 27)
    axs[1].set_title("Coupe verticale par l'axe : rotonde ≈ cylindre + hémisphère (D = H)", fontsize=9)
    for ax in axs:
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.25)
    fig.suptitle("Panthéon : diamètre 43,3 / 24,15 → 1,79 ; hauteur au bord de l'oculus 42,8 / 23,8 → 1,80", fontsize=10)
    fig.tight_layout()
    save(fig, out / "pantheon_mesures.jpg")

    rr_ = "reading-room"
    fig, ax = plt.subplots(figsize=(10, 4.6))
    elev(ax, rr_, "+x", (-0.5, 3.0, -0.1, 2.1, -0.4, 3.6), 0.01,
         [(1.692, "plateau 1,692", "r"), (1.055, "assise ≈ 1,055", "b"), (0.043, "sol 0,043", "k")],
         "Salle de lecture, table 1 et chaises (échelle 1) : table 1,65 → 0,74/1,65 = 0,45 ; assise 1,01 → 0,45")
    fig.tight_layout()
    save(fig, out / "salle-lecture_mesures.jpg")

    ap = "apartment-07"
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1.6, 1]})
    elev(axs[0], ap, "-z", (-5.5, 0.6, -0.1, 2.4, -3.6, -1.3), 0.012,
         [(0.918, "plan de travail 0,918", "r"), (0.743, "table 0,743", "b"), (-0.027, "sol −0,027", "k")],
         "Cuisine et table (échelle 1)")
    elev(axs[1], ap, "-z", (0.8, 2.8, -0.1, 2.4, -3.6, -0.5), 0.01,
         [(1.95, "traverse 1,95", "r"), (-0.027, "sol", "k")], "Porte intérieure : 1,98 × 0,74 m")
    fig.suptitle("Appartement : dimensions déjà métriques (échelle ≈ 1)", fontsize=10)
    fig.tight_layout()
    save(fig, out / "appartement_mesures.jpg")

    sg = "small-garden"
    fig, axs = plt.subplots(1, 2, figsize=(12, 5.2), gridspec_kw={"width_ratios": [1, 1.3]})
    elev(axs[0], sg, "-x", (-2.5, -1.0, -0.4, 4.6, -0.5, 4.5), 0.012,
         [(4.54, "fleurons ≈ 4,54", "r"), (0.35, "sol au pied ≈ 0,35", "k")], "Treillage : ≈ 4,2 m à l'échelle 1")
    elev(axs[1], sg, "-x", (2.4, 3.6, 0.7, 1.4, -0.3, 1.4), 0.004, [],
         "Capucines : fleurs de 0,09–0,16 m (réel 5–6 cm)")
    fig.suptitle("Petit jardin : treillage 1,8–2,4 m → 0,45–0,6 ; capucines → 0,35–0,55 ; retenu 0,5", fontsize=10)
    fig.tight_layout()
    save(fig, out / "jardin_mesures.jpg")


def main():
    refs = references()
    cur = None
    for name, lab, real, src, meas, det in refs:
        if name != cur:
            print(f"\n== {name}")
            cur = name
        print(f"  {lab:48s} réel {real:7.3f} m | mesuré {meas:7.3f} | échelle {real / meas:5.3f}  ({src} ; {det})")
    if len(sys.argv) > 1:
        figures(sys.argv[1])


if __name__ == "__main__":
    main()
