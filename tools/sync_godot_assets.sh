#!/usr/bin/env bash
# Synchronize the shared resources into the Godot project (godot/assets/).
#
#   alignments : assets/splats/<name>.align.json     -> godot/assets/decors/<name>.align.json
#   lighting   : assets/splats/<name>.env.png        -> godot/assets/decors/<name>.env.png (optional)
#   mannequins : assets/mannequins/mpfb_*.glb        -> godot/assets/mannequins/
#   scenes     : data/splats/<id>_<name>/ (unbundled SOG v2: meta.json + .webp)
#                -> godot/assets/decors/<name>.sog (uncompressed zip, reproducible
#                bytes: fixed order and dates)
#   levels     : godot/assets/decors/<name>.sog, decimated by splat-transform
#                -> godot/assets/decors/<level>/<name>.sog for the "moyenne" and
#                "basse" quality levels (at most COUNT_MOYENNE and COUNT_BASSE
#                gaussians, SOG v2). Same frame as the original (no recentering):
#                the alignment JSON applies unchanged. A decor already under the
#                target gets no copy, the application then loads the original.
#                Fingerprint <level>/<name>.sog.build (source hash, target, tool
#                version): a copy is rebuilt only when it changed.
#
# The .sog files are read at runtime by scripts/sog_loader.gd (GPU decoding): their
# .import file declares them "keep" (exported as is), which rules out
# the GDGS import (≈ 490 bytes per gaussian, 2.4 GB for 5 M).
#
# Idempotent: an identical file is not rewritten and an existing .import is
# kept (stable UID). Rerun after any update of the JSON files, the GLB files or
# the scenes. Ends with the Godot import (godot --headless --import) if something
# changed or if an import is missing.
#
# Options: --no-import    do not run the Godot import;
#          --force-import run the Godot import in every case;
#          --no-levels    do not build the decimated quality levels;
#          --check-levels only check that every level copy exists and matches
#                         its original (nothing written; exit status 1 otherwise,
#                         used by tools/export_godot.sh).
# Variables: GODOT (Godot 4.8 executable, default: godot);
#            COUNT_MOYENNE (2500000), COUNT_BASSE (1000000): gaussians per level.
# Level build requirement: splat-transform (npm @playcanvas/splat-transform,
# tested with v3.13.1; SOG compression on the GPU through WebGPU).
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GODOT_DIR="$ROOT/godot"
GODOT_BIN="${GODOT:-godot}"
DECORS_OUT="$GODOT_DIR/assets/decors"
MANNEQUINS_OUT="$GODOT_DIR/assets/mannequins"

run_import=auto
build_levels=1
check_levels=0
COUNT_MOYENNE="${COUNT_MOYENNE:-2500000}"
COUNT_BASSE="${COUNT_BASSE:-1000000}"
for arg in "$@"; do
  case "$arg" in
    --no-import) run_import=no ;;
    --force-import) run_import=yes ;;
    --no-levels) build_levels=0 ;;
    --check-levels) check_levels=1 ;;
    *) echo "option inconnue : $arg" >&2; exit 2 ;;
  esac
done

mkdir -p "$DECORS_OUT" "$MANNEQUINS_OUT"
changed=0

# Copy src to dst only if the content differs.
install_if_changed() {
  local src="$1" dst="$2"
  if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then
    echo "[ok]    ${dst#"$ROOT"/}"
  else
    cp "$src" "$dst.tmp" && mv "$dst.tmp" "$dst"
    echo "[maj]   ${dst#"$ROOT"/}"
    changed=1
  fi
}

# Write a .import file only if it is missing or if its importer differs
# (an existing .import keeps its UID).
write_import() {
  local dst="$1" importer="$2" body="$3"
  if [[ -f "$dst" ]] && grep -q "^importer=\"$importer\"" "$dst"; then
    return
  fi
  printf '%s' "$body" > "$dst"
  echo "[maj]   ${dst#"$ROOT"/} (importer=$importer)"
  changed=1
}

KEEP_IMPORT='[remap]

importer="keep"
'

# --- Quality levels: helpers (build below, after the scenes) ------------------------
# Gaussian count of a .sog (meta.json inside the zip).
sog_count() {
  python3 -I - "$1" <<'EOF'
import json, sys, zipfile
print(json.loads(zipfile.ZipFile(sys.argv[1]).read("meta.json"))["count"])
EOF
}

# splat-transform without Dawn's repeated warnings about WebGPU limits, nor the
# SOG v2 notice about opacities above 1 (clamped; the GDGS layout clamps them too).
st() {
  splat-transform "$@" 2> >(grep -vE '^Warning: maxDynamic|SOG v2 cannot store opacity' >&2)
}

