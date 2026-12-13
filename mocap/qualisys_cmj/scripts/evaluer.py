#!/usr/bin/env python3
"""Compare a Pose2Sim .trc (and an OpenSim .mot) with the .c3d reference.

Usage: evaluer.py "<take>.c3d" <take.trc> [<take.mot>]

Reference: segments from the Qualisys markerless capture software (PRISMA),
stored in the .c3d as 4x4 matrices (origin = proximal joint
center), and AMTI force plates at 425 Hz. Direct comparison
in the laboratory frame, without registration: same calibration.
PRISMA remains a video estimate, not a ground truth; the force
plates are the only independent physical measurement.
"""
import struct
import sys
from pathlib import Path

import numpy as np

G = 9.81
# Pose2Sim point (HALPE_26) -> PRISMA segment whose origin is the same joint center
PAIRES = {"Hip": "Femur", "Knee": "Shank", "Ankle": "Hindfoot",
          "Shoulder": "Humerus", "Elbow": "Forearm", "Wrist": "Metacarpus"}


def c3d_param(d, groupe, nom):
    """Read a C3D parameter (integers, floats or strings) by group and name."""
    p = (d[0] - 1) * 512 + 4
    groupes, valeurs = {}, {}
    while d[p]:
        n, g = struct.unpack_from("2b", d, p)
        n = abs(n)
        cle, q = d[p + 2:p + 2 + n].decode("latin1"), p + 2 + n
        if g < 0:
            groupes[cle] = -g
        else:
            genre, nd = struct.unpack_from("2b", d, q + 2)
            dims = list(d[q + 4:q + 4 + nd])
            nb, o = int(np.prod(dims)) if dims else 1, q + 4 + nd
            if genre == -1:
                v = [d[o + i:o + i + dims[0]].decode("latin1").strip() for i in range(0, nb, dims[0])]
            else:
                v = np.frombuffer(d, {1: "u1", 2: "<i2", 4: "<f4"}[genre], nb, o)
            valeurs[g, cle] = v
        saut = struct.unpack_from("<h", d, q)[0]
        if not saut:
            break
        p = q + saut
    return valeurs[groupes[groupe], nom]


def read_c3d(chemin):
    d = Path(chemin).read_bytes()
    nb_images = int(c3d_param(d, "POINT", "FRAMES")[0])
    cadence = float(c3d_param(d, "POINT", "RATE")[0])
    voies, frq = int(c3d_param(d, "ANALOG", "USED")[0]), float(c3d_param(d, "ANALOG", "RATE")[0])
    par_image = round(frq / cadence)
    ana = np.frombuffer(d, "<f4", nb_images * par_image * voies,
                        (int(c3d_param(d, "POINT", "DATA_START")[0]) - 1) * 512).reshape(-1, voies)
    noms = [n.removesuffix("_4X4") for n in c3d_param(d, "ROTATION", "LABELS")]
    rot = np.frombuffer(d, "<f4", nb_images * len(noms) * 17,
                        (int(c3d_param(d, "ROTATION", "DATA_START")[0]) - 1) * 512)
    rot = rot.reshape(nb_images, len(noms), 17)[..., :16].reshape(nb_images, len(noms), 4, 4)
    origine = {n: rot[:, i, 3, :3] / 1000 for i, n in enumerate(noms)}
    etiquettes = c3d_param(d, "ANALOG", "LABELS")
    fz = sum(ana[:, i] for i, e in enumerate(etiquettes) if e.endswith("_Fz"))
    return cadence, origine, frq, fz


def read_trc(chemin):
    lignes = Path(chemin).read_text().splitlines()
    cadence = float(lignes[2].split()[0])
    noms = [n for n in lignes[3].split("\t")[2:] if n.strip()]
    v = np.array([[float(x) if x.strip() else np.nan for x in l.split("\t")] for l in lignes[5:] if l.strip()])
    xyz = v[:, 2:2 + 3 * len(noms)].reshape(len(v), len(noms), 3)
    xyz = xyz[..., [2, 0, 1]]  # trc (X, Y, Z) = laboratory (y, z, x)
    return cadence, v[:, 0].astype(int), {n: xyz[:, i] for i, n in enumerate(noms)}


def read_mot(chemin):
    lignes = Path(chemin).read_text().splitlines()
    i = next(k for k, l in enumerate(lignes) if l.strip() == "endheader")
    noms = lignes[i + 1].split()
    return dict(zip(noms, np.array([[float(x) for x in l.split()] for l in lignes[i + 2:] if l.strip()]).T))


