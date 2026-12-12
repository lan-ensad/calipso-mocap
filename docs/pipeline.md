# Pipeline

De la vidéo multicaméra au mannequin animé dans un décor en gaussian
splatting, sur ordinateur, dans le navigateur et en VR. Commandes exactes :
[README › Reproduire](../README.md#reproduire). Chronologie détaillée :
[journal](journal.md).

## Vue d'ensemble

```mermaid
flowchart LR
  V["6 vidéos Qualisys Miqus<br/>25 i/s, calibrées"] --> P["Pose2Sim 0.10.51<br/>pose 2D, triangulation,<br/>filtrage, OpenSim"]
  P -- ".bvh (30 articulations)" --> R["Blender 5.3<br/>retargeting scripté"]
  M["MPFB 2.0.18<br/>humain standard"] --> R
  R -- "GLB animé" --> G["Godot 4.8 + GDGS<br/>bureau, VR"]
  R -- "GLB animé" --> W["Moteur web<br/>ordinateur, mobile, WebXR"]
  S["5 décors superspl.at<br/>(SOG)"] --> A["Alignement<br/>sol, origine, échelle"]
  A --> G
  A --> W
  S --> B["Blender<br/>contrôle visuel (SPZ)"]
```

## Étapes

| # | Étape | Outil | Entrée → sortie | Script | État |
|---|---|---|---|---|---|
| 1 | Récupération des données | curl | liens de l'énoncé → `data/` | `tools/fetch_data.sh` | fait |
| 2 | Session de capture | bash | vidéos + calibration → `mocap/calipso/` (format batch Pose2Sim) | `tools/prepare_mocap.sh` | fait |
| 3 | Mocap | Pose2Sim (RTMPose, OpenSim) | vidéos → `.trc` (points 3D), `.mot` (angles), `.osim`, `.bvh` | `tools/run_pose2sim.sh` | `trial1` et `trial2` faits |
| 4 | Mannequin | MPFB (MakeHuman pour Blender) | humain par défaut (1,66 m), squelette `game_engine` (53 os), matériau gris de mannequin | dans le script de retargeting | fait |
| 5 | Retargeting | Blender 5.3, sans interface | `.bvh` → action sur le squelette MPFB → `assets/mannequins/*.glb` | `tools/retarget.sh` | `trial1` et `trial2` faits ([planche 1](img/retarget_trial1_planche.png), [planche 2](img/retarget_trial2_planche.png)) |
| 6 | Décors | splat-transform, Blender | SOG → SPZ ; sol, origine, caméra auteur → `assets/splats/*.align.json` | `tools/convert_splats.sh`, `tools/build_splat_libs.sh` | fait (5 décors) |
| 7 | Application de bureau | Godot 4.8 + addon GDGS | décor + GLB + interface → `godot/` | `godot/scenes/main.tscn`, `tools/sync_godot_assets.sh` | fait : 5 décors × 2 prises, export Linux 363 Mo ([planche](img/godot_5_decors.jpg)) |
| 8 | Expérience web | PlayCanvas 2.24.4 (moteur seul, sans bundler) | décor SOG + GLB → `web/` | `web/src/main.js`, `tools/sync_web_assets.sh` | fait : 5 décors (LOD en flux) × 2 prises, 576 Mo, workflow Pages prêt ([planche](img/web_5_decors.jpg), [sonde](tests/sonde-web-playcanvas/README.md)) |
| 9 | VR | WebXR (web) ; OpenXR / APK Quest-Pico (Godot) | – | – | à faire |

## Conventions

- **Unités** : mètres ; mocap à 25 i/s (cadence des caméras).
- **Axes** : Y vers le haut pour Pose2Sim, OpenSim, glTF, Godot et PlayCanvas ;
  Z vers le haut dans Blender. Passage de Blender à Y vers le haut :
  (x, y, z) → (x, z, −y).
- **Données splat brutes** (convention 3DGS, Y vers le bas) : rotation de 180°
  autour de Z dans les moteurs (repère du visualiseur superspl.at), 180° autour
  de Y après import SPZ dans Blender.
- **Sol** : y = 0. Côté mocap, origine de la calibration Qualisys au sol ; côté
  décor, plan estimé dans le nuage de gaussiennes (pic de densité le plus bas
  sous une zone dégagée).
- **Mannequin** : posé sur une zone dégagée et lisible depuis la caméra auteur
  (`moteurs.mannequin` : position monde, y = sol local mesuré, et orientation
  vers la caméra) ; il danse presque sur place.
- **Échelle des décors** : les reconstructions ne sont pas métriques. Facteur
  mesuré sur des objets de taille connue ([étude](tests/echelle-decors/README.md)) :
  Capitole 1,15 (main, roi barbare et tête du colosse de Constantin), Panthéon
  1,79 (diamètre de 43,3 m), salle de lecture 0,445 (tables, assises),
  appartement 1,0 (table, porte), jardin 0,5 (treillage, fleurs, ± 20 %).
  Formule commune : `monde = echelle × (Rz(180°) × brut + position)`
  (`assets/splats/*.align.json`, section `moteurs`).

## Choix principaux

- **Mocap multicaméra** : les 6 caméras CALIPSO sont calibrées et synchronisées
  par le matériel ; calibration (déjà convertie) et synchronisation sautées.
  Pose 2D RTMPose `Body_with_feet` (26 points), calculée sur CPU via OpenVINO.
- **Retargeting depuis la cinématique OpenSim** (BVH exporté par Pose2Sim) plutôt
  que depuis les points bruts : longueurs d'os constantes, limites articulaires
  respectées, bruit de triangulation absorbé.
- **Mannequin MPFB standard** : sorties sous licence CC0, déformations soignées,
  squelette prévu pour les moteurs de jeu.
- **glTF binaire (GLB)** plutôt que FBX : format ouvert, lu nativement par Godot
  et les moteurs web ; un même fichier pour toutes les sorties.
- **Godot pour le bureau et la VR**, moteur web séparé : la sonde Godot web
  tourne à 60 i/s sur ordinateur, mais le tri des splats en GDScript (≈ 1 s sur
  smartphone) et la mémoire (≈ 1 Go) l'écartent pour le mobile.
- **PlayCanvas pour le web** : lecture native du SOG (format des décors
  imposés, même éditeur que splat-transform), tri dans un worker en WebGL2 ou
  sur GPU en WebGPU, LOD en flux. Face à Godot web : 14 Mo téléchargés au lieu
  de 87, premier rendu 4 à 7 fois plus rapide, mémoire 6 fois plus faible,
  aucune isolation cross-origin nécessaire sur GitHub Pages.

## Verrous et contournements

| Verrou | Contournement |
|---|---|
| Blender 5.3 refuse le SPZ v4 sans harmoniques sphériques | SPZ v3 pour ces décors |
| Faux sol sur les intérieurs meublés (assises plus denses que le sol) | pic dense le plus bas, sous la zone dégagée la plus proche du centre |
| GDGS revendique l'extension `.glb` (splats glTF) | import du mannequin forcé en `importer="scene"` |
| GDGS recentre les gaussiennes à l'import | origine du décor recalculée (barycentre réappliqué) |
| GDGS ne compile pas dans l'export web (pas de RenderingDevice) | correctif d'une ligne ([patch](tests/sonde-web-godot/gdgs-web-selector.patch)) |
| Décor importé par GDGS : 340 Mo (690 k), 2,4 Go (5 M) | Godot bureau : `.sog` d'origine embarqué, décodé au chargement par un shader de calcul (72 Mo pour 5 M) ; sonde web : blob Zstd (77 Mo pour 690 k) |
| Threads web sur GitHub Pages (en-têtes COOP/COEP impossibles) | service worker + gabarit HTML corrigé |
| Pose2Sim ouvre un éditeur manuel bloquant | `run_pose_editor = false` dans `Config.toml` |
| MPFB sans opérateurs hors interface | API interne `HumanService` |
| PlayCanvas : ombre invisible au sol sous les splats | attrapeur d'ombre placé dans un calque rendu après les splats |
| WebXR + WebGPU : `XRGPUBinding` absent des navigateurs | bascule automatique en WebGL2 (tri dans un worker) à l'entrée en VR |
| 1re ligne du BVH Pose2Sim : état par défaut du modèle OpenSim (bras à 82°), pas la pose neutre | pose neutre de référence = tous canaux à zéro |
| Poses de repos différentes (OpenSim bras le long du corps, MPFB bras écartés) | IK des bras vers le poignet relatif à l'épaule, correspondance d'axes explicite pour les mains |
| Pli d'aisselle bras levés, effet « papillote » au poignet | clavicules entraînées par l'élévation du bras ; 50 % de la torsion de la main sur l'avant-bras |
| Export glTF : l'action source part aussi dans le GLB (os homonymes) | export des seules actions actives |

## Qualité mesurée

- **Mocap** : erreur de reprojection moyenne 8,6 px (≈ 22 mm) pour `trial1`,
  8,8 px pour `trial2` ; erreur RMS des marqueurs OpenSim 3,0 et 3,6 cm ; pieds
  entre −0,5 et +6 cm du sol ([planche `trial1`](img/trial1_squelette.png)).
  `trial1` : danse debout (bras, petits sauts, accroupi, assise finale) ;
  `trial2` : travail au sol (allongée, assise, relevé).
- **Retargeting** : 97,5 % (`trial1`) et 98,7 % (`trial2`) des appuis à ±1 cm du
  sol après épinglage des pieds ; glissement hérité de la source (0,09 à 0,10 m/s, la source étant à 0,08
  à 0,09) ; GLB de 1,06 Mo, 53 os, 4 influences par sommet
  ([contact](img/retarget_trial1_contact.png),
  [déformations](img/retarget_trial1_deformations.png)).
- **Décors** : cadrage identique aux vignettes officielles, dans Blender et
  dans Godot ([Blender](img/splats_blender_vs_superspl.png),
  [Godot](img/godot_vs_superspl.png)).
- **Godot sur ordinateur** (RTX 3080, 1280×720) : 215 i/s en Forward+, 330 i/s
  en Compatibility et en Mobile.

## Outils de test

- `tools/serve_web.py` : serveur local des exports web (isolation cross-origin,
  HTTPS auto-signé, réseau local pour smartphone ou casque).
- `tools/web_check.py` : mesure automatique dans un navigateur (chargement, fps,
  mémoire, WebXR, émulation smartphone avec bridage CPU).
