#!/usr/bin/env bash
# Build the Pose2Sim session from the raw CALIPSO data.
#
# Resulting tree ("batch" layout expected by Pose2Sim):
#   mocap/calipso/
#   ├── Config.toml              copy of the provided Config.toml (session)
#   ├── calibration/             Calib_qualisys.toml already converted + source .qca
#   ├── trial1/Config.toml       minimal override, inherits from the session
#   ├── trial1/videos/*.avi      symbolic links to data/raw
#   └── trial2/...
#
# Never rename the videos: Pose2Sim pairs pose directories and cameras
# through the last number of the name (Miqus serial number), and the calibration
# through the natural order of the camera names (same serial numbers).
set -euo pipefail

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

echo "Session Pose2Sim prête : $SESSION"
find "$SESSION" -mindepth 1 | sed "s#^$ROOT/##" | sort