def flexion(a, b, c):
    """Flexion angle (0° = straight limb) at point b."""
    u, v = b - a, c - b
    cos = (u * v).sum(1) / np.linalg.norm(u, axis=1) / np.linalg.norm(v, axis=1)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def main(c3d, trc, mot=None):
    cad_ref, ref, frq, fz = read_c3d(c3d)
    cad, images, pts = read_trc(trc)
    assert cad == cad_ref, f"cadences différentes : {cad} et {cad_ref}"
    k = images  # Pose2Sim numbers from 0; row k of the .c3d = same instant
    print(f"{len(images)} images à {cad:g} i/s")

    # 1. Distance to the PRISMA joint centers
    print("\nÉcart aux centres articulaires PRISMA (mm)      moyenne  biais(x, y, z)        hors biais")
    somme = []
    for p, s in PAIRES.items():
        for c, cote in (("R", "Right"), ("L", "Left")):
            e = (pts[c + p] - ref[cote + s][k]) * 1000
            biais = np.nanmean(e, 0)
            reste = np.linalg.norm(e - biais, axis=1)
            somme.append((np.nanmean(np.linalg.norm(e, axis=1)), np.sqrt(np.nanmean(reste ** 2))))
            print(f"  {c + p:<10} / {cote + s:<16} {'':14}{somme[-1][0]:7.1f}  {np.round(biais).astype(int)!s:<20} {somme[-1][1]:7.1f}")
    print(f"  ensemble : moyenne {np.mean([s[0] for s in somme]):.1f} mm ; RMS hors biais constant {np.sqrt(np.mean([s[1] ** 2 for s in somme])):.1f} mm")

    # 2. Jump
    repos = fz[:int(0.4 * frq)].mean()
    vol = np.where(fz < 20)[0]
    vol = max(np.split(vol, np.where(np.diff(vol) > 1)[0] + 1), key=len)
    t_vol = len(vol) / frq
    dec, rec = vol[0] / frq, vol[-1] / frq
    # Take-off velocity by integration of the net force (sensor zero read during the flight)
    zero = fz[vol].mean()
    v_envol = G * np.sum((fz[:vol[0]] - zero) / (repos - zero) - 1) / frq
    print(f"\nPlateformes : poids {repos - zero:.0f} N ({(repos - zero) / G:.1f} kg), vol {t_vol:.3f} s -> saut de {100 * G * t_vol ** 2 / 8:.1f} cm ; "
          f"par l'impulsion : {100 * v_envol ** 2 / 2 / G:.1f} cm")
    n0 = int(0.4 * cad)
    for nom, z in (("PRISMA, bassin", ref["Pelvis"][k][:, 2]), ("Pose2Sim, hanches", (pts["RHip"] + pts["LHip"])[:, 2] / 2)):
        i_dec, h = int(round(dec * cad)), np.nanargmax(z)
        print(f"{nom} : repos {z[:n0].mean():.3f} m, creux {z[:h].min():.3f} m, sommet {z[h]:.3f} m à {h / cad:.2f} s ; "
              f"montée {100 * (z[h] - z[:n0].mean()):.1f} cm depuis le repos, {100 * (z[h] - z[i_dec]):.1f} cm depuis le décollage")
    pied = np.nanmin([pts[n][:, 2] for n in pts if n[1:] in ("BigToe", "SmallToe", "Heel")], axis=0)
    sol = np.nanmedian(pied[:n0])
    leve = np.where(pied > sol + 0.03)[0]
    leve = max(np.split(leve, np.where(np.diff(leve) > 1)[0] + 1), key=len)
    print(f"Pose2Sim, pieds : point le plus bas à {100 * sol:+.1f} cm du sol au repos ; pieds à plus de 3 cm de ce niveau "
          f"de {leve[0] / cad:.2f} à {leve[-1] / cad:.2f} s (plateformes : vol de {dec:.2f} à {rec:.2f} s)")

    # 3. Angles
    q = read_mot(mot) if mot else None
    print("\nFlexion du genou (hanche-genou-cheville), creux / écart RMS à PRISMA")
    for c, cote in (("R", "Right"), ("L", "Left")):
        a = flexion(*(ref[cote + s][k] for s in ("Femur", "Shank", "Hindfoot")))
        b = flexion(*(pts[c + p] for p in ("Hip", "Knee", "Ankle"))) if c + "Hip" in pts else None
        ligne = f"  {cote:<6} PRISMA max {a.max():.0f}° ; trc max {np.nanmax(b):.0f}°, RMS {np.sqrt(np.nanmean((a - b) ** 2)):.1f}°"
        if q is not None:
            o = q[f"knee_angle_{c.lower()}"]
            j = np.round(q["time"] * cad).astype(int) - k[0]
            ligne += f" ; OpenSim max {o.max():.0f}°, RMS {np.sqrt(np.mean((a[j] - o) ** 2)):.1f}°"
        print(ligne)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
