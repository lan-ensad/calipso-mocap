"""Build the master character: blender/mannequin.blend (MPFB human + armature).

Usage (Blender 5.3, MPFB 2.0.18 extension installed):

    blender -b --python retarget/build_mannequin.py -- --out blender/mannequin.blend [--force]

The output file is the single source of the character: mesh, game_engine armature
(53 bones) and weights. The animation files (blender/animation/<take>.blend) link it
(library override): a weight repainted here applies to all takes, at the
next export. The file is never overwritten without --force, so as not to lose
weight painting work.

Contents:
- "mannequin" collection: "mannequin" mesh (grey material, MPFB helper eyes
  kept in the mask), "mannequin_rig" armature; influences limited to 4 bones
  per vertex and normalised (limit of real-time engines);
- "amplitudes" action on the armature: sweep of the joint ranges of motion (ROM)
  to judge the deformations while painting weights, named markers in the
  timeline;
- "LISEZMOI" text: instructions.

Dressing (optional, official MakeHuman packs downloaded by tools/fetch_data.sh mpfb):

    blender -b --python retarget/build_mannequin.py -- --force \
        --tenue matcreator_mc-skinsuit_2022 --peau young_caucasian_male --yeux brown

- --tenue: MakeHuman garment (.mhclo) fitted by MPFB to the body before the helpers
  are masked, weights interpolated from the body (game_engine armature); covered body
  faces masked (delete group of the garment); simple generated textures:
  solid colour, seams along the borders of the UV island (colour and normal map);
- --peau: skin texture from the system pack (visible parts: head, hands);
- --yeux: "low-poly" eyeballs from the system pack and iris texture.
Everything is merged into the single "mannequin" mesh (one material per part): same
objects, same bones, same rest pose; the linked animation files have nothing to
change. JPEG textures packed into the .blend, carried over as is into the GLB.
"""

import argparse
import importlib
import math
import os
import sys
import tempfile

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_MPFB = os.path.join(REPO, "data", "mpfb")

LISEZMOI = """MANNEQUIN MAÎTRE (CALIPSO) : PEINTURE DES POIDS
================================================

Ce fichier est la source unique du personnage. Les fichiers d'animation
blender/animation/<prise>.blend le lient : ne pas renommer les objets
« mannequin » et « mannequin_rig » ni la collection « mannequin ».

Tester les déformations
-----------------------
L'action « amplitudes » parcourt les poses extrêmes (repères dans la timeline :
accroupi, assis, écarts, bras levés, torsions...). Lire l'animation ou se placer
sur un repère.

Repeindre des poids
-------------------
1. Mode Objet : cliquer le squelette, puis Maj+clic le maillage (maillage actif).
2. Ctrl+Tab (ou menu des modes) : Weight Paint. Ctrl+clic sur un os : groupe
   de sommets de cet os sélectionné ; l'os reste manipulable (R) pour tester.
3. Peindre (Ajouter / Soustraire / Flou / Moyenne). Ne pas toucher aux groupes
   « body », « helper-* », « body_eyes », « Delete.* » : groupes MPFB du masque,
   pas des os.
4. Avant d'enregistrer : menu Poids > Limiter le total (limite 4, sous-ensemble
   « Os de déformation »), puis Poids > Normaliser tout (verrouillage actif).
   Les moteurs (Godot, PlayCanvas) n'utilisent que 4 influences par sommet ;
   l'export signale les sommets qui en ont davantage.
5. Enregistrer (Ctrl+S).

Voir le résultat sur une prise
------------------------------
Ouvrir blender/animation/trial1.blend : Outliner, affichage « Fichier Blender »,
clic droit sur la bibliothèque mannequin.blend > Recharger (ou rouvrir le
fichier). Puis exporter : tools/export_animation.sh trial1 (et trial2).

Zones connues
-------------
- aine et fessiers en flexion profonde de hanche (accroupi, assis) : perte de
  volume ; groupes thigh_l/r, pelvis, spine_01 ;
- aisselles bras levés : clavicle, upperarm, spine_03 ;
- poignets en torsion (effet « papillote ») : lowerarm, hand ;
- genoux et coudes pliés à fond : calf / thigh, lowerarm / upperarm.
"""

