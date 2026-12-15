#!/usr/bin/env bash
# Build the Blender libraries of the splat scenes (one per scene):
#   blender/splats/<name>.blend    collection SPLAT_<name>, outside Git (large)
#   assets/splats/<name>.align.json selected alignment, versioned
# Requirements: tools/convert_splats.sh. Blender 5.3+ (native SPZ import).
# Usage: tools/build_splat_libs.sh [name ...]   (all scenes by default)
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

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
