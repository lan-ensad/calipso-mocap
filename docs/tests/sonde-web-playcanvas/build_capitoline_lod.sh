#!/usr/bin/env bash
# Version LOD en flux (lod-meta.json) de Capitoline Courtyard, pour le test de charge web.
# Niveaux : 0 = données d'origine (4 998 324 gaussiennes), puis décimations successives
# de 50 % (2,5 M, 1,25 M, 625 k, 312 k, 156 k). Sortie : web/assets-test/capitoline-lod/
# (ignorée par Git, 135 Mo, 21 blocs SOG). Durée : environ 3 min 30 (RTX 3080), 2,3 Go de RAM.
# Usage : build_capitoline_lod.sh [dossier_de_travail]   (PLY intermédiaires : 2,3 Go)
# Variante en blocs de 128 k (meilleure sur mobile, voir mesures.md) : CHUNK=128, sortie
# web/assets-test/capitoline-lod-128/, chargée par ?decor=capitoline-lod&src=assets-test/capitoline-lod-128/lod-meta.json
set -euo pipefail
R="$(cd "$(dirname "$0")/../../.." && pwd)"
SRC="$R/data/splats/5ab604fa_capitoline-courtyard/meta.json"
W="${1:-$(mktemp -d)}"
CHUNK="${CHUNK:-}"
OUT="$R/web/assets-test/capitoline-lod${CHUNK:+-$CHUNK}"
cd "$W"
# Le format lod-meta.json exige des PLY locaux en entrée : niveau 0 converti d'abord.
splat-transform -w "$SRC" L0.ply
prev=L0.ply
for i in 1 2 3 4 5; do
  splat-transform -w "$prev" -d 50% "L$i.ply"   # décimation : dernière action, sortie .ply
  prev="L$i.ply"
done
mkdir -p "$OUT"
splat-transform -w ${CHUNK:+--lod-chunk-count "$CHUNK"} L0.ply -l 0 L1.ply -l 1 L2.ply -l 2 L3.ply -l 3 L4.ply -l 4 L5.ply -l 5 \
  "$OUT/lod-meta.json"
du -sh "$OUT"
