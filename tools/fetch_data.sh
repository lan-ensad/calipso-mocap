#!/usr/bin/env bash
# Récupération des données sources de l'exercice (idempotent : reprise des
# téléchargements interrompus, fichiers déjà complets ignorés).
# Usage : tools/fetch_data.sh [calipso|mannequins|splats|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"

# Télécharger une URL vers un chemin, avec reprise et contrôle de taille.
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
  # Extraire à côté de l'archive, sans écraser une extraction existante.
  if [[ ! -d "$DATA/raw/calipso/extrait" ]]; then
    unzip -q "$zip" -d "$DATA/raw/calipso/extrait"
  fi
}

mannequins() {
  local base="https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models"
  fetch "$base/CesiumMan/glTF-Binary/CesiumMan.glb"       "$DATA/mannequins/CesiumMan.glb"
  fetch "$base/RiggedFigure/glTF-Binary/RiggedFigure.glb" "$DATA/mannequins/RiggedFigure.glb"
}

# Scènes superspl.at fournies par l'énoncé (toutes CC BY 4.0, téléchargement
# autorisé par les auteurs). Format SOG v2 : meta.json + textures WebP.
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
    # Lister les fichiers référencés par meta.json (noms simples uniquement).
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
    # Conserver la configuration du lecteur (caméra initiale, fond).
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

case "${1:-all}" in
  calipso)    calipso ;;
  mannequins) mannequins ;;
  splats)     splats ;;
  all)        mannequins; splats; calipso ;;
  *) echo "Cible inconnue : $1" >&2; exit 1 ;;
esac
