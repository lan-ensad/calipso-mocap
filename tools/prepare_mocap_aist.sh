#!/usr/bin/env bash
# Build the "waack" Pose2Sim session from the AIST Dance Video
# Database (9 videos) and the AIST++ cameras (calibration).
#
# Usage: tools/prepare_mocap_aist.sh
#   Downloads what is missing (≈ 343 MB, one file after another), then prepares the session.
#
# Terms to read before any use: https://aistdancedb.ongaaccel.jp/terms_of_use/
#   (research, prior form, redistribution forbidden without permission).
#   Videos kept in data/, a directory ignored by Git.
#
# Resulting tree (layout expected by Pose2Sim):
#   mocap/aist_waack/
#   ├── Config.toml               session settings (versioned)
#   ├── calibration/origine/      converted AIST++ calibration (then refined by scripts/lancer.py)
#   └── waack/videos/waack_c0N.mp4  links to data/raw
#
# Renamed links: Pose2Sim sorts the views by the LAST number in the name. With the
# original names (…c01…ch06, …c02…ch06), that number is 6 everywhere and the pairing
# with the cameras depends on the arbitrary file system order.
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SEQ="gWA_sFM_cAll_d25_mWA5_ch06"
BRUT="$ROOT/data/raw/aist"
VIDEOS="$BRUT/$SEQ"
CAMERAS="$BRUT/aistpp_cameras"
SESSION="$ROOT/mocap/aist_waack"
CIBLE="$SESSION/waack/videos"

mkdir -p "$VIDEOS" "$CAMERAS" "$CIBLE" "$SESSION/calibration/origine"

download() { # url, file; two-step write: never a truncated file
  [[ -s "$2" ]] && return 0
  echo "Téléchargement : $(basename "$2")"
  curl -fsSL -C - -o "$2.partiel" "$1" && mv "$2.partiel" "$2"
  sleep 2
}

download "https://github.com/google/aistplusplus_dataset/releases/download/v1.0/cameras.zip" "$CAMERAS/cameras.zip"
[[ -f "$CAMERAS/cameras/mapping.txt" ]] || unzip -q -n "$CAMERAS/cameras.zip" 'cameras/*' -d "$CAMERAS"

for i in 1 2 3 4 5 6 7 8 9; do
  nom="${SEQ/cAll/c0$i}.mp4"
  download "https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/$nom" "$VIDEOS/$nom"
  ln -sfn "$(realpath --relative-to="$CIBLE" "$VIDEOS/$nom")" "$CIBLE/waack_c0$i.mp4"
done

# The 9 files must have the same frame count (synchronization by the cut)
n="$(for f in "$CIBLE"/*.mp4; do
  ffprobe -v error -select_streams v -show_entries stream=nb_frames -of default=nw=1:nk=1 "$f"
done | sort -u)"
[[ "$n" == 1769 ]] || { echo "Nombre d'images inattendu : $n (1769 attendues partout)" >&2; exit 1; }

"$ROOT/.venv/bin/python" -I "$SESSION/scripts/convertir_calibration.py" "$CAMERAS/cameras" "$SEQ" "$SESSION/calibration/origine"

if [[ ! -f "$SESSION/waack/Config.toml" ]]; then
  printf '# Paramètres hérités de ../Config.toml, surcharger ici au besoin.\n[project]\n' > "$SESSION/waack/Config.toml"
fi

echo "Session Pose2Sim prête : $SESSION"
