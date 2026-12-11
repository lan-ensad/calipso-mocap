#!/usr/bin/env bash
# Construction des bibliothèques Blender des scènes splat (une par scène) :
#   blender/splats/<nom>.blend    collection SPLAT_<nom>, hors Git (volumineux)
#   assets/splats/<nom>.align.json alignement retenu, versionné
# Prérequis : tools/convert_splats.sh. Blender 5.3+ (import SPZ natif).
# Usage : tools/build_splat_libs.sh [nom ...]   (toutes les scènes par défaut)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/Applications/Blender/stable/blender-5.3.0-stable.02f0899d78e3/blender}"
mkdir -p "$ROOT/blender/splats" "$ROOT/assets/splats"

for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"; name="$(basename "$dir")"; name="${name#*_}"
  [[ $# -gt 0 && ! " $* " =~ " $name " ]] && continue
  [[ -f "$dir/$name.spz" ]] || { echo "[skip] $name.spz absent (lancer tools/convert_splats.sh)"; continue; }
  echo "[lib]  $name"
  "$BLENDER" -b --factory-startup --python "$ROOT/tools/blender/build_splat_lib.py" -- \
    "$dir" "$ROOT/blender/splats/$name.blend" "$ROOT/assets/splats/$name.align.json" 2>&1 \
    | grep -E "^(ALIGN|Error|Traceback)|Error:" || true
done
