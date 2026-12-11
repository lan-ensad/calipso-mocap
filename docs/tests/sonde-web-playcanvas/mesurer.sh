#!/usr/bin/env bash
# Matrice de mesures de la version web PlayCanvas avec tools/web_check.py.
# Une ligne de matrices.txt = « étiquette requête navigateur bridage mobile options »,
# options : liste séparée par des virgules (webgpu, exe159, inline, port=NNNN) ou « - ».
# Prérequis : tools/serve_web.py web --port 8070 --gzip, session graphique ouverte (DISPLAY).
# Usage : mesurer.sh matrices.txt [dossier_résultats]   puis   resumer.py dossier_résultats
set -uo pipefail
export LC_ALL=C DISPLAY=${DISPLAY:-:1}
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../../../tools"
OUT="${2:-$HERE/resultats}"
DURATION=${DURATION:-20}
mkdir -p "$OUT"
while read -r label query browser throttle mobile extra; do
  [[ -z "$label" || "$label" == \#* ]] && continue
  port=8070
  opts=(--browser "$browser" --duration "$DURATION" --timeout 120 --quiet
        --screenshot "$OUT/$label.png" --json "$OUT/$label.json")
  [[ "$throttle" != "1" ]] && opts+=(--cpu-throttle "$throttle")
  [[ "$mobile" == "1" ]] && opts+=(--mobile)
  IFS=',' read -ra xs <<< "${extra:--}"
  for x in "${xs[@]}"; do
    case "$x" in
      webgpu) opts+=(--webgpu) ;;
      exe159) opts+=(--executable /snap/bin/chromium) ;;
      inline) opts+=(--inline-workers) ;;
      port=*) port=${x#port=} ;;
    esac
  done
  echo "=== $label ($(date +%H:%M:%S), charge $(cut -d' ' -f1 /proc/loadavg))"
  timeout 300 python3 "$TOOLS/web_check.py" "http://localhost:$port/index.html?$query" "${opts[@]}" \
    > "$OUT/$label.txt" 2>&1
  grep -E "^(perf|chargement|erreurs|tri)" "$OUT/$label.txt" | sed 's/^/    /'
done < "${1:?matrices.txt attendu}"
