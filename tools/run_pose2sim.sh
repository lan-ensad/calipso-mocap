#!/usr/bin/env bash
# Lancer Pose2Sim sur la session CALIPSO avec l'environnement .venv du projet.
#
# Usage : tools/run_pose2sim.sh [trial1|trial2]
#   sans argument : les deux essais (mode lot, depuis le dossier de session) ;
#   avec un essai : cet essai seul (calibration lue dans le dossier parent).
#
# Étapes sautées :
#   - calibration : Calib_qualisys.toml déjà converti depuis calibration.qca.txt ;
#   - synchronisation : caméras Miqus synchronisées matériellement par Qualisys.
#
# Prérequis (une fois) :
#   uv venv .venv --python 3.12
#   uv pip install --python .venv -r mocap/requirements.txt
set -euo pipefail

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
