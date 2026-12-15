# Sources et licences des données

Toutes les données brutes sont récupérées par `tools/fetch_data.sh` dans `data/`,
dossier exclu du dépôt Git.

## Capture vidéo (entrée de Pose2Sim)

| Élément | Détail |
|---|---|
| Archive | `261210_Data_Exos.zip` (440 Mo), https://p8media.gagnere.fr/calipso/261210_Data_Exos.zip |
| Fournisseur | Exercice CALIPSO (Université Paris 8) |
| Système | Qualisys, 6 caméras Miqus Video (séries 36527, 36528, 36529, 36530, 36561, 36562) |
| Prises | `VideoTrial 1` et `VideoTrial 2`, 10 s chacune, 25 i/s, 1920×1088, MJPEG |
| Calibration | `calibration.qca.txt` (QTM, résidu moyen 0,29 à 0,45 mm) et sa conversion Pose2Sim `Calib_qualisys.toml` |
| Configuration | `Config.toml` Pose2Sim fourni : une personne, modèle `Body_with_feet`, calibration `convert` depuis `qualisys` |
| Licence | Non précisée. Usage limité à l'exercice : vidéos non redistribuées dans le dépôt public |

## Mannequins 3D

| Fichier | Source | Licence |
|---|---|---|
| `CesiumMan.glb` | [Khronos glTF-Sample-Assets](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/CesiumMan) | © 2017 Cesium, CC BY 4.0. Texture portant le logo Cesium (marque déposée) |
| `RiggedFigure.glb` | [Khronos glTF-Sample-Assets](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/RiggedFigure) | © 2017 Cesium, CC BY 4.0 |
| `assets/mannequins/mpfb_trial1.glb` | Humain par défaut de [MPFB 2.0.18](https://extensions.blender.org/add-ons/mpfb/) (MakeHuman pour Blender), squelette `game_engine`, animé par la mocap CALIPSO `trial1` (`retarget/retarget_bvh_to_mpfb.py`) ; de même `mpfb_trial2.glb` et `mpfb_enchainement.glb` (`trial1` puis `trial2` à partir de son image 10) | Mesh et squelette MakeHuman : CC0. Mouvement : dérivé des vidéos CALIPSO (voir plus haut) |
| Tenue des cinq GLB `mpfb_<prise>.glb` | **MC-SkinSuit 2022** de MatCreator (combinaison intégrale moulante), pack officiel MakeHuman [`suits02_cc0.zip`](https://files.makehumancommunity.org/asset_packs/suits02/suits02_cc0.zip) ; page d'origine http://www.makehumancommunity.org/node/2991 (404 au 13/12/2026) ; couleur, coutures et normal map du tissu générées par `retarget/build_mannequin.py` | CC0 |
| Peau et yeux des cinq GLB | Peau `young_caucasian_male` (réduite à 1024 px), yeux `low-poly` et iris `brown` du pack officiel [`makehuman_system_assets_cc0.zip`](https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip) | CC0 |

## Scènes gaussian splatting (superspl.at)

Format SOG v2 (`meta.json` + textures WebP), tel que servi par le viewer
SuperSplat. Téléchargement autorisé par les auteurs pour les cinq scènes.
`viewer.json` conserve la caméra initiale définie par l'auteur.

| Dossier | Titre | Auteur | Gaussiennes | Taille | Licence |
|---|---|---|---|---|---|
| `5ab604fa_capitoline-courtyard` | [Capitoline Museum Courtyard](https://superspl.at/scene/5ab604fa) | David Fletcher (artfletch) | 4 998 324 | 69 Mo | CC BY 4.0 |
| `108dd868_small-garden` | [Small Garden](https://superspl.at/scene/108dd868) | SteveB (scbenoit) | 689 694 | 13 Mo | CC BY 4.0 |
| `9d370db9_reading-room` | [Reading Room (No Lidar, Only Photos)](https://superspl.at/scene/9d370db9) | Ethan (ethan3111) | 5 722 544 | 63 Mo | CC BY 4.0 |
| `dac6e508_pantheon-interior` | [The Pantheon Interior](https://superspl.at/scene/dac6e508) | David Fletcher (artfletch) | 3 999 998 | 57 Mo | CC BY 4.0 |
| `e0c6defe_apartment-07` | [Apartment_07_Spirula Studio](https://superspl.at/scene/e0c6defe) | Goce Milanoski (milanoski) | 4 993 222 | 72 Mo | CC BY 4.0 |

Attribution à reproduire dans l'application et sur la page web pour toute scène
utilisée. Dans Blender, l'attribution est portée en custom properties
par chaque empty `DECOR_<nom>`.

Données dérivées : `<nom>.spz` dans chaque dossier de scène
(`tools/convert_splats.sh`), bibliothèques `blender/splats/<nom>.blend` et
alignements `assets/splats/<nom>.align.json` (`tools/build_splat_libs.sh`).

## Logiciels tiers intégrés au dépôt

| Composant | Version | Licence | Emplacement |
|---|---|---|---|
| [GDGS, Godot Gaussian Splatting](https://github.com/ReconWorldLab/godot-gaussian-splatting) | 3.3.0, commit `c22024b` (25/08/2026) | MIT, © 2026 ReconWorldLab | `godot/addons/gdgs/` |
| [Moteur PlayCanvas](https://github.com/playcanvas/engine) (build minifié + scripts `shadow-catcher`, `xr-session`) | 2.24.4 (npm) | MIT, © PlayCanvas Ltd | `web/lib/playcanvas/` (copié par `npm install`) |

Logiciels utilisés sans être redistribués : [Pose2Sim](https://github.com/perfanalytics/pose2sim)
0.10.51 (BSD 3-Clause), [OpenSim](https://simtk.org/projects/opensim) 4.6
(Apache 2.0), RTMPose via rtmlib 0.0.16 (Apache 2.0), MPFB 2.0.18 (GPL 3),
Blender 5.3 (GPL), Godot 4.8 (MIT), splat-transform 3.13.1 (MIT).

L'[Asset Library](https://godotengine.org/asset-library/asset/5076) distribue
encore la 3.1.0, sans backend Raster (ajouté en 3.2.0, requis pour les
renderers Mobile et Compatibility, donc pour l'export web et l'APK) ni
correctif de rotation des spherical harmonics (#29) : version prise
directement sur GitHub. Réglage `gdgs/rendering/backend = "Auto"` : Compute sur
Forward+ (bureau), Raster ailleurs.

## Capture secondaire : saut vertical Qualisys

| Élément | Détail |
|---|---|
| Origine | Qualisys File Library, projet [markerless-example-data-for-prisma](https://qfl.qualisys.com/#!/project/markerless-example-data-for-prisma) (proposé par l'exercice), téléchargé à la main dans `data/raw/qualisys/Joe Doe_02/` |
| Contenu | Saut vertical (CMJ), 9 caméras Miqus Video, 85 i/s, 5,1 s ; `.qtm`, `.c3d` (cinématique PRISMA, plateformes de force) |
| Calibration | Absente des fichiers livrés, retrouvée dans les `.qtm` |
| Usage | Session Pose2Sim `mocap/qualisys_cmj/` ([note](../mocap/qualisys_cmj/README.md)) |
| Licence | Non fournie avec les fichiers : à vérifier avant de publier la planche ou les données dérivées |

## Danse du mode rave : AIST, Waack

| Élément | Détail |
|---|---|
| Vidéos | [AIST Dance Video Database](https://aistdancedb.ongaaccel.jp/), séquence `gWA_sFM_cAll_d25_mWA5_ch06` : 29,5 s, 130 BPM, 343 Mo, dans `data/raw/aist/` (hors dépôt) |
| Liens des 9 vues | [c01](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c01_d25_mWA5_ch06.mp4) · [c02](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c02_d25_mWA5_ch06.mp4) · [c03](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c03_d25_mWA5_ch06.mp4) · [c04](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c04_d25_mWA5_ch06.mp4) · [c05](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c05_d25_mWA5_ch06.mp4) · [c06](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c06_d25_mWA5_ch06.mp4) · [c07](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c07_d25_mWA5_ch06.mp4) · [c08](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c08_d25_mWA5_ch06.mp4) · [c09](https://aistdancedb.ongaaccel.jp/v1.0.0/video/10M/gWA_sFM_c09_d25_mWA5_ch06.mp4) (MP4, ≈ 38 Mo chacun ; liens vérifiés le 12/12/2026) |
| Nom de la séquence | `cAll` désigne les 9 vues ensemble : aucun fichier ni page ne porte ce nom, remplacer par `c01` à `c09`. [Liste de toutes les vidéos](https://aistdancedb.ongaaccel.jp/all_links/), [signification des noms](https://aistdancedb.ongaaccel.jp/data_formats/) |
| Calibration | Caméras [AIST++](https://google.github.io/aistplusplus_dataset/factsfigures.html) (Google), CC BY 4.0 : [cameras.zip](https://github.com/google/aistplusplus_dataset/releases/download/v1.0/cameras.zip) ; raffinée sur le sol du studio |
| Usage | Session Pose2Sim `mocap/aist_waack/` ([note](../mocap/aist_waack/README.md)), prise `waack` des deux applications |
| Droits | [Conditions](https://aistdancedb.ongaaccel.jp/terms_of_use/) : gratuit pour la recherche, formulaire préalable, redistribution des vidéos interdite sans autorisation |
| Référence | Tsuchida, Fukayama, Hamasaki, Goto, « AIST Dance Video Database », ISMIR 2019 ; Li, Yang, Ross, Kanazawa, « AI Choreographer », ICCV 2021 |

## Musique du mode rave

| Fichier | Origine | Droits |
|---|---|---|
| `aist_waack.ogg` | Bande son des vidéos de la danse (musique `mWA5` de l'AIST Dance Video Database, 130 BPM, identique dans les 9 vues) : 64 temps exacts depuis la première image, comme dans la vidéo ; fin et raccord de boucle reconstitués avec la mesure précédente (`tools/boucle_aist.py`) | [Conditions AIST](https://aistdancedb.ongaaccel.jp/terms_of_use/) : usage de recherche, redistribution interdite sans autorisation ; présente dans le dépôt, sur le site web et dans les archives de release |
| `rythme_130.wav` | Rythme original calculé par `tools/rythme_rave.py` | Libre ; joué quand la boucle est absente ou que le navigateur refuse le format Ogg Vorbis |

## Navigation

Gestes du viewer [superspl.at](https://superspl.at)
([supersplat-viewer](https://github.com/playcanvas/supersplat-viewer), MIT)
réécrits pour les deux applications ; aucun code repris.

## Sources étudiées, non téléchargées

- **AIST Dance Video DB** : 10 genres, aucun techno ni danse électro ; seules les
  séquences « advanced » (sFM) sont en solo, longues (≈ 30 s) et filmées par
  9 caméras fixes. Autre candidate à 130 BPM : House `gHO_sFM_cAll_d20_mHO4_ch12`.
  Liste locale
  `data/raw/aist/links_raw_basic.txt` : prises « basic » de 8 s seulement.
  [Conditions](https://aistdancedb.ongaaccel.jp/terms_of_use/) : formulaire avant
  toute utilisation, gratuit pour la recherche, redistribution interdite sans
  autorisation.
- **AIST++** (Google) : mouvements 3D déjà calculés pour les séquences
  AIST, non utilisés, [annotations sous CC BY 4.0](https://google.github.io/aistplusplus_dataset/factsfigures.html).