HABILLAGE = """
Habillage
---------
Tenue {tenue}, peau {peau}, yeux {yeux} : packs MakeHuman (CC0),
réunis dans le maillage « mannequin », un matériau par partie (mannequin_peau,
mannequin_tenue, mannequin_yeux). Poids de la tenue interpolés depuis le corps
par MPFB, puis limités à 4 comme le reste : ils se repeignent de la même façon.
Groupe « Delete.<tenue> » : sommets du corps cachés sous la tenue (retirés du
masque « body_eyes »). Une peau qui traverse le tissu dans une pose extrême se
corrige en repeignant la tenue comme le corps voisin (Flou, Moyenne), ou en
retirant ces sommets du groupe « body_eyes ».
Reconstruction : retarget/build_mannequin.py --force --tenue ... (voir l'en-tête
du script).
"""


def log(*args):
    print("[mannequin]", *args, flush=True)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Construction du mannequin maître MPFB")
    p.add_argument("--out", default=os.path.join(REPO, "blender", "mannequin.blend"))
    p.add_argument("--force", action="store_true", help="écraser un mannequin.blend existant")
    p.add_argument("--no-eyes", action="store_true", help="ne pas inclure les yeux d'aide MPFB")
    p.add_argument("--tenue", default=None,
                   help="vêtement MakeHuman : dossier clothes/<nom> d'un pack de --data "
                        "(ex. matcreator_mc-skinsuit_2022) ; sans : mannequin nu")
    p.add_argument("--peau", default=None,
                   help="peau du pack système : dossier skins/<nom> (ex. young_caucasian_male) ; sans : gris")
    p.add_argument("--yeux", default=None,
                   help="matériau d'yeux du pack système : eyes/materials/<nom>.mhmat (ex. brown) ; "
                        "sans : globes d'aide gris")
    p.add_argument("--couleur-tenue", default="#3c4a5e", help="couleur de base de la tenue (sRVB, #rrvvbb)")
    p.add_argument("--texture", type=int, default=1024, help="côté des textures de tenue et de peau (px)")
    p.add_argument("--data", default=DATA_MPFB, help="racine des packs MakeHuman (tools/fetch_data.sh mpfb)")
    return p.parse_args(argv)


def reset_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.actions,
                 bpy.data.cameras, bpy.data.lights):
        for item in list(coll):
            if item.users == 0:
                coll.remove(item)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def build_human(args):
    with_eyes = not args.no_eyes
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mpfb")
    HumanService = importlib.import_module("bl_ext.blender_org.mpfb.services.humanservice").HumanService
    human = HumanService.create_human(scale=0.1)  # default macros, in metres
    rig = HumanService.add_builtin_rig(human, "game_engine", import_weights=True)
    human.name, human.data.name = "mannequin", "mannequin"
    rig.name, rig.data.name = "mannequin_rig", "mannequin_rig"
    mask = next(m for m in human.modifiers if m.type == "MASK")  # "Hide helpers"

    if args.peau:
        mat = make_material("mannequin_peau", image=skin_texture(args), rugosite=0.5)
    else:
        # Neutral mannequin material (without a skin pack).
        mat = bpy.data.materials.new("mannequin_gris")
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.55, 0.55, 0.55, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.6
        mat.diffuse_color = (0.55, 0.55, 0.55, 1.0)
        mat.roughness = 0.6
    human.data.materials.clear()
    human.data.materials.append(mat)

    # Garment and eyes: fitted by MPFB on the full base geometry, helpers included
    # (the .mhclo files rely on the vertex numbers of the whole base mesh).
    pieces, hidden = [], set()
    if args.tenue:
        suit, hidden = add_outfit(HumanService, human, args)
        pieces.append(suit)
    if with_eyes and args.yeux:
        pieces.append(add_eyes(HumanService, human, args))

    # Mask: body, except the faces covered by the outfit. Eyes: without --yeux, minimal
    # solution, the MPFB helper eyeballs (helper-l/r-eye, weighted 100 % to head).
    if with_eyes or pieces:
        names = ("body",) + (("helper-l-eye", "helper-r-eye") if with_eyes and not args.yeux else ())
        keep = {human.vertex_groups[n].index for n in names}
        vg = human.vertex_groups.new(name="body_eyes")
        sel = [v.index for v in human.data.vertices
               if v.index not in hidden and any(g.group in keep and g.weight > 0.5 for g in v.groups)]
        vg.add(sel, 1.0, "REPLACE")
        mask.vertex_group = vg.name
    if pieces:
        join_pieces(human, pieces)

    weights = limit_weights(human, rig)
    return human, rig, weights


