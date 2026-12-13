#!/usr/bin/env python3
"""Measure the quality of the "waack" capture (no ground truth available).

Usage (from mocap/aist_waack): evaluer.py
Reads calibration/, waack/pose-sync, waack/pose-3d, waack/kinematics and the last
run in waack/logs.txt.
"""
import re
import sys
import tomllib
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from outils import CADENCE, NOMS, read_calib, read_poses, project  # noqa: E402

BPM = 130
OS = {"bras": ("Shoulder", "Elbow"), "avant-bras": ("Elbow", "Wrist"), "cuisse": ("Hip", "Knee"), "jambe": ("Knee", "Ankle"),
      "pied (talon-orteil)": ("Heel", "BigToe")}


def read_trc(chemin):
    """Return times (s) and {point: (frame, 3)} (X, Y up, Z; meters)."""
    lignes = Path(chemin).read_text().splitlines()
    noms = [n for n in lignes[3].split("\t")[2:] if n.strip()]
    v = np.array([[float(x) if x.strip() else np.nan for x in l.split("\t")[:2 + 3 * len(noms)]] for l in lignes[5:] if l.strip()])
    return v[:, 1], {n: v[:, 2 + 3 * i:5 + 3 * i] for i, n in enumerate(noms)}


def to_calib_frame(p):
    """.trc frame (Y up) -> calibration frame (Z up)."""
    return p[..., [2, 0, 1]]


def intervals(masque, t, duree=0.05):
    """Intervals (start, end) where the mask is true for at least `duree` seconds."""
    i = np.flatnonzero(np.diff(np.r_[False, masque, False].astype(int)))
    return [(t[a], t[b - 1]) for a, b in i.reshape(-1, 2) if t[b - 1] - t[a] >= duree]


def fmt_time(s):
    return f"{s:.2f} s (temps {s * BPM / 60 + 1:.1f})"


def opensim_wrists(osim, mot, instants):
    """Position of the wrists and elbows in the OpenSim pose (.trc frame)."""
    import opensim
    opensim.Logger.setLevelString("Error")
    modele = opensim.Model(str(osim))
    etat = modele.initSystem()
    table = opensim.TimeSeriesTable(str(mot))
    noms = list(table.getColumnLabels())
    t = np.array(table.getIndependentColumn())
    val = np.array([[table.getDependentColumn(n)[i] for i in range(len(t))] for n in noms]).T
    coord = [modele.getCoordinateSet().get(n) for n in noms]
    rotation = [c.getMotionType() == 1 for c in coord]
    corps = {"RWrist": "hand_r", "LWrist": "hand_l", "RElbow": "ulna_r", "LElbow": "ulna_l", "RAnkle": "talus_r", "LAnkle": "talus_l"}
    sortie = {n: np.empty((len(t), 3)) for n in corps}
    for i in range(len(t)):
        for c, v, r in zip(coord, val[i], rotation):
            c.setValue(etat, np.radians(v) if r else v, False)
        modele.realizePosition(etat)
        for n, b in corps.items():
            p = modele.getBodySet().get(b).getPositionInGround(etat)
            sortie[n][i] = [p.get(k) for k in range(3)]
    return t, sortie


