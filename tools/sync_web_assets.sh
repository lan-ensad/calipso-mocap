#!/usr/bin/env bash
# Synchronisation des fichiers publiés par la version web (web/assets/), seul
# dossier servi par GitHub Pages. Idempotent : relancer après toute mise à jour
# des alignements (assets/splats/*.align.json), des mannequins ou des décors.
#
#   assets/splats/<nom>.align.json   -> web/assets/splats/<nom>.align.json   (copie si différent)
#   assets/mannequins/mpfb_*.glb     -> web/assets/mannequins/               (copie si différent)
#   data/splats/<id>_small-garden/   -> web/assets/decors/small-garden/      (SOG simple, copie)
#   data/splats/<id>_<nom>/meta.json -> web/assets/decors/<nom>/lod-meta.json (LOD en flux, construit)
#
# LOD en flux (splat-transform) : niveau 0 = données d'origine, puis LOD_LEVELS-1
# décimations successives de 50 %, blocs de LOD_CHUNK k gaussiennes (128 k : moins
# de données reçues et pics plus courts sur mobile, voir docs/tests/sonde-web-playcanvas).
# LOD_SH : bande d'harmoniques sphériques maximale gardée par niveau, du plus fin au
# plus grossier (le dernier chiffre se répète) ; 3 = toutes (défaut), 0 = couleur seule.
# Un fichier lod-build.json garde ces réglages et l'empreinte de la source : un décor
# déjà construit avec les mêmes réglages est ignoré.
# Réglage retenu (11/12/2026) : 6 niveaux, blocs de 128 k, SH complètes, soit 576 Mo publiés
# (web/ entier). LOD_SH=0 économiserait 96 Mo, mais la couleur s'écarte nettement de
# l'original (PSNR 26 à 29 dB à la caméra auteur, reflets et teinte perdus).
# Durée d'une construction : 2 à 6 min par décor de 4 à 5,7 M (RTX 3080, machine chargée),
# 3,7 Go de RAM au plus, PLY intermédiaires (≈ 2,5 Go) dans un dossier temporaire
# supprimé à la fin.
#
# Usage : tools/sync_web_assets.sh [--no-lod] [--force] [nom ...]
#   --no-lod  copier alignements, mannequins et Small Garden sans construire de LOD ;
#   --force   reconstruire les LOD même si lod-build.json correspond ;
#   nom ...   limiter aux décors cités (tous par défaut).
# Variables : LOD_LEVELS (6), LOD_CHUNK (128), LOD_SH (3), TMPDIR.
# Outil requis : splat-transform (npm @playcanvas/splat-transform, testé en v3.13.1).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WEB="$ROOT/web/assets"
LOD_LEVELS="${LOD_LEVELS:-6}"
LOD_CHUNK="${LOD_CHUNK:-128}"
LOD_SH="${LOD_SH:-3}"
# Décors gardés en SOG simple (petits : chargement en un bloc, pas de LOD).
SIMPLE=" small-garden "
# Taille maximale d'un fichier accepté par GitHub (100 Mo).
MAX_FILE_MB=100

build_lod=1
force=0
only=()
for arg in "$@"; do
  case "$arg" in
    --no-lod) build_lod=0 ;;
    --force) force=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) only+=("$arg") ;;
  esac
