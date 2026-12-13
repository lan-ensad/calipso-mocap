"""GLB export of a take from its workfile (blender/animation/<take>.blend).

Usage (Blender 5.3, headless; tools/export_animation.sh <take>):

    blender -b blender/animation/trial1.blend --python retarget/export_animation.py -- \
        --out assets/mannequins/mpfb_trial1.glb --report assets/mannequins/mpfb_trial1.metrics.json

This script never saves the workfile. The exported animation is
the full stack as evaluated by Blender (mocap + nettoyage_auto + retouches,
constraints included), sampled at each frame (SCENE mode of the glTF
exporter) into a single animation named after the take; the mesh and the weights
come from the linked master mannequin. After the export: the GLB is read back, ground
contact is measured on the exported animation, the metrics report is updated (contact,
retouches, glb sections). Dressed mannequin (retarget/build_mannequin.py --tenue): same mesh,
one primitive per material (skin, outfit, eyes), JPEG textures of the .blend carried over
as is; the report then lists the images (glb.images).
"""

import argparse
import json
import os
import struct
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outils_retouche as OR  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(*args):
    print("[export]", *args, flush=True)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Export GLB d'une prise (pile d'animation complète)")
    p.add_argument("--out", required=True, help="GLB de sortie")
    p.add_argument("--report", default=None, help="rapport JSON (défaut : <glb sans extension>.metrics.json)")
    p.add_argument("--name", default=None, help="nom de l'animation (défaut : nom de la scène = prise)")
    return p.parse_args(argv)


def export_glb(human, rig, path):
    bpy.ops.object.select_all(action="DESELECT")
    human.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    sc = bpy.context.scene
    sc.frame_set(sc.frame_start)
    # The glTF exporter of Blender 5.3 multiplies fps by fps_base instead of dividing: base
    # inverted during the export (59.94 fps = 60 / 1.001). No effect at an integer frame rate.
    base = sc.render.fps_base
    sc.render.fps_base = 1.0 / base
    bpy.ops.export_scene.gltf(
        filepath=path, export_format="GLB", use_selection=True,
        export_apply=True,               # mask of the helper geometries applied, armature kept
        export_yup=True, export_texcoords=True, export_normals=True,
        export_materials="EXPORT", export_cameras=False, export_lights=False, export_extras=False,
        export_skins=True, export_influence_nb=4, export_all_influences=False, export_def_bones=False,
        export_morph=False,
        # SCENE: the evaluated NLA stack (mocap + Combine layers + active action) is
        # sampled frame by frame into a single animation, named after the scene.
        export_animations=True, export_animation_mode="SCENE", export_anim_scene_split_object=False,
        export_force_sampling=True,
        export_frame_range=True, export_anim_slide_to_zero=False, export_optimize_animation_size=True,
        export_reset_pose_bones=True, export_rest_position_armature=True,
    )
    sc.render.fps_base = base


def inspect_glb(path):
    """Read the GLB back: bones, vertices, triangles, animations, duration, bounding box."""
    with open(path, "rb") as fh:
        data = fh.read()
    length = struct.unpack_from("<I", data, 8)[0]
    clen = struct.unpack_from("<I", data, 12)[0]
    gl = json.loads(data[20:20 + clen])
    acc = gl["accessors"]
    out = {"bytes": len(data), "declared_bytes": length, "nodes": len(gl.get("nodes", [])),
           "skins": [len(s["joints"]) for s in gl.get("skins", [])], "meshes": [], "animations": [],
           "materials": [m.get("name") for m in gl.get("materials", [])]}
    for m in gl.get("meshes", []):
        for prim in m["primitives"]:
            pa = acc[prim["attributes"]["POSITION"]]
            out["meshes"].append({
                "name": m.get("name"), "vertices": pa["count"],
                "triangles": acc[prim["indices"]]["count"] // 3 if "indices" in prim else None,
                "min": [round(x, 4) for x in pa["min"]], "max": [round(x, 4) for x in pa["max"]],
                "joints_sets": sum(1 for k in prim["attributes"] if k.startswith("JOINTS_")),
                "morph_targets": len(prim.get("targets", [])),
            })
    if gl.get("images"):  # dressed mannequin: embedded textures (GLB size)
        views = gl.get("bufferViews", [])
        out["images"] = [{"name": im.get("name"), "mime": im.get("mimeType"),
                          "bytes": views[im["bufferView"]]["byteLength"] if "bufferView" in im else None}
                         for im in gl["images"]]
    for a in gl.get("animations", []):
        tmax = max(acc[s["input"]]["max"][0] for s in a["samplers"])
        tmin = min(acc[s["input"]]["min"][0] for s in a["samplers"])
        out["animations"].append({"name": a.get("name"), "channels": len(a["channels"]),
                                  "t_min": round(tmin, 4), "t_max": round(tmax, 4)})
    return out


def layer_summary(rig, action):
    """Bones and frame ranges carrying keys in a layer."""
    if action is None:
        return None
    bones, lo, hi = set(), None, None
    for fc in OR.channelbag(rig, action).fcurves:
        if fc.data_path.startswith('pose.bones["') and len(fc.keyframe_points):
            bones.add(fc.data_path.split('"')[1])
            a, b = fc.range()
            lo = a if lo is None else min(lo, a)
            hi = b if hi is None else max(hi, b)
    return {"action": action.name, "bones": sorted(bones),
            "frames": [int(lo), int(hi)] if lo is not None else None}


