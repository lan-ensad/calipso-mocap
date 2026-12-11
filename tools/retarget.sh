#!/usr/bin/env bash
# Retargeting de la mocap Pose2Sim (BVH OpenSim) vers l'humain MPFB standard, export GLB animé.
#
# Usage : tools/retarget.sh [trial1|trial2]   (trial1 par défaut)
#   options supplémentaires transmises au script Blender après le nom de l'essai,
#   par exemple : tools/retarget.sh trial1 --no-pin --yaw 0
#
# Produits :
#   assets/mannequins/mpfb_<essai>.glb            humain MPFB + squelette game_engine + action <essai>
#   assets/mannequins/mpfb_<essai>.metrics.json   métriques (échelle, contact au sol, glissement, GLB)
#   blender/retarget/<essai>.blend                fichier d'inspection (mannequin + squelette source)
#
# Prérequis : tools/run_pose2sim.sh <essai> (BVH dans mocap/calipso/<essai>/kinematics/),
# Blender 5.3 avec l'extension MPFB 2.0.18 installée (chargée sans --factory-startup).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/Applications/Blender/stable/blender-5.3.0-stable.02f0899d78e3/blender}"
TRIAL="${1:-trial1}"
shift || true

KIN="$ROOT/mocap/calipso/$TRIAL/kinematics"
shopt -s nullglob
BVHS=("$KIN"/*_LSTM.bvh)
[[ ${#BVHS[@]} -gt 0 ]] || BVHS=("$KIN"/*.bvh)
[[ ${#BVHS[@]} -gt 0 ]] || { echo "BVH introuvable dans $KIN : lancer tools/run_pose2sim.sh $TRIAL" >&2; exit 1; }
[[ -x "$BLENDER" ]] || { echo "Blender introuvable : définir BLENDER=/chemin/vers/blender" >&2; exit 1; }

mkdir -p "$ROOT/assets/mannequins" "$ROOT/blender/retarget"
LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT
echo "[retarget] $TRIAL : ${BVHS[0]#$ROOT/}"
if ! "$BLENDER" -b --python-exit-code 1 --python "$ROOT/retarget/retarget_bvh_to_mpfb.py" -- \
    --bvh "${BVHS[0]}" \
    --out "$ROOT/assets/mannequins/mpfb_$TRIAL.glb" \
    --blend "$ROOT/blender/retarget/$TRIAL.blend" \
    --name "$TRIAL" "$@" > "$LOG" 2>&1; then
  tail -n 30 "$LOG" >&2
  echo "Échec du retargeting (journal ci-dessus)." >&2
  exit 1
fi
grep -E "^\[retarget\]" "$LOG"