# ---------------------------------------------------------------------------
# Dressing: garment, eyes, textures (MakeHuman packs from data/mpfb)
# ---------------------------------------------------------------------------

def find_pack_file(data, *parts):
    """File <pack>/<parts...> under the packs root (first pack, alphabetical order)."""
    if os.path.isdir(data):
        for pack in sorted(os.listdir(data)):
            path = os.path.join(data, pack, *parts)
            if os.path.isfile(path):
                return path
    raise FileNotFoundError(f"{'/'.join(parts)} introuvable sous {data} : lancer tools/fetch_data.sh mpfb")


def mhmat_texture(mhmat, key="diffuseTexture"):
    """Path of the texture named by a "<key> <file>" line of a .mhmat, or None."""
    with open(mhmat, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split(None, 1)
            if len(parts) == 2 and parts[0] == key:
                return os.path.join(os.path.dirname(mhmat), parts[1].strip())
    return None


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def read_pixels(path, size):
    """RGBA pixels (sRGB values, row 0 = bottom of the image) resized to size × size."""
    img = bpy.data.images.load(path, check_existing=False)
    if tuple(img.size) != (size, size):
        img.scale(size, size)
    px = np.empty(size * size * 4, np.float32)
    img.pixels.foreach_get(px)
    flottante = img.is_float
    bpy.data.images.remove(img)
    px = px.reshape(size, size, 4)
    if flottante:  # float buffer = linear values
        c = np.clip(px[..., :3], 0.0, 1.0)
        px[..., :3] = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return px


def strip_jpeg_metadata(data):
    """Remove the APP1 to APP15 segments from a JPEG (keep APP0/JFIF). Blender writes an
    ICC profile (APP2) there that the JPEG decoder of Godot 4.8 rejects (image ignored on
    GLB import); without a profile, glTF assumes sRGB, as Blender does."""
    out, i = bytearray(data[:2]), 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xDA:  # start of the image data: all the rest as is
            break
        size = int.from_bytes(data[i + 2:i + 4], "big")
        if not 0xE1 <= marker <= 0xEF:
            out += data[i:i + 2 + size]
        i += 2 + size
    return bytes(out + data[i:])


def packed_jpeg_image(name, rgb, non_color=False, quality=88):
    """JPEG image packed into the .blend: the glTF export carries its bytes over as is."""
    h, w = rgb.shape[:2]
    tmp = bpy.data.images.new(name + "_brut", w, h)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(rgb, 0.0, 1.0)
    tmp.pixels.foreach_set(px.ravel())
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, name + ".jpg")
        tmp.file_format = "JPEG"
        tmp.save(filepath=path, quality=quality)
        with open(path, "rb") as fh:
            data = strip_jpeg_metadata(fh.read())
        with open(path, "wb") as fh:
            fh.write(data)
        img = bpy.data.images.load(path, check_existing=False)
        img.pack()
    bpy.data.images.remove(tmp)
    img.name = name
    img.filepath_raw = f"//textures/{name}.jpg"  # indicative path: packed data
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def make_material(name, couleur=(1.0, 1.0, 1.0), image=None, normale=None, rugosite=0.5):
    """Principled BSDF and image textures only (the only nodes carried over by the glTF export)."""
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*couleur, 1.0)
    bsdf.inputs["Roughness"].default_value = rugosite
    bsdf.inputs["Metallic"].default_value = 0.0
    if image is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image, tex.location = image, (-500, 300)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        px = np.empty(len(image.pixels), np.float32)
        image.pixels.foreach_get(px)
        couleur = tuple(float(x) for x in px.reshape(-1, 4)[:, :3].mean(0))
    if normale is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image, tex.location = normale, (-700, -250)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-300, -250)
        nt.links.new(tex.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    mat.diffuse_color = (*couleur, 1.0)
    mat.roughness = rugosite
    return mat


def skin_texture(args):
    mhmat = find_pack_file(args.data, "skins", args.peau, args.peau + ".mhmat")
    src = mhmat_texture(mhmat)
    if not src or not os.path.isfile(src):
        raise FileNotFoundError(f"texture de peau absente : {mhmat}")
    log(f"peau : {os.path.relpath(src, args.data)} -> {args.texture} px")
    return packed_jpeg_image("peau", read_pixels(src, args.texture)[..., :3])


def uv_island_mask(ob, size):
    """UV islands of the object rasterised at size × size (row 0 = v = 0)."""
    me = ob.data
    me.calc_loop_triangles()
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2) * size - 0.5  # texel centres on the integers
    loops = np.empty(len(me.loop_triangles) * 3, np.int64)
    me.loop_triangles.foreach_get("loops", loops)
    mask = np.zeros((size, size), bool)
    for a, b, c in uv[loops].reshape(-1, 3, 2):
        lo = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)).astype(int), 0)
        hi = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c)).astype(int), size - 1)
        if (hi < lo).any():
            continue
        ys, xs = np.mgrid[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
        w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (1 - w0 - w1 >= -1e-3)
        mask[ys[inside], xs[inside]] = True
    return mask


def outfit_textures(ob, couleur, size):
    """Solid colour, seams along the borders of the UV islands (pattern cut): darker
    line and slight groove in the normal map (tangent space, glTF convention)."""
    mask = uv_island_mask(ob, size)
    # Distance to the island border (texels), by successive erosions (4 neighbours).
    dist = np.zeros((size, size), np.float32)
    m = mask.copy()
    for _ in range(8):
        dist += m
        p = np.pad(m, 1)
        m = m & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    couture = np.exp(-((dist - 2.5) / 1.1) ** 2) * mask
    rgb = np.empty((size, size, 3), np.float32)
    rgb[:] = couleur
    rgb *= (1.0 - 0.3 * couture)[..., None]
    h = -0.9 * couture
    p = np.pad(h, 1, mode="edge")
    du = (p[1:-1, 2:] - p[1:-1, :-2]) * 0.5   # columns: increasing u
    dv = (p[2:, 1:-1] - p[:-2, 1:-1]) * 0.5   # rows: increasing v (bottom to top)
    n = np.stack([-du, -dv, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    log(f"tenue : îlots UV {mask.mean() * 100:.0f} % de la texture, coutures sur leurs bords")
    return packed_jpeg_image("tenue_couleur", rgb), packed_jpeg_image("tenue_normales", n * 0.5 + 0.5, non_color=True, quality=92)


def add_outfit(HumanService, human, args):
    """Garment fitted and weighted by MPFB; returns the object and the body vertices it covers."""
    mhclo = find_pack_file(args.data, "clothes", args.tenue, args.tenue + ".mhclo")
    groups = {g.name for g in human.vertex_groups}
    modifiers = {m.name for m in human.modifiers}
    suit = HumanService.add_mhclo_asset(mhclo, human, asset_type="Clothes", subdiv_levels=0,
                                        material_type="NONE")
    # Delete group of the garment: merged into the single "Hide helpers" mask.
    for m in list(human.modifiers):
        if m.name not in modifiers:
            human.modifiers.remove(m)
    hidden = set()
    for g in human.vertex_groups:
        if g.name not in groups and g.name.startswith("Delete"):
            hidden |= {v.index for v in human.data.vertices
                       if any(x.group == g.index and x.weight > 0.5 for x in v.groups)}
    hexa = args.couleur_tenue.lstrip("#")
    srvb = tuple(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))
    couleur, normales = outfit_textures(suit, srvb, args.texture)
    mat = make_material("mannequin_tenue", couleur=tuple(srgb_to_linear(c) for c in srvb),
                   image=couleur, normale=normales, rugosite=0.45)
    suit.data.materials.clear()
    suit.data.materials.append(mat)
    log(f"tenue : {os.path.relpath(mhclo, args.data)}, {len(suit.data.vertices)} sommets, "
        f"{len(hidden)} sommets du corps masqués")
    return suit, hidden


def add_eyes(HumanService, human, args):
    """"Low-poly" eyeballs from the system pack (weighted to head) and iris texture."""
    mhclo = find_pack_file(args.data, "eyes", "low-poly", "low-poly.mhclo")
    mhmat = find_pack_file(args.data, "eyes", "materials", args.yeux + ".mhmat")
    eyes = HumanService.add_mhclo_asset(mhclo, human, asset_type="Eyes", subdiv_levels=0,
                                        material_type="NONE")
    src = mhmat_texture(mhmat)
    img = packed_jpeg_image("yeux", read_pixels(src, 256)[..., :3])
    eyes.data.materials.clear()
    eyes.data.materials.append(make_material("mannequin_yeux", image=img, rugosite=0.15))
    log(f"yeux : {os.path.relpath(mhmat, args.data)}, {len(eyes.data.vertices)} sommets")
    return eyes


def join_pieces(human, pieces):
    """Merge garment and eyes into the "mannequin" mesh: a single skinned object to
    export, deformed by its Armature modifier; bone groups merged by name."""
    uv = human.data.uv_layers[0].name
    for ob in pieces:
        for m in list(ob.modifiers):
            ob.modifiers.remove(m)
        vg = ob.vertex_groups.get("body_eyes") or ob.vertex_groups.new(name="body_eyes")
        vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
        if ob.data.uv_layers:
            ob.data.uv_layers[0].name = uv
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob is human or ob in pieces)
    bpy.context.view_layer.objects.active = human
    bpy.ops.object.join()
    log(f"maillage réuni : {len(human.data.vertices)} sommets, matériaux "
        f"{[m.name for m in human.data.materials]}")


def limit_weights(human, rig, limit=4):
    """Limit to 4 bone influences per vertex then normalise (deterministic result).

    Equivalent of vertex_group_limit_total + vertex_group_normalize_all (BONE_DEFORM
    mode), written in Python: headless, on a freshly generated MPFB human, the
    limit operator finishes without changing anything. With equal weights, the
    alphabetical order of the bones breaks the tie.
    """
    bones = {b.name for b in rig.data.bones if b.use_deform}
    groups = {g.index: g for g in human.vertex_groups if g.name in bones}
    before = removed = 0
    for v in human.data.vertices:
        ws = sorted(((g.weight, groups[g.group].name, g.group) for g in v.groups
                     if g.group in groups and g.weight > 0.0), key=lambda t: (-t[0], t[1]))
        before = max(before, len(ws))
        for _w, _n, gi in ws[limit:]:
            groups[gi].remove([v.index])
            removed += 1
        kept = ws[:limit]
        total = sum(w for w, _n, _g in kept)
        if kept and abs(total - 1.0) > 1e-6:
            for w, _n, gi in kept:
                groups[gi].add([v.index], w / total, "REPLACE")
    log(f"influences : {before} -> {limit} au plus par sommet ({removed} poids retirés)")
    return {"max_before": before, "removed": removed}


# ---------------------------------------------------------------------------
# "amplitudes" action (ROM)
# ---------------------------------------------------------------------------

FWD, BACK = Vector((0, -1, 0)), Vector((0, 1, 0))    # the mannequin faces -Y
LEFT, RIGHT = Vector((1, 0, 0)), Vector((-1, 0, 0))  # its left is at +X
UP, DOWN = Vector((0, 0, 1)), Vector((0, 0, -1))


class Rom:
    """Joint rotations expressed in world axes at rest, converted into
    local rotations (pose basis): q_local = R_rest^-1 . q_world . R_rest."""

    def __init__(self, rig):
        self.bones = rig.data.bones

    def dir(self, b):
        bone = self.bones[b]
        return (bone.tail_local - bone.head_local).normalized()

    def local(self, b, qw):
        r = self.bones[b].matrix_local.to_3x3().normalized().to_quaternion()
        return r.inverted() @ qw @ r

    def flex(self, b, axis, deg, toward):
        """Rotation of deg around axis, direction chosen to bring the bone closer to toward."""
        d = self.dir(b)
        for sgn in (1.0, -1.0):  # direction judged on a small angle (a large angle may overshoot toward)
            if (Quaternion(axis, math.radians(2.0) * sgn) @ d).dot(toward) > d.dot(toward):
                return Quaternion(axis, math.radians(deg) * sgn)
        return Quaternion()

    def aim(self, b, direction):
        return self.dir(b).rotation_difference(direction.normalized())

    def twist(self, b, deg):
        return Quaternion(self.dir(b), math.radians(deg))

    def hinge(self, b, deg, toward):
        """Flexion around the axis perpendicular to the bone and to toward (elbow, wrist)."""
        axis = self.dir(b).cross(toward)
        return self.flex(b, axis.normalized(), deg, toward) if axis.length > 1e-6 else Quaternion()


def rom_poses(r):
    both = lambda f: {f"{k}_{s}": v(s) for s in "lr" for k, v in f.items()}
    side = lambda s, l, rr: l if s == "l" else rr
    spine = ("spine_01", "spine_02", "spine_03")
    return [
        ("repos", {}),
        ("accroupi", {**both({"thigh": lambda s: r.flex(f"thigh_{s}", LEFT, 120, FWD),
                              "calf": lambda s: r.flex(f"calf_{s}", LEFT, 135, BACK)}),
                      "spine_01": r.flex("spine_01", LEFT, 15, FWD)}),
        ("assis jambes tendues", {**both({"thigh": lambda s: r.flex(f"thigh_{s}", LEFT, 95, FWD)}),
                                  "spine_01": r.flex("spine_01", LEFT, 10, FWD)}),
        ("genou levé", {"thigh_l": r.flex("thigh_l", LEFT, 115, FWD),
                        "calf_l": r.flex("calf_l", LEFT, 125, BACK)}),
        ("jambe arrière", {"thigh_r": r.flex("thigh_r", LEFT, 40, BACK),
                           "calf_r": r.flex("calf_r", LEFT, 70, BACK)}),
        ("grand écart latéral", both({"thigh": lambda s: r.flex(f"thigh_{s}", FWD, 55, side(s, LEFT, RIGHT))})),
        ("bras levés", both({"upperarm": lambda s: r.aim(f"upperarm_{s}", side(s, LEFT, RIGHT) * 0.25 + UP)})),
        ("bras devant", both({"upperarm": lambda s: r.aim(f"upperarm_{s}", FWD)})),
        ("bras en croix", both({"upperarm": lambda s: r.aim(f"upperarm_{s}", side(s, LEFT, RIGHT))})),
        ("bras croisés", both({"upperarm": lambda s: r.aim(f"upperarm_{s}", FWD + side(s, RIGHT, LEFT) * 0.8 + DOWN * 0.5)})),
        ("coudes pliés", both({"lowerarm": lambda s: r.hinge(f"lowerarm_{s}", 95, FWD)})),
        ("pronation", both({"lowerarm": lambda s: r.twist(f"lowerarm_{s}", side(s, 80, -80)),
                            "hand": lambda s: r.twist(f"hand_{s}", side(s, 40, -40))})),
        ("supination", both({"lowerarm": lambda s: r.twist(f"lowerarm_{s}", side(s, -80, 80)),
                             "hand": lambda s: r.twist(f"hand_{s}", side(s, -40, 40))})),
        ("poignets fléchis", both({"hand": lambda s: r.hinge(f"hand_{s}", 70, FWD)})),
        ("poignets étendus", both({"hand": lambda s: r.hinge(f"hand_{s}", 60, BACK)})),
        ("épaules haussées", both({"clavicle": lambda s: r.flex(f"clavicle_{s}", FWD, 20, UP)})),
        ("tronc penché avant", {b: r.flex(b, LEFT, 25, FWD) for b in spine}),
        ("tronc en arrière", {b: r.flex(b, LEFT, 12, BACK) for b in spine}),
        ("inclinaison latérale", {b: r.flex(b, FWD, 12, LEFT) for b in spine}),
        ("rotation du tronc", {b: r.twist(b, 15) for b in spine}),
        ("tête penchée", {"neck_01": r.flex("neck_01", LEFT, 20, FWD), "head": r.flex("head", LEFT, 20, FWD)}),
        ("tête tournée", {"neck_01": r.twist("neck_01", 25), "head": r.twist("head", 35)}),
        ("repos", {}),
    ]


def build_rom(rig, step=15):
    r = Rom(rig)
    poses = rom_poses(r)
    bones = sorted({b for _n, p in poses for b in p})
    act = bpy.data.actions.new("amplitudes")
    act.use_fake_user = True
    rig.animation_data_create()
    rig.animation_data.action = act
    slot = rig.animation_data.action_slot or act.slots.new(id_type="OBJECT", name=rig.name)
    rig.animation_data.action_slot = slot
    bag = anim_utils.action_ensure_channelbag_for_slot(act, slot)
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    curves = {b: [bag.fcurves.new(f'pose.bones["{b}"].rotation_quaternion', index=i, group_name=b)
                  for i in range(4)] for b in bones}
    sc = bpy.context.scene
    for m in list(sc.timeline_markers):
        sc.timeline_markers.remove(m)
    prev = {}
    for k, (name, pose) in enumerate(poses):
        f = k * step
        sc.timeline_markers.new(name, frame=f)
        for b in bones:
            qw = pose.get(b, Quaternion())
            q = r.local(b, qw).normalized()
            if b in prev and q.dot(prev[b]) < 0.0:
                q = -q
            prev[b] = q
            for i in range(4):
                curves[b][i].keyframe_points.insert(f, q[i], options={"FAST"})
    for fcs in curves.values():
        for fc in fcs:
            fc.update()
    sc.frame_start, sc.frame_end = 0, (len(poses) - 1) * step
    sc.render.fps, sc.render.fps_base = 25, 1.0
    log(f"action « amplitudes » : {len(poses)} poses, {len(bones)} os, images 0-{sc.frame_end}")
    return act


def main():
    args = parse_args()
    out = os.path.abspath(args.out)
    if os.path.exists(out) and not args.force:
        log(f"{os.path.relpath(out, REPO)} existe déjà : conservé (--force pour le reconstruire)")
        return
    reset_scene()
    human, rig, _weights = build_human(args)
    coll = bpy.data.collections.new("mannequin")
    bpy.context.scene.collection.children.link(coll)
    for ob in (human, rig):
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        coll.objects.link(ob)
    rig.show_in_front = True
    build_rom(rig)
    txt = bpy.data.texts.get("LISEZMOI") or bpy.data.texts.new("LISEZMOI")
    txt.from_string(LISEZMOI + (HABILLAGE.format(tenue=args.tenue, peau=args.peau or "aucune (gris)",
                                                   yeux=args.yeux or "globes d'aide")
                                if args.tenue else ""))
    bpy.context.scene.name = "mannequin"
    bpy.context.scene.frame_set(0)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    log(f"enregistré : {os.path.relpath(out, REPO)} ({len(rig.data.bones)} os, "
        f"{len(human.data.vertices)} sommets)")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
