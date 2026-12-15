#!/usr/bin/env bash
# Publish the archives built by tools/export_godot.sh as a GitHub release.
#
# Usage: tools/publish_release.sh [--draft]
#
#   tag     v<version> (application/config/version in godot/project.godot), created
#           by gh on the remote, on the commit of HEAD (which must be pushed)
#   assets  godot/build/release/calipso-mocap-<version>-{linux.tar.gz,windows.zip,macos.zip}
#           and SHA256SUMS-<version>.txt
#   notes   download table, how to launch, unsigned applications, sources
#
# The README links to releases/latest: a draft is not "latest" until published
# (gh release edit v<version> --draft=false, or on GitHub).
# Requirements: gh authenticated (gh auth login), GitHub remote "origin".
set -euo pipefail
# -h, --help: print the header comment above (without the '#') and exit.
for a in "$@"; do case "$a" in -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;; esac; done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RELEASE="$ROOT/godot/build/release"
NAME="calipso-mocap"

draft=()
for arg in "$@"; do
  case "$arg" in
    --draft) draft=(--draft) ;;
    *) echo "option inconnue : $arg" >&2; exit 2 ;;
  esac
done

cd "$ROOT"
version="$(sed -n 's/^config\/version="\(.*\)"$/\1/p' godot/project.godot)"
[[ -n "$version" ]] || { echo "version absente : application/config/version dans godot/project.godot" >&2; exit 1; }
tag="v$version"

command -v gh > /dev/null || { echo "gh absent : https://cli.github.com/" >&2; exit 1; }
gh auth status > /dev/null 2>&1 || { echo "gh non authentifié : gh auth login" >&2; exit 1; }
git remote get-url origin > /dev/null 2>&1 || { echo "aucun dépôt distant « origin »" >&2; exit 1; }

assets=(
  "$RELEASE/$NAME-$version-linux.tar.gz"
  "$RELEASE/$NAME-$version-windows.zip"
  "$RELEASE/$NAME-$version-macos.zip"
  "$RELEASE/SHA256SUMS-$version.txt"
)
for f in "${assets[@]}"; do
  [[ -f "$f" ]] || { echo "archive absente : ${f#"$ROOT"/} (tools/export_godot.sh)" >&2; exit 1; }
done
(cd "$RELEASE" && sha256sum --quiet -c "SHA256SUMS-$version.txt") \
  || { echo "sommes de contrôle invalides : relancer tools/export_godot.sh" >&2; exit 1; }

if gh release view "$tag" > /dev/null 2>&1; then
  echo "release $tag déjà publiée : changer config/version dans godot/project.godot" >&2
  exit 1
fi

git fetch --quiet origin
commit="$(git rev-parse HEAD)"
[[ -n "$(git branch -r --contains "$commit")" ]] \
  || { echo "commit $commit absent du dépôt distant : git push d'abord" >&2; exit 1; }
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "[attention] modifications non validées : les archives peuvent différer du commit $commit" >&2
fi

repo_url="$(gh repo view --json url --jq .url)"
pages_url="$(gh api "repos/{owner}/{repo}/pages" --jq .html_url 2> /dev/null || true)"

notes="$(mktemp)"
trap 'rm -f "$notes"' EXIT
{
  echo "Mannequin animé par motion capture dans cinq décors en gaussian splatting :"
  echo "application desktop (Godot 4.8)."
  if [[ -n "$pages_url" ]]; then
    echo "Expérience web, sans installation : $pages_url"
  fi
  echo
  echo "## Télécharger"
  echo
  echo "| Système | Archive | Lancer |"
  echo "|---|---|---|"
  echo "| Linux x86_64 | \`$NAME-$version-linux.tar.gz\` | extraire, puis \`./$NAME.x86_64\` |"
  echo "| Windows x86_64 | \`$NAME-$version-windows.zip\` | extraire, puis \`$NAME.exe\` |"
  echo "| macOS, à l'essai | \`$NAME-$version-macos.zip\` | extraire, puis ouvrir \`$NAME.app\` |"
  echo
  echo "Garder le fichier \`.pck\` à côté de l'exécutable (Linux, Windows)."
  echo
  echo "> [!WARNING]"
  echo "> **Application gourmande** : décors de 4 à 5,7 millions de gaussiennes, rendus"
  echo "> par compute shaders. Conseillé (Linux, Windows) : carte graphique dédiée"
  echo "> compatible Vulkan, 8 Go de mémoire vidéo, 16 Go de RAM."
  echo "> **macOS à l'essai** : sur Apple Silicon, mémoire partagée entre processeur et"
  echo "> GPU (de l'ordre de 6 à 12 Go pour un décor de 5 M) ; ralentissement très"
  echo "> important mesuré sur M2. Partir du Jardin, sans plein écran :"
  echo "> \`./$NAME.app/Contents/MacOS/* -- --decor=2\`."
  echo ">"
  echo "> Mesures et détail : [README › Télécharger]($repo_url/blob/$tag/README.md#télécharger)."
  echo
  echo "## Applications non signées"
  echo
  echo "- **Windows** : si SmartScreen bloque le lancement, « Informations"
  echo "  complémentaires », puis « Exécuter quand même »."
  echo "- **macOS** : signature ad hoc, sans notarisation. Au premier lancement,"
  echo "  Réglages Système › Confidentialité et sécurité › « Ouvrir quand même », ou :"
  echo "  \`xattr -dr com.apple.quarantine $NAME.app\`."
  echo
  echo "Mode d'emploi dans chaque archive (\`LISEZMOI.txt\`), commandes et options :"
  echo "[godot/README.md]($repo_url/blob/$tag/godot/README.md)."
  echo "Sources et licences (décors CC BY 4.0, captures, musique) :"
  echo "[docs/sources.md]($repo_url/blob/$tag/docs/sources.md)."
  echo "Sommes de contrôle : \`SHA256SUMS-$version.txt\`."
} > "$notes"

gh release create "$tag" "${assets[@]}" \
  --target "$commit" \
  --title "CALIPSO mocap $version" \
  --notes-file "$notes" \
  ${draft[@]+"${draft[@]}"}
