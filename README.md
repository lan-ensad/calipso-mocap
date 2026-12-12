# Motion capture dans un décor en gaussian splatting

Exercice « Technologue créatif », projet CALIPSO. Énoncé :
[docs/enonce/](docs/enonce/261210_Exercice_TechnologueCreatif_CALIPSO_.pdf).

Chaîne : vidéo multicam → Pose2Sim → mannequin 3D animé (glTF) → scène en
gaussian splatting → application desktop et expérience web.

## Arborescence

```
data/          données brutes, hors Git (tools/fetch_data.sh)
  raw/calipso/   vidéos Qualisys 6 caméras + calibration
  mannequins/    CesiumMan.glb, RiggedFigure.glb
  splats/        5 scènes superspl.at (SOG)
mocap/         sessions Pose2Sim (tools/prepare_mocap.sh)
blender/       fichiers .blend de travail (integration.blend)
  splats/        bibliothèques de décors, hors Git (tools/build_splat_libs.sh)
retarget/      script Blender : BVH Pose2Sim → humain MPFB → GLB animé
assets/        fichiers finaux partagés : GLB animés, splats allégés, scene.json
  splats/        alignement de chaque décor (*.align.json)
web/           expérience web (desktop, mobile, WebXR)
godot/         projet Godot 4.8 + addon GDGS : application autonome
               (exports web et APK casque à l'essai)
tools/         scripts de récupération et de préparation
docs/          énoncé, journal de bord, sources et licences, usage de l'IA
```

## Reproduire

Prérequis : Blender 5.3+ (import SPZ natif), Node.js avec
`@playcanvas/splat-transform` (testé en v3.13.1), Godot 4.8-stable et ses
modèles d'export (addon GDGS déjà inclus dans `godot/addons/gdgs`),
[uv](https://docs.astral.sh/uv/) pour l'environnement Python de Pose2Sim.

```bash
tools/fetch_data.sh          # données brutes (≈ 1,1 Go), idempotent
tools/prepare_mocap.sh       # session Pose2Sim dans mocap/calipso
uv venv .venv --python 3.12  # environnement Pose2Sim (≈ 1,9 Go)
uv pip install --python .venv -r mocap/requirements.txt   # versions exactes : mocap/requirements.lock.txt
tools/run_pose2sim.sh        # pose 2D, triangulation, filtrage, augmentation, OpenSim (.trc, .mot)
tools/retarget.sh trial1     # BVH Pose2Sim -> humain MPFB animé (assets/mannequins/mpfb_trial1.glb), idem trial2
tools/convert_splats.sh      # scènes SOG -> SPZ (data/splats/*/<nom>.spz)
tools/build_splat_libs.sh    # bibliothèques Blender + alignements (assets/splats/*.align.json)
tools/align_to_engines.py    # section « moteurs » des alignements (Y vers le haut)
tools/echelle/mesures.py     # mesures d'échelle des décors ; ecrire_alignements.py les reporte
tools/sync_godot_assets.sh   # décors .sog, alignements, GLB -> godot/assets/
tools/sync_web_assets.sh     # LOD en flux, alignements, GLB -> web/assets/
```

Puis, dans `blender/integration.blend` : exécuter
`tools/blender/link_splat_libs.py` (éditeur de texte de Blender).

Vue d'ensemble et état de chaque étape : [docs/pipeline.md](docs/pipeline.md).

## Décors gaussian splatting dans Blender

| Étape | Outil | Détail |
|---|---|---|
| SOG → SPZ | `splat-transform` | SPZ v4, ou v3 pour les scènes sans harmoniques sphériques (v4 refusé par Blender 5.3 dans ce cas) |
| SPZ → objet Blender | `wm.spz_import` natif | Objet POINTCLOUD : position, échelle, rotation, `radiance:*` |
| Alignement | `build_splat_lib.py` | Empty racine : rotation 180° autour de Y (convention 3DGS, Y vers le bas), sol à z = 0, origine sur une zone dégagée |
| Intégration | `link_splat_libs.py` | Collection `Decors` › `decor_<nom>` : un empty `DECOR_<nom>` par scène, instanciant la collection liée `SPLAT_<nom>` ; une seule sous-collection incluse |

Changer de décor : dans l'outliner, cocher la case de `Decors › decor_<nom>`
et décocher la précédente (une collection exclue n'est ni affichée, ni rendue,
ni évaluée). Affiner le calage : déplacer l'empty `DECOR_<nom>` ; reporter la
correction dans `assets/splats/<nom>.align.json` pour les moteurs.

Scène en mètres, transformation de vue « Standard » (restitue les couleurs
capturées des splats). Contrôles visuels :
[rendus Blender / vignettes superspl.at](docs/img/splats_blender_vs_superspl.png),
[mannequin dans chaque décor](docs/img/splats_decors_mannequin.png).

## Documentation

- [Pipeline](docs/pipeline.md) : vue d'ensemble, étapes, conventions, verrous
- [Journal de bord](docs/journal.md)
- [Sources et licences](docs/sources.md)
- [Usage de l'IA](docs/usage-ia.md)
