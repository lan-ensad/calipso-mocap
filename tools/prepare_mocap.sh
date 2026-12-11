#!/usr/bin/env bash
# Construction de la session Pose2Sim à partir des données CALIPSO brutes.
#
# Arborescence produite (format « batch » attendu par Pose2Sim) :
#   mocap/calipso/
#   ├── Config.toml              copie du Config.toml fourni (session)
#   ├── calibration/             Calib_qualisys.toml déjà converti + .qca source
#   ├── trial1/Config.toml       surcharge minimale, hérite de la session
#   ├── trial1/videos/*.avi      liens symboliques vers data/raw
#   └── trial2/...
#
# Ne jamais renommer les vidéos : Pose2Sim apparie dossiers de pose et caméras
# via le dernier nombre du nom (numéro de série Miqus), et la calibration via
# l'ordre naturel des noms de caméras (mêmes numéros de série).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/data/raw/calipso/extrait/261210_Data_Exos"
SESSION="$ROOT/mocap/calipso"

[[ -d "$SRC" ]] || { echo "Données absentes : lancer d'abord tools/fetch_data.sh calipso" >&2; exit 1; }

mkdir -p "$SESSION/calibration"
# Copier sans écraser : les fichiers de session peuvent avoir été ajustés.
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
