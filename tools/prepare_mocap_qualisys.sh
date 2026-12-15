#!/usr/bin/env bash
# Build the "vertical jump" (CMJ) Pose2Sim session from the
# Qualisys example data (markerless-example-data-for-prisma).
#
# Usage: tools/prepare_mocap_qualisys.sh [source directory]
#   (default: data/raw/qualisys/Joe Doe_02/2026-09-25_CMJ)
#
# Resulting tree (layout expected by Pose2Sim):
#   mocap/qualisys_cmj/
#   ├── Config.toml               session settings (versioned)
#   ├── calibration/              calibration extracted from "Dynamic 1.qtm"
#   └── dynamic1/videos/*.avi     links to data/raw, except rotated cameras
#
# Cameras mounted sideways (EXIF orientation 6 or 8): OpenCV ignores this
# orientation and the subject would appear lying down. Copy straightened by a
# quarter turn under the same name; extraire_calibration.py rotates the calibration to match.
#
# Never rename the videos: pairing by the trailing serial number.
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:-$ROOT/data/raw/qualisys/Joe Doe_02/2026-09-25_CMJ}"
SESSION="$ROOT/mocap/qualisys_cmj"
VIDEOS="$SESSION/dynamic1/videos"

[[ -f "$SRC/Dynamic 1.qtm" ]] || { echo "Données absentes : $SRC (téléchargement manuel depuis Qualisys)" >&2; exit 1; }

mkdir -p "$SESSION/calibration" "$VIDEOS"
"$ROOT/.venv/bin/python" "$SESSION/scripts/extraire_calibration.py" "$SRC/Dynamic 1.qtm" "$SESSION/calibration"

if [[ ! -f "$SESSION/dynamic1/Config.toml" ]]; then
  printf '# Paramètres hérités de ../Config.toml, surcharger ici au besoin.\n[project]\n' > "$SESSION/dynamic1/Config.toml"
fi

for v in "$SRC"/"Dynamic 1_"*.avi; do
  cible="$VIDEOS/$(basename "$v")"
  orientation="$(ffprobe -v error -select_streams v -read_intervals '%+#1' -show_entries frame_tags=Orientation \
    -of default=nw=1:nk=1 "$v" | tr -d ' ' | head -n 1)"
  case "$orientation" in
    8) filtre='transpose=2' ;; # counterclockwise quarter turn
    6) filtre='transpose=1' ;; # clockwise quarter turn
    *) filtre='' ;;
  esac
  if [[ -n "$filtre" ]]; then
    rm -f "$cible" # remove an old link: never write into data/raw
    ffmpeg -v error -y -noautorotate -i "$v" -vf "$filtre" -c:v mjpeg -q:v 2 -an "$cible"
    echo "redressée ($filtre) : $(basename "$v")"
  else
    ln -sfn "$(realpath --relative-to="$VIDEOS" "$v")" "$cible"
  fi
done

echo "Session Pose2Sim prête : $SESSION"
