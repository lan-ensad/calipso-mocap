#!/usr/bin/env python3
"""Reading of SOG v2 scenes and conversion into the engines' world frame.

World frame: Y up, floor at y = 0, origin on the clear area,
from the "moteurs" section of assets/splats/<name>.align.json:
    world = echelle × (Rz(180°) × raw + position)
The functions accept an explicit scale (1 by default) to measure in
the aligned but unscaled frame.

Decoding taken from PlayCanvas (gsplat-sog-data.js): positions quantized on
16 bits after a log transform, log scales through a 256-entry table,
DC color through a table, opacity in the alpha channel of sh0.webp (0–255).
"""
import json
import pathlib

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
SH_C0 = 0.28209479177387814
SCENES = {
    "capitoline-courtyard": "5ab604fa_capitoline-courtyard",
    "small-garden": "108dd868_small-garden",
    "reading-room": "9d370db9_reading-room",
    "pantheon-interior": "dac6e508_pantheon-interior",
    "apartment-07": "e0c6defe_apartment-07",
}


def _rgba(path):
    """Read a webp image as an (n, 4) uint8 array, pixel order = gaussian order."""
    im = Image.open(path).convert("RGBA")
    return np.asarray(im, dtype=np.uint8).reshape(-1, 4)


def load_align(name):
    return json.loads((ROOT / "assets" / "splats" / f"{name}.align.json").read_text())


def load_sog(name):
    """Decode raw positions, scales (m), RGB color (0–1) and opacity (0–1)."""
    d = ROOT / "data" / "splats" / SCENES[name]
    meta = json.loads((d / "meta.json").read_text())
    n = meta["count"]
    lo, hi = _rgba(d / "means_l.webp")[:n, :3], _rgba(d / "means_u.webp")[:n, :3]
    t = ((hi.astype(np.uint32) << 8) | lo).astype(np.float64) / 65535.0
    mins, maxs = np.array(meta["means"]["mins"]), np.array(meta["means"]["maxs"])
    v = mins + t * (maxs - mins)
    pos = (np.sign(v) * np.expm1(np.abs(v))).astype(np.float32)
    sc = _rgba(d / "scales.webp")[:n, :3]
    scales = np.exp(np.array(meta["scales"]["codebook"], dtype=np.float32)[sc])
    c = _rgba(d / "sh0.webp")[:n]
    cb = np.array(meta["sh0"]["codebook"], dtype=np.float32)
    rgb = np.clip(0.5 + cb[c[:, :3]] * SH_C0, 0, 1)
    opacity = c[:, 3].astype(np.float32) / 255.0
    return {"pos": pos, "scale": scales, "rgb": rgb, "opacity": opacity, "meta": meta}


def load_normals(name):
    """Normal of each gaussian (axis of smallest scale), raw frame, and flatness.

    SOG v2 quaternions: three smallest components in RGB, index of the
    largest in alpha (252 + i), PlayCanvas (x, y, z, w) order.
    Flatness = smallest scale / median scale (small = flat disk).
    """
    d = ROOT / "data" / "splats" / SCENES[name]
    meta = json.loads((d / "meta.json").read_text())
    n = meta["count"]
    q = _rgba(d / "quats.webp")[:n]
    abc = (q[:, :3].astype(np.float32) / 255.0 - 0.5) * np.sqrt(2.0)
    big = np.sqrt(np.clip(1.0 - (abc ** 2).sum(1), 0, None))
    mode = q[:, 3].astype(int) - 252
    a, b, c = abc.T
    x, y, z, w = a.copy(), b.copy(), c.copy(), big.copy()
    m = mode == 1
    x[m], y[m], z[m], w[m] = big[m], b[m], c[m], a[m]
    m = mode == 2
    x[m], y[m], z[m], w[m] = b[m], big[m], c[m], a[m]
    m = mode == 3
    x[m], y[m], z[m], w[m] = b[m], c[m], big[m], a[m]
    # Columns of the rotation matrix = local axes.
    axes = np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)], 1),
        np.stack([2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)], 1),
        np.stack([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)], 1),
    ], 1)  # (n, axis, component)
    sc = _rgba(d / "scales.webp")[:n, :3]
    scales = np.array(meta["scales"]["codebook"], dtype=np.float32)[sc]
    k = np.argmin(scales, axis=1)
    normal = axes[np.arange(n), k]
    flat = np.exp(scales.min(1) - np.median(scales, axis=1))
    return normal.astype(np.float32), flat.astype(np.float32)


def normals_world(normal):
    """Raw normals → world frame (rotation only: Rz(180°))."""
    w = normal.copy()
    w[:, 0], w[:, 1] = -normal[:, 0], -normal[:, 1]
    return w


def to_world(pos, align, echelle=1.0):
    """Apply world = echelle × (Rz(180°) × raw + position)."""
    m = align["moteurs"]
    assert m["rotation_deg"] == [0, 0, 180], m["rotation_deg"]
    w = np.empty_like(pos, dtype=np.float32)
    w[:, 0], w[:, 1], w[:, 2] = -pos[:, 0], -pos[:, 1], pos[:, 2]
    w += np.asarray(m["position"], dtype=np.float32)
    return w * echelle


def load_world(name, echelle=1.0, min_opacity=0.0):
    """Load a scene in the world frame (Y up), filtered by opacity."""
    s = load_sog(name)
    a = load_align(name)
    keep = s["opacity"] >= min_opacity
    return {
        "p": to_world(s["pos"][keep], a, echelle),
        "scale": s["scale"][keep] * echelle,
        "rgb": s["rgb"][keep],
        "opacity": s["opacity"][keep],
        "align": a,
    }


def camera_world(align, echelle=1.0):
    """Author camera in the world frame (position, target, vertical FOV in degrees)."""
    c = align["moteurs"]["camera_auteur"]
    return (np.array(c["position"]) * echelle, np.array(c["cible"]) * echelle,
            float(c["fov_vertical_deg"]))
