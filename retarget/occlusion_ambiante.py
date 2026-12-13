"""Ambient occlusion of the mannequin, written into the GLB (COLOR_0 vertex colour).

Usage (called by tools/export_animation.sh):
    blender -b --factory-startup --python retarget/occlusion_ambiante.py -- <file.glb> [...]

Purpose: under uniform lighting (bright room, backlight), a body without occlusion looks flat,
as if cut out. For each vertex, fraction of the sky visible from the skin in rest pose: hollows
(armpits, crotch, chin, fingers) darker, open surfaces unchanged.

glTF standard: COLOR_0 multiplies the material colour, with no code in Godot or PlayCanvas.
Dressed mannequin (one primitive per material: skin, outfit, eyes): a single ray cast
for all primitives, the outfit shades the skin and vice versa.
Limitation: computed in rest pose, so a hollow stays slightly dark even with raised arms.
Idempotent: an existing occlusion is replaced. Geometry, weights and animation intact.
Blender is only used for ray casting; no .blend file is read or written.
"""
import json
import math
import struct
import sys

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

RAYONS = 128        # directions per vertex
PORTEE = 0.8        # m: an obstacle counts less and less up to this distance
FORCE = 0.9         # 0 = no effect, 1 = full occlusion
DECOLLEMENT = 0.002  # m: start of the ray above the skin
TYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
TAILLES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_glb(path):
    data = open(path, "rb").read()
    assert data[:4] == b"glTF", f"{path} : pas un GLB"
    n = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + n])
    taille_bin = struct.unpack("<I", data[20 + n:24 + n])[0]
    return doc, bytearray(data[28 + n:28 + n + taille_bin])


def accessor_array(doc, binaire, index):
    a = doc["accessors"][index]
    v = doc["bufferViews"][a["bufferView"]]
    assert "byteStride" not in v, "tampon entrelacé non géré"
    debut = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    k = TAILLES[a["type"]]
    return np.frombuffer(binaire, TYPES[a["componentType"]], a["count"] * k, debut).reshape(a["count"], k)


def occlusion(pos, nor, tri):
    arbre = BVHTree.FromPolygons([Vector(p) for p in pos], [tuple(map(int, t)) for t in tri])
    # Cosine-weighted directions around +Z (Vogel spiral), rotated toward each normal.
    i = np.arange(RAYONS) + 0.5
    r, a = np.sqrt(i / RAYONS), i * math.pi * (3 - math.sqrt(5))
    local = np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - r * r)], 1)
    # Vertices duplicated at seams (UV, normals): a single computation per position.
    uniques, inverse = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    somme = np.zeros((len(uniques), 3))
    np.add.at(somme, inverse, nor)
    normales = somme / np.maximum(np.linalg.norm(somme, axis=1, keepdims=True), 1e-9)
    ouvert = np.ones(len(uniques))
    for s, (p, n) in enumerate(zip(uniques, normales)):
        t = np.cross(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.7 else (0.0, 1.0, 0.0))
        t /= np.linalg.norm(t)
        dirs = local @ np.stack([t, np.cross(n, t), n])
        depart, masque = Vector(p + n * DECOLLEMENT), 0.0
        for d in dirs:
            distance = arbre.ray_cast(depart, Vector(d), PORTEE)[3]
            if distance is not None:
                masque += 1 - distance / PORTEE
        ouvert[s] = 1 - masque / RAYONS
    # Smoothing over the neighbours: sampling noise.
    e = inverse[np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])]
    for _ in range(2):
        cumul, nombre = ouvert * 2, np.full(len(uniques), 2.0)
        for x, y in ((0, 1), (1, 0)):
            np.add.at(cumul, e[:, x], ouvert[e[:, y]])
            np.add.at(nombre, e[:, x], 1)
        ouvert = cumul / nombre
    return (1 - FORCE * (1 - ouvert))[inverse]


def write_glb(path, doc, binaire):
    texte = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    texte += b" " * (-len(texte) % 4)
    binaire += b"\0" * (-len(binaire) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(texte) + len(binaire)))
        f.write(struct.pack("<I4s", len(texte), b"JSON") + texte)
        f.write(struct.pack("<I4s", len(binaire), b"BIN\0") + binaire)


def process_glb(path):
    doc, binaire = read_glb(path)
    # All primitives (body, outfit, eyes: one per material) in a single ray
    # cast: the outfit darkens the neck and the wrists, and receives the shadow of the arms. Common
    # frame: skinned meshes, positions in the rest space of the armature.
    prims = [prim for mesh in doc["meshes"] for prim in mesh["primitives"]]
    pos = [accessor_array(doc, binaire, p["attributes"]["POSITION"]).astype(float) for p in prims]
    debuts = np.cumsum([0] + [len(p) for p in pos])
    tout = occlusion(np.concatenate(pos),
                     np.concatenate([accessor_array(doc, binaire, p["attributes"]["NORMAL"]).astype(float) for p in prims]),
                     np.concatenate([accessor_array(doc, binaire, p["indices"]).reshape(-1, 3).astype(np.int64) + d
                                     for p, d in zip(prims, debuts)]))
    materiaux = doc.get("materials", [])
    for k, prim in enumerate(prims):
        att = prim["attributes"]
        ao = tout[debuts[k]:debuts[k + 1]]
        couleur = np.full((len(ao), 4), 255, np.uint8)
        couleur[:, :3] = (np.clip(ao, 0, 1) * 255 + 0.5).astype(np.uint8)[:, None]
        octets = couleur.tobytes()
        if "COLOR_0" in att:
            v = doc["bufferViews"][doc["accessors"][att["COLOR_0"]]["bufferView"]]
            binaire[v["byteOffset"]:v["byteOffset"] + len(octets)] = octets
        else:
            binaire += b"\0" * (-len(binaire) % 4)
            doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binaire), "byteLength": len(octets), "target": 34962})
            doc["accessors"].append({"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5121,
                                     "normalized": True, "count": len(ao), "type": "VEC4"})
            att["COLOR_0"] = len(doc["accessors"]) - 1
            binaire += octets
        nom = f" ({materiaux[prim['material']].get('name')})" if len(prims) > 1 and "material" in prim else ""
        print(f"[occlusion] {path}{nom} : {len(ao)} sommets, médiane {np.median(ao):.2f}, "
              f"5 % les plus creux ≤ {np.percentile(ao, 5):.2f}", flush=True)
    binaire += b"\0" * (-len(binaire) % 4)
    doc["buffers"][0]["byteLength"] = len(binaire)
    write_glb(path, doc, binaire)


for fichier in sys.argv[sys.argv.index("--") + 1:]:
    process_glb(fichier)
