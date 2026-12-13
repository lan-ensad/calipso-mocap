#!/usr/bin/env python3
"""Cut the rave-mode loop out of the soundtrack of the AIST Waack videos.

Usage: tools/boucle_aist.py [video] [--temps 64] [--bpm 130]
       ->  assets/musique/aist_waack.ogg, then copied into both applications by
           tools/sync_web_assets.sh and tools/sync_godot_assets.sh

Default video: data/raw/aist/gWA_sFM_cAll_d25_mWA5_ch06/gWA_sFM_c01_d25_mWA5_ch06.mp4
(tools/prepare_mocap_aist.sh). The soundtrack is the music the dancer performed on
(AIST music mWA5, 130 BPM), identical in the 9 views.

Loop start = first sample of the soundtrack = first video frame = time 0 of the "waack"
take: dance and music line up as in the video (first beat measured at +3 ms by
mocap/aist_waack/scripts/dater_temps.py). Exact length of 64 beats, so that the musical
clock of the applications stays on the beat lap after lap.

Loop seam: the soundtrack stops 13 ms before the end of the 64th beat, after a 15 ms
fade, and opens on 9 ms of silence. Its last 30 ms are replaced by the same moment one
bar earlier (same snare drum), crossfaded, and that bar keeps ringing for 15 ms under the
start of the loop, as the previous bar would in the full piece.

Rights: AIST conditions (https://aistdancedb.ongaaccel.jp/terms_of_use/), research use,
redistribution forbidden without permission: loop excluded from the Git repository
(.gitignore); a site built from the repository plays the original beat.
Requirements: ffmpeg, numpy.
"""
import argparse
import pathlib
import subprocess

import numpy as np

FE = 48000
RACINE = pathlib.Path(__file__).resolve().parents[1]
VIDEO = RACINE / "data/raw/aist/gWA_sFM_cAll_d25_mWA5_ch06/gWA_sFM_c01_d25_mWA5_ch06.mp4"
SORTIE = RACINE / "assets" / "musique" / "aist_waack.ogg"
# Faded end of the soundtrack replaced (s), crossfade at the patch (s), ringing under the start (s).
FIN_REMPLACEE = 0.030
FONDU = 0.005
DEBORD = 0.015


def equal_power(n):
    """Fade-in and fade-out gains of an equal-power crossfade over n samples."""
    r = np.linspace(0, 1, n)[:, None]
    return np.sqrt(r), np.sqrt(1 - r)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("video", nargs="?", default=str(VIDEO))
    a.add_argument("--temps", type=int, default=64)
    a.add_argument("--bpm", type=float, default=130)
    a = a.parse_args()
    brut = subprocess.run(["ffmpeg", "-v", "error", "-i", a.video, "-vn", "-ac", "2", "-ar", str(FE), "-f", "f32le", "-"],
                          check=True, capture_output=True).stdout
    x = np.frombuffer(brut, "<f4").reshape(-1, 2).astype(np.float64)
    n = round(a.temps * 60 / a.bpm * FE)
    mesure = round(4 * 60 / a.bpm * FE)
    debut_patch = min(len(x), n) - round(FIN_REMPLACEE * FE)
    if debut_patch < mesure:
        raise SystemExit("Bande son trop courte pour cette boucle.")

    boucle = np.zeros((n, 2))
    boucle[:debut_patch] = x[:debut_patch]
    # End: one bar earlier, from the patch start to the end of the 64th beat, crossfaded.
    k = round(FONDU * FE)
    patch = x[debut_patch - mesure:n - mesure]
    entree, sortie = equal_power(k)
    boucle[debut_patch:] = patch
    boucle[debut_patch:debut_patch + k] = x[debut_patch:debut_patch + k] * sortie + patch[:k] * entree
    # Start: that bar keeps ringing under the silence and the first attack, faded out.
    d = round(DEBORD * FE)
    _, sortie = equal_power(d)
    boucle[:d] += x[n - mesure:n - mesure + d] * sortie

    boucle *= min(1, 0.9 / np.abs(boucle).max())
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(FE), "-ac", "2", "-i", "-",
                    "-c:a", "libvorbis", "-q:a", "6", str(SORTIE)], input=boucle.astype("<f4").tobytes(), check=True)
    rms = 20 * np.log10(np.sqrt(np.mean(boucle ** 2)))
    print(f"bande son {len(x) / FE:.3f} s ; boucle {n / FE:.4f} s, {a.temps} temps, {n - len(x)} échantillons ajoutés ; "
          f"fin remplacée à partir de {debut_patch / FE:.3f} s ; RMS {rms:.1f} dBFS ; {SORTIE.stat().st_size / 1e6:.2f} Mo")


if __name__ == "__main__":
    main()