done
wanted() { [[ ${#only[@]} -eq 0 || " ${only[*]} " == *" $1 "* ]]; }
# Dossiers temporaires supprimés à la sortie, même en cas d'interruption.
CLEAN=()
trap 'rm -rf "${CLEAN[@]}"' EXIT

# splat-transform sans les avertissements répétés de Dawn sur les limites WebGPU.
st() {
  splat-transform "$@" 2> >(grep -v '^Warning: maxDynamic' >&2)
}

# Copier un fichier seulement s'il diffère (horodatage de la cible conservé sinon).
sync_file() {
  local src="$1" dst="$2"
  if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then return 1; fi
  mkdir -p "$(dirname "$dst")"
  cp "$src" "$dst"
}

# --- Alignements -------------------------------------------------------------------------
n=0
for src in "$ROOT"/assets/splats/*.align.json; do
  if sync_file "$src" "$WEB/splats/$(basename "$src")"; then echo "[copie] splats/$(basename "$src")"; n=$((n + 1)); fi
done
echo "[align] $n fichier(s) d'alignement mis à jour"

# --- Mannequins --------------------------------------------------------------------------
for src in "$ROOT"/assets/mannequins/mpfb_*.glb; do
  if sync_file "$src" "$WEB/mannequins/$(basename "$src")"; then echo "[copie] mannequins/$(basename "$src")"; fi
done

# --- Décors ------------------------------------------------------------------------------
# Paramètres de construction écrits dans lod-build.json (comparés à chaque lancement).
lod_params() {
  local src="$1"
  python3 -I - "$src" "$LOD_LEVELS" "$LOD_CHUNK" "$LOD_SH" "$(splat-transform --version 2>&1 | head -1)" <<'EOF'
import hashlib, json, sys
src, levels, chunk, sh, version = sys.argv[1:6]
sh = [int(x) for x in sh.split(",")]
levels = int(levels)
sh = (sh + [sh[-1]] * levels)[:levels]
print(json.dumps({
    "source_meta_sha256": hashlib.sha256(open(src, "rb").read()).hexdigest(),
    "niveaux": levels,
    "decimation": "50 % par niveau (-d 50%)",
    "blocs_k": int(chunk),
    "sh_max_par_niveau": sh,
    "outil": version.split(" (")[0],
}, ensure_ascii=False, indent=1))
EOF
}

build_one_lod() {
  local name="$1" src="$2" out="$3" params="$4"
  local work tmp_out levels=$LOD_LEVELS
  work="$(mktemp -d "${TMPDIR:-/tmp}/lod-$name.XXXXXX")"
  tmp_out="$out.partiel"
  CLEAN+=("$work" "$tmp_out")
  rm -rf "$tmp_out"
  echo "[lod]  $name : niveau 0 (données d'origine) -> PLY"
  st -q -w --no-tty "$src" "$work/L0.ply"
  local prev="$work/L0.ply" i
  for ((i = 1; i < levels; i++)); do
    echo "[lod]  $name : niveau $i (décimation 50 %)"
    st -q -w --no-tty "$prev" -d 50% "$work/L$i.ply"
    prev="$work/L$i.ply"
  done
  # Bande SH maximale par niveau : -H n n'est ajouté que si n < 3.
  local args=() sh_list
  IFS=',' read -r -a sh_list <<< "$LOD_SH"
  for ((i = 0; i < levels; i++)); do
    local sh="${sh_list[$((i < ${#sh_list[@]} ? i : ${#sh_list[@]} - 1))]}"
    args+=("$work/L$i.ply")
    [[ "$sh" -lt 3 ]] && args+=(-H "$sh")
    args+=(-l "$i")
  done
  echo "[lod]  $name : assemblage (blocs de ${LOD_CHUNK} k, SH $LOD_SH)"
  mkdir -p "$tmp_out"
  st -q -w --no-tty --lod-chunk-count "$LOD_CHUNK" "${args[@]}" "$tmp_out/lod-meta.json"
  printf '%s\n' "$params" > "$tmp_out/lod-build.json"
  rm -rf "$out"
  mv "$tmp_out" "$out"
  rm -rf "$work"
}

for dir in "$ROOT"/data/splats/*/; do
  dir="${dir%/}"
  [[ -f "$dir/meta.json" ]] || continue
  name="$(basename "$dir")"; name="${name#*_}"   # retirer l'identifiant superspl.at
  wanted "$name" || continue
  out="$WEB/decors/$name"
  if [[ "$SIMPLE" == *" $name "* ]]; then
    # SOG simple : meta.json et ses images WebP, copiés tels quels.
    c=0
    for f in "$dir"/meta.json "$dir"/*.webp; do
      if sync_file "$f" "$out/$(basename "$f")"; then c=$((c + 1)); fi
    done
    echo "[sog]  $name : $c fichier(s) copié(s)"
    continue
  fi
  command -v splat-transform >/dev/null || { echo "splat-transform introuvable (npm i -g @playcanvas/splat-transform)" >&2; exit 1; }
  params="$(lod_params "$dir/meta.json")"
  if [[ $force -eq 0 && -f "$out/lod-build.json" && -f "$out/lod-meta.json" ]] \
     && [[ "$(cat "$out/lod-build.json")" == "$params" ]]; then
    echo "[ok]   $name : LOD à jour"
    continue
  fi
  if [[ $build_lod -eq 0 ]]; then
    echo "[à faire] $name : LOD absent ou périmé (relancer sans --no-lod)"
    continue
  fi
  t0=$SECONDS
  build_one_lod "$name" "$dir/meta.json" "$out" "$params"
  echo "[lod]  $name : $(du -s --si --apparent-size "$out" | cut -f1) en $((SECONDS - t0)) s"
done

# --- Bilan -------------------------------------------------------------------------------
big="$(find "$ROOT/web" -path "$ROOT/web/node_modules" -prune -o -type f -size +${MAX_FILE_MB}M -print)"
if [[ -n "$big" ]]; then
  echo "ERREUR : fichier(s) de plus de ${MAX_FILE_MB} Mo, refusés par GitHub :" >&2
  echo "$big" >&2
  exit 1
fi
echo "--- poids publié (web/ hors node_modules et assets-test) ---"
du -s --si --apparent-size "$WEB"/decors/* "$WEB"/mannequins "$WEB"/splats "$ROOT/web/lib" 2>/dev/null
du -s --si --apparent-size --exclude=node_modules --exclude=assets-test "$ROOT/web" | sed 's/\t.*/\ttotal web\//'
