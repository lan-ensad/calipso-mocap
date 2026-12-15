#!/usr/bin/env bash
# Fetch the source data of the exercise (idempotent: interrupted downloads
# are resumed, files already complete are skipped).
# Usage: tools/fetch_data.sh [calipso|mannequins|splats|mpfb|all]
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"

# Download a URL to a path, with resume and size check.
fetch() {
  local url="$1" out="$2"
  mkdir -p "$(dirname "$out")"
  local remote_size
  remote_size="$(curl -sIL "$url" | grep -i '^content-length' | tail -1 | tr -dc '0-9' || true)"
  if [[ -f "$out" && -n "$remote_size" && "$(stat -c %s "$out")" == "$remote_size" ]]; then
    echo "[ok]   $(basename "$out") déjà présent ($remote_size octets)"
    return
  fi
  echo "[get]  $url"
  curl -fsSL --retry 3 -C - -o "$out" "$url"
}

calipso() {
  local zip="$DATA/raw/calipso/261210_Data_Exos.zip"
  fetch "https://p8media.gagnere.fr/calipso/261210_Data_Exos.zip" "$zip"
  # Extract next to the archive, without overwriting an existing extraction.
  if [[ ! -d "$DATA/raw/calipso/extrait" ]]; then
    unzip -q "$zip" -d "$DATA/raw/calipso/extrait"
  fi
}

mannequins() {
  local base="https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models"
  fetch "$base/CesiumMan/glTF-Binary/CesiumMan.glb"       "$DATA/mannequins/CesiumMan.glb"
  fetch "$base/RiggedFigure/glTF-Binary/RiggedFigure.glb" "$DATA/mannequins/RiggedFigure.glb"
}

# superspl.at scenes provided by the assignment (all CC BY 4.0, download
# allowed by the authors). SOG v2 format: meta.json + WebP textures.
SPLATS=(
  "5ab604fa:capitoline-courtyard"
  "108dd868:small-garden"
  "9d370db9:reading-room"
  "dac6e508:pantheon-interior"
  "e0c6defe:apartment-07"
)

splats() {
  local cdn="https://d28zzqy0iyovbz.cloudfront.net"
  local entry id name dir f
  for entry in "${SPLATS[@]}"; do
    id="${entry%%:*}"; name="${entry#*:}"; dir="$DATA/splats/${id}_${name}"
    fetch "$cdn/$id/v1/meta.json" "$dir/meta.json"
    # List the files referenced by meta.json (plain names only).
    python3 -I -c '
import json, re, sys
d = json.load(open(sys.argv[1]))
for v in d.values():
    if isinstance(v, dict):
        for f in v.get("files", []):
            if re.fullmatch(r"[A-Za-z0-9_.-]+", f) and ".." not in f:
                print(f)
' "$dir/meta.json" | while read -r f; do
      fetch "$cdn/$id/v1/$f" "$dir/$f"
    done
    # Keep the viewer configuration (initial camera, background).
    if [[ ! -f "$dir/viewer.json" ]]; then
      curl -sfL "https://superspl.at/s?id=$id" | python3 -I -c '
import json, re, sys
m = re.search(r"(\{\"settings\".*?\})\s*;?\s*</script>", sys.stdin.read(), re.S)
if m:
    d = json.loads(m.group(1)); d.pop("telemetry", None)
    json.dump(d, open(sys.argv[1], "w"), indent=1)
' "$dir/viewer.json"
    fi
  done
}

# Official MakeHuman / MPFB packs (files.makehumancommunity.org), for dressing the
# mannequin (retarget/build_mannequin.py --tenue): one directory per pack under data/mpfb/,
# MakeHuman data root (clothes/, skins/, eyes/...). Extracted once (.extrait
# marker), paths outside the directory rejected by unzip.
MPFB_PACKS=(
  "makehuman_system_assets:makehuman_system_assets_cc0.zip"  # CC0: skins, eyes
  "suits02:suits02_cc0.zip"                                  # CC0: tight-fitting suits
)

mpfb() {
  local base="https://files.makehumancommunity.org/asset_packs"
  local entry pack zip dir
  for entry in "${MPFB_PACKS[@]}"; do
    pack="${entry%%:*}"; zip="${entry#*:}"; dir="$DATA/mpfb/$pack"
    fetch "$base/$pack/$zip" "$DATA/mpfb/zips/$zip"
    if [[ ! -f "$dir/.extrait" ]]; then
      rm -rf "$dir"
      unzip -q "$DATA/mpfb/zips/$zip" -d "$dir"
      touch "$dir/.extrait"
    fi
  done
}

case "${1:-all}" in
  calipso)    calipso ;;
  mannequins) mannequins ;;
  splats)     splats ;;
  mpfb)       mpfb ;;
  all)        mannequins; splats; calipso; mpfb ;;
  *) echo "Cible inconnue : $1" >&2; exit 1 ;;
esac
