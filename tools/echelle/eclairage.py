#!/usr/bin/env python3
"""Light received by the mannequin, measured in the scene itself.

Usage: tools/echelle/eclairage.py [name ...]
       (no argument: scenes whose "lumiere.environnement" is set in ecrire_alignements.py)

Two outputs per scene:
  assets/splats/<name>.env.png  equirectangular panorama (256 × 128, sRGB) seen from the chest of
                                the mannequin: ambient light, with its tints and directions.
                                Image center = +Z, edges = −Z, left quarter = +X (Godot and
                                PlayCanvas convention, checked on a white sphere).
                                Values divided by ENV_MAX; the engines multiply back by
                                "lumiere.environnement_gain";
  printed measurements          ambient light received per face (white = 1), then indicative
                                shadow strength derived from the direct source "lumiere.directe":
                                    direct × sin(elevation) / (ambient from above + direct × sin(elevation)).
                                Low value when the scene rendering compresses the whites
                                (Apartment): then match the strength to the real shadows on the floor.

A panorama of gaussians is clipped (8 bits): windows and lamps look less intense there
than in reality. Two corrections, tuned in ETALONNAGE on white surfaces of the scene
(assumed reflectance 0.8): a global gain, matched on vertical faces, then a contribution of the
ceiling, matched on horizontal tops. The direct source (sun, spotlights) is measured separately:
direction read from the cast shadows, strength from a lit floor and the same floor in shadow.

Required tool: splat-transform (npm @playcanvas/splat-transform, tested with v3.13.1).
"""
import math
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

import sog
from ecrire_alignements import DECORS

HAUTEUR_BUSTE = 1.1      # m above the feet
PROCHE = 0.35            # m: ignore the gaussians where the body stands
TAILLE = (256, 128)
LUM = np.array([0.2126, 0.7152, 0.0722])
ENV_MAX = 2.5            # value represented by the PNG white (= lumiere.environnement_gain)
PLAFOND_DEG = 50         # half-angle of the ceiling contribution cone, around the vertical
# Per scene: panorama gain, light added by the ceiling on a horizontal face (linear RGB).
ETALONNAGE = {
    # White chair backs (0.69; 0.60; 0.50), table top and kitchen island (0.81; 0.75; 0.68).
    "apartment-07": (1.5, (0.21, 0.29, 0.35)),
    # White pillar (0.74), light wood table (0.46); spotlights already counted in "lumiere.directe".
    "reading-room": (1.4, (0.0, 0.0, 0.0)),
}


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def panorama(name):
    """Render the scene in 360° from the mannequin's chest (positions read from the alignment)."""
    m = sog.load_align(name)["moteurs"]
    s, p, pieds = m["echelle"], m["position"], m["mannequin"]["position"]
    oeil = (pieds[0], pieds[1] + HAUTEUR_BUSTE, pieds[2])
    # splat-transform frame: 180° rotation about Z already applied, before scaling.
    to_raw = lambda w: ",".join(f"{w[i] / s - p[i]:.5f}" for i in range(3))  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        out = f"{tmp}/pano.webp"
        subprocess.run(
            ["splat-transform", "-q", "-w", "--no-tty", str(sog.ROOT / "data" / "splats" / sog.SCENES[name] / "meta.json"),
             out, "--projection", "equirect", "--resolution", "1024x512", f"--camera-pos={to_raw(oeil)}",
             f"--camera-target={to_raw((oeil[0], oeil[1], oeil[2] - 1))}", f"--camera-near={PROCHE / s:.4f}"],
            check=True, stderr=subprocess.DEVNULL)
        return np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255


def angles(lin):
    h, w = lin.shape[:2]
    return np.meshgrid((np.arange(h) + 0.5) / h * np.pi, ((np.arange(w) + 0.5) / w - 0.5) * 2 * np.pi, indexing="ij")


def calibrate(lin, name):
    """Restore the intensity lost to clipping: global gain, then ceiling contribution."""
    gain, plafond = ETALONNAGE.get(name, (1.0, (0.0, 0.0, 0.0)))
    t, _ = angles(lin)
    limite = math.radians(PLAFOND_DEG)
    cone = np.clip((limite - t) / math.radians(10) + 0.5, 0, 1)          # edge softened over 10°
    return np.minimum(lin * gain + cone[..., None] * np.array(plafond) / math.sin(limite) ** 2, ENV_MAX)


def ambient_light(lin, normale):
    """Light received by a white face oriented along `normale`, without the direct source."""
    h, w = lin.shape[:2]
    t, f = angles(lin)
    d = np.stack([np.sin(t) * np.sin(f), np.cos(t), -np.sin(t) * np.cos(f)], -1)
    poids = np.sin(t) * (np.pi / h) * (2 * np.pi / w) * np.clip(d @ np.asarray(normale, float), 0, None)
    return (lin * poids[..., None]).sum((0, 1)) / np.pi


def main(names):
    for name in names or [n for n, d in DECORS.items() if "environnement" in d["lumiere"]]:
        lin = calibrate(srgb_to_linear(panorama(name)), name)
        # Downsampling in linear light (block mean), then back to 8-bit sRGB.
        k = lin.shape[1] // TAILLE[0]
        petit = lin.reshape(TAILLE[1], k, TAILLE[0], k, 3).mean((1, 3)) / ENV_MAX
        srvb = np.where(petit <= 0.0031308, petit * 12.92, 1.055 * np.power(petit, 1 / 2.4) - 0.055)
        out = sog.ROOT / "assets" / "splats" / f"{name}.env.png"
        srvb = np.roll(srvb, TAILLE[0] // 2, axis=1)      # render centered on −Z, engines centered on +Z
        Image.fromarray((np.clip(srvb, 0, 1) * 255 + 0.5).astype(np.uint8)).save(out, optimize=True)
        print(f"{name} : {out.relative_to(sog.ROOT)} ({out.stat().st_size / 1000:.0f} ko)")
        for face, n in (("haut", (0, 1, 0)), ("+X", (1, 0, 0)), ("−X", (-1, 0, 0)), ("+Z", (0, 0, 1)), ("−Z", (0, 0, -1))):
            print(f"  ambiante {face:4s} {ambient_light(lin, n).round(2)}")
        lum = DECORS[name]["lumiere"]
        if "directe" in lum:
            direct = float(np.array(lum["directe"]) @ LUM) * math.sin(math.radians(lum["elevation_deg"]))
            fond = float(ambient_light(lin, (0, 1, 0)) @ LUM)
            print(f"  au sol : directe {direct:.2f}, ambiante {fond:.2f} → force d'ombre indicative {direct / (direct + fond):.2f} "
                  f"(retenue {lum['force_ombre']})")


if __name__ == "__main__":
    main(sys.argv[1:])
