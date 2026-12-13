"""Before / after tracking sheet (system Python, Pillow and numpy).

    python3 planche_suivi.py <output.jpg> <view> <label>=<dir> [<label>=<dir> ...]
        [--largeur-max 2400] [--titre "..."] [--zmax 0.6]

view: face or profil. Each directory comes from suivi_face_profil.py (same take, same
framing): one row per directory, one column per frame. Each thumbnail shows the ground
(dark band below z = 0, ground line), a horizontal grid every 10 cm up to
50 cm then every 50 cm, and the body parts below the ground tinted red. The
columns are cropped horizontally to the union of the silhouettes of all rows:
the framing of a column stays identical from one row to the next. Vertically, the sheet
goes from 20 cm below the ground to the top of the highest silhouette, or to --zmax (close-up of the
ground contact).
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

args = sys.argv[1:]
out, view = args[0], args[1]
rows, max_w, title, zmax = [], 2400, None, None
i = 2
while i < len(args):
    if args[i] == "--largeur-max":
        max_w = int(args[i + 1])
        i += 2
    elif args[i] == "--zmax":
        zmax = float(args[i + 1])
        i += 2
    elif args[i] == "--titre":
        title = args[i + 1]
        i += 2
    else:
        lab, d = args[i].split("=", 1)
        rows.append((lab, d))
        i += 1

cad = [json.load(open(os.path.join(d, "cadrage.json"), encoding="utf-8")) for _, d in rows]
ref = cad[0]
for c in cad[1:]:
    for k in ("centre_xy", "largeur_m", "hauteur_m", "px_par_m", "z_bas_m"):
        if c[k] != ref[k]:
            print(f"attention : cadrage différent ({k} : {c[k]} contre {ref[k]})", file=sys.stderr)
frames = [f for f in ref["images"] if all(f in c["images"] for c in cad)]
ppm, z0 = ref["px_par_m"], ref["z_bas_m"]
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
except OSError:
    font = small = ImageFont.load_default()

BG, FLOOR, GRID, LINE = (236, 236, 232), (150, 146, 138), (200, 200, 196), (40, 40, 40)


def tile(path):
    im = np.asarray(Image.open(path).convert("RGBA")).astype(float) / 255.0
    h, w = im.shape[:2]
    row_floor = int(round(h - (0.0 - z0) * ppm))  # image row of the ground z = 0
    canvas = np.empty((h, w, 3))
    canvas[:] = np.array(BG) / 255.0
    canvas[row_floor:] = np.array(FLOOR) / 255.0
    for zc in [0.1, 0.2, 0.3, 0.4, 0.5] + list(np.arange(1.0, 3.01, 0.5)):
        r = int(round(row_floor - zc * ppm))
        if 0 <= r < h:
            canvas[r] = np.array(GRID) / 255.0
    rgb, a = im[..., :3], im[..., 3:4]
    body = rgb.copy()
    body[row_floor + 1:] = body[row_floor + 1:] * 0.45 + np.array([0.85, 0.05, 0.05]) * 0.55  # below the ground
    canvas = canvas * (1 - a) + body * a
    canvas[max(row_floor - 1, 0):row_floor + 1] = np.array(LINE) / 255.0
    return (canvas * 255).astype(np.uint8), im[..., 3] > 0.05, row_floor


cols, tops = [], []
for f in frames:
    tiles = [tile(os.path.join(d, f"{f:04d}_{view}.png")) for _, d in rows]
    mask = np.any([t[1] for t in tiles], axis=0)
    xs = np.where(mask.any(axis=0))[0]
    w = tiles[0][0].shape[1]
    margin = int(0.12 * ppm)
    x0, x1 = (max(xs[0] - margin, 0), min(xs[-1] + margin, w)) if len(xs) else (0, w)
    x0, x1 = (x0, max(x1, x0 + int(0.6 * ppm)))
    ys = np.where(mask.any(axis=1))[0]
    tops.append(ys[0] if len(ys) else 0)
    cols.append((f, [t[0][:, x0:x1] for t in tiles], tiles[0][2]))
# Common vertical crop: top of the highest silhouette (8 cm margin), or --zmax.
row_floor = cols[0][2]
y_cut = max(min(tops) - int(0.08 * ppm), 0) if zmax is None else max(int(round(row_floor - zmax * ppm)), 0)
cols = [(f, [Image.fromarray(a[y_cut:]) for a in ims], rf - y_cut) for f, ims, rf in cols]

label_w, head_h = 70, 26
H = cols[0][1][0].height
Wt = label_w + sum(c[1][0].width for c in cols) + 4 * len(cols)
sheet = Image.new("RGB", (Wt, head_h * (2 if title else 1) + len(rows) * (H + 4)), (255, 255, 255))
d = ImageDraw.Draw(sheet)
y_top = head_h * (2 if title else 1)
if title:
    d.text((6, 4), title, fill=(0, 0, 0), font=font)
for ri, (lab, _) in enumerate(rows):
    d.text((6, y_top + ri * (H + 4) + H // 2 - 8), lab, fill=(0, 0, 0), font=font)
x = label_w
for f, ims, row_floor in cols:
    d.text((x + 4, y_top - head_h + 4), f"image {f} ({f / ref['fps']:.2f} s)", fill=(0, 0, 0), font=font)
    for ri, im in enumerate(ims):
        y = y_top + ri * (H + 4)
        sheet.paste(im, (x, y))
        for zc, txt in ((0.0, "0"), (0.1, "10 cm"), (0.5, "50 cm")):
            ty = row_floor - int(zc * ppm) - 13
            if 0 <= ty < im.height - 12:
                d.text((x + 2, y + ty), txt, fill=(90, 90, 90), font=small)
    x += ims[0].width + 4
if sheet.width > max_w:
    sheet = sheet.resize((max_w, int(sheet.height * max_w / sheet.width)), Image.LANCZOS)
sheet.save(out, quality=88)
print(f"[planche] {out} {sheet.size[0]}x{sheet.size[1]} ({len(frames)} images, {len(rows)} lignes, vue {view})")
