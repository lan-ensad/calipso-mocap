#!/usr/bin/env python3
"""Extract the video camera calibration stored in a .qtm file.

Usage: extraire_calibration.py "<take>.qtm" <calibration directory/>

A .qtm file is an OLE container ("Compound File Binary"). Each camera there
occupies a stream /Measurement/Cameras/Camera - N, a sequence of records
(uint32 tag, uint32 length, value). Format not documented by Qualisys:
meaning of the tags inferred by comparison with a .qca.txt exported by QTM
(CALIPSO session), then checked by projecting into the images the force
plates described by the .c3d (see README.md).

Tags used:
  1-3   camera position (mm, laboratory frame, Z up)
  4-12  rotation matrix, rows = (-optical axis, right, up) of the image;
        same values as r3*, r1*, r2* in a .qca.txt
  13    float32 intrinsics: -, fu, fv, cu, cv (1/64 px), k1, k2, p1, p2
  19-20 number of points and mean residual (calibration, mm)
  23    serial number
  45-48 active image area: left, top, right, bottom (px)
  83    display rotation (90, 270: camera mounted sideways)

Outputs: Calib_qualisys.toml (Pose2Sim format, cameras in serial number
order) and calibration_qtm.json (raw values, for traceability).
"""
import json
import struct
import sys
from pathlib import Path

import cv2
import numpy as np


def ole_streams(chemin):
    """Return {stream path: bytes} for an OLE container (read-only)."""
    d = Path(chemin).read_bytes()
    if d[:8] != bytes.fromhex("d0cf11e0a1b11ae1"):
        raise ValueError(f"{chemin} : pas un conteneur OLE")
    bits, bits_mini = struct.unpack_from("<2H", d, 30)
    taille, taille_mini = 1 << bits, 1 << bits_mini
    _, debut_rep, _, seuil, debut_minifat, nb_minifat, debut_difat, _ = struct.unpack_from("<8I", d, 44)
    fin = 0xFFFFFFFC  # reserved values: end of chain, free sector...
    sector = lambda i: d[(i + 1) * taille:(i + 2) * taille]
    u32s = lambda b: struct.unpack(f"<{len(b) // 4}I", b)

    difat, n = list(struct.unpack_from("<109I", d, 76)), debut_difat
    while n < fin:
        v = u32s(sector(n))
        difat += v[:-1]
        n = v[-1]
    fat = [x for s in difat if s < fin for x in u32s(sector(s))]

    def read_chain(n, table, lire):
        morceaux = []
        while n < fin:
            morceaux.append(lire(n))
            n = table[n]
        return b"".join(morceaux)

    rep = read_chain(debut_rep, fat, sector)
    minifat = u32s(read_chain(debut_minifat, fat, sector)) if nb_minifat else ()
    entrees = []
    for i in range(0, len(rep), 128):
        e = rep[i:i + 128]
        longueur_nom = struct.unpack_from("<H", e, 64)[0]
        entrees.append((e[:max(longueur_nom - 2, 0)].decode("utf-16le"), e[66],
                        *struct.unpack_from("<3I", e, 68),
                        struct.unpack_from("<I", e, 116)[0], struct.unpack_from("<Q", e, 120)[0]))
    mini = read_chain(entrees[0][5], fat, sector)
    mini_sector = lambda i: mini[i * taille_mini:(i + 1) * taille_mini]

    flux, pile = {}, [(entrees[0][4], "")]
    while pile:
        i, parent = pile.pop()
        if i == 0xFFFFFFFF:
            continue
        nom, genre, gauche, droite, enfant, debut, longueur = entrees[i]
        pile += [(gauche, parent), (droite, parent)]
        if genre == 1:
            pile.append((enfant, f"{parent}/{nom}"))
        elif genre == 2:
            o = read_chain(debut, minifat, mini_sector) if longueur < seuil else read_chain(debut, fat, sector)
            flux[f"{parent}/{nom}"] = o[:longueur]
    return flux


def parse_records(b):
    """Decode the (tag, length, value) sequence of a camera stream."""
    champs, i = {}, 4
    while i + 8 <= len(b):
        etiquette, longueur = struct.unpack_from("<II", b, i)
        if etiquette == 15:  # only UTF-16 string: length in characters
            longueur *= 2
        champs.setdefault(etiquette, b[i + 8:i + 8 + longueur])
        i += 8 + longueur
    if i != len(b):
        raise ValueError("flux caméra de structure inattendue (autre version de QTM ?)")
    return champs


