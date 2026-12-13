#!/usr/bin/env python3
"""Fallback beat for the rave mode: original 8-bar techno loop at 130 BPM.

Usage: tools/rythme_rave.py   ->   assets/musique/rythme_130.wav (mono, 16-bit, 44.1 kHz)

Role: give the rave mode a sound when the AIST music loop is not available (site built
from the repository, Godot application without the file). Original creation fully computed here, with no
sample or borrowing: royalty-free (CC0). Same tempo as the AIST dance and its music,
first beat at t = 0, exact loop: 32 beats = 14.769 s, two loops = 64 beats of the dance.
Kick drum on every beat, off-beat hi-hat, clap on 2 and 4, eighth-note bass,
short chords from bar 5 on. Requirements: numpy.
"""
import pathlib
import wave

import numpy as np

FE = 44100
BPM = 130
TEMPS = 60 / BPM
MESURES = 8
N = round(MESURES * 4 * TEMPS * FE)
hasard = np.random.default_rng(130)


def place(piste, son, t):
    """Add a sound at time t (s); whatever overflows wraps to the start: seamless loop."""
    i = round(t * FE)
    np.add.at(piste, (i + np.arange(len(son))) % N, son)


def env(duree, chute):
    return np.exp(-np.arange(round(duree * FE)) / FE * chute)


def kick_drum():
    t = np.arange(round(0.32 * FE)) / FE
    phase = 2 * np.pi * (48 * t + 110 / 32 * (1 - np.exp(-32 * t)))
    return np.tanh(1.7 * np.sin(phase)) * np.exp(-9 * t) * np.minimum(1, t * 2000)


def noise(duree, chute, aigu):
    """White noise filtered by successive differences (simple high-pass)."""
    b = hasard.standard_normal(round(duree * FE) + aigu)
    for _ in range(aigu):
        b = np.diff(b)
    return b / np.abs(b).max() * env(duree, chute)


def sawtooth(f, duree, coupure):
    """Band-limited sum of harmonics: no aliasing."""
    t = np.arange(round(duree * FE)) / FE
    s = sum(np.sin(2 * np.pi * f * k * t) / k * np.exp(-k * f / coupure) for k in range(1, int(9000 / f)))
    return s * np.minimum(1, t * 400) * np.minimum(1, (duree - t) * 200)


def main():
    caisse, reste = np.zeros(N), np.zeros(N)
    midi = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    basse = [33, 33, 45, 33, 33, 36, 45, 40]                     # A minor, eighth notes
    accords = [(57, 60, 64), (57, 60, 65), (55, 59, 64), (55, 60, 64)]
    for b in range(MESURES * 4):
        t = b * TEMPS
        place(caisse, 0.95 * kick_drum(), t)
        place(reste, 0.20 * noise(0.09, 55, 2), t + TEMPS / 2)
        for q in (0.25, 0.75):
            place(reste, 0.06 * noise(0.04, 110, 2), t + q * TEMPS)
        if b % 2:
            place(reste, 0.26 * noise(0.16, 26, 1), t)
    for c in range(MESURES * 8):
        note = basse[c % 8] + (3 if (c // 8) % 4 == 2 else 0)
        ouverture = 500 + 500 * np.sin(np.pi * c / (MESURES * 8))
        if c % 2:                                                # off the kick drum beat
            place(reste, 0.24 * sawtooth(midi(note), TEMPS * 0.42, ouverture), c * TEMPS / 2)
    for m in range(4, MESURES):
        for pas in (0, 0.75, 1.5, 2.5, 3.25):
            for n in accords[m % 4]:
                place(reste, 0.075 * sawtooth(midi(n + 12), 0.16, 2600) , (m * 4 + pas) * TEMPS)
    # Pumping effect: the rest ducks under each kick drum hit.
    phase = (np.arange(N) / FE / TEMPS) % 1
    mix = np.tanh(1.15 * (caisse + reste * (0.25 + 0.75 * np.minimum(1, phase * 2.4))))
    mix *= 0.85 / np.abs(mix).max()
    out = pathlib.Path(__file__).resolve().parents[1] / "assets" / "musique" / "rythme_130.wav"
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(FE)
        f.writeframes((mix * 32767).astype("<i2").tobytes())
    print(f"{out} : {N / FE:.3f} s, {out.stat().st_size / 1e6:.2f} Mo")


if __name__ == "__main__":
    main()
