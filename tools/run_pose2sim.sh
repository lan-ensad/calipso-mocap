#!/usr/bin/env bash
# Run Pose2Sim on the CALIPSO session with the project's .venv environment.
#
# Usage: tools/run_pose2sim.sh [trial1|trial2|enchainement]
#   no argument: all trials (batch mode, from the session directory);
#   enchainement: trial1 and trial2 joined end to end (tools/prepare_mocap.sh);
#   with a trial: that trial only (calibration read from the parent directory).
#
# Skipped steps:
#   - calibration: Calib_qualisys.toml already converted from calibration.qca.txt;
#   - synchronization: Miqus cameras hardware-synchronized by Qualisys.
#
# Requirements (once):
#   uv venv .venv --python 3.12
#   uv pip install --python .venv -r mocap/requirements.txt
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Environnement absent : uv venv .venv --python 3.12 && uv pip install --python .venv -r mocap/requirements.txt" >&2
  exit 1
fi

DIR="$ROOT/mocap/calipso${1:+/$1}"
[[ -d "$DIR" ]] || { echo "Dossier introuvable : $DIR" >&2; exit 1; }
[[ -e "$ROOT/mocap/calipso/trial1/videos" ]] || { echo "Vidéos absentes : lancer tools/fetch_data.sh calipso puis tools/prepare_mocap.sh" >&2; exit 1; }

cd "$DIR"
"$PY" -c 'from Pose2Sim import Pose2Sim; Pose2Sim.runAll(do_calibration=False, do_synchronization=False)'
