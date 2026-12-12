#!/usr/bin/env bash
# Synchronisation des ressources partagées vers le projet Godot (godot/assets/).
#
#   alignements : assets/splats/<nom>.align.json      -> godot/assets/decors/<nom>.align.json
#   mannequins  : assets/mannequins/mpfb_trial*.glb   -> godot/assets/mannequins/
#   décors      : data/splats/<id>_<nom>/ (SOG v2 dégroupé : meta.json + .webp)
#                 -> godot/assets/decors/<nom>.sog (zip sans compression, octets
#                 reproductibles : ordre et dates fixes)
#
# Les .sog sont lus à l'exécution par scripts/sog_loader.gd (décodage GPU) : leur
# fichier .import les déclare « keep » (exportés tels quels), ce qui écarte
# l'import GDGS (≈ 490 octets par gaussienne, 2,4 Go pour 5 M).
#
# Idempotent : un fichier identique n'est pas réécrit et un .import existant est
# conservé (UID stable). Relancer après toute mise à jour des JSON, des GLB ou
# des décors. Termine par l'import Godot (godot --headless --import) si quelque
# chose a changé ou si un import manque.
#
# Options : --no-import  ne pas lancer l'import Godot ;
#           --force-import lancer l'import Godot dans tous les cas.
# Variable : GODOT (exécutable Godot 4.8, défaut : godot).
set -euo pipefail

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

# Copier src vers dst seulement si le contenu diffère.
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

# Écrire un fichier .import seulement s'il manque ou si son importeur diffère
# (un .import existant garde son UID).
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

# --- Décors : alignements et .sog regroupés --------------------------------
for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # retirer l'identifiant superspl.at
  align="$ROOT/assets/splats/$name.align.json"
  if [[ ! -f "$align" ]]; then
    echo "[saut]  $name : pas d'alignement assets/splats/$name.align.json" >&2
    continue
  fi
  install_if_changed "$align" "$DECORS_OUT/$name.align.json"

  # Le .import « keep » doit exister avant que l'éditeur ne voie le .sog.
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

# --- Mannequins --------------------------------------------------------------
for glb in "$ROOT"/assets/mannequins/mpfb_trial*.glb; do
  [[ -f "$glb" ]] || continue
  base="$(basename "$glb")"
  # GDGS revendique aussi l'extension .glb (splats glTF) : imposer l'import
  # en scène. Animation à 25 i/s (cadence de la capture).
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
animation/fps=25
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

# --- Import Godot --------------------------------------------------------------
missing_import=0
for imp in "$MANNEQUINS_OUT"/mpfb_trial*.glb.import "$GODOT_DIR"/shaders/*.glsl.import; do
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
