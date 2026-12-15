"""Planted hand in a workfile: hand locked on the ground, elbow swivel smoothed (headless).

Usage:
    blender -b blender/animation/<take>.blend --python retarget/retouche_bras.py -- \\
        --cote d --debut 360 --fin 395 [--fondu 4] [--cap DEG] [--essai]

Against the OpenSim IK flips on a hand placed on the ground (elbow swinging around the
shoulder-wrist axis, hand spinning): see outils_retouche.lock_hand. The correction goes
into the retouches layer (<take>_retouches), which tools/retarget.sh keeps; the
workfile is saved (.blend1 backup). Close the file in Blender first. Then:
tools/export_animation.sh <take>.
"""

import argparse
import json
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outils_retouche as OR  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="retouche_bras.py",
                                description="Main posée : main verrouillée au sol, rotation du coude lissée")
    p.add_argument("--cote", choices=("g", "d"), required=True, help="bras gauche (g) ou droit (d)")
    p.add_argument("--debut", type=int, required=True, help="première image où la main est posée")
    p.add_argument("--fin", type=int, required=True, help="dernière image où la main est posée")
    p.add_argument("--fondu", type=int, default=None,
                   help="images de transition de part et d'autre (défaut : 0,12 s, 3 images à 25 i/s)")
    p.add_argument("--cap", type=float, default=None,
                   help="direction des doigts en degrés, repère de l'armature (défaut : à l'opposé du bassin)")
    p.add_argument("--essai", action="store_true", help="afficher le rapport sans enregistrer le fichier")
    return p.parse_args(argv)


def main():
    args = parse_args()
    rig, _mesh = OR.find_mannequin()
    act = rig.animation_data.action if rig.animation_data else None
    if act is None or not act.name.endswith("_retouches"):
        raise SystemExit("couche de retouches active introuvable : fichier de travail de tools/retarget.sh ?")
    side = {"g": "l", "d": "r"}[args.cote]
    rep = OR.lock_hand(rig, act, side, args.debut, args.fin, blend=args.fondu, heading=args.cap)
    print("[retouche_bras] " + json.dumps(rep, ensure_ascii=False))
    if args.essai:
        print("[retouche_bras] essai : fichier non enregistré")
        return
    bpy.ops.wm.save_mainfile(compress=True)  # .blend1 backup copy kept
    print(f"[retouche_bras] enregistré : {bpy.data.filepath}")


if __name__ == "__main__":
    main()
