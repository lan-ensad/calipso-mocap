#!/usr/bin/env bash
# Export the Godot application for Linux, Windows and macOS, then package each
# build as a release archive (published by tools/publish_release.sh).
#
# Usage: tools/export_godot.sh [linux] [windows] [macos]    (no argument: all three)
#
#   godot/build/<platform>/   raw export (presets of godot/export_presets.cfg)
#   godot/build/release/calipso-mocap-<version>-<platform>.<ext>
#     linux    .tar.gz  calipso-mocap.x86_64 + calipso-mocap.pck
#     windows  .zip     calipso-mocap.exe + calipso-mocap.pck
#     macos    .zip     calipso-mocap.app (universal x86_64 + arm64, built-in ad-hoc
#                       signature, not notarized)
#     each archive also holds LISEZMOI.txt (how to launch, sources)
#   godot/build/release/SHA256SUMS-<version>.txt
#
# Version: application/config/version in godot/project.godot.
# Requirements: Godot 4.8 and its export templates; the five .sog scenes in
# godot/assets/decors/ (tools/sync_godot_assets.sh). The AIST music is exported
# when present in godot/assets/musique/ (rights: docs/sources.md).
# Variable: GODOT (Godot 4.8 executable, default: godot).
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GODOT_DIR="$ROOT/godot"
GODOT_BIN="${GODOT:-godot}"
BUILD="$GODOT_DIR/build"
RELEASE="$BUILD/release"
NAME="calipso-mocap"
DECORS=(capitoline-courtyard small-garden reading-room pantheon-interior apartment-07)

declare -A PRESET=([linux]="Linux" [windows]="Windows" [macos]="macOS")
declare -A OUTPUT=([linux]="$NAME.x86_64" [windows]="$NAME.exe" [macos]="$NAME.zip")
declare -A LABEL=([linux]="Linux x86_64" [windows]="Windows x86_64" [macos]="macOS, Intel et Apple Silicon")

