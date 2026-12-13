#!/usr/bin/env python3
"""Time-stamp the music beats in the soundtrack of the videos (130 BPM).

Usage: dater_temps.py <waack/videos/waack_c01.mp4>

Attack = strongest energy rise over 4 ms, searched within ± 45 ms of each theoretical
beat k x 60/130 s. Line fitted on the 64 attacks: time of the first
beat and tempo. Audio read through ffmpeg, nothing is written.
"""
import subprocess
import sys

import numpy as np
from scipy.signal import butter, sosfiltfilt

FE, BPM = 48000, 130


def main(video):
    son = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", str(FE), "-f", "f32le", "-"],
                                       capture_output=True, check=True).stdout, "<f4")
    print(f"son : {len(son) / FE:.3f} s, première valeur non nulle à {1000 * np.flatnonzero(np.abs(son) > 1e-3)[0] / FE:.1f} ms")
    periode = 60 / BPM
    for nom, bande in (("200 à 2000 Hz", (200, 2000)), ("4 à 15 kHz", (4000, 15000))):
        y = sosfiltfilt(butter(3, bande, "band", fs=FE, output="sos"), np.r_[np.zeros(FE // 2), son])
        e = 20 * np.log10(np.sqrt(np.convolve(y ** 2, np.ones(144) / 144, "same"))[::48] + 1e-4)  # one point per ms
        montee = np.maximum(0, e[4:] - e[:-4])
        t = (np.arange(len(montee)) + 2) / 1000 - 0.5
        pics = []
        for k in range(64):
            z = np.abs(t - k * periode) < 0.045
            if montee[z].max() > 6:
                pics.append((k, t[z][montee[z].argmax()] - k * periode))
        k, ecart = np.array(pics).T
        A, w = np.c_[np.ones(len(k)), k], np.ones(len(k))
        for _ in range(20):  # robust line fit
            s = np.linalg.lstsq(A * w[:, None], ecart * w, rcond=None)[0]
            w = 1 / (1 + ((A @ s - ecart) / 0.004) ** 2)
        print(f"{nom} : {len(k)} attaques sur 64 ; premier temps à {1000 * s[0]:+.0f} ms, tempo {60 / (periode + s[1]):.2f} BPM ; "
              f"temps impairs (grosse caisse) {1000 * np.median(ecart[k % 2 == 0]):+.0f} ms, pairs (caisse claire) {1000 * np.median(ecart[k % 2 == 1]):+.0f} ms")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