def main():
    prise = Path("waack")
    calib = read_calib("calibration/Calib_aist.toml")
    config = tomllib.loads(Path("Config.toml").read_text())
    seuil = config["triangulation"]["reproj_error_threshold_triangulation"]
    obs = read_poses(prise / "pose-sync", calib)
    brut = next(f for f in prise.glob("pose-3d/*.trc") if "filt" not in f.name)
    filtre = next(f for f in prise.glob("pose-3d/*_filt_*.trc") if "LSTM" not in f.name)
    tb, pb = read_trc(brut)
    t, p = read_trc(filtre)
    images = np.round(tb * CADENCE).astype(int)
    print(f"{brut.name} : {len(tb)} images, {tb[0]:.3f} à {tb[-1]:.3f} s ; {filtre.name} : {len(t)} images à {1 / np.diff(t).mean():.2f} i/s")

    print("\n1. Reprojection (points 3D bruts, puis filtrés, contre points 2D recalés)")
    noms = [n for n in NOMS if n in pb]
    X = np.stack([to_calib_frame(pb[n]) for n in noms], 1)
    Xf = np.stack([to_calib_frame(np.stack([np.interp(tb, t, p[n][:, k]) for k in range(3)], 1)) for n in noms], 1)
    k = [NOMS.index(n) for n in noms]
    tous, tousf = [], []
    for c, o in zip(calib, obs):
        o = o[images][:, k]
        vu = o[..., 2] >= 0.3
        e, ef = (np.where(vu, np.linalg.norm(project(calib[c], x) - o[..., :2], axis=2), np.nan) for x in (X, Xf))
        tous.append(e)
        tousf.append(ef)
        print(f"  {c} : médiane {np.nanmedian(e):4.1f} px, 90e centile {np.nanpercentile(e, 90):5.1f} px, "
              f"au-delà de {seuil} px {100 * np.mean(e[vu] > seuil):4.1f} %, points peu sûrs {100 * np.mean(~vu):.1f} %")
    tous, tousf = np.array(tous), np.array(tousf)
    print(f"  ensemble : médiane {np.nanmedian(tous):.1f} px brut, {np.nanmedian(tousf):.1f} px filtré")
    for n in ("Wrist", "Elbow", "Shoulder", "Hip", "Knee", "Ankle", "BigToe", "Heel", "Head"):
        j = [i for i, m in enumerate(noms) if m in (n, "L" + n, "R" + n)]
        print(f"    {n:<9} médiane {np.nanmedian(tous[..., j]):4.1f} px ; filtré {np.nanmedian(tousf[..., j]):4.1f} px")
    log = (prise / "logs.txt").read_text()
    log = log[log.rindex("Triangulation of 2D points"):] if "Triangulation of 2D points" in log else log
    for motif in (r"--> Mean reprojection error.*", r"In average, .*", r"Camera c\d+ was excluded.*"):
        m = re.findall(motif, log)
        print("  Pose2Sim :", m[-1] if m else "ligne absente du journal")
    # Filled gaps: the Pose2Sim 0.10.51 log counts them after interpolation and always
    # reports zero. Criterion redone here: no group of n views below the mean threshold.
    n_min = config["triangulation"]["min_cameras_for_triangulation"]
    trou = np.sort(np.where(np.isfinite(tous), tous, np.inf), axis=0)[:n_min].mean(0) > seuil
    print(f"  points comblés par interpolation : {100 * trou.mean():.2f} % ; par point : "
          + (", ".join(f"{n} {v}" for n, v in zip(noms, trou.sum(0)) if v) or "aucun"))
    longs = [(b - a + 1 / CADENCE, n, a, b) for i, n in enumerate(noms) for a, b in intervals(trou[:, i], tb, 0)]
    print("  plus longs trous : " + ", ".join(f"{n} {d:.2f} s à {a:.2f} s" for d, n, a, b in sorted(longs, reverse=True)[:8]))

    print("\n2. Longueurs d'os (cm) : moyenne ± écart type, données filtrées")
    L = lambda a, b: 100 * np.linalg.norm(p[a] - p[b], axis=1)
    for nom, (a, b) in OS.items():
        g, d = L("L" + a, "L" + b), L("R" + a, "R" + b)
        print(f"  {nom:<20} gauche {g.mean():5.1f} ± {g.std():.1f}   droite {d.mean():5.1f} ± {d.std():.1f}")
    print(f"  largeur d'épaules {L('LShoulder', 'RShoulder').mean():.1f}, de bassin {L('LHip', 'RHip').mean():.1f}, "
          f"tronc {L('Hip', 'Neck').mean():.1f} ; hauteur du sommet du crâne, 95e centile {100 * np.percentile(p['Head'][:, 1], 95):.0f} cm")
    for m in re.findall(r"Subject height automatically calculated for .*", (prise / "logs.txt").read_text())[-1:]:
        print("  Pose2Sim :", m)

    print("\n3. Sol (hauteur en cm, 0 = plan du sol mesuré dans les images)")
    speed = lambda q: np.linalg.norm(np.gradient(q, t, axis=0), axis=1)
    for n in ("BigToe", "SmallToe", "Heel"):
        for c in "LR":
            h, v = 100 * p[c + n][:, 1], speed(p[c + n])
            appui = (v < 0.15) & (h < 12)
            print(f"  {c + n:<10} immobile {100 * appui.mean():3.0f} % du temps : médiane {np.median(h[appui]):4.1f}, "
                  f"5e-95e centiles {np.percentile(h[appui], 5):4.1f} à {np.percentile(h[appui], 95):4.1f} ; minimum {h.min():4.1f}")
    bas = np.min([p[c + n][:, 1] for c in "LR" for n in ("BigToe", "SmallToe", "Heel")], axis=0)
    print("  deux pieds à plus de 6 cm du sol :", [f"{fmt_time(a)} à {b:.2f} s" for a, b in intervals(bas > 0.06, t)] or "jamais")
    bassin = p["Hip"][:, 1]
    print(f"  hauteur des hanches : médiane {100 * np.median(bassin):.0f}, minimum {100 * bassin.min():.0f} à {fmt_time(t[bassin.argmin()])}")
    print("  hanches sous 60 cm :", [f"{fmt_time(a)} à {b:.2f} s" for a, b in intervals(bassin < 0.6, t)] or "jamais")
    mains = np.min([p[c + "Wrist"][:, 1] for c in "LR"], axis=0)
    print("  poignet sous 25 cm :", [f"{fmt_time(a)} à {b:.2f} s" for a, b in intervals(mains < 0.25, t)] or "jamais")
    plan = p["Hip"][:, [0, 2]]
    print(f"  déplacement des hanches au sol : X {plan[:, 0].min():.2f} à {plan[:, 0].max():.2f} m, Z {plan[:, 1].min():.2f} à {plan[:, 1].max():.2f} m")

    print("\n4. Gestes rapides (données filtrées)")
    for c in "LR":
        v = speed(p[c + "Wrist"])
        i = [j for j in range(1, len(v) - 1) if v[j] == v[max(0, j - 20):j + 21].max()]
        i = sorted(i, key=lambda j: -v[j])[:4]
        print(f"  {c}Wrist : médiane {np.median(v):.1f} m/s, pointes " + ", ".join(f"{v[j]:.1f} m/s à {t[j]:.2f} s" for j in i))

    kin = prise / "kinematics"
    mot = next(kin.glob("*.mot"))
    osim = next(f for f in kin.glob("*.osim") if "scaled" not in f.name)
    e = np.loadtxt(kin / "_ik_marker_errors.sto", skiprows=1 + next(i for i, l in enumerate((kin / "_ik_marker_errors.sto").open()) if l.startswith("time")))
    rms = 100 * e[:, 2]
    print(f"\n5. OpenSim : erreur RMS des marqueurs {rms.mean():.2f} cm en moyenne, 95e centile {np.percentile(rms, 95):.2f}, maximum {rms.max():.2f} à {fmt_time(e[rms.argmax(), 0])}")
    print("  RMS supérieure à 4 cm :", [f"{fmt_time(a)} à {b:.2f} s" for a, b in intervals(rms > 4, e[:, 0], 0.1)] or "jamais")
    to, q = opensim_wrists(osim, mot, t)
    for n in q:
        ref = np.stack([np.interp(to, t, p[n][:, k]) for k in range(3)], 1)
        d = q[n] - ref
        reste = 100 * np.linalg.norm(d - np.median(d, 0), axis=1)
        dist = 100 * np.linalg.norm(d, axis=1)
        vq, vr = (np.linalg.norm(np.diff(a, axis=0), axis=1) * 60 for a in (q[n], ref))
        pires = [f"{a:.2f}-{b:.2f} s" for a, b in intervals(dist > 12, to, 0.1)]
        print(f"  {n:<7} squelette / point triangulé : écart médian {np.median(dist):.1f} cm, 95e centile {np.percentile(dist, 95):.1f} ; "
              f"pointes de vitesse conservées à {100 * np.percentile(vq, 95) / np.percentile(vr, 95):.0f} % ; plus de 12 cm : {pires or 'jamais'}")


if __name__ == "__main__":
    main()