LEVEL_TMP=()
trap 'rm -rf "${LEVEL_TMP[@]}"' EXIT

build_level() {
  local src="$1" level="$2" target="$3"
  local name out count params work t0
  name="$(basename "$src" .sog)"
  out="$DECORS_OUT/$level/$name.sog"
  count="$(sog_count "$src")"
  if (( count <= target )); then
    # Already under the target: the original serves this level.
    if [[ -f "$out" && $check_levels -eq 1 ]]; then
      stale_levels+=("$level/$name (en trop)")
    elif [[ -f "$out" ]]; then
      rm -f "$out" "$out.build" "$out.import"
      echo "[suppr] ${out#"$ROOT"/} ($count gaussiennes, sous la cible $target)"
      changed=1
    fi
    return
  fi
  params="$(printf 'source_sha256=%s\ncible=%s\noutil=%s' \
    "$(sha256sum "$src" | cut -d' ' -f1)" "$target" "$st_version")"
  if [[ -f "$out" && -f "$out.build" ]] && [[ "$(cat "$out.build")" == "$params" ]]; then
    [[ $check_levels -eq 1 ]] || echo "[ok]    ${out#"$ROOT"/}"
    return
  fi
  if [[ $check_levels -eq 1 ]]; then
    stale_levels+=("$level/$name")
    return
  fi
  if [[ -z "$st_version" ]]; then
    echo "[à faire] ${out#"$ROOT"/} : splat-transform introuvable (npm i -g @playcanvas/splat-transform)" >&2
    return
  fi
  mkdir -p "$DECORS_OUT/$level"
  write_import "$out.import" keep "$KEEP_IMPORT"
  work="$(mktemp -d "${TMPDIR:-/tmp}/niveau-$name.XXXXXX")"
  LEVEL_TMP+=("$work")
  t0=$SECONDS
  # Decimation must be the last action and write a PLY; SOG v2 for sog_loader.gd.
  st -q -w --no-tty "$src" -d "$target" "$work/decime.ply"
  st -q -w --no-tty "$work/decime.ply" --sog-version 2 "$work/decime.sog"
  mv "$work/decime.sog" "$out"
  printf '%s\n' "$params" > "$out.build"
  rm -rf "$work"
  echo "[maj]   ${out#"$ROOT"/} ($count -> $target gaussiennes, $(du -m "$out" | cut -f1) Mo, $((SECONDS - t0)) s)"
  changed=1
}

