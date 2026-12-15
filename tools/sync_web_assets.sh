#!/usr/bin/env bash
# Synchronize the files published by the web version (web/assets/), the only
# directory served by GitHub Pages. Idempotent: rerun after any update of
# the alignments (assets/splats/*.align.json), the mannequins or the scenes.
#
#   assets/splats/<name>.align.json  -> web/assets/splats/<name>.align.json  (copy if different)
#   assets/splats/<name>.env.png     -> web/assets/splats/<name>.env.png     (lighting panorama)
#   assets/mannequins/mpfb_*.glb     -> web/assets/mannequins/               (copy if different)
#   data/splats/<id>_small-garden/   -> web/assets/decors/small-garden/      (plain SOG, copy)
#   data/splats/<id>_<name>/meta.json -> web/assets/decors/<name>/lod-meta.json (streamed LOD, built)
#
# Streamed LOD (splat-transform): level 0 = original data, then LOD_LEVELS-1
# successive 50 % decimations, chunks of LOD_CHUNK k gaussians (128 k: less
# data received and shorter spikes on mobile, see docs/tests/sonde-web-playcanvas).
# LOD_SH: maximum spherical harmonics band kept per level, from finest to
# coarsest (the last digit repeats); 3 = all (default), 0 = color only.
# A lod-build.json file keeps these settings and the source fingerprint: a scene
# already built with the same settings is skipped.
# Selected setting (2026-12-11): 6 levels, 128 k chunks, full SH, i.e. 576 MB published
# (whole web/). LOD_SH=0 would save 96 MB, but the color departs markedly from
# the original (PSNR 26 to 29 dB at the author camera, highlights and tint lost).
# Build time: 2 to 6 min per scene of 4 to 5.7 M (RTX 3080, loaded machine),
# 3.7 GB of RAM at most, intermediate PLY files (≈ 2.5 GB) in a temporary directory
# deleted at the end.
#
# Usage: tools/sync_web_assets.sh [--no-lod] [--force] [name ...]
#   --no-lod  copy alignments, mannequins and Small Garden without building LOD;
#   --force   rebuild the LOD even if lod-build.json matches;
#   name ...  restrict to the listed scenes (all by default).
# Variables: LOD_LEVELS (6), LOD_CHUNK (128), LOD_SH (3), TMPDIR.
# Required tool: splat-transform (npm @playcanvas/splat-transform, tested with v3.13.1).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WEB="$ROOT/web/assets"
LOD_LEVELS="${LOD_LEVELS:-6}"
LOD_CHUNK="${LOD_CHUNK:-128}"
LOD_SH="${LOD_SH:-3}"
# Scenes kept as plain SOG (small: loaded in one block, no LOD).
SIMPLE=" small-garden "
# Maximum size of a file accepted by GitHub (100 MB).
MAX_FILE_MB=100

build_lod=1
force=0
only=()
for arg in "$@"; do
  case "$arg" in
    --no-lod) build_lod=0 ;;
    --force) force=1 ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) only+=("$arg") ;;
  esac
