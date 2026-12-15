#!/usr/bin/env bash
# Export the Godot application for Linux, Windows and macOS, in two variants,
# then package each build as a release archive (published by
# tools/publish_release.sh).
#
# Usage: tools/export_godot.sh [linux] [windows] [macos] [light] [full]
#        (no platform: all three; no variant: both)
#
#   variants  light  "basse" and "moyenne" quality levels: decimated copies, and
#                    the originals of the decors without copies (Jardin);
#                    presets "<Platform> light", about half the weight of full
#             full   the three levels, original decors included (presets
#                    "Linux", "Windows", "macOS")
#   godot/build/<platform>/, <platform>-light/   raw export (godot/export_presets.cfg)
#   godot/build/release/calipso-mocap-<version>-<platform>-<variant>.<ext>
#     linux    .tar.gz  calipso-mocap.x86_64 + calipso-mocap.pck
#     windows  .zip     calipso-mocap.exe + calipso-mocap.pck
#     macos    .zip     calipso-mocap.app (universal x86_64 + arm64, built-in ad-hoc
#                       signature, not notarized)
#     each archive also holds LISEZMOI.txt (how to launch, variant, sources)
#   godot/build/release/SHA256SUMS-<version>.txt
# Each PCK is checked: original decors absent from light, present in full.
#
# Version: application/config/version in godot/project.godot.
# Requirements: Godot 4.8 and its export templates; the five .sog scenes in
# godot/assets/decors/ and their decimated copies for the "basse" and "moyenne"
# quality levels in godot/assets/decors/<level>/, up to date with the originals
# (tools/sync_godot_assets.sh, checked here). The AIST music is exported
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

platforms=()
variants=()
for a in "$@"; do
  case "$a" in
    linux|windows|macos) platforms+=("$a") ;;
    light|full) variants+=("$a") ;;
    *) echo "argument inconnu : $a (linux, windows, macos, light, full)" >&2; exit 2 ;;
  esac
