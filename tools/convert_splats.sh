#!/usr/bin/env bash
# Conversion des scènes SOG (data/splats/*/meta.json) en SPZ, format importé
# nativement par Blender 5.3 (wm.spz_import). Idempotent : une scène déjà
# convertie et plus récente que sa source est ignorée.
# Outil requis : splat-transform (npm @playcanvas/splat-transform, testé en v3.13.1).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
command -v splat-transform >/dev/null || { echo "splat-transform introuvable (npm i -g @playcanvas/splat-transform)" >&2; exit 1; }

for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # retirer l'identifiant superspl.at
  out="$dir/$name.spz"
  if [[ -f "$out" && "$out" -nt "$dir/meta.json" ]]; then
    echo "[ok]   $name.spz déjà à jour"
    continue
  fi
  echo "[conv] $name"
  # Blender 5.3 refuse les SPZ v4 sans harmoniques sphériques (« SPZ Read:
  # Unexpected number of Zstd streams ») mais lit le v3 : basculer en v3 pour
  # les scènes sans bande SH (pas de section shN dans meta.json).
  spz_opts=()
  python3 -I -c 'import json, sys; sys.exit(0 if "shN" in json.load(open(sys.argv[1])) else 1)' "$dir/meta.json" \
    || spz_opts=(--spz-version 3)
  # -N : retirer les gaussiennes invalides (NaN, rotation nulle).
  splat-transform -w --no-tty "$dir/meta.json" -N "${spz_opts[@]}" "$out"
done
