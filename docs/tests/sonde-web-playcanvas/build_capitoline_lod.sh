#!/usr/bin/env bash
# Streamed LOD version (lod-meta.json) of Capitoline Courtyard, for the web load test.
# Levels: 0 = original data (4,998,324 gaussians), then successive decimations
# of 50 % (2.5 M, 1.25 M, 625 k, 312 k, 156 k). Output: web/assets-test/capitoline-lod/
# (ignored by Git, 135 MB, 21 SOG chunks). Duration: about 3 min 30 s (RTX 3080), 2.3 GB of RAM.
# Usage: build_capitoline_lod.sh [work_dir]   (intermediate PLY files: 2.3 GB)
# Variant with 128 k chunks (better on mobile, see mesures.md): CHUNK=128, output
# web/assets-test/capitoline-lod-128/, loaded by ?decor=capitoline-lod&src=assets-test/capitoline-lod-128/lod-meta.json
set -euo pipefail
R="$(cd "$(dirname "$0")/../../.." && pwd)"
SRC="$R/data/splats/5ab604fa_capitoline-courtyard/meta.json"
W="${1:-$(mktemp -d)}"
CHUNK="${CHUNK:-}"
OUT="$R/web/assets-test/capitoline-lod${CHUNK:+-$CHUNK}"
cd "$W"
# The lod-meta.json format requires local PLY inputs: level 0 converted first.
splat-transform -w "$SRC" L0.ply
prev=L0.ply
for i in 1 2 3 4 5; do
  splat-transform -w "$prev" -d 50% "L$i.ply"   # decimation: last action, .ply output
  prev="L$i.ply"
done
mkdir -p "$OUT"
splat-transform -w ${CHUNK:+--lod-chunk-count "$CHUNK"} L0.ply -l 0 L1.ply -l 1 L2.ply -l 2 L3.ply -l 3 L4.ply -l 4 L5.ply -l 5 \
  "$OUT/lod-meta.json"
du -sh "$OUT"
