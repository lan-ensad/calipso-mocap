# Habillage du mannequin : combinaison intégrale et textures simples

Test du 13 décembre 2026. Demande : habiller le mannequin avec les bibliothèques MPFB, une tenue intégrale de type lycra, puis des textures simples (tenue, peau visible, yeux).

Travail mené **sur copies** (mannequin, fichiers d'animation, GLB, `web/`, `godot/`), puis intégré dans les fichiers réels le 13/12 à 11:00, après l'affinage de trial1 et trial2 ([note](../affinage-prises/README.md)) : commandes en fin de note, écart des articulations de 0 mm sur les quatre prises, web et Godot vérifiés sans erreur. Mannequin nu conservé dans `blender/mannequin_nu.blend`.

## Résultat

- Tenue : **MC-SkinSuit 2022** de MatCreator, combinaison moulante du col montant aux poignets, pieds compris (chaussons), licence **CC0**, pack officiel MakeHuman `suits02`.
- Peau `young_caucasian_male` et yeux `low-poly` + iris `brown` du pack officiel `makehuman_system_assets` (CC0). Parties visibles : tête, cou au-dessus du col, mains.
- Squelette, noms d'os, rest pose : inchangés. Écart des articulations entre GLB nu et GLB habillé : **0 mm** sur toutes les keyframes des quatre prises, bind matrices identiques.
- GLB de **1,57 à 2,03 Mo** (limite fixée : 3 Mo) : 18 490 vertices, 3 matériaux, 4 textures JPEG (187 Ko en tout).
- Web (WebGPU et WebGL2) et Godot : mode normal, exposition/teinte et rave, ombre sur le décor, sol et clic, sans erreur ni écart d'images par seconde mesurable. Trois corrections : JPEG sans profil ICC (refusés par Godot 4.8) ; textures des prises secondaires libérées, sur le web comme dans Godot (66 à 67 Mo de mémoire graphique en trop) ; textures compressées pour le GPU dans Godot (étape d'intégration).
- Traversées de peau : au bord des manches seulement, poignets très fléchis, 11 vertices au plus, 6 mm au plus, sur 2 % des images de la prise waack.

![Rest pose : face, profil, dos, tête, col](blender_repos.jpg)

## Choix de la tenue

Recherche dans les packs officiels de files.makehumancommunity.org (liste : static.makehumancommunity.org/assets/assetpacks.html). Le pack système ne contient aucune tenue intégrale : jeans et t-shirts, costumes, bleu de travail, ensemble de sport féminin en deux pièces (brassière et legging), chapeaux, chaussures. Les combinaisons se trouvent dans `suits02` (CC0) et `suits03` (CC-BY).

| Candidate | Pack, licence | Vertices | Écartée parce que |
|---|---|---|---|
| **matcreator_mc-skinsuit_2022** | suits02, CC0 | 9 848 | **retenue** : unisexe, dérivée du helper « tights » du base mesh, très près de la peau (z_depth 5), du cou aux pieds |
| matcreator_mc-bodysuit-2021 | suits02, CC0 | 27 871 | même forme, 2,8 fois plus lourde, étiquetée homme, texture pailletée |
| culturalibre_hero_suit_1 / 2 / 3 | suits02, CC0 | 5 652 à 7 724 | couleurs imposées (rouge, noir et rouge), ancien format, hero_suit_2 sans manches |
| joachip_cyborg_suit, green_tomato_rei_ayanami, slayer227_spider-gwen | suits02, CC0 | – | costumes à motifs ou à pièces d'armure, coupe féminine pour deux d'entre eux |
| tiomegamanx_skintight_body_suit_female, punkduck_wetsuit, punkduck_triathlon_suit_female | suits03, CC-BY | – | coupe féminine ou combinaison épaisse ; licence avec attribution alors qu'une CC0 convient (pack non téléchargé) |

Fiche de la tenue retenue (métadonnées du pack) : auteur MatCreator, licence CC0, source http://www.makehumancommunity.org/node/2991 (page aujourd'hui en erreur 404, pack toujours servi). Pack : https://files.makehumancommunity.org/asset_packs/suits02/suits02_cc0.zip, 192 511 027 octets. Pack système : https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip, 280 737 770 octets, CC0 (Data Collection AB, Joel Palmius, Jonas Hauquier).

Téléchargement : `tools/fetch_data.sh mpfb` (idempotent), zips dans `data/mpfb/zips/`, un dossier extrait par pack (`data/mpfb/makehuman_system_assets/`, `data/mpfb/suits02/`), hors Git (`data/` ignoré). Place occupée : 452 Mo de zips, 501 Mo extraits.

