# Pipeline

De la vidéo multicaméra au mannequin animé dans un décor en gaussian
splatting, sur ordinateur, dans le navigateur et en VR. Commandes exactes :
[README › Reproduire](../README.md#reproduire).

## Vue d'ensemble

```mermaid
flowchart LR
  V["6 vidéos Qualisys Miqus<br/>25 i/s, calibrées"] --> P["Pose2Sim 0.10.51<br/>pose 2D, triangulation,<br/>filtrage, OpenSim"]
  P -- ".bvh (30 articulations)" --> R["Blender 5.3<br/>retargeting scripté<br/>+ nettoyage auto"]
  M["MPFB 2.0.18<br/>mannequin maître (skin weights,<br/>tenue, textures)"] -- "lien" --> R
  H["Retouche manuelle<br/>skin weights, poses, sol"] -.-> R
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
| 1 | Récupération des données | curl | liens fournis avec l'exercice → `data/` | `tools/fetch_data.sh` | fait |
| 2 | Session de capture | bash | vidéos + calibration → `mocap/calipso/` (format batch Pose2Sim) | `tools/prepare_mocap.sh` | fait |
| 3 | Mocap | Pose2Sim (RTMPose, OpenSim) | vidéos → `.trc` (points 3D), `.mot` (angles), `.osim`, `.bvh` | `tools/run_pose2sim.sh` | `trial1`, `trial2` et `enchainement` (les deux raccordées, 490 images) faits ; autres sources : [saut Qualisys](../mocap/qualisys_cmj/README.md), [danse AIST](../mocap/aist_waack/README.md) |
| 4 | Mannequin | MPFB (MakeHuman pour Blender) | humain par défaut (1,66 m), squelette `game_engine` (53 os), combinaison intégrale MC-SkinSuit, peau et yeux MakeHuman (CC0), textures de 1024 px → `blender/mannequin.blend` (skin weights repeignables) | `retarget/build_mannequin.py --tenue …`, `tools/fetch_data.sh mpfb` | fait ([amplitudes](img/mannequin_amplitudes.jpg), [habillage](tests/habillage/README.md)) |
| 5 | Retargeting | Blender 5.3, headless | `.bvh` → fichier de travail `blender/animation/<prise>.blend` (layers mocap, nettoyage auto, retouches) → `assets/mannequins/*.glb` | `tools/retarget.sh`, `tools/export_animation.sh` | `trial1`, `trial2` et `enchainement` faits, appuis lus dans les keypoints triangulés ([planche 1](img/retarget_trial1_planche.png), [planche 2](img/retarget_trial2_planche.png), [affinage](tests/affinage-prises/README.md), [retouche](retouche-animation.md)) |
| 6 | Décors | splat-transform, Blender | SOG → SPZ ; sol, origine, caméra auteur → `assets/splats/*.align.json` | `tools/convert_splats.sh`, `tools/build_splat_libs.sh` | fait (5 décors) |
| 7 | Application de bureau | Godot 4.8 + addon GDGS | décor + GLB + interface → `godot/` | `godot/scenes/main.tscn`, `tools/sync_godot_assets.sh` | fait : 5 décors × 5 prises, export Linux 381 Mo (archive 326 Mo) ([planche](img/godot_5_decors.jpg)) |
| 8 | Expérience web | PlayCanvas 2.24.4 (moteur seul, sans bundler) | décor SOG + GLB → `web/` | `web/src/main.js`, `tools/sync_web_assets.sh` | fait : 5 décors (LOD streaming) × 2 prises, 576 Mo, workflow Pages prêt ([planche](img/web_5_decors.jpg), [sonde](tests/sonde-web-playcanvas/README.md)) |
| 9 | VR | WebXR (web) ; OpenXR / APK Quest-Pico (Godot) | – | – | à faire |

## Conventions

- **Unités** : mètres ; mocap à la cadence des caméras (25 i/s pour CALIPSO, 85
  pour le saut, 60 pour la danse AIST).
- **Axes** : Y vers le haut pour Pose2Sim, OpenSim, glTF, Godot et PlayCanvas ;
  Z vers le haut dans Blender. Passage de Blender à Y vers le haut :
  (x, y, z) → (x, z, −y).
- **Données splat brutes** (convention 3DGS, Y vers le bas) : rotation de 180°
  autour de Z dans les moteurs (repère du viewer superspl.at), 180° autour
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
- **Lumière du mannequin** : mesurée dans le décor (panorama vu depuis sa place,
  direction lue sur les ombres réelles) pour l'Appartement et la Salle de
  lecture ; fixe pour les trois autres ([ombre et lumière](ombres.md)).

## Choix principaux

- **Mocap multicaméra** : les 6 caméras CALIPSO sont calibrées et synchronisées
  par le matériel ; calibration (déjà convertie) et synchronisation sautées.
  Pose 2D RTMPose `Body_with_feet` (26 keypoints), calculée sur CPU via OpenVINO.
- **Retargeting depuis la cinématique OpenSim** (BVH exporté par Pose2Sim) plutôt
  que depuis les points bruts : longueurs d'os constantes, limites articulaires
  respectées, bruit de triangulation absorbé.
- **Mannequin MPFB standard** : sorties sous licence CC0, déformations soignées,
  squelette prévu pour les moteurs de jeu.
- **Automatique d'abord, retouche humaine non destructive ensuite** : le script
  produit une animation mesurée (contact, glissement), puis la main peut la
  corriger. Les skin weights sont dans un mannequin maître lié, et les corrections dans
  un layer Blender qu'aucune relance n'écrase. L'export reprend la stack
  complète ([retouche](retouche-animation.md)).
- **glTF binaire (GLB)** plutôt que FBX : format ouvert, lu nativement par Godot
  et les moteurs web ; un même fichier pour toutes les sorties.
- **Godot pour le bureau et la VR**, moteur web séparé : la sonde Godot web
  tourne à 60 i/s sur ordinateur, mais le sorting des splats en GDScript (≈ 1 s sur
  smartphone) et la mémoire (≈ 1 Go) l'écartent pour le mobile.
- **Navigation sur le modèle de superspl.at** : orbite autour du mannequin au
  lancement ; vol libre (bouton ou touche O) pour regarder autour de soi, se
  déplacer au clavier (position physique des touches, donc ZQSD ou WASD), cliquer
  pour avancer, double-cliquer pour tourner autour d'un point. Le point visé est lu
  dans la profondeur des gaussiennes. Mêmes gestes dans les deux applications.
- **PlayCanvas pour le web** : lecture native du SOG (format des décors
  imposés, même éditeur que splat-transform), sorting dans un worker en WebGL2 ou
  sur GPU en WebGPU, LOD streaming. Face à Godot web : 14 Mo téléchargés au lieu
  de 87, premier rendu 4 à 7 fois plus rapide, mémoire 6 fois plus faible,
  aucune cross-origin isolation nécessaire sur GitHub Pages.

## Verrous et contournements

| Verrou | Contournement |
|---|---|
| Blender 5.3 refuse le SPZ v4 sans spherical harmonics (SH) | SPZ v3 pour ces décors |
| Faux sol sur les intérieurs meublés (assises plus denses que le sol) | pic dense le plus bas, sous la zone dégagée la plus proche du centre |
| GDGS revendique l'extension `.glb` (splats glTF) | import du mannequin forcé en `importer="scene"` |
| GDGS recentre les gaussiennes à l'import | origine du décor recalculée (barycentre réappliqué) |
| GDGS ne compile pas dans l'export web (pas de RenderingDevice) | correctif d'une ligne ([patch](tests/sonde-web-godot/gdgs-web-selector.patch)) |
| Décor importé par GDGS : 340 Mo (690 k), 2,4 Go (5 M) | Godot bureau : `.sog` d'origine embarqué, décodé au chargement par un compute shader (72 Mo pour 5 M) ; sonde web : blob Zstd (77 Mo pour 690 k) |
| Threads web sur GitHub Pages (en-têtes COOP/COEP impossibles) | service worker + shell HTML corrigé |
| Pose2Sim ouvre un éditeur manuel bloquant | `run_pose_editor = false` dans `Config.toml` |
| MPFB sans opérateurs hors interface | API interne `HumanService` |
| Godot 4.8 refuse les JPEG packed par Blender avec un profil ICC : toutes les textures du GLB perdues à l'import | segments APP1 à APP15 retirés des JPEG à la construction du mannequin ([note](tests/habillage/README.md)) |
| Ombre du mannequin dessinée par-dessus meubles et plantes (shadow catcher plan, splats absents du depth buffer) | web : ombre reçue par les gaussiennes elles-mêmes, dans le shader des splats ; Godot (Forward+) : shadow catcher en screen space, posé sur le depth buffer écrit par GDGS ([fiche](ombres.md), [note](tests/ombres-decors/README.md)) |
| Mannequin éclairé par une lumière fixe, étrangère au décor | panorama du décor comme lumière ambiante, source directe lue sur les ombres réelles, intensité calée sur des objets blancs ; ambient occlusion du corps en vertex colors dans le GLB ([fiche](ombres.md)) |
| WebXR + WebGPU : `XRGPUBinding` absent des navigateurs | bascule automatique en WebGL2 (sorting dans un worker) à l'entrée en VR |
| 1re ligne du BVH Pose2Sim : état par défaut du modèle OpenSim (bras à 82°), pas la pose neutre | pose neutre de référence = tous canaux à zéro |
| Rest poses différentes (OpenSim bras le long du corps, MPFB bras écartés) | IK des bras vers le poignet relatif à l'épaule, correspondance d'axes explicite pour les mains |
| Pli d'aisselle bras levés, effet « candy wrapper » au poignet | clavicules entraînées par l'élévation du bras ; 50 % de la torsion de la main sur l'avant-bras |
| Export glTF : l'action source part aussi dans le GLB (os homonymes) | export de la stack évaluée du seul mannequin (mode SCENE, une animation nommée d'après la prise) |
| Retouches manuelles perdues à chaque relance du script (humain recréé, `.blend` écrasé) | mannequin maître lié (override), mocap et nettoyage sur des NLA tracks régénérées, retouches dans une action en mode Combiner conservée |
| Glissement des pieds hérité de la source (0,08 à 0,10 m/s) | phases d'appui détectées sur le mesh, centre de semelle verrouillé par IK de jambe dans un layer automatique |
| Pied verrouillé alors que le corps s'en éloigne : jambe tendue à fond, puis genou qui claque en fin d'appui (3,6° puis 16,4° d'une image à l'autre) | allonge limitée : genou plié d'au moins 15°, ou autant que dans la mocap ; le pied cède de quelques millimètres |
| Semelles posées au sol sur toute la prise : corps enfoncé pendant les appuis sur genou, main ou assise | images où une autre partie du corps est plus basse que les semelles laissées telles quelles ; corps jamais descendu sous le sol |
| Mannequin qui flotte (CALIPSO) : cheville droite d'OpenSim 1,3 cm trop haute, danseuse en vêtements amples plus épaisse que le mannequin, épaules 8 cm trop hautes en position assise | appuis réels lus dans les keypoints triangulés (`--appuis`) : tronc, mains, coudes ou deux pieds posés à z = 0 selon la partie du corps réellement au sol ([note](tests/affinage-prises/README.md)) |
| Calibration AIST++ estimée sans mire, caméras décalées jusqu'à 14 ms | taches du sol du studio prises comme mire commune, keypoints 2D interpolés au même instant ([note](../mocap/aist_waack/README.md)) |
| Danse et musique qui dérivent, prise un peu plus courte que la boucle | horloge unique (musique), vitesse de la prise ajustée en continu, dernière seconde étirée de 7 % |

## Qualité mesurée

- **Mocap** : erreur de reprojection moyenne 8,6 px (≈ 22 mm) pour `trial1`,
  8,8 px pour `trial2` ; erreur RMS des marqueurs OpenSim 3,0 et 3,6 cm ; pieds
  entre −0,5 et +6 cm du sol ([planche `trial1`](img/trial1_squelette.png)).
  `trial1` : danse debout (bras, petits sauts, accroupi, assise finale) ;
  `trial2` : travail au sol (allongée, assise, relevé).
- **Affinage** (13/12, [note](tests/affinage-prises/README.md)) : contact
  jugé sur la partie du corps réellement posée dans les keypoints triangulés.
  `trial1` : pied posé à plus de 1 cm du sol sur 3,2 / 4,9 % des images
  (droit / gauche ; 54,3 / 13,7 % avant), bassin de l'assise finale à 3,6 cm
  (13,8 avant). `trial2` : mains posées à 2,3 / 2,8 cm au p90 (9,2 / 9,1),
  coudes 1,9 / 3,3 cm (9,3 / 9,6), bassin 0,1 cm en médiane (3,3), pieds
  posés en l'air sur 5 % des images (25 à 28 %).
- **Retargeting** (avant affinage) : 98,0 % (`trial1`) et 97,8 % (`trial2`) des appuis à ±1 cm du
  sol ; pieds posés immobiles après nettoyage automatique (vitesse médiane
  0,000 à 0,012 m/s, contre 0,09 à 0,10 m/s avant), glissement cumulé divisé
  par deux ; genou jamais tendu à fond par le foot locking ;
  plus aucune image où le corps passe sous le sol (3 et 13 avant) ; GLB habillé
  de 1,57 Mo (2,03 Mo pour `waack`), 53 os, 4 influences par vertex, identique à la stack évaluée dans
  Blender (0,0 mm sur les articulations)
  ([contact](img/retarget_trial1_contact.png),
  [déformations](img/retarget_trial1_deformations.png),
  [retouche](retouche-animation.md)).
- **Saut Qualisys** (`saut`) : reprojection 5,2 px, 20 mm d'écart moyen à la
  cinématique PRISMA, 99,5 % des appuis à ±1 cm
  ([planche](img/retarget_saut_planche.png)).
- **Danse AIST** (`waack`) : reprojection 5,7 px, premier temps daté à 3 ms,
  98,7 % des appuis à ±1 cm, aucune image sous le sol
  ([planche](img/retarget_waack_planche.png),
  [contact](img/retarget_waack_contact.png),
  [déformations](img/retarget_waack_deformations.png)).
- **Décors** : cadrage identique aux vignettes officielles, dans Blender et
  dans Godot ([Blender](img/splats_blender_vs_superspl.png),
  [Godot](img/godot_vs_superspl.png)).
- **Godot sur ordinateur** (RTX 3080, 1280×720) : 215 i/s en Forward+, 330 i/s
  en Compatibility et en Mobile.

## Outils de test

- `tools/serve_web.py` : serveur local des exports web (cross-origin isolation,
  HTTPS auto-signé, réseau local pour smartphone ou casque).
- `tools/web_check.py` : mesure automatique dans un navigateur (chargement, fps,
  mémoire, WebXR, émulation smartphone avec CPU throttling).
