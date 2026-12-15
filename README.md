# Motion capture dans un décor en gaussian splatting

Exercice « Technologue créatif », projet CALIPSO.

Chaîne : vidéo multicam → Pose2Sim → mannequin 3D animé (glTF) → scène en
gaussian splatting → application desktop et expérience web.

## Télécharger

Application desktop, prête à lancer : **[dernière release](../../releases/latest)**,
en deux versions par système :

- **light** (≈ 250 Mo) : qualités basse et moyenne, décors réduits à 1 et 2,5
  millions de gaussiennes ; convient à la plupart des ordinateurs ;
- **full** (≈ 520 Mo) : ajoute la qualité haute, décors d'origine de 4 à 5,7
  millions de gaussiennes, pour une carte de 8 Go de mémoire vidéo.

| Système | Archives | Lancer |
|---|---|---|
| Linux x86_64 | `calipso-mocap-<version>-linux-light.tar.gz`, `…-linux-full.tar.gz` | extraire, puis `./calipso-mocap.x86_64` |
| Windows x86_64 | `calipso-mocap-<version>-windows-light.zip`, `…-windows-full.zip` | extraire, puis `calipso-mocap.exe` |
| macOS, à l'essai (voir ci-dessous) | `calipso-mocap-<version>-macos-light.zip`, `…-macos-full.zip` | extraire, puis ouvrir `calipso-mocap.app` |