## Construction (`retarget/build_mannequin.py`)

Nouvelles options : `--tenue <dossier clothes/>`, `--peau <dossier skins/>`, `--yeux <matériau eyes/materials/>`, `--couleur-tenue` (défaut `#3c4a5e`, bleu ardoise), `--texture` (défaut 1024 px), `--data` (défaut `data/mpfb`). Sans ces options, le fichier produit est **identique** au mannequin actuel (vertices, weights, vertex groups, modifiers, matériau, os, action « amplitudes » comparés).

Étapes, toutes par l'API MPFB 2.0.18 :

1. Humain par défaut et squelette `game_engine` (53 os), comme avant.
2. Tenue chargée par `HumanService.add_mhclo_asset` **avant** tout masquage : l'ajustement des `.mhclo` lit les numéros de vertices du base mesh complet, helpers compris. Weights interpolés depuis le corps par MPFB.
3. Groupe de suppression du vêtement (5 840 vertices du corps) retiré du masque « Hide helpers » : un seul masque, comme avant (`body_eyes`), sans les faces couvertes.
4. Yeux `low-poly` (96 vertices, skinnés sur `head`) au lieu des globes helper gris.
5. Tenue et yeux réunis dans l'objet `mannequin` (`bpy.ops.object.join`) : mêmes objets, même collection, mêmes modifiers. Les fichiers d'animation, qui lient `mannequin.blend` par override, prennent le nouveau mesh sans retouche (vérifié par l'export des quatre prises depuis leurs copies).
6. Limitation à 4 influences et normalisation sur le mesh entier (1 580 weights retirés, 1 004 auparavant).

Mannequin.blend : 3,1 Mo (1,9 Mo nu), construction en 4 s.

![Poses extrêmes de l'action « amplitudes »](blender_amplitudes.jpg)

## Textures

Principled BSDF et textures image seulement, exportées telles quelles en glTF :

| Matériau | Texture | Taille | Réglages |
|---|---|---|---|
| mannequin_tenue | couleur unie, coutures plus sombres le long des bords de l'UV island (dos, côtés, épaules, poignets, col) | 1024 px, 25 Ko | roughness 0,45 (tissu synthétique un peu satiné), metallic 0 |
| mannequin_tenue | normal map : léger creux sur les mêmes coutures | 1024 px, 39 Ko | tangent space, convention glTF |
| mannequin_peau | peau du pack système, réduite de 2048 à 1024 px | 116 Ko | roughness 0,5 |
| mannequin_yeux | iris `brown`, réduit à 256 px | 7 Ko | roughness 0,15 |

Les textures d'origine de la combinaison (4096 px, motif d'écailles, 30 Mo) ne sont pas reprises : à 1024 px, leur motif devient du bruit. Les coutures sont tirées de la découpe du patron elle-même : l'UV island est rastérisée, la distance au bord donne la position de la couture.

JPEG écrits par Blender, puis segments APP1 à APP15 retirés : le décodeur JPEG de Godot 4.8 refuse le profil ICC (APP2) qu'ajoute Blender, et l'import du GLB perd alors toutes ses textures sans arrêter l'import. Sans profil, glTF suppose du sRGB, comme Blender. Les JPEG sont packed dans `mannequin.blend` ; l'exporter glTF en reprend les octets sans réencodage.

![Détail : peau au bord de la manche (waack, image 948) ; textures](details.jpg)

## Ambient occlusion (`retarget/occlusion_ambiante.py`)

Toutes les primitives du GLB entrent dans un seul ray casting : le col assombrit le cou, les manches les poignets, et la tenue reçoit l'ombre des bras. Médianes : peau 0,87, tenue 0,98, yeux 0,25 (face avant des yeux 0,62, sous les paupières). Sur le mannequin nu (une primitive), le GLB produit est identique à l'octet près.

## Prises

Trial2 (travail au sol) et waack (rave), rendus depuis les copies des fichiers d'animation :

![Prises trial2 et waack](blender_prises.jpg)

## Moteurs

Un seul nœud skinné `mannequin`, trois primitives (une par matériau) : le code des deux moteurs parcourait déjà tous les meshes et toutes les surfaces.

Web (`web/src/`, PlayCanvas 2.24.4) :

- ombre sur les gaussiennes (`OmbreSplat.attach`) : copie de chaque mesh instance, les trois parties projettent leur ombre ;
- exposition, teinte, rave (`Ambiance.attach`) : couleur de chaque matériau multipliée par l'étalonnage ; le shader standard multiplie couleur, texture et vertex color (ambient occlusion) ;
- normal map sans tangentes exportées : tangent space calculé par dérivées dans le shader ;
- **correction** (`main.js`) : chaque fichier de prise chargeait ses quatre textures, alors que seul le premier sert au rendu. Textures des fichiers suivants libérées dès leur chargement : 17 Mo de mémoire graphique au lieu de 67.

Godot (`godot/`, 4.8, Forward+) :

- import glTF : textures extraites à côté des GLB, vertex color en albedo, tangentes générées (`meshes/ensure_tangents`) ;
- sol et clic : `_prepare_skin_data` lit toutes les surfaces, hauteur en rest pose 1,663 m (1,659 m nu : chaussons sous la plante) ; clic par sphères sur les os, inchangé ; ombre en screen space et projecteurs de la rave : éclairage standard ;
- **correction** (`scripts/mannequin.gd`) : les scènes des prises supplémentaires, préchargées par `main.tscn`, sont libérées après lecture de leurs animations ;
- **à l'intégration** : textures extraites passées en compression GPU (S3TC/BPTC, normal map en RGTC). L'import headless les laisse en « Lossless », non compressées en mémoire graphique.

![Web : WebGPU et WebGL2, normal, trial2, rave, exposition et teinte](web_decors.jpg)

![Godot : avant et après, normal, trial2, rave, exposition et teinte](godot_decors.jpg)

## Mesures

RTX 3080 Laptop, machine partagée avec d'autres exports : écarts de quelques pour cent non significatifs.

| GLB | Avant (nu) | Après (habillé) |
|---|---|---|
| trial1 | 1 115 288 o | 1 566 452 o |
| trial2 | 1 115 564 o | 1 566 732 o |
| saut | 1 171 792 o | 1 622 880 o |
| waack | 1 577 436 o | 2 028 460 o |
| vertices exportés | 14 677 | 18 490 (peau 8 192, tenue 10 202, yeux 96) |
| matériaux, textures | 1, aucune | 3, 4 JPEG (187 Ko) |
| os, influences | 53, 4 au plus | 53, 4 au plus (aucun vertex au-delà) |
| articulations (`compare_joints.py`) | – | 0 mm sur 249, 249, 435 et 1 769 instants ; bind matrices identiques |

Web, Chromium headless, 960 × 540, vsync désactivée, médiane des fenêtres de 2 s, vue du mannequin, prise trial1 (rave : waack) :

| i/s | WebGL2 avant | WebGL2 après | WebGPU avant | WebGPU après |
|---|---|---|---|---|
| Petit jardin | 602 | 597 | 234 | 285 |
| Petit jardin, rave | 508 | 507 | 172 | 169 |
| Salle de lecture | 361 | 366 | 151 | 154 |
| Salle de lecture, rave | 288 | 283 | 127 | 123 |
| Mémoire graphique, jardin | 96 Mo | 113 Mo (162 sans correction) | 162 Mo | 180 Mo |

Godot, Forward+ Vulkan, 960 × 540, vsync désactivée, deux passages alternés par variante :

| | Avant | Après |
|---|---|---|
| Petit jardin, i/s | 293 ; 290 | 206 ¹ ; 286 |
| Salle de lecture, i/s | 56 ¹ ; 75 | 78 ; 77 |
| Mémoire graphique, jardin | 775 Mo | 841 Mo sans correction ; 788 Mo scènes libérées ; 775 Mo avec textures compressées (772 Mo nu, scènes libérées) |

¹ Passage perturbé par la charge de la machine (l'autre passage de la même variante est stable).

Le décor domine le coût d'une image ; le mannequin habillé n'y change rien de mesurable, dans un moteur comme dans l'autre.

## Limites

- **Peau au bord des manches.** Vertices de peau sous le tissu en rest pose et ressortis de plus de 1 mm dans une image (`traversees.py`) : aucun dans trial1 et saut ; trial2 2 images sur 125 (11 vertices au plus, 4,4 mm) ; waack 22 images sur 885 (11 vertices, 5,9 mm) ; action « amplitudes » 3 poses sur 111 (poignets fléchis et étendus, 4 vertices, 5,9 mm). Toujours au poignet en flexion forte : petite bosse de peau au ras de la manche, visible en gros plan seulement. Correction possible : weights de la manche lissés sur ceux du poignet (weight painting dans `mannequin.blend`), ou vertices de peau sous la manche ajoutés aux vertices masqués (`build_mannequin.py`).
- **Semelles.** Le chausson passe 1 à 2 mm sous la plante : semelle la plus basse en appui à −1 à −2 mm (0 mm avant). Part des appuis à ± 1 cm inchangée ou meilleure (trial1 98,0 → 98,5 %, trial2 97,8 → 97,8 %, saut 99,5 → 99,7 %, waack 98,7 → 99,5 %), aucune pénétration du corps sous −1 cm.
- **Visage.** Peau à 1024 px pour le corps entier : environ 200 px pour le visage, net en vue d'ensemble, doux en gros plan. Ni sourcils, ni cils, ni cheveux (textures à transparence, hors de ce premier pas).
- **Coutures.** Elles suivent la découpe du patron fournie par l'auteur : dos, épaules, côtés, poignets, col. Rien sur le devant.
- **Reflet du tissu.** Pas d'extension glTF de sheen (`KHR_materials_sheen`, ignorée par Godot) : aspect satiné obtenu par le seul roughness.
- **Godot.** L'import extrait les textures de chaque GLB : 16 JPEG et leurs `.import` dans `godot/assets/mannequins/` (quatre jeux identiques, 0,75 Mo), 11 Mo de textures compressées dans l'export (2,8 Mo par prise). Un seul jeu sert à l'affichage.
- **Ambient occlusion.** Toujours calculée en rest pose, comme avant : creux un peu sombres même bras levés.
- **Couleur.** Bleu ardoise plus sombre que l'ancien gris : silhouette moins détachée dans les décors sombres (Petit jardin de nuit). Réglage : `--couleur-tenue`.

## Intégration finale

Lancée le 13/12 à 11:00, après l'affinage de trial1 et trial2 : tous les exports passent par `mannequin.blend`, donc toutes les prises sont habillées dès l'étape 2.

```bash
# Depuis la racine du dépôt
B=blender   # Blender 5.3 avec l'extension MPFB

# 0. Packs MakeHuman (déjà présents ; sans effet s'ils sont complets)
tools/fetch_data.sh mpfb

# 1. Sauvegarde du mannequin nu
cp -p blender/mannequin.blend blender/mannequin_nu.blend

# 2. Mannequin habillé (Blender sans --factory-startup : extension MPFB nécessaire)
"$B" -b --python-exit-code 1 --python retarget/build_mannequin.py -- --force \
    --tenue matcreator_mc-skinsuit_2022 --peau young_caucasian_male --yeux brown

# 3. Quatre prises : GLB, rapport, ambient occlusion
for p in trial1 trial2 saut waack; do tools/export_animation.sh "$p" || break; done

# 4. Moteurs (copie des GLB ; import Godot, qui extrait les textures)
tools/sync_web_assets.sh --no-lod
tools/sync_godot_assets.sh

# 5. Godot, une fois : textures extraites compressées pour le GPU (réglage gardé aux imports suivants)
M=godot/assets/mannequins
sed -i 's|^compress/mode=0$|compress/mode=2|' $M/mpfb_*_{peau,tenue_couleur,tenue_normales,yeux}.jpg.import
sed -i 's|^compress/normal_map=0$|compress/normal_map=1|' $M/mpfb_*_tenue_normales.jpg.import
godot --headless --path godot --import
```

Fichiers nouveaux à versionner ensuite : `godot/assets/mannequins/mpfb_<prise>_{peau,tenue_couleur,tenue_normales,yeux}.jpg` et leurs `.import` (créés par l'import Godot, réglés à l'étape 5). Retour au mannequin nu : `cp -p blender/mannequin_nu.blend blender/mannequin.blend`, puis étapes 3 et 4 ; les JPEG extraits deviennent alors inutiles.

## Reproduire les mesures

- `compare_joints.py <nu.glb> <habillé.glb>` : positions monde des 53 os à chaque keyframe, recalculées depuis les TRS animés du GLB, et bind matrices.
- `traversees.py` (dans Blender, sur un `mannequin.blend` ou un fichier d'animation) : vertices de peau sous la tenue en rest pose qui passent à l'extérieur du tissu.
- Captures web : Chromium headless (`--mute-audio`, `input=0`, `son=0`), WebGL2 par ANGLE/OpenGL, WebGPU par Vulkan (`--enable-unsafe-webgpu --enable-features=Vulkan --use-angle=vulkan`, adaptateur NVIDIA Ampere) ; en WebGPU, image lue dans le canvas à la fin d'une image PlayCanvas, la capture d'écran headless restant noire.
- Godot : `--audio-driver Dummy`, `--disable-vsync`, entrées du jeu coupées par l'instrumentation (`--shot`, `--quit-after`), fenêtre placée sous les autres (`wmctrl -b add,below`).