def main():
    t0 = time.time()
    args = parse_args()
    out = os.path.abspath(args.out)
    report_path = os.path.abspath(args.report or os.path.splitext(out)[0] + ".metrics.json")
    sc = bpy.context.scene
    rig, human = OR.find_mannequin(sc)
    name = args.name or sc.name
    sc.name = name
    ad = rig.animation_data
    if ad is None or not ad.nla_tracks.get(OR.TRACK_MOCAP):
        raise RuntimeError("piste « mocap » absente : lancer d'abord tools/retarget.sh")
    auto_tr = ad.nla_tracks.get(OR.TRACK_AUTO)
    layers = {
        "mocap": layer_summary(rig, ad.nla_tracks[OR.TRACK_MOCAP].strips[0].action),
        "auto": dict(layer_summary(rig, auto_tr.strips[0].action) or {}, muted=auto_tr.mute) if auto_tr and auto_tr.strips else None,
        "retouches": dict(layer_summary(rig, ad.action) or {}, influence=round(ad.action_influence, 3),
                          blend=ad.action_blend_type) if ad.action else None,
    }
    log(f"prise {name} : images {sc.frame_start}-{sc.frame_end} ; couches : "
        + " ; ".join(f"{k} {v['action']} ({len(v['bones'])} os)" for k, v in layers.items() if v))

    deform = {b.name for b in rig.data.bones if b.use_deform}
    idx = {g.index for g in human.vertex_groups if g.name in deform}
    counts = np.array([sum(1 for g in v.groups if g.group in idx and g.weight > 0.0) for v in human.data.vertices])
    infl = {"max": int(counts.max()), "vertices_over_4": int((counts > 4).sum())}
    if infl["vertices_over_4"]:
        log(f"attention : {infl['vertices_over_4']} sommets ont plus de 4 influences (max {infl['max']}) ; "
            "l'export garde les 4 plus fortes. Dans mannequin.blend : Poids > Limiter le total (4).")

    os.makedirs(os.path.dirname(out), exist_ok=True)
    export_glb(human, rig, out)
    glb = inspect_glb(out)
    anims = [a["name"] for a in glb["animations"]]
    if anims != [name]:
        raise RuntimeError(f"animations du GLB {anims} : une seule attendue, nommée {name}")
    fps = sc.render.fps / sc.render.fps_base
    if abs(glb["animations"][0]["t_max"] - sc.frame_end / fps) > 1e-3:
        raise RuntimeError(f"fin de l'animation à {glb['animations'][0]['t_max']} s dans le GLB, "
                           f"{sc.frame_end / fps:.4f} s attendues à {fps:g} i/s")
    log(f"GLB : {os.path.relpath(out, REPO)} {glb['bytes'] / 1e6:.2f} Mo, os {glb['skins']}, "
        f"animation {glb['animations'][0]}")
    if len(glb["meshes"]) > 1 or glb.get("images"):
        log(f"maillage : {sum(m['vertices'] for m in glb['meshes'])} sommets, matériaux {glb['materials']}, "
            f"textures {sum(i['bytes'] or 0 for i in glb.get('images', [])) / 1e6:.2f} Mo")

    # Ground contact on the exported animation (all layers).
    frames = list(range(sc.frame_start, sc.frame_end + 1))
    soles, _h, _n = OR.sole_indices(rig, human)
    m = OR.measure(human, soles, frames, fps)
    report = {}
    if os.path.exists(report_path):
        with open(report_path, encoding="utf-8") as fh:
            report = json.load(fh)
    pf = report.setdefault("per_frame", {})
    stance = np.array(pf.get("stance") or [1] * len(frames), dtype=bool)
    src_speed = None
    if "source_foot_speed_l" in pf and len(pf["source_foot_speed_l"]) == len(frames):
        src_speed = {s: np.array(pf[f"source_foot_speed_{s}"]) for s in OR.SIDES}
    if len(stance) != len(frames):
        stance = np.ones(len(frames), dtype=bool)
    contact = OR.contact_report(m, stance, fps, src_speed)
    report["contact"] = contact  # contact_mocap_layer and contact_auto_layers: written by the solver
    pf.update({"lowest_sole_l": np.round(m["low"]["l"], 4).tolist(),
               "lowest_sole_r": np.round(m["low"]["r"], 4).tolist(),
               "body_min": np.round(m["body_min"], 4).tolist(),
               "foot_speed_l": np.round(m["speed"]["l"], 4).tolist(),
               "foot_speed_r": np.round(m["speed"]["r"], 4).tolist()})
    report["glb"] = glb
    report["export"] = {"glb": os.path.relpath(out, REPO), "workfile": os.path.relpath(bpy.data.filepath, REPO),
                        "animation": name, "mode": "SCENE (pile NLA évaluée, échantillonnée à chaque image)",
                        "layers": layers, "influences": infl, "elapsed_s": round(time.time() - t0, 1)}
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    cs = contact["lowest_sole_stance_m"]
    log(f"contact (exporté) : semelle la plus basse médiane {cs['median']:+.3f} m, {contact['stance_within_1cm_pct']} % "
        f"à ±1 cm ; glissement G {contact['slip']['l']['slide_distance_m']} m D {contact['slip']['r']['slide_distance_m']} m ; "
        f"corps sous -1 cm {contact['penetration_ranges_body_below_minus_1cm']}")
    log(f"rapport : {os.path.relpath(report_path, REPO)} ({report['export']['elapsed_s']} s)")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
