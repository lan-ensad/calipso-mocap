#!/usr/bin/env python3
"""Quantify the "ghost" shadow: share of the shadow drawn on a volume that does not receive it.

Usage: mesure_ombre.py DIRECTORY VARIANT... [--carte OUTPUT.jpg]
DIRECTORY contains f_aucune, f_hauteur and f_<variant> (same views). f_hauteur: red = height
of the visible scene above the floor (0 to 1 m), green = 1 on the scene, gray on the mannequin.

Darkening = 1 − variant / without shadow. The planar catcher computes its shadow at y = floor:
any darkened pixel whose visible scene lies more than 10 cm above the floor is an error.
Columns: ghost share of the plane, then darkening of the variants in these same pixels
(mean, in % of that of the plane; nonzero where the shadow really falls on the volume).
"""
import pathlib, sys
import numpy as np
from PIL import Image
d = pathlib.Path(sys.argv[1]); var = [a for a in sys.argv[2:] if not a.startswith('--')]
carte = None
if '--carte' in sys.argv: carte = var.pop()
L = lambda f: np.asarray(Image.open(f).convert('RGB'), float)
rows = []
print(f"{'vue':12s} {'ombre plan (px)':>15s} {'fantôme':>8s} " + ' '.join(f'{v:>10s}' for v in var if v != 'plan'))
tot = dict.fromkeys(var, 0.0); tp = tf = 0
for f in sorted((d / 'f_plan').glob('*.png')):
    ref, h = L(d / 'f_aucune' / f.name), L(d / 'f_hauteur' / f.name)
    decor = h[..., 1] > 200                                   # excluding mannequin and background
    haut = h[..., 0] / np.maximum(h[..., 1], 1)               # meters
    s = {}
    for v in var:
        a = L(d / f'f_{v}' / f.name)
        s[v] = np.where(decor & (ref.sum(2) > 45), np.clip(1 - a.sum(2) / np.maximum(ref.sum(2), 1), 0, 1), 0)
    p = s['plan'] > 0.04; fant = p & (haut > 0.10)
    tp += p.sum(); tf += fant.sum(); ref_p = s['plan'][fant].sum()
    for v in var: tot[v] += s[v][fant].sum()
    print(f"{f.stem:12s} {p.sum():15d} {fant.sum() / max(p.sum(), 1):8.0%} " + ' '.join(f"{s[v][fant].sum() / max(ref_p, 1e-9):10.0%}" for v in var if v != 'plan'))
    ims = []
    for v in var:
        g = (ref.mean(2) * 0.45 + 60)[..., None].repeat(3, 2); k = np.clip(s[v] / 0.3, 0, 1)[..., None]
        vol = (haut > 0.10)[..., None]
        ims.append(np.clip(g * (1 - k) + k * np.where(vol, [255, 60, 40], [40, 160, 255]), 0, 255).astype('uint8'))
    rows.append((f.stem, ims))
print(f"{'total':12s} {tp:15d} {tf / tp:8.0%} " + ' '.join(f"{tot[v] / tot['plan']:10.0%}" for v in var if v != 'plan'))
if carte:
    from PIL import ImageDraw, ImageFont
    fo = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 15)
    W, H = 560, 315; s = Image.new('RGB', (len(var) * (W + 4), len(rows) * (H + 4)))
    for i, (n, ims) in enumerate(rows):
        for j, im in enumerate(ims):
            t = Image.fromarray(im).resize((W, H), Image.LANCZOS); ImageDraw.Draw(t).text((8, 6), f'{n} · {var[j]}', font=fo, fill='white', stroke_width=2, stroke_fill='black')
            s.paste(t, (j * (W + 4), i * (H + 4)))
    s.save(carte, quality=86)
