#!/usr/bin/env python3
"""Choose the cutoff frequency of the low-pass filter, without ground truth.

Usage: choisir_filtre.py <Calib.toml> <waack/pose-sync>

Two independent triangulations: odd cameras (c01, c03, c05, c07) and even ones
(c02, c04, c06, c08). Their noises being distinct, the deviation between the first one
filtered and the second one raw is minimal when the filter removes the most noise
while flattening the least motion (the noise share of the second one is constant).
Noise of one half, after filtering: half the squared deviation of the two filtered halves.
With 9 views instead of 4, this noise counts 4/9 times ("9 vues"): that is the line
to read to choose the cutoff of the final result.
Same filter as Pose2Sim: order-4 forward-backward Butterworth.
"""
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, filtfilt

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from outils import CADENCE, I, read_calib, read_poses, triangulate  # noqa: E402

GROUPES = {"poignets": "LWrist RWrist", "coudes": "LElbow RElbow", "épaules, hanches": "LShoulder RShoulder LHip RHip",
           "genoux, chevilles": "LKnee RKnee LAnkle RAnkle", "pieds": "LBigToe RBigToe LHeel RHeel"}


def fill_gaps(x):
    """Linear interpolation of the missing values, column by column."""
    x = x.reshape(len(x), -1).copy()
    t = np.arange(len(x))
    for c in x.T:
        ok = np.isfinite(c)
        c[~ok] = np.interp(t[~ok], t[ok], c[ok])
    return x


def main(toml, poses):
    calib = read_calib(toml)
    obs = read_poses(poses, calib)
    triangulate_half = lambda noms: triangulate({n: calib[n] for n in noms}, obs[[list(calib).index(n) for n in noms]])[0]
    A, B = triangulate_half(("c01", "c03", "c05", "c07")), triangulate_half(("c02", "c04", "c06", "c08"))
    tout = triangulate(calib, obs)[0]
    coupures = (4, 5, 6, 7, 8, 10, 12, 14, 16, 20, 25)
    lowpass = lambda x, f: filtfilt(*butter(2, f / (CADENCE / 2)), x, axis=0)
    print("écart RMS robuste (mm) entre moitiés de caméras, l'une filtrée ; dernière colonne : sans filtre")
    print(f"{'coupure (Hz)':<20}" + "".join(f"{f:>7}" for f in coupures) + "   brut")
    for nom, points in GROUPES.items():
        k = [I[p] for p in points.split()]
        a, b = fill_gaps(A[:, k]), fill_gaps(B[:, k])
        # Constant bias removed; deviations capped at 10 cm to limit the effect of outliers
        quad = lambda p, q: (np.minimum(np.linalg.norm((p - q - np.median(p - q, 0)).reshape(len(a), -1, 3), axis=2), 0.1) ** 2).mean()
        moities, neuf = [], []
        for f in (*coupures, None):
            fa, fb = (lowpass(a, f), lowpass(b, f)) if f else (a, b)
            croise = (quad(fa, b) + quad(fb, a)) / 2
            moities.append(croise)
            neuf.append(croise - quad(fa, fb) / 2 * (1 - 4 / 9))
        for titre, v in ((nom, moities), ("  9 vues", neuf)):
            print(f"{titre:<20}" + "".join(f"{1000 * np.sqrt(max(x, 0)):7.1f}" for x in v))
    print("\nPoignets (9 caméras) : part conservée des pointes de vitesse (95e centile) et du trajet, par rapport à 20 Hz")
    x = fill_gaps(tout[:, [I["LWrist"], I["RWrist"]]])
    speed = lambda f: np.linalg.norm(np.diff(lowpass(x, f), axis=0).reshape(len(x) - 1, 2, 3), axis=2) * CADENCE
    ref = speed(20)
    for f in coupures:
        v = speed(f)
        print(f"  {f:>2} Hz : pointes {np.percentile(v, 95):.2f} m/s ({100 * np.percentile(v, 95) / np.percentile(ref, 95):.0f} %), "
              f"maximum {v.max():.1f} m/s, trajet {100 * v.sum() / ref.sum():.0f} %")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
