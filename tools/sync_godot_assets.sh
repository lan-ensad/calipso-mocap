#!/usr/bin/env bash
# Synchronize the shared resources into the Godot project (godot/assets/).
#
#   alignments : assets/splats/<name>.align.json     -> godot/assets/decors/<name>.align.json
#   lighting   : assets/splats/<name>.env.png        -> godot/assets/decors/<name>.env.png (optional)
#   mannequins : assets/mannequins/mpfb_*.glb        -> godot/assets/mannequins/
#   scenes     : data/splats/<id>_<name>/ (unbundled SOG v2: meta.json + .webp)
#                -> godot/assets/decors/<name>.sog (uncompressed zip, reproducible
#                bytes: fixed order and dates)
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
#          --force-import run the Godot import in every case.
# Variable: GODOT (Godot 4.8 executable, default: godot).
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GODOT_DIR="$ROOT/godot"
GODOT_BIN="${GODOT:-godot}"
DECORS_OUT="$GODOT_DIR/assets/decors"
MANNEQUINS_OUT="$GODOT_DIR/assets/mannequins"

run_import=auto
for arg in "$@"; do
  case "$arg" in
    --no-import) run_import=no ;;
    --force-import) run_import=yes ;;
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
