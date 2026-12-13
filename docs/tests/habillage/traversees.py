"""Skin poke-through: skin vertices located under the outfit at rest (inner side,
within 3 cm) that pass outside the fabric (> 1 mm) in a frame.
Usage: blender -b <file> --python traversees.py -- <json> [start end step]"""
import bpy, sys, json
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
argv = sys.argv[sys.argv.index("--") + 1:]
out = argv[0]
sc = bpy.context.scene
rig = next(o for o in sc.objects if o.type == "ARMATURE" and o.name.split(".")[0] == "mannequin_rig")
mesh = next(o for o in sc.objects if o.type == "MESH" and o.parent == rig)
lo, hi, step = (int(argv[1]), int(argv[2]), int(argv[3])) if len(argv) > 3 else (sc.frame_start, sc.frame_end, 2)
mats = [m.name for m in mesh.data.materials]
ip, it = mats.index("mannequin_peau") if "mannequin_peau" in mats else 0, mats.index("mannequin_tenue")

def state():
    dg = bpy.context.evaluated_depsgraph_get()
    me = mesh.evaluated_get(dg).data
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    polys = [(p.material_index, list(p.vertices)) for p in me.polygons]
    return co, polys

def suit_tree(co, polys):
    faces = [v for m, v in polys if m == it]
    return BVHTree.FromPolygons([Vector(c) for c in co], faces), faces

# Rest: rest pose, without animation.
ad = rig.animation_data
saved = (ad.use_nla, ad.action) if ad else None
if ad: ad.use_nla = False; ad.action = None
for pb in rig.pose.bones: pb.matrix_basis.identity()
bpy.context.view_layer.update()
co0, polys = state()
skin = sorted({v for m, vs in polys if m == ip for v in vs})
tree, faces = suit_tree(co0, polys)
edges = {}
for f in faces:
    for a, b in zip(f, f[1:] + f[:1]):
        k = (min(a, b), max(a, b)); edges[k] = edges.get(k, 0) + 1
border = {v for k, n in edges.items() if n == 1 for v in k}
under = []
for v in skin:
    q, n, fi, d = tree.find_nearest(Vector(co0[v]), 0.03)
    if q is not None and (Vector(co0[v]) - q).dot(n) < 0 and not (set(faces[fi]) & border):
        under.append(v)
print(f"peau : {len(skin)} sommets, dont {len(under)} sous la tenue au repos", flush=True)
if ad: ad.use_nla, ad.action = saved
res = {"skin": len(skin), "under": len(under), "frames": {}}
worst = (0, None)
for f in range(lo, hi + 1, step):
    sc.frame_set(f)
    co, _ = state()
    tree, _ = suit_tree(co, polys)
    out_v, depth = 0, 0.0
    for v in under:
        q, n, fi, d = tree.find_nearest(Vector(co[v]), 0.05)
        if q is None: continue
        s = (Vector(co[v]) - q).dot(n)
        if s > 0.001:
            out_v += 1; depth = max(depth, s)
    res["frames"][f] = [out_v, round(depth * 1000, 1)]
    if out_v > worst[0]: worst = (out_v, f)
vals = np.array([v[0] for v in res["frames"].values()])
res["summary"] = {"frames": len(vals), "frames_with_poke": int((vals > 0).sum()), "max_verts": int(vals.max()),
                  "worst_frame": worst[1], "max_depth_mm": max(v[1] for v in res["frames"].values())}
markers = sorted((m.frame, m.name) for m in sc.timeline_markers)
res["markers"] = markers
print("RESUME", json.dumps(res["summary"]), flush=True)
json.dump(res, open(out, "w"))
