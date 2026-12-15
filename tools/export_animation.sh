#!/usr/bin/env bash
# GLB export of a take from its workfile, after retouching in Blender.
#
# Usage: tools/export_animation.sh [trial1|trial2|enchainement|saut|waack]   (trial1 by default)
#
# Reads blender/animation/<take>.blend (without saving it): full stack mocap +
# nettoyage_auto + retouches, weights of the linked master mannequin. Produces
# assets/mannequins/mpfb_<take>.glb and updates mpfb_<take>.metrics.json. Last
# step: ambient occlusion of the body added to the GLB (retarget/occlusion_ambiante.py).
# Save the file in Blender before running. Then, for the engines:
# tools/sync_godot_assets.sh and tools/sync_web_assets.sh.
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/Applications/Blender/stable/blender-5.3.0-stable.02f0899d78e3/blender}"
TRIAL="${1:-trial1}"
case "$TRIAL" in
  trial1|trial2|enchainement|saut|waack) ;;
  *) echo "Prise inconnue : $TRIAL (prises : trial1, trial2, enchainement, saut, waack)" >&2; exit 1 ;;
esac
BLEND="$ROOT/blender/animation/$TRIAL.blend"
[[ -f "$BLEND" ]] || { echo "Fichier de travail absent : $BLEND (lancer tools/retarget.sh $TRIAL)" >&2; exit 1; }
[[ -x "$BLENDER" ]] || { echo "Blender introuvable : définir BLENDER=/chemin/vers/blender" >&2; exit 1; }

LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT
if ! "$BLENDER" -b "$BLEND" --python-exit-code 1 --python "$ROOT/retarget/export_animation.py" -- \
    --out "$ROOT/assets/mannequins/mpfb_$TRIAL.glb" \
    --report "$ROOT/assets/mannequins/mpfb_$TRIAL.metrics.json" \
    --name "$TRIAL" > "$LOG" 2>&1; then
  tail -n 30 "$LOG" >&2
  echo "Échec de l'export (journal ci-dessus)." >&2
  exit 1
fi
grep -E "^\[export\]" "$LOG"
if ! "$BLENDER" -b --factory-startup --python-exit-code 1 --python "$ROOT/retarget/occlusion_ambiante.py" -- \
    "$ROOT/assets/mannequins/mpfb_$TRIAL.glb" > "$LOG" 2>&1; then
  tail -n 30 "$LOG" >&2
  echo "Échec de l'occlusion ambiante (journal ci-dessus) : GLB exporté sans elle." >&2
  exit 1
fi
grep -E "^\[occlusion\]" "$LOG"
