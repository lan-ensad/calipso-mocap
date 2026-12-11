# Sources et licences des données

Toutes les données brutes sont récupérées par `tools/fetch_data.sh` dans `data/`,
dossier exclu du dépôt Git.

## Capture vidéo (entrée de Pose2Sim)

| Élément | Détail |
|---|---|
| Archive | `261210_Data_Exos.zip` (440 Mo), https://p8media.gagnere.fr/calipso/261210_Data_Exos.zip |
| Fournisseur | Énoncé de l'exercice CALIPSO (Université Paris 8) |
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
| `assets/mannequins/mpfb_trial1.glb` | Humain par défaut de [MPFB 2.0.18](https://extensions.blender.org/add-ons/mpfb/) (MakeHuman pour Blender), squelette `game_engine`, animé par la mocap CALIPSO `trial1` (`retarget/retarget_bvh_to_mpfb.py`) | Maillage et squelette MakeHuman : CC0. Mouvement : dérivé des vidéos CALIPSO (voir plus haut) |

## Scènes gaussian splatting (superspl.at)

Format SOG v2 (`meta.json` + textures WebP), tel que servi par le lecteur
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
utilisée. Dans Blender, l'attribution est portée en propriétés personnalisées
par chaque empty `DECOR_<nom>`.

Données dérivées : `<nom>.spz` dans chaque dossier de scène
(`tools/convert_splats.sh`), bibliothèques `blender/splats/<nom>.blend` et
alignements `assets/splats/<nom>.align.json` (`tools/build_splat_libs.sh`).

## Logiciels tiers intégrés au dépôt

| Composant | Version | Licence | Emplacement |
|---|---|---|---|
| [GDGS, Godot Gaussian Splatting](https://github.com/ReconWorldLab/godot-gaussian-splatting) | 3.3.0, commit `c22024b` (25/08/2026) | MIT, © 2026 ReconWorldLab | `godot/addons/gdgs/` |
| [Moteur PlayCanvas](https://github.com/playcanvas/engine) (build minifié + scripts `camera-controls`, `shadow-catcher`, `xr-session`) | 2.24.4 (npm) | MIT, © PlayCanvas Ltd | `web/lib/playcanvas/` (copié par `npm install`) |

Logiciels utilisés sans être redistribués : [Pose2Sim](https://github.com/perfanalytics/pose2sim)
0.10.51 (BSD 3-Clause), [OpenSim](https://simtk.org/projects/opensim) 4.6
(Apache 2.0), RTMPose via rtmlib 0.0.16 (Apache 2.0), MPFB 2.0.18 (GPL 3),
Blender 5.3 (GPL), Godot 4.8 (MIT), splat-transform 3.13.1 (MIT).

L'[Asset Library](https://godotengine.org/asset-library/asset/5076) distribue
encore la 3.1.0, sans backend Raster (ajouté en 3.2.0, requis pour les
renderers Mobile et Compatibility, donc pour l'export web et l'APK) ni
correctif de rotation des harmoniques sphériques (#29) : version prise
directement sur GitHub. Réglage `gdgs/rendering/backend = "Auto"` : Compute sur
Forward+ (bureau), Raster ailleurs.

## Sources secondaires (non téléchargées)

- **AIST Dance Video DB** : 1 200 séquences × 9 vues, environ 36 Mo par vidéo.
  Liste des liens dans `data/raw/aist/links_raw_basic.txt`. Calibration non
  incluse dans ces liens (à chercher du côté d'AIST++).
- **Qualisys File Library**, projet public
  [markerless-example-data-for-prisma](https://qfl.qualisys.com/#!/project/markerless-example-data-for-prisma) :
  8 caméras Miqus Video, archive `Joe Doe_02.zip` de 1,05 Go. URL de
  téléchargement direct non encore identifiée.