platforms=("$@")
((${#platforms[@]})) || platforms=(linux windows macos)
for p in "${platforms[@]}"; do
  [[ -n "${PRESET[$p]:-}" ]] || { echo "plateforme inconnue : $p (linux, windows, macos)" >&2; exit 2; }
done

version="$(sed -n 's/^config\/version="\(.*\)"$/\1/p' "$GODOT_DIR/project.godot")"
[[ -n "$version" ]] || { echo "version absente : application/config/version dans godot/project.godot" >&2; exit 1; }

missing=()
for d in "${DECORS[@]}"; do
  [[ -f "$GODOT_DIR/assets/decors/$d.sog" ]] || missing+=("$d")
done
if ((${#missing[@]})); then
  echo "décors absents : ${missing[*]} (lancer tools/sync_godot_assets.sh)" >&2
  exit 1
fi
if [[ -f "$GODOT_DIR/assets/musique/aist_waack.ogg" ]]; then
  echo "[info] musique AIST incluse"
else
  echo "[info] musique AIST absente : rythme original seul en mode rave (tools/boucle_aist.py)"
fi

# Repository URL for LISEZMOI.txt, when a GitHub remote exists.
repo_url="$(git -C "$ROOT" remote get-url origin 2>/dev/null \
  | sed -E 's#^git@github\.com:#https://github.com/#; s#\.git$##' || true)"
sources="docs/sources.md du dépôt${repo_url:+ ($repo_url)}"

# Usage notes shipped in each archive.
write_readme() {
  local platform="$1" out="$2"
  {
    echo "CALIPSO - mocap dans un décor en gaussian splatting"
    echo "Version $version, ${LABEL[$platform]}"
    echo
    case "$platform" in
      linux)
        echo "Lancer : ./$NAME.x86_64 (garder $NAME.pck dans le même dossier)."
        echo "Conseillé : carte graphique dédiée compatible Vulkan, 8 Go de mémoire"
        echo "vidéo, 16 Go de RAM (décors de 4 à 5,7 millions de gaussiennes)." ;;
      windows)
        echo "Lancer : $NAME.exe (garder $NAME.pck dans le même dossier)."
        echo "Application non signée : si SmartScreen bloque le lancement,"
        echo "« Informations complémentaires », puis « Exécuter quand même »."
        echo "Conseillé : carte graphique dédiée compatible Vulkan, 8 Go de mémoire"
        echo "vidéo, 16 Go de RAM (décors de 4 à 5,7 millions de gaussiennes)." ;;
      macos)
        echo "Lancer : $NAME.app."
        echo "Application signée ad hoc, non notariée : au premier lancement, macOS"
        echo "la bloque. Réglages Système > Confidentialité et sécurité > « Ouvrir quand"
        echo "même », ou dans le Terminal, depuis ce dossier :"
        echo "  xattr -dr com.apple.quarantine $NAME.app"
        echo
        echo "Version à l'essai. Sur Apple Silicon, processeur et GPU partagent la"
        echo "mémoire : de l'ordre de 6 à 12 Go pour un décor de 5 millions de"
        echo "gaussiennes ; ralentissement très important mesuré sur M2. Partir du"
        echo "Jardin, sans plein écran :"
        echo "  ./$NAME.app/Contents/MacOS/* -- --decor=2" ;;
    esac
    echo
    echo "Caméra en orbite autour du mannequin au lancement (O : vol libre ou orbite)."
    echo "Touches : Espace lecture/pause · 1 à 5 décors · T prise suivante · R rave ·"
    echo "M son · P ou F11 plein écran. Options de lancement (après « -- ») et gestes :"
    echo "godot/README.md du dépôt."
    echo "Sources et licences (décors CC BY 4.0, captures, musique) : $sources."
  } > "$out"
}

mkdir -p "$RELEASE"
for p in "${platforms[@]}"; do
  out="$BUILD/$p"
  archive_dir="$NAME-$version-$p"
  stage="$RELEASE/.stage/$archive_dir"
  rm -rf "$out" "$RELEASE/.stage"
  mkdir -p "$out" "$stage"

  echo "[export] ${PRESET[$p]} -> godot/build/$p/"
  "$GODOT_BIN" --headless --audio-driver Dummy --path "$GODOT_DIR" \
    --export-release "${PRESET[$p]}" "$out/${OUTPUT[$p]}"
  [[ -s "$out/${OUTPUT[$p]}" ]] || { echo "échec de l'export ${PRESET[$p]}" >&2; exit 1; }
  if [[ "$p" != macos && ! -s "$out/$NAME.pck" ]]; then
    echo "échec de l'export ${PRESET[$p]} : $NAME.pck absent" >&2
    exit 1
  fi

  write_readme "$p" "$stage/LISEZMOI.txt"
  case "$p" in
    linux)
      cp -p "$out/$NAME.x86_64" "$out/$NAME.pck" "$stage/"
      chmod +x "$stage/$NAME.x86_64"
      archive="$RELEASE/$archive_dir.tar.gz"
      rm -f "$archive"
      tar -C "$RELEASE/.stage" -czf "$archive" "$archive_dir" ;;
    windows)
      cp -p "$out/$NAME.exe" "$out/$NAME.pck" "$stage/"
      archive="$RELEASE/$archive_dir.zip"
      rm -f "$archive"
      (cd "$RELEASE/.stage" && zip -qr "$archive" "$archive_dir") ;;
    macos)
      # Godot's zip already holds the signed .app, named after config/name: extract
      # it as is (permissions and symlinks kept), give the bundle the short name
      # (the signature seals Contents/, not the bundle name), add the notes, zip again.
      (cd "$stage" && unzip -q "$out/$NAME.zip")
      apps=("$stage"/*.app)
      [[ ${#apps[@]} -eq 1 && -d "${apps[0]}" ]] || { echo "bundle .app introuvable dans $out/$NAME.zip" >&2; exit 1; }
      [[ "${apps[0]}" == "$stage/$NAME.app" ]] || mv "${apps[0]}" "$stage/$NAME.app"
      archive="$RELEASE/$archive_dir.zip"
      rm -f "$archive"
      (cd "$RELEASE/.stage" && zip -qry "$archive" "$archive_dir") ;;
  esac
  rm -rf "$RELEASE/.stage"
  echo "[ok]     $(du -h "$archive" | cut -f1)  godot/build/release/$(basename "$archive")"
done

# Checksums of every archive of this version present in the release directory.
(
  cd "$RELEASE"
  shopt -s nullglob
  files=("$NAME-$version"-*.tar.gz "$NAME-$version"-*.zip)
  sha256sum "${files[@]}" > "SHA256SUMS-$version.txt"
)
echo "[ok]     godot/build/release/SHA256SUMS-$version.txt"