done
((${#platforms[@]})) || platforms=(linux windows macos)
((${#variants[@]})) || variants=(light full)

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
# Quality levels: every decimated copy present and built from the current originals.
"$ROOT/tools/sync_godot_assets.sh" --check-levels
if [[ -f "$GODOT_DIR/assets/musique/aist_waack.ogg" ]]; then
  echo "[info] musique AIST incluse"
else
  echo "[info] musique AIST absente : rythme original seul en mode rave (tools/boucle_aist.py)"
fi

# Repository URL for LISEZMOI.txt, when a GitHub remote exists.
repo_url="$(git -C "$ROOT" remote get-url origin 2>/dev/null \
  | sed -E 's#^git@github\.com:#https://github.com/#; s#\.git$##' || true)"
sources="docs/sources.md du dépôt${repo_url:+ ($repo_url)}"

# Decors with decimated copies: their original is left out of the light variant.
reduced=()
for d in "${DECORS[@]}"; do
  [[ -f "$GODOT_DIR/assets/decors/basse/$d.sog" ]] && reduced+=("$d")
done

# Paths of the files held by a Godot 4 PCK (format 2 to 4), one per line; for
# macOS, the PCK inside the exported zip.
pck_paths() {
  python3 -I - "$1" <<'EOF'
import struct, sys, zipfile
path = sys.argv[1]
if path.endswith(".zip"):
    z = zipfile.ZipFile(path)
    f = z.open(next(n for n in z.namelist() if n.endswith(".pck")))
else:
    f = open(path, "rb")
assert f.read(4) == b"GDPC", "PCK illisible"
version = struct.unpack("<I", f.read(4))[0]
f.read(16)
f.read(8)  # file base
if version >= 3:
    f.seek(struct.unpack("<Q", f.read(8))[0])
else:
    f.read(64)
for _ in range(struct.unpack("<I", f.read(4))[0]):
    n = struct.unpack("<I", f.read(4))[0]
    print(f.read(n).rstrip(b"\0").decode().removeprefix("res://"))
    f.read(16 + 16 + 4)
EOF
}

# Usage notes shipped in each archive.
write_readme() {
  local platform="$1" variant="$2" out="$3"
  {
    echo "CALIPSO - mocap dans un décor en gaussian splatting"
    echo "Version $version, ${LABEL[$platform]}, $variant"
    echo
    if [[ "$variant" == light ]]; then
      echo "Version light : qualités basse et moyenne (décors réduits à 1 et 2,5 millions"
      echo "de gaussiennes). La qualité haute (décors d'origine, 8 Go de mémoire vidéo)"
      echo "est dans la version full, sur la même page de téléchargement."
    else
      echo "Version full : qualités basse, moyenne et haute (décors d'origine, 4 à 5,7"
      echo "millions de gaussiennes). Pour une machine modeste, la version light suffit."
    fi
    echo
    case "$platform" in
      linux)
        echo "Lancer : ./$NAME.x86_64 (garder $NAME.pck dans le même dossier)."
        echo "Minimum : carte graphique compatible Vulkan, 2 Go de mémoire vidéo, 8 Go de RAM."
        echo "Casque VR : démarrer SteamVR (HTC Vive, Valve Index) ou le runtime OpenXR du"
        echo "casque, puis bouton « VR » (touche V), ou : ./$NAME.x86_64 --xr-mode on" ;;
      windows)
        echo "Lancer : $NAME.exe (garder $NAME.pck dans le même dossier)."
        echo "Application non signée : si SmartScreen bloque le lancement,"
        echo "« Informations complémentaires », puis « Exécuter quand même »."
        echo "Minimum : carte graphique compatible Vulkan, 2 Go de mémoire vidéo, 8 Go de RAM."
        echo "Ordinateur portable : brancher sur secteur ; si l'image reste lente,"
        echo "vérifier que l'application utilise la carte dédiée (Paramètres > Système >"
        echo "Affichage > Graphiques > $NAME.exe > Hautes performances)."
        echo "Casque VR : démarrer SteamVR (HTC Vive, Valve Index) ou le runtime OpenXR du"
        echo "casque (Quest : Link), puis bouton « VR » (touche V), ou : $NAME.exe --xr-mode on" ;;
      macos)
        echo "Lancer : $NAME.app."
        echo "Application signée ad hoc, non notariée : au premier lancement, macOS"
        echo "la bloque. Réglages Système > Confidentialité et sécurité > « Ouvrir quand"
        echo "même », ou dans le Terminal, depuis ce dossier :"
        echo "  xattr -dr com.apple.quarantine $NAME.app"
        echo
        echo "Version à l'essai. Sur Apple Silicon, processeur et GPU partagent la"
        echo "mémoire : la qualité automatique reste en « Qualité basse » (décors"
        echo "réduits à 1 million de gaussiennes). La qualité haute (décors d'origine,"
        echo "4 à 5,7 millions) dépasse la mémoire de nombreux Mac." ;;
    esac
    echo
    echo "Qualité (menu en haut à gauche) : automatique par défaut. Départ en qualité"
    echo "basse, puis niveau ajusté à la machine d'après la fluidité mesurée et retenu"
    echo "pour les lancements suivants. Basse : 2 Go de mémoire vidéo, 8 Go de RAM ;"
    echo "moyenne : 4 Go ; haute (décors d'origine, version full) : 8 Go, à choisir"
    echo "dans le menu."
    echo
    echo "Caméra en orbite autour du mannequin au lancement (O : vol libre ou orbite)."
    if [[ "$platform" != macos ]]; then
      echo "Dans le casque : pavé gauche pour marcher, bord du pavé droit pour tourner,"
      echo "gâchette droite lecture/pause, poignée droite prise suivante, poignée gauche"
      echo "décor suivant, gâchette gauche rave, menu pour revenir devant le mannequin."
    fi
    echo "Touches : Espace lecture/pause · 1 à 5 décors · T prise suivante · R rave ·"
    echo "M son · P ou F11 plein écran. Options de lancement (après « -- ») et gestes :"
    echo "godot/README.md du dépôt."
    echo "Sources et licences (décors CC BY 4.0, captures, musique) : $sources."
  } > "$out"
}

mkdir -p "$RELEASE"
for p in "${platforms[@]}"; do
for variant in "${variants[@]}"; do
  if [[ "$variant" == full ]]; then preset="${PRESET[$p]}"; out="$BUILD/$p"
  else preset="${PRESET[$p]} light"; out="$BUILD/$p-light"; fi
  archive_dir="$NAME-$version-$p-$variant"
  stage="$RELEASE/.stage/$archive_dir"
  rm -rf "$out" "$RELEASE/.stage"
  mkdir -p "$out" "$stage"

  echo "[export] $preset -> godot/build/$(basename "$out")/"
  "$GODOT_BIN" --headless --audio-driver Dummy --path "$GODOT_DIR" \
    --export-release "$preset" "$out/${OUTPUT[$p]}"
  [[ -s "$out/${OUTPUT[$p]}" ]] || { echo "échec de l'export $preset" >&2; exit 1; }
  pck="$out/$NAME.pck"
  [[ "$p" == macos ]] && pck="$out/$NAME.zip"
  if [[ "$p" != macos && ! -s "$pck" ]]; then
    echo "échec de l'export $preset : $NAME.pck absent" >&2
    exit 1
  fi
  # Content of the variant: originals of the reduced decors left out of light
  # (presets "<Platform> light", exclude_filter), kept in full; copies in both.
  paths="$(pck_paths "$pck")"
  for d in "${reduced[@]}"; do
    has_original=0; grep -qxF "assets/decors/$d.sog" <<< "$paths" && has_original=1
    if [[ "$variant" == light && $has_original -eq 1 ]] || [[ "$variant" == full && $has_original -eq 0 ]]; then
      echo "export $preset : décor d'origine $d $([[ $has_original -eq 1 ]] && echo présent || echo absent)" \
        "(exclude_filter de godot/export_presets.cfg)" >&2
      exit 1
    fi
    for level in basse moyenne; do
      grep -qxF "assets/decors/$level/$d.sog" <<< "$paths" \
        || { echo "export $preset : copie $level/$d.sog absente" >&2; exit 1; }
    done
  done

  write_readme "$p" "$variant" "$stage/LISEZMOI.txt"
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
done

# Checksums of every archive of this version present in the release directory.
(
  cd "$RELEASE"
  shopt -s nullglob
  files=("$NAME-$version"-*.tar.gz "$NAME-$version"-*.zip)
  sha256sum "${files[@]}" > "SHA256SUMS-$version.txt"
)
echo "[ok]     godot/build/release/SHA256SUMS-$version.txt"