def camera(b):
    c = parse_records(b)
    f64 = lambda t: struct.unpack("<d", c[t])[0]
    u32 = lambda t: struct.unpack("<I", c[t])[0]
    fu, fv, cu, cv, k1, k2, p1, p2 = np.frombuffer(c[13], "<f4", 8, 4).astype(float).tolist()
    return {
        "serie": u32(23),
        "position_mm": [f64(t) for t in (1, 2, 3)],
        "rotation_stockee": [[f64(t) for t in range(a, a + 3)] for a in (4, 7, 10)],
        "fu_fv_cu_cv_1_64px": [fu, fv, cu, cv],
        "k1_k2_p1_p2": [k1, k2, p1, p2],
        "zone_gauche_haut_droite_bas": [u32(t) for t in (45, 46, 47, 48)],
        "rotation_affichage_deg": u32(83),
        "calib_points": u32(19),
        "calib_residu_mm": f64(20),
    }


def to_pose2sim(c):
    """Convert to the OpenCV convention (X right, Y down, Z forward, meters)."""
    fu, fv, cu, cv = (v / 64 for v in c["fu_fv_cu_cv_1_64px"])
    k1, k2, p1, p2 = c["k1_k2_p1_p2"]
    g, h, d, b = c["zone_gauche_haut_droite_bas"]
    larg, haut, cu, cv = d - g + 1, b - h + 1, cu - g, cv - h

    arriere, droite, dessus = np.array(c["rotation_stockee"])
    rot = np.array([droite, -dessus, -arriere])
    if np.abs(rot @ rot.T - np.eye(3)).max() > 1e-4 or np.linalg.det(rot) < 0:
        raise ValueError(f"caméra {c['serie']} : matrice de rotation invalide")
    trans = -rot @ np.array(c["position_mm"]) / 1000

    # Camera mounted sideways: video straightened by prepare_mocap_qualisys.sh,
    # hence the same quarter turn applied to the camera frame and to the intrinsics.
    angle = c["rotation_affichage_deg"]
    if angle == 270:  # 90° counterclockwise straightening
        quart = np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]])
        fu, fv, cu, cv, p1, p2 = fv, fu, cv, larg - 1 - cu, -p2, p1
    elif angle == 90:  # 90° clockwise straightening
        quart = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        fu, fv, cu, cv, p1, p2 = fv, fu, haut - 1 - cv, cu, p2, -p1
    elif angle == 0:
        quart = np.eye(3)
    else:
        raise ValueError(f"caméra {c['serie']} : rotation d'affichage {angle}° non prévue")
    if angle:
        rot, trans, larg, haut = quart @ rot, quart @ trans, haut, larg
    return {
        "size": [float(larg), float(haut)],
        "matrix": [[fu, 0.0, cu], [0.0, fv, cv], [0.0, 0.0, 1.0]],
        "distortions": [k1, k2, p1, p2],
        "rotation": cv2.Rodrigues(rot)[0].ravel().tolist(),
        "translation": trans.tolist(),
    }


def main(qtm, dossier):
    dossier = Path(dossier)
    flux = ole_streams(qtm)
    cameras = {}
    for nom, b in flux.items():
        if not nom.startswith("/Measurement/Cameras/Camera - "):
            continue
        c = camera(b)
        # Marker cameras (4096 x 3072 area) and empty slot discarded:
        # only the video Miqus cameras (1920 px wide sensor) produced an .avi.
        if c["fu_fv_cu_cv_1_64px"][0] > 0 and c["zone_gauche_haut_droite_bas"][2] < 1920:
            cameras[c["serie"]] = {"numero_qtm": int(nom.rsplit(" ", 1)[1]), **c}
    cameras = dict(sorted(cameras.items()))  # serial number order: Pose2Sim pairing

    lignes = []
    for serie, c in cameras.items():
        p = to_pose2sim(c)
        lignes += [f"[{serie}]", f'name = "{serie}"', *(f"{k} = {v}" for k, v in p.items()), "fisheye = false", ""]
    (dossier / "Calib_qualisys.toml").write_text("\n".join(lignes) + "\n[metadata]\nadjusted = false\nerror = 0.0\n")
    (dossier / "calibration_qtm.json").write_text(json.dumps(
        {"source": Path(qtm).name, "cameras": cameras}, indent=1, ensure_ascii=False) + "\n")
    for s, c in cameras.items():
        print(f"caméra {c['numero_qtm']} (série {s}) : résidu de calibration {c['calib_residu_mm']:.2f} mm, "
              f"{c['calib_points']} points, rotation d'affichage {c['rotation_affichage_deg']}°")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
