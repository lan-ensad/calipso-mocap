#!/usr/bin/env bash
# Retargeting of the Pose2Sim mocap (OpenSim BVH) onto the master MPFB mannequin, then GLB export.
#
# Usage: tools/retarget.sh [trial1|trial2|enchainement|saut|waack]   (trial1 by default)
#   extra options passed to the solver after the take name,
#   for example: tools/retarget.sh trial1 --no-foot-lock
#
# Steps:
#   1. blender/mannequin.blend built if missing (retarget/build_mannequin.py);
#   2. solver (retarget/retarget_bvh_to_mpfb.py): workfile
#      blender/animation/<take>.blend created, or reopened and updated (mocap and
#      nettoyage_auto layers regenerated, manual retouches kept);
#   3. export (retarget/export_animation.py): full stack -> GLB.
#
# Outputs:
#   blender/animation/<take>.blend               workfile (retouching in Blender)
#   assets/mannequins/mpfb_<take>.glb            mannequin + game_engine armature + <take> animation
#   assets/mannequins/mpfb_<take>.metrics.json   metrics (scale, ground contact, sliding, GLB)
#
# Requirements: Pose2Sim BVH and .mot in the kinematics folder of the take (table
# below), Blender 5.3 with the MPFB 2.0.18 extension installed (loaded without
# --factory-startup). Close the workfile in Blender before running again.
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/Applications/Blender/stable/blender-5.3.0-stable.02f0899d78e3/blender}"
TRIAL="${1:-trial1}"
shift || true

# Take -> kinematics folder, BVH origin, session-specific solver options.
# CALIPSO: known lab frame (--yaw 180 by default). Other sessions: subject turned toward
# the front of the engines from the mean direction of its pelvis, and recentred at the origin.
OPTS=()
case "$TRIAL" in
  trial1|trial2|enchainement)
    KIN="$ROOT/mocap/calipso/$TRIAL/kinematics"
    AIDE="lancer tools/run_pose2sim.sh $TRIAL"
    # Real supports read from the triangulated points (filtered TRC, no augmentation, lab floor):
    # torso on the ground (sitting, lying), planted hands, both feet planted; vertical correction
    # of the hands smoothed over 2 frames. trial2 (floor work) and enchainement (trial1 then
    # trial2): source orientation of the arms smoothed as well, against the flips of the OpenSim
    # IK (elbow jumping, hand spinning).
    APPUIS=("$KIN"/../pose-3d/*_filt_butterworth.trc)
    if [[ -f "${APPUIS[0]}" ]]; then
      OPTS=(--appuis "${APPUIS[0]}" --lisser-mains 2)
      [[ "$TRIAL" != trial1 ]] && OPTS+=(--lisser-bras 1.5)
    fi ;;
  saut)
    KIN="$ROOT/mocap/qualisys_cmj/dynamic1/kinematics"
    AIDE="passer Pose2Sim sur le saut vertical (mocap/qualisys_cmj/README.md)"
    # Subject standing with legs almost straight (knee at 10°): minimum bend reduced, otherwise the
    # locked foot gives way and jumps by a few millimetres in jerks.
    OPTS=(--yaw auto --center --knee-min 5) ;;
  waack)
    KIN="$ROOT/mocap/aist_waack/waack/kinematics"
    AIDE="passer Pose2Sim sur la session mocap/aist_waack, ou attendre la fin du calcul en cours"
    OPTS=(--yaw auto --center) ;;
  *)
    echo "Prise inconnue : $TRIAL (prises : trial1, trial2, enchainement, saut, waack)" >&2; exit 1 ;;
esac

shopt -s nullglob
BVHS=("$KIN"/*_LSTM.bvh)
[[ ${#BVHS[@]} -gt 0 ]] || BVHS=("$KIN"/*.bvh)
[[ ${#BVHS[@]} -gt 0 ]] || { echo "BVH introuvable dans $KIN : $AIDE" >&2; exit 1; }
[[ -x "$BLENDER" ]] || { echo "Blender introuvable : définir BLENDER=/chemin/vers/blender" >&2; exit 1; }
# Subject height estimated by Pose2Sim (take log), for the metrics report.
TAILLE="$(sed -n 's/.*height automatically calculated for .*: \([0-9.]*\) m$/\1/p' "$KIN/../logs.txt" 2>/dev/null | tail -n 1 || true)"
[[ -z "$TAILLE" ]] || OPTS+=(--subject-height "$TAILLE")

LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT
run() {  # run <log prefix> <blender arguments...>
  local tag="$1"; shift
  if ! "$BLENDER" -b --python-exit-code 1 "$@" > "$LOG" 2>&1; then
    tail -n 30 "$LOG" >&2
    echo "Échec ($tag) : journal ci-dessus." >&2
    exit 1
  fi
  grep -E "^\[$tag\]" "$LOG" || true
}

if [[ ! -f "$ROOT/blender/mannequin.blend" ]]; then
  run mannequin --python "$ROOT/retarget/build_mannequin.py" -- --out "$ROOT/blender/mannequin.blend"
fi
mkdir -p "$ROOT/assets/mannequins" "$ROOT/blender/animation"
echo "[retarget] $TRIAL : ${BVHS[0]#$ROOT/}"
run retarget --python "$ROOT/retarget/retarget_bvh_to_mpfb.py" -- \
    --bvh "${BVHS[0]}" \
    --blend "$ROOT/blender/animation/$TRIAL.blend" \
    --mannequin "$ROOT/blender/mannequin.blend" \
    --report "$ROOT/assets/mannequins/mpfb_$TRIAL.metrics.json" \
    --name "$TRIAL" "${OPTS[@]}" "$@"
"$ROOT/tools/export_animation.sh" "$TRIAL"
