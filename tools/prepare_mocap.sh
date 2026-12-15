#!/usr/bin/env bash
# Build the Pose2Sim session from the raw CALIPSO data.
#
# Usage: tools/prepare_mocap.sh   (no argument)
#
# Resulting tree ("batch" layout expected by Pose2Sim):
#   mocap/calipso/
#   ├── Config.toml              copy of the provided Config.toml (session)
#   ├── calibration/             Calib_qualisys.toml already converted + source .qca
#   ├── trial1/Config.toml       minimal override, inherits from the session
#   ├── trial1/videos/*.avi      symbolic links to data/raw
#   ├── trial2/...
#   └── enchainement/videos/*.avi  trial1, then trial2 from its frame 10, joined end to end
#                                  (19.6 s, 490 frames), one file per camera, single take
#
# Never rename the videos: Pose2Sim pairs pose directories and cameras
# through the last number of the name (Miqus serial number), and the calibration
# through the natural order of the camera names (same serial numbers).
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/data/raw/calipso/extrait/261210_Data_Exos"
SESSION="$ROOT/mocap/calipso"

[[ -d "$SRC" ]] || { echo "Données absentes : lancer d'abord tools/fetch_data.sh calipso" >&2; exit 1; }

mkdir -p "$SESSION/calibration"
# Copy without overwriting: the session files may have been tuned.
cp --update=none "$SRC/Config.toml" "$SESSION/Config.toml"
cp --update=none "$SRC/calibration/Calib_qualisys.toml" "$SRC/calibration/calibration.qca.txt" "$SESSION/calibration/"

for n in 1 2; do
  trial="$SESSION/trial$n"
  mkdir -p "$trial/videos"
  if [[ ! -f "$trial/Config.toml" ]]; then
    printf '# Prise %s : paramètres hérités de ../Config.toml, surcharger ici au besoin.\n[project]\n' "$n" > "$trial/Config.toml"
  fi
  for v in "$SRC"/"VideoTrial ${n}_"*.avi; do
    ln -sfn "$(realpath --relative-to="$trial/videos" "$v")" "$trial/videos/$(basename "$v")"
  done
done

# Joined take: VideoTrial 1 followed by VideoTrial 2 for each camera. The two takes were
# recorded 6 min 23 s apart, so frame 250 is a cut, not a continuous movement.
# Trial 2 starts by repeating the end of trial 1 (squat, then sitting down with a hand on
# the ground): it is joined from its frame TRIAL2_FROM, where its pose matches the last
# frame of trial 1 (sitting; joints 9 cm apart on average, pelvis 0.4 cm horizontally,
# versus 23 cm with the whole of trial 2).
# Only stream 0 (MJPEG) is kept, copied without re-encoding (every frame is a keyframe, so
# the inpoint is exact): stream 1 of the Qualisys AVI is an unreadable data stream. Same
# camera suffix as the sources (pairing by serial number). Rebuilt if the frame count differs.
TRIAL2_FROM=10
FPS=25
joined="$SESSION/enchainement"
mkdir -p "$joined/videos"
if [[ ! -f "$joined/Config.toml" ]]; then
  printf '# Prises 1 et 2 mises bout à bout : paramètres hérités de ../Config.toml, surcharger ici au besoin.\n[project]\n' > "$joined/Config.toml"
fi
list="$(mktemp)"
trap 'rm -f "$list"' EXIT
for v1 in "$SRC"/"VideoTrial 1_"*.avi; do
  cam="${v1##*/VideoTrial 1_}"
  out="$joined/videos/VideoTrial 1-2_$cam"
  n1="$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of csv=p=0 "$v1")"
  n2="$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of csv=p=0 "$SRC/VideoTrial 2_$cam")"
  want=$((n1 + n2 - TRIAL2_FROM))
  if [[ -s "$out" ]]; then
    have="$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames -of csv=p=0 "$out")"
    [[ "$have" == "$want" ]] && continue
    echo "[enchainement] $(basename "$out") : $have images au lieu de $want, reconstruite"
  fi
  { printf "file '%s'\n" "$v1" "$SRC/VideoTrial 2_$cam"
    printf "inpoint %s\n" "$(LC_ALL=C awk -v f="$TRIAL2_FROM" -v r="$FPS" 'BEGIN { printf "%.4f", f / r }')"; } > "$list"
  ffmpeg -nostdin -v error -y -f concat -safe 0 -i "$list" -map 0:0 -c copy "$out"
done

echo "Session Pose2Sim prête : $SESSION"
find "$SESSION" -mindepth 1 | sed "s#^$ROOT/##" | sort