done
wanted() { [[ ${#only[@]} -eq 0 || " ${only[*]} " == *" $1 "* ]]; }
# Temporary directories deleted on exit, even on interruption.
CLEAN=()
trap 'rm -rf "${CLEAN[@]}"' EXIT

# splat-transform without Dawn's repeated warnings about WebGPU limits.
st() {
  splat-transform "$@" 2> >(grep -v '^Warning: maxDynamic' >&2)
}

# Copy a file only if it differs (otherwise the target timestamp is kept).
sync_file() {
  local src="$1" dst="$2"
  if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then return 1; fi
  mkdir -p "$(dirname "$dst")"
  cp "$src" "$dst"
}

# --- Alignments --------------------------------------------------------------------------
n=0
for src in "$ROOT"/assets/splats/*.align.json "$ROOT"/assets/splats/*.env.png; do
  if sync_file "$src" "$WEB/splats/$(basename "$src")"; then echo "[copie] splats/$(basename "$src")"; n=$((n + 1)); fi
done
echo "[align] $n fichier(s) d'alignement mis à jour"

# --- Mannequins --------------------------------------------------------------------------
for src in "$ROOT"/assets/mannequins/mpfb_*.glb; do
  if sync_file "$src" "$WEB/mannequins/$(basename "$src")"; then echo "[copie] mannequins/$(basename "$src")"; fi
done

# --- Rave-mode music: AIST dance soundtrack loop (ignored by Git) and original beat -----------
for src in "$ROOT"/assets/musique/*.{ogg,wav}; do
  if [[ -f "$src" ]] && sync_file "$src" "$WEB/musique/$(basename "$src")"; then echo "[copie] musique/$(basename "$src")"; fi
done

# --- Scenes ------------------------------------------------------------------------------
# Build parameters written to lod-build.json (compared on every run).
lod_params() {
  local src="$1"
  python3 -I - "$src" "$LOD_LEVELS" "$LOD_CHUNK" "$LOD_SH" "$(splat-transform --version 2>&1 | head -1)" <<'EOF'
import hashlib, json, sys
src, levels, chunk, sh, version = sys.argv[1:6]
sh = [int(x) for x in sh.split(",")]
levels = int(levels)
sh = (sh + [sh[-1]] * levels)[:levels]
print(json.dumps({
    "source_meta_sha256": hashlib.sha256(open(src, "rb").read()).hexdigest(),
    "niveaux": levels,
    "decimation": "50 % par niveau (-d 50%)",
    "blocs_k": int(chunk),
    "sh_max_par_niveau": sh,
    "outil": version.split(" (")[0],
}, ensure_ascii=False, indent=1))
EOF
}

build_one_lod() {
  local name="$1" src="$2" out="$3" params="$4"
  local work tmp_out levels=$LOD_LEVELS
  work="$(mktemp -d "${TMPDIR:-/tmp}/lod-$name.XXXXXX")"
  tmp_out="$out.partiel"
  CLEAN+=("$work" "$tmp_out")
  rm -rf "$tmp_out"
  echo "[lod]  $name : niveau 0 (données d'origine) -> PLY"
  st -q -w --no-tty "$src" "$work/L0.ply"
  local prev="$work/L0.ply" i
  for ((i = 1; i < levels; i++)); do
    echo "[lod]  $name : niveau $i (décimation 50 %)"
    st -q -w --no-tty "$prev" -d 50% "$work/L$i.ply"
    prev="$work/L$i.ply"
  done
  # Maximum SH band per level: -H n is added only if n < 3.
  local args=() sh_list
  IFS=',' read -r -a sh_list <<< "$LOD_SH"
  for ((i = 0; i < levels; i++)); do
    local sh="${sh_list[$((i < ${#sh_list[@]} ? i : ${#sh_list[@]} - 1))]}"
    args+=("$work/L$i.ply")
    [[ "$sh" -lt 3 ]] && args+=(-H "$sh")
    args+=(-l "$i")
  done
  echo "[lod]  $name : assemblage (blocs de ${LOD_CHUNK} k, SH $LOD_SH)"
  mkdir -p "$tmp_out"
  st -q -w --no-tty --lod-chunk-count "$LOD_CHUNK" "${args[@]}" "$tmp_out/lod-meta.json"
  printf '%s\n' "$params" > "$tmp_out/lod-build.json"
  rm -rf "$out"
  mv "$tmp_out" "$out"
  rm -rf "$work"
}

for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # strip the superspl.at identifier
  wanted "$name" || continue
  out="$WEB/decors/$name"
  if [[ "$SIMPLE" == *" $name "* ]]; then
    # Plain SOG: meta.json and its WebP images, copied as is.
    c=0
    for f in "$dir"/meta.json "$dir"/*.webp; do
      if sync_file "$f" "$out/$(basename "$f")"; then c=$((c + 1)); fi
    done
    echo "[sog]  $name : $c fichier(s) copié(s)"
    continue
  fi
  command -v splat-transform >/dev/null || { echo "splat-transform introuvable (npm i -g @playcanvas/splat-transform)" >&2; exit 1; }
  params="$(lod_params "$dir/meta.json")"
  if [[ $force -eq 0 && -f "$out/lod-build.json" && -f "$out/lod-meta.json" ]] \
     && [[ "$(cat "$out/lod-build.json")" == "$params" ]]; then
    echo "[ok]   $name : LOD à jour"
    continue
  fi
  if [[ $build_lod -eq 0 ]]; then
    echo "[à faire] $name : LOD absent ou périmé (relancer sans --no-lod)"
    continue
  fi
  t0=$SECONDS
  build_one_lod "$name" "$dir/meta.json" "$out" "$params"
  echo "[lod]  $name : $(du -s --si --apparent-size "$out" | cut -f1) en $((SECONDS - t0)) s"
done

# --- Summary -----------------------------------------------------------------------------
big="$(find "$ROOT/web" -path "$ROOT/web/node_modules" -prune -o -type f -size +${MAX_FILE_MB}M -print)"
if [[ -n "$big" ]]; then
  echo "ERREUR : fichier(s) de plus de ${MAX_FILE_MB} Mo, refusés par GitHub :" >&2
  echo "$big" >&2
  exit 1
fi
echo "--- poids publié (web/ hors node_modules et assets-test) ---"
du -s --si --apparent-size "$WEB"/decors/* "$WEB"/mannequins "$WEB"/splats "$ROOT/web/lib" 2>/dev/null
du -s --si --apparent-size --exclude=node_modules --exclude=assets-test "$ROOT/web" | sed 's/\t.*/\ttotal web\//'