# --check-levels: verify the copies of the current originals, write nothing.
stale_levels=()
if [[ $check_levels -eq 1 ]]; then
  st_version="$(command -v splat-transform >/dev/null && splat-transform --version 2>&1 | head -1 | cut -d' ' -f1-2 || true)"
  for src in "$DECORS_OUT"/*.sog; do
    [[ -f "$src" ]] || continue
    build_level "$src" moyenne "$COUNT_MOYENNE"
    build_level "$src" basse "$COUNT_BASSE"
  done
  if ((${#stale_levels[@]})); then
    echo "niveaux de qualité absents ou périmés : ${stale_levels[*]} (lancer tools/sync_godot_assets.sh)" >&2
    exit 1
  fi
  echo "[ok]    niveaux de qualité à jour"
  exit 0
fi

# --- Scenes: alignments and bundled .sog -----------------------------------
for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # strip the superspl.at identifier
  align="$ROOT/assets/splats/$name.align.json"
  if [[ ! -f "$align" ]]; then
    echo "[saut]  $name : pas d'alignement assets/splats/$name.align.json" >&2
    continue
  fi
  install_if_changed "$align" "$DECORS_OUT/$name.align.json"
  env="$ROOT/assets/splats/$name.env.png"
  if [[ -f "$env" ]]; then install_if_changed "$env" "$DECORS_OUT/$name.env.png"; fi

  # The "keep" .import must exist before the editor sees the .sog.
  write_import "$DECORS_OUT/$name.sog.import" keep "$KEEP_IMPORT"
  tmp="$DECORS_OUT/.$name.sog.tmp"
  python3 -I - "$dir" "$tmp" <<'EOF'
import json, os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.join(src, "meta.json"), encoding="utf-8"))
names = ["meta.json"]
for key in ("means", "scales", "quats", "sh0", "shN"):
    names += meta.get(key, {}).get("files", [])
with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
    for n in names:
        info = zipfile.ZipInfo(n, date_time=(1980, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        with open(os.path.join(src, n), "rb") as f:
            z.writestr(info, f.read(), zipfile.ZIP_STORED)
EOF
  if [[ -f "$DECORS_OUT/$name.sog" ]] && cmp -s "$tmp" "$DECORS_OUT/$name.sog"; then
    rm -f "$tmp"
    echo "[ok]    ${DECORS_OUT#"$ROOT"/}/$name.sog"
  else
    mv "$tmp" "$DECORS_OUT/$name.sog"
    echo "[maj]   ${DECORS_OUT#"$ROOT"/}/$name.sog ($(du -m "$DECORS_OUT/$name.sog" | cut -f1) Mo)"
    changed=1
  fi
done

if [[ $build_levels -eq 1 ]]; then
  st_version="$(command -v splat-transform >/dev/null && splat-transform --version 2>&1 | head -1 | cut -d' ' -f1-2 || true)"
  for src in "$DECORS_OUT"/*.sog; do
    [[ -f "$src" ]] || continue
    build_level "$src" moyenne "$COUNT_MOYENNE"
    build_level "$src" basse "$COUNT_BASSE"
  done
else
  echo "[saut]  niveaux de qualité (--no-levels)"
fi

# --- Rave-mode music: AIST dance soundtrack loop (ignored by Git), original beat -----
mkdir -p "$GODOT_DIR/assets/musique"
for son in "$ROOT"/assets/musique/*.{ogg,wav}; do
  if [[ -f "$son" ]]; then install_if_changed "$son" "$GODOT_DIR/assets/musique/$(basename "$son")"; fi
done

# --- Mannequins --------------------------------------------------------------
# Key rate of a GLB (fps, rounded): 25 for CALIPSO, 85 for the jump, 60 for the AIST dance.
glb_fps() {
  python3 -I - "$1" <<'EOF'
import json, struct, sys
b = open(sys.argv[1], "rb").read()
d = json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]])
a = max((d["accessors"][s["input"]] for s in d["animations"][0]["samplers"]), key=lambda x: x["count"])
print(min(120, round((a["count"] - 1) / (a["max"][0] - a["min"][0]))))
EOF
}

for glb in "$ROOT"/assets/mannequins/mpfb_*.glb; do
  [[ -f "$glb" ]] || continue
  base="$(basename "$glb")"
  # GDGS also claims the .glb extension (glTF splats): force the import
  # as a scene. Animation imported at the capture frame rate.
  fps="$(glb_fps "$glb")"
  write_import "$MANNEQUINS_OUT/$base.import" scene "[remap]

importer=\"scene\"
importer_version=1
type=\"PackedScene\"

[deps]

source_file=\"res://assets/mannequins/$base\"

[params]

nodes/root_type=\"\"
nodes/root_name=\"\"
nodes/root_script=null
nodes/apply_root_scale=true
nodes/root_scale=1.0
nodes/import_as_skeleton_bones=false
nodes/use_name_suffixes=true
nodes/use_node_type_suffixes=true
meshes/ensure_tangents=true
meshes/generate_lods=true
meshes/create_shadow_meshes=true
meshes/light_baking=1
meshes/lightmap_texel_size=0.2
meshes/force_disable_compression=false
skins/use_named_skins=true
animation/import=true
animation/fps=$fps
animation/trimming=false
animation/remove_immutable_tracks=true
animation/import_rest_as_RESET=false
import_script/path=\"\"
materials/extract=0
materials/extract_format=0
materials/extract_path=\"\"
_subresources={}
gltf/naming_version=2
gltf/embedded_image_handling=1
gltf/texture_map_mode=0
"
  install_if_changed "$glb" "$MANNEQUINS_OUT/$base"
done

# --- Godot import --------------------------------------------------------------
missing_import=0
for imp in "$MANNEQUINS_OUT"/mpfb_*.glb.import "$GODOT_DIR"/shaders/*.glsl.import; do
  [[ -f "$imp" ]] || continue
  grep -q '^path=' "$imp" || missing_import=1
done
[[ -d "$GODOT_DIR/.godot/imported" ]] || missing_import=1

if [[ "$run_import" == yes || ( "$run_import" == auto && ( $changed == 1 || $missing_import == 1 ) ) ]]; then
  if command -v "$GODOT_BIN" >/dev/null; then
    echo "[godot] import des ressources ($GODOT_BIN --headless --import)"
    "$GODOT_BIN" --headless --path "$GODOT_DIR" --import 2>&1 \
      | grep -vE '^\s*$|^Godot Engine' || true
  else
    echo "[godot] exécutable introuvable ($GODOT_BIN) : ouvrir le projet dans l'éditeur pour importer" >&2
  fi
else
  echo "[godot] rien à importer"
fi
echo "Synchronisation terminée."
