"""Assembly of the validation sheets (system Python, matplotlib).

python3 compose.py <renders_dir> <metrics.json> <output_dir>
"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

RENDERS, METRICS, OUT = sys.argv[1:4]
# Take name derived from the report (mpfb_<take>.metrics.json)
TRIAL = os.path.basename(METRICS).replace("mpfb_", "").replace(".metrics.json", "")
os.makedirs(OUT, exist_ok=True)
data = json.load(open(os.path.join(RENDERS, "planche", "joints.json")))
joints, right_axes = data["frames"], {k: np.array(v) for k, v in data["right_axes"].items()}
frames = sorted(int(f) for f in joints)
m = json.load(open(METRICS))
FPS = m["source"]["fps"]
DEC = 1 if FPS <= 25 else 2  # decimals of the displayed times

R, L, C = "#d62728", "#1f77b4", "black"
SEGS = [
    (["femur_r", "tibia_r", "talus_r", "calcn_r", "toes_r"], R),
    (["femur_l", "tibia_l", "talus_l", "calcn_l", "toes_l"], L),
    (["humerus_r", "ulna_r", "hand_r", "hand_r_tail"], R),
    (["humerus_l", "ulna_l", "hand_l", "hand_l_tail"], L),
    (["femur_r", "femur_l"], C),
    (["humerus_r", "humerus_l"], C),
    (["hips", "lumbar5", "lumbar3", "lumbar1", "shoulders", "head", "head_tail"], C),
]


def project(p, view):
    # Orthographic cameras centred on the vertical z axis: abscissa = projection on the right axis of the image.
    return (float(np.dot(p, right_axes[view])), p[2])


fig, axes = plt.subplots(2, len(frames), figsize=(2.3 * len(frames), 5.0), dpi=150)
for i, f in enumerate(frames):
    J = {k: np.array(v) for k, v in joints[str(f)].items() if k != "mpfb"}
    J["hips"] = (J["femur_l"] + J["femur_r"]) / 2
    J["shoulders"] = (J["humerus_l"] + J["humerus_r"]) / 2
    for row, view in enumerate(("face", "profil")):
        ax = axes[row, i]
        img = Image.open(os.path.join(RENDERS, "planche", f"{f:03d}_{view}.png"))
        ax.imshow(img, extent=(-1, 1, 0, 2))
        for names, col in SEGS:
            pts = np.array([project(J[n], view) for n in names])
            ax.plot(pts[:, 0], pts[:, 1], "-", color=col, lw=1.4, alpha=0.9)
            ax.plot(pts[:, 0], pts[:, 1], "o", color=col, ms=1.8, alpha=0.9)
        ax.axhline(0.0, color="0.4", lw=0.8)
        ax.set_xlim(-1, 1)
        ax.set_ylim(-0.05, 2.0)
        ax.set_aspect("equal")
        ax.tick_params(labelsize=5)
        lab = "face" if view == "face" else "profil"
        ax.set_title(f"image {f} ({f / FPS:.{DEC}f} s) {lab}", fontsize=6)
fig.suptitle(f"{TRIAL} : mannequin MPFB (rendu) et squelette source OpenSim mis à l'échelle et relevé du décalage global "
             "(fil de fer), droite en rouge, gauche en bleu, sol z = 0 ; face : caméra devant le sujet", fontsize=8)
fig.tight_layout()
fig.savefig(os.path.join(OUT, f"1_planche_{TRIAL}.png"))
plt.close(fig)

# --- Contact and foot speed curves.
pf = m["per_frame"]
n = len(pf["lowest_sole_l"])
t = np.arange(n) / FPS
stance = np.array(pf["stance"], dtype=bool)
fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6), dpi=130, sharex=True)


def shade(ax):
    for s, e in m["contact"]["flight_ranges"]:
        ax.axvspan(s / FPS, (e + 1) / FPS, color="0.85", lw=0)


shade(a1)
a1.plot(t, np.array(pf["lowest_sole_l"]) * 100, color=L, lw=1, label="semelle gauche")
a1.plot(t, np.array(pf["lowest_sole_r"]) * 100, color=R, lw=1, label="semelle droite")
a1.plot(t, np.array(pf["lowest_sole_global_offset_only"]) * 100, color="0.45", lw=0.8, ls="--",
        label="semelle la plus basse, décalage global seul")
a1.plot(t, np.array(pf["body_min"]) * 100, color="k", lw=0.8, ls=":", label="point le plus bas du corps")
a1.axhspan(-1, 1, color="green", alpha=0.12, lw=0, label="±1 cm")
a1.axhline(0, color="0.3", lw=0.6)
a1.set_ylabel("hauteur (cm)")
a1.set_ylim(-10, max(25, 130 * max(pf["body_min"])))  # room for the legend above the jumps
cs = m["contact"]["lowest_sole_stance_m"]
a1.set_title(f"Hauteur du point de semelle le plus bas (sommets déformés). Appui : médiane {cs['median'] * 100:+.1f} cm, "
             f"p95 {cs['p95'] * 100:+.1f} cm, {m['contact']['stance_within_1cm_pct']} % à ±1 cm ; gris : envol (source)",
             fontsize=8)
a1.legend(fontsize=7, ncol=3, loc="upper left")
shade(a2)
a2.plot(t, pf["foot_speed_l"], color=L, lw=1, label="pied gauche (mannequin)")
a2.plot(t, pf["foot_speed_r"], color=R, lw=1, label="pied droit (mannequin)")
a2.plot(t, pf["source_foot_speed_l"], color=L, lw=0.7, ls="--", alpha=0.6, label="pied gauche (source)")
a2.plot(t, pf["source_foot_speed_r"], color=R, lw=0.7, ls="--", alpha=0.6, label="pied droit (source)")
a2.set_ylabel("vitesse horizontale (m/s)")
a2.set_xlabel("temps (s)")
a2.set_ylim(0, 2.0)
sl = m["contact"]["slip"]
a2.set_title("Vitesse horizontale du centre de semelle. Pied posé (< 2 cm) : médiane "
             f"G {sl['l']['speed_m_s']['median']:.2f} / D {sl['r']['speed_m_s']['median']:.2f} m/s "
             f"(source G {sl['l']['source_speed_m_s']['median']:.2f} / D {sl['r']['source_speed_m_s']['median']:.2f})",
             fontsize=8)
a2.legend(fontsize=7, ncol=4, loc="upper left")
fig.tight_layout()
fig.savefig(os.path.join(OUT, f"2_courbes_contact_{TRIAL}.png"))
plt.close(fig)

# --- Close-ups.
gp = os.path.join(RENDERS, "gros_plans")
files = sorted(f for f in os.listdir(gp) if f.endswith(".png"))
prefixes = [f.split("_", 1)[0] for f in files]
completes = sorted({p for p in prefixes if prefixes.count(p) >= 6})  # one row per frame seen through six zones
rows = [[f for f in files if f.startswith(p + "_")] for p in completes]
rows.append([f for f, p in zip(files, prefixes) if p not in completes])
ncol = max(len(r) for r in rows)
fig, axes = plt.subplots(len(rows), ncol, figsize=(2.2 * ncol, 2.45 * len(rows)), dpi=150)
for i, r in enumerate(rows):
    for j in range(ncol):
        ax = axes[i, j]
        ax.set_axis_off()
        if j < len(r):
            fr, zone = r[j][:-4].split("_", 1)
            ax.imshow(Image.open(os.path.join(gp, r[j])))
            ax.set_title(f"image {int(fr)} : {zone.replace('_', ' ')}", fontsize=7)
TITRES = {
    "saut": "144 élan (flexion maximale) ; 203 sommet du saut ; dernière ligne : mains au repos (0), "
            "envol (184), réception (224), amorti (264)",
}
CALIPSO = ("106 bras levés ; 177 accroupi ; dernière ligne : torsions extrêmes de l'avant-bras "
           "(102 gauche, 202 droit), mains au repos (0), bras en croix (141), fin de prise (248)")
titre = TITRES.get(TRIAL, CALIPSO if TRIAL.startswith("trial") else "images réparties sur la prise")
fig.suptitle("Déformations : " + titre, fontsize=8)
fig.tight_layout()
fig.savefig(os.path.join(OUT, f"3_deformations_{TRIAL}.png"))
plt.close(fig)
print("planches :", OUT)
