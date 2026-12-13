#!/usr/bin/env python3
"""Run the whole pipeline on the "waack" take, from the videos to the .bvh.

Usage: ../../.venv/bin/python scripts/lancer.py [--pose | --3d | --cinematique]
       no option: everything (2D pose included, the only long step);
       --3d: resume after the 2D pose; --cinematique: resume at filtering.

Steps added to those of Pose2Sim 0.10.51:
  - AIST++ calibration refined on the floor spots (ajuster_calibration.py);
  - sub-frame time alignment of the cameras (synchroniser_poses.py);
  - frame rate: 59.94 fps at capture, brought to exactly 60 fps (cubic
    interpolation of the filtered .trc), because the .bvh export truncates the frame
    rate to the lower integer (59) and the downstream tools round it. Real duration kept;
  - "Frame Time" of the .bvh rewritten to 1/60 s.
"""
import os
import re
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
SESSION, PRISE = ICI.parent, ICI.parent / "waack"
CADENCE = 60


def resample_trc(trc):
    """Resample a .trc to exactly 60 fps; time 0 unchanged."""
    from Pose2Sim.common import read_trc, write_trc
    from scipy.interpolate import CubicSpline
    import pandas as pd
    q, _, t, _, entete = read_trc(trc)
    n = int(np.floor(t.iloc[-1] * CADENCE + 1e-6)) + 1
    instants = np.arange(n) / CADENCE
    valeurs = CubicSpline(t.to_numpy(), q.to_numpy(), axis=0)(instants)
    champs = entete[2].rstrip("\n").split("\t")
    champs[0] = champs[1] = champs[5] = str(CADENCE)
    champs[2] = champs[7] = str(n)
    entete[2] = "\t".join(champs) + "\n"
    write_trc(trc, pd.DataFrame(valeurs, columns=q.columns), pd.Series(range(n)), pd.Series(instants).round(6), entete)
    print(f"{trc.name} : {len(q)} images à {1 / t.diff().mean():.2f} i/s -> {n} images à {CADENCE} i/s")


def fix_bvh_frame_time(bvh):
    """Rewrite the frame rate of the .bvh (line 0 = rest pose, line k + 1 = frame k of the .mot)."""
    texte = bvh.read_text()
    avant = re.search(r"Frame Time:\s*([\d.]+)", texte)[1]
    bvh.write_text(re.sub(r"Frame Time:\s*[\d.]+", f"Frame Time: {1 / CADENCE:.8f}", texte, count=1))
    print(f"{bvh.name} : Frame Time {avant} -> {1 / CADENCE:.8f}")


def main(option=None):
    from Pose2Sim import Pose2Sim
    import ajuster_calibration
    import synchroniser_poses
    os.chdir(PRISE)
    if option in (None, "--pose"):
        Pose2Sim.poseEstimation()
    if option == "--pose":
        return
    calib = SESSION / "calibration" / "Calib_aist.toml"
    if option != "--cinematique":
        ajuster_calibration.main(SESSION / "calibration/origine/Calib_aistpp.toml", "pose", "videos", calib)
        synchroniser_poses.main(calib, "pose", "pose-sync")
        Pose2Sim.personAssociation()
        Pose2Sim.triangulation()
    for f in [*PRISE.glob("pose-3d/*_filt_*"), *PRISE.glob("kinematics/*")]:
        f.unlink()  # outputs of a previous setting: otherwise also processed by Pose2Sim
    Pose2Sim.filtering()
    for f in PRISE.glob("pose-3d/*_filt_*.trc"):
        resample_trc(f)
    Pose2Sim.markerAugmentation()
    Pose2Sim.kinematics()
    for f in PRISE.glob("kinematics/*.bvh"):
        fix_bvh_frame_time(f)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--pose"], ["--3d"], ["--cinematique"]):
        sys.exit(__doc__)
    main(*sys.argv[1:])
