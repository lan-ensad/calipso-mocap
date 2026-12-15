#!/usr/bin/env bash
# Convert the SOG scenes (data/splats/*/meta.json) to SPZ, the format imported
# natively by Blender 5.3 (wm.spz_import). Idempotent: a scene already
# converted and newer than its source is skipped.
# Required tool: splat-transform (npm @playcanvas/splat-transform, tested with v3.13.1).
# Usage: tools/convert_splats.sh   (no argument: every scene in data/splats)
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
command -v splat-transform >/dev/null || { echo "splat-transform introuvable (npm i -g @playcanvas/splat-transform)" >&2; exit 1; }

for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # strip the superspl.at identifier
  out="$dir/$name.spz"
  if [[ -f "$out" && "$out" -nt "$dir/meta.json" ]]; then
    echo "[ok]   $name.spz déjà à jour"
    continue
  fi
  echo "[conv] $name"
  # Blender 5.3 rejects SPZ v4 files without spherical harmonics ("SPZ Read:
  # Unexpected number of Zstd streams") but reads v3: switch to v3 for
  # the scenes without an SH band (no shN section in meta.json).
  spz_opts=()
  python3 -I -c 'import json, sys; sys.exit(0 if "shN" in json.load(open(sys.argv[1])) else 1)' "$dir/meta.json" \
    || spz_opts=(--spz-version 3)
  # -N: remove the invalid gaussians (NaN, zero rotation).
  splat-transform -w --no-tty "$dir/meta.json" -N "${spz_opts[@]}" "$out"
done