Casque de réalité virtuelle (Windows, Linux) : bouton « VR » de l'application, avec
SteamVR (HTC Vive, Valve Index) ou un autre runtime OpenXR (Quest par Link) ;
détail dans [godot/README.md](godot/README.md#casque-vr-openxr).

Applications non signées : SmartScreen (Windows) et Gatekeeper (macOS) bloquent
le premier lancement. Marche à suivre dans les notes de la release et dans le
`LISEZMOI.txt` de chaque archive. Commandes et options : [godot/README.md](godot/README.md).

> [!NOTE]
> **Qualité adaptée à la machine.** Quatre des cinq décors comptent 4 à 5,7 millions
> de gaussiennes, triées et rendues à chaque image par compute shaders (Jardin :
> 0,7 million). Menu « Qualité » en haut à gauche, automatique par défaut : départ
> en qualité basse, puis niveau ajusté d'après la fluidité mesurée et retenu pour
> les lancements suivants ([godot/README.md](godot/README.md#niveaux-de-qualité)).

| Qualité | Décors | Machine visée | Mesuré : GPU par image, mémoire vidéo, RAM |
|---|---|---|---|
| basse (départ) | réduits à 1 million de gaussiennes, rendu 3D à 75 % | 2 Go de mémoire vidéo, 8 Go de RAM | 4,0 à 4,3 ms ; 0,7 Go ; 1,1 Go |
| moyenne (plafond automatique) | réduits à 2,5 millions | 4 Go de mémoire vidéo, 16 Go de RAM | 8,0 à 9,4 ms ; 1,4 Go ; 1,5 Go |
| haute (au choix dans le menu, version full) | d'origine, 4 à 5,7 millions | 8 Go de mémoire vidéo, 16 Go de RAM | 13,6 à 16 ms ; 2,1 à 2,9 Go ; 2,3 Go |

Mesures : RTX 3080 Laptop, 1280 × 720, vue par défaut ; mémoire vidéo comptée par
Godot, RAM = baisse de la mémoire disponible du système (Capitole). Godot ne
donne pas la taille de la mémoire vidéo : le mode automatique ne dépasse pas la
qualité moyenne, et reste en basse avec un GPU intégré ou moins de 12 Go de RAM.
Changer de décor fige l'image 0,15 s (basse) à 0,7 s (haute) ; agrandir la
fenêtre ou passer en plein écran ne réserve plus de mémoire vidéo supplémentaire.

| | Linux, Windows | macOS (Apple Silicon) |
|---|---|---|
| Minimum | carte graphique compatible Vulkan, 2 Go de mémoire vidéo ; 8 Go de RAM | à l'essai : 8 Go de mémoire, qualité basse |
| Essayé | Linux ; Windows sous Wine seulement | M2, avant les niveaux de qualité : ralentissement très important ; Mac Intel non essayé |

**Spécificité macOS.** Sur Apple Silicon, processeur et GPU partagent la même
mémoire, et le GPU intégré d'un M1 ou d'un M2 offre 4 à 5 fois moins de calcul
et de bande passante que la carte de mesure ; l'écran Retina double en outre la
définition en largeur comme en hauteur. Le mode automatique y reste donc en
qualité basse et la version light suffit ; la qualité haute (décors d'origine)
dépasse la mémoire de nombreux Mac.

## Arborescence

```
data/          données brutes, hors Git (tools/fetch_data.sh)
  raw/calipso/   vidéos Qualisys 6 caméras + calibration
  mannequins/    CesiumMan.glb, RiggedFigure.glb
  splats/        5 scènes superspl.at (SOG)
  mpfb/          packs MakeHuman CC0 : tenue (suits02), peau et yeux (system assets)
mocap/         sessions Pose2Sim : calipso (trial1, trial2, enchainement : les deux
               raccordées en une prise de 490 images), qualisys_cmj (saut),
               aist_waack (danse du mode rave)
blender/       fichiers .blend de travail (integration.blend)
  mannequin.blend  mannequin MPFB maître : mesh habillé, textures, squelette, skin weights
  mannequin_nu.blend  sauvegarde du mannequin avant habillage
  animation/     un fichier de travail par prise (mocap, nettoyage, retouches)
  splats/        bibliothèques de décors, hors Git (tools/build_splat_libs.sh)
retarget/      scripts Blender : mannequin maître, BVH Pose2Sim → animation,
               outils de retouche, export GLB
assets/        fichiers finaux partagés par les deux moteurs
  mannequins/    GLB animés, un par prise, et leur rapport (*.metrics.json)
  splats/        alignement de chaque décor (*.align.json), panorama
                 d'éclairage du mannequin (*.env.png)
  musique/       boucle du mode rave (musique de la vidéo AIST hors Git, rythme original)
web/           expérience web (desktop, mobile, WebXR)
godot/         projet Godot 4.8 + addon GDGS : application autonome
               (exports web et APK casque à l'essai)
tools/         scripts de récupération et de préparation
docs/          pipeline, notes techniques et de tests, sources et licences, usage de l'IA
```

## Reproduire

Prérequis : Blender 5.3+ (import SPZ natif), Node.js avec
`@playcanvas/splat-transform` (testé en v3.13.1), Godot 4.8-stable et ses
export templates (addon GDGS déjà inclus dans `godot/addons/gdgs`),
[uv](https://docs.astral.sh/uv/) pour l'environnement Python de Pose2Sim.
Chaque script `tools/*.sh` affiche son mode d'emploi avec `-h` ou `--help`.

```bash
tools/fetch_data.sh          # données brutes (≈ 1,1 Go), idempotent
tools/fetch_data.sh mpfb     # packs MakeHuman de la tenue, de la peau et des yeux (452 Mo)
tools/prepare_mocap.sh       # session Pose2Sim dans mocap/calipso, dont les vidéos raccordées d'enchainement
uv venv .venv --python 3.12  # environnement Pose2Sim (≈ 1,9 Go)
uv pip install --python .venv -r mocap/requirements.txt   # versions exactes : mocap/requirements.lock.txt
tools/run_pose2sim.sh        # pose 2D, triangulation, filtrage, marker augmentation, OpenSim (.trc, .mot)
blender -b --python retarget/build_mannequin.py -- --force --tenue matcreator_mc-skinsuit_2022 \
    --peau young_caucasian_male --yeux brown   # mannequin habillé, Blender 5.3 avec MPFB (sans option : mannequin nu)
tools/retarget.sh trial1     # BVH -> blender/animation/trial1.blend -> assets/mannequins/mpfb_trial1.glb, idem trial2, enchainement, saut, waack
                             # autres sessions : mocap/qualisys_cmj/README.md (saut), mocap/aist_waack/README.md (danse)
tools/export_animation.sh trial1   # après retouche dans Blender : GLB seul (docs/retouche-animation.md)
tools/convert_splats.sh      # scènes SOG -> SPZ (data/splats/*/<nom>.spz)
tools/build_splat_libs.sh    # bibliothèques Blender + alignements (assets/splats/*.align.json)
tools/align_to_engines.py    # section « moteurs » des alignements (Y vers le haut)
tools/echelle/mesures.py     # mesures d'échelle des décors ; ecrire_alignements.py les reporte
tools/echelle/eclairage.py   # lumière du mannequin mesurée dans le décor (docs/ombres.md)
tools/sync_godot_assets.sh   # décors .sog et copies réduites par qualité, alignements, GLB -> godot/assets/
tools/sync_web_assets.sh     # LOD streaming, alignements, GLB -> web/assets/
```

Puis, dans `blender/integration.blend` : exécuter
`tools/blender/link_splat_libs.py` (Text Editor de Blender).

Vue d'ensemble et état de chaque étape : [docs/pipeline.md](docs/pipeline.md).

### Publier une version

```bash
tools/export_godot.sh         # exports Linux, Windows, macOS, en light et full -> godot/build/release/ (archives, SHA256SUMS)
tools/publish_release.sh --notes-only   # aperçu des notes de la release
tools/publish_release.sh      # release GitHub v<version> avec ces archives (--draft : brouillon)
```

Version : `config/version` dans `godot/project.godot`, à changer avant chaque
nouvelle release. Prérequis : export templates Godot 4.8, décors `.sog` et
leurs copies réduites (`tools/sync_godot_assets.sh`), `gh` authentifié, commit
poussé sur GitHub. Les notes de la release présentent les deux versions (light,
full) avec leurs liens de téléchargement et leurs tailles.

### Hors dépôt

Exclu par `.gitignore` (volumineux, régénérable ou sans droit de
redistribution), et moyen de le récupérer :

| Élément | Récupération |
|---|---|
| `data/` : vidéos, scènes SOG, mannequins de test, packs MakeHuman | `tools/fetch_data.sh` ; saut : téléchargement manuel ([note](mocap/qualisys_cmj/README.md)) ; danse : `tools/prepare_mocap_aist.sh` |
| `.venv/` | `uv venv`, puis `uv pip install` (ci-dessus) |
| Sorties intermédiaires de Pose2Sim : liens vers les vidéos, poses 2D, doublons `.c3d`, graphiques de filtrage, journaux | `tools/run_pose2sim.sh` (CALIPSO) ; commandes des notes de session pour le saut et la danse |
| `blender/splats/` | `tools/build_splat_libs.sh` |
| `godot/assets/decors/*.sog`, sauf `small-garden`, et `godot/assets/decors/{basse,moyenne}/*.sog` | `tools/sync_godot_assets.sh` |
| `godot/build/` : exports et archives de release | `tools/export_godot.sh` ([godot/README.md](godot/README.md#export)) |

## Mode dev : expérience web en local

Le dossier `web/` se sert tel quel, sans étape de construction : PlayCanvas
(`web/lib/`) et les fichiers publiés (`web/assets/`) sont versionnés.
Commandes à lancer depuis la racine du dépôt :

```bash
python3 tools/serve_web.py web          # ordinateur seul : http://localhost:8060/
python3 tools/serve_web.py web --https  # smartphone ou casque VR sur le même réseau Wi-Fi
tools/sync_web_assets.sh                # après modification d'un GLB, d'un alignement ou d'un décor
```

Avec `--https` :

- ouvrir, dans le navigateur de l'appareil, l'adresse `https://<IP locale>:8060/`
  affichée au lancement : en `http://`, aucune réponse, même en `localhost` ;
- pare-feu actif (ufw sous Ubuntu) : ouvrir le port au réseau local, sinon seule
  la machine elle-même obtient la page :
  `sudo ufw allow from 192.168.1.0/24 to any port 8060 proto tcp` ;
- accepter une fois l'avertissement de sécurité : le certificat est auto-signé,
  créé par openssl dans `~/.cache/serve_web/` et recréé si l'IP locale change ;
- motif : hors `localhost`, le navigateur n'expose WebXR qu'en contexte
  sécurisé ; en http, le bouton VR n'apparaît pas.

Variantes : `--port 8061` si le port est pris ; `--gzip` pour compresser à la
volée comme GitHub Pages (`npm run serve` dans `web/` fait de même) ; casque
Quest ou téléphone Android en USB, débogage activé : `adb reverse tcp:8060 tcp:8060`,
puis `http://localhost:8060/` sur l'appareil, sans certificat. Arrêt : Ctrl+C.

Paramètres d'URL utiles (liste complète en tête de
[web/src/main.js](web/src/main.js)) : `?decor=reading-room`, `?trial=saut`,
`?rave=1` ou `?trial=waack` (rave et danse Waack), `?trial=enchainement`, `?nav=vol` (démarrer en vol
au lieu de l'orbite), `?son=0`, `?play=0`, `?hud=1` (images/s et API graphique),
`?device=webgl2`.

## Décors gaussian splatting dans Blender

| Étape | Outil | Détail |
|---|---|---|
| SOG → SPZ | `splat-transform` | SPZ v4, ou v3 pour les scènes sans spherical harmonics (SH) (v4 refusé par Blender 5.3 dans ce cas) |
| SPZ → objet Blender | `wm.spz_import` natif | Objet POINTCLOUD : position, échelle, rotation, `radiance:*` |
| Alignement | `build_splat_lib.py` | Empty racine : rotation 180° autour de Y (convention 3DGS, Y vers le bas), sol à z = 0, origine sur une zone dégagée |
| Intégration | `link_splat_libs.py` | Collection `Decors` › `decor_<nom>` : un empty `DECOR_<nom>` par scène, instanciant la collection liée `SPLAT_<nom>` ; une seule sous-collection incluse |

Changer de décor : dans l'outliner, cocher la case de `Decors › decor_<nom>`
et décocher la précédente (une collection exclue n'est ni affichée, ni rendue,
ni évaluée). Affiner le calage : déplacer l'empty `DECOR_<nom>` ; reporter la
correction dans `assets/splats/<nom>.align.json` pour les moteurs.

Scène en mètres, view transform « Standard » (restitue les couleurs
capturées des splats). Contrôles visuels :
[rendus Blender / vignettes superspl.at](docs/img/splats_blender_vs_superspl.png),
[mannequin dans chaque décor](docs/img/splats_decors_mannequin.png).

## Documentation

- [Pipeline](docs/pipeline.md) : vue d'ensemble, étapes, conventions, verrous
- Captures : [saut Qualisys](mocap/qualisys_cmj/README.md),
  [danse Waack AIST](mocap/aist_waack/README.md) : calibration, qualité, limites
- [Ombre et lumière du mannequin](docs/ombres.md) : principe, réglages par décor,
  exposition et teinte, mode rave, relighting
- [Retouche de l'animation](docs/retouche-animation.md) : skin weights, poses, sol et
  pieds dans Blender, sans perte à la relance des scripts
- [Habillage du mannequin](docs/tests/habillage/README.md) : combinaison
  intégrale MakeHuman, textures, mesures dans les deux moteurs
- [Affinage des prises 1 et 2](docs/tests/affinage-prises/README.md) : contact
  au sol mesuré face aux vidéos, corrections, avant / après
- [Sources et licences](docs/sources.md)
- [Usage de l'IA](docs/usage-ia.md)
