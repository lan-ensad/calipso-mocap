"""Joint deviation between two GLB files (skeleton, bindings, animation): world
positions of each bone at each keyframe time, computed from the animated TRS."""
import json, struct, sys
import numpy as np
T = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
K = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
def load(p):
    b = open(p, "rb").read(); n = struct.unpack("<I", b[12:16])[0]
    d = json.loads(b[20:20 + n]); binc = b[28 + n:]
    def acc(i):
        a = d["accessors"][i]; v = d["bufferViews"][a["bufferView"]]
        o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(binc, T[a["componentType"]], a["count"] * K[a["type"]], o).reshape(a["count"], K[a["type"]])
    return d, acc
def qmat(q):
    x, y, z, w = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
def world_positions(p):
    d, acc = load(p)
    nodes = d["nodes"]; skin = d["skins"][0]; joints = skin["joints"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    an = d["animations"][0]
    times = acc(an["samplers"][0]["input"]).ravel()
    tracks = {}
    for ch in an["channels"]:
        s = an["samplers"][ch["sampler"]]
        tracks[(ch["target"]["node"], ch["target"]["path"])] = (acc(s["input"]).ravel(), acc(s["output"]))
    def trs(i, t):
        n = nodes[i]
        out = {}
        for path, default in (("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1])):
            if (i, path) in tracks:
                ts, vs = tracks[(i, path)]; k = int(np.clip(np.searchsorted(ts, t), 0, len(ts) - 1)); out[path] = vs[k]
            else:
                out[path] = np.array(n.get(path, default), float)
        M = np.eye(4); M[:3, :3] = qmat(out["rotation"]) * out["scale"]; M[:3, 3] = out["translation"]; return M
    names = [nodes[j]["name"] for j in joints]
    allt = np.unique(np.concatenate([v[0] for v in tracks.values()]))
    res = np.zeros((len(allt), len(joints), 3))
    for ti, t in enumerate(allt):
        cache = {}
        def W(i):
            if i in cache: return cache[i]
            M = trs(i, t); M = W(parent[i]) @ M if i in parent else M
            cache[i] = M; return M
        for k, j in enumerate(joints): res[ti, k] = W(j)[:3, 3]
    ibm = acc(skin["inverseBindMatrices"]).copy()
    return names, allt, res, ibm
a, b = sys.argv[1], sys.argv[2]
na, ta, ra, ia = world_positions(a); nb, tb, rb, ib = world_positions(b)
assert na == nb, "noms d'os différents"
assert np.array_equal(ta, tb), "instants différents"
e = np.linalg.norm(ra - rb, axis=2)
print(json.dumps({"os": len(na), "instants": len(ta), "ecart_max_mm": round(float(e.max()) * 1000, 4),
                  "ecart_moyen_mm": round(float(e.mean()) * 1000, 4),
                  "liaisons_max": float(np.abs(ia - ib).max())}))
