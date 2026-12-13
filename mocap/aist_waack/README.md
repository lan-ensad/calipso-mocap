# Danse Waack : séquence AIST, 9 vues

Passage de Pose2Sim sur `gWA_sFM_cAll_d25_mWA5_ch06`, solo de Waack de l'AIST
Dance Video Database : 64 temps à 130 BPM, 29,5 s, 9 caméras fixes, 1920 × 1080,
59,94 i/s. Prise choisie pour le mode « rave », calé sur une musique au même tempo.

![Keypoints 3D filtrés (vert) reprojetés dans trois vues, à cinq instants](planche.jpg)

## Démarche

1. **Vidéos** ([liens](../../docs/sources.md#danse-du-mode-rave--aist-waack)) : 9 fichiers de 1769 images, coupés par les auteurs au début de la
   musique. Liens renommés `waack_c0N.mp4` : Pose2Sim trie les vues par le dernier
   nombre du nom, identique partout dans les noms d'origine (`…ch06`).
2. **Calibration** : caméras AIST++, réglage `setting10_2`. Translations converties
   de centimètres en mètres, axe vertical permuté.
3. **Calibration raffinée** (`scripts/ajuster_calibration.py`) : AIST++ a estimé
   ses caméras sans mire. Les petites taches du sol blanc, visibles dans toutes les
   vues, servent ici de repères communs, avec les keypoints du corps. Échelle conservée,
   sol ramené à la hauteur zéro.
4. **Recalage temporel** (`scripts/synchroniser_poses.py`) : caméras non asservies,
   décalées de −14 à +11 ms. Un poignet parcourt jusqu'à 8 cm entre deux images :
   keypoints 2D interpolés au même instant.
5. **Pose2Sim** : triangulation, filtre, marker augmentation, OpenSim, `.bvh`.
   Cadence ramenée à 60 i/s exactement, sans changer la durée.

## Reproduire

```sh
tools/prepare_mocap_aist.sh                  # 343 Mo, puis liens et calibration d'origine
cd mocap/aist_waack
../../.venv/bin/python scripts/lancer.py     # toute la chaîne ; --3d : sans refaire la pose 2D

../../.venv/bin/python scripts/evaluer.py
../../.venv/bin/python scripts/dater_temps.py waack/videos/waack_c01.mp4
../../.venv/bin/python scripts/planche.py planche.jpg
```

Durée sur 16 cœurs : 51 min pour la pose 2D, 7 min pour la suite.

Réglages propres à cette prise (`Config.toml`) : seuil de triangulation de 8 px,
3 caméras d'accord au minimum, filtre à 8 Hz. Deux moitiés indépendantes de
caméras s'accordent le mieux entre 7 et 8 Hz (`scripts/choisir_filtre.py`) ; 6 Hz,
valeur habituelle, efface 8 % des pointes de vitesse des poignets, 8 Hz 4 %.

## Qualité mesurée

Aucune ground truth : mesures de cohérence entre vues, pas d'exactitude.

| Mesure | Valeur |
|---|---|
| Reprojection moyenne (Pose2Sim) | 5,7 px (≈ 21 mm) ; médiane 4,2 px, de 3,1 (c01) à 5,4 px (c03) |
| Effet du raffinement et du recalage | poignets : médiane de 4,9 à 3,2 px ; sol entre vues : 0,55 px |
| Caméras exclues | 0,49 en moyenne ; c07 10 %, c03 8 %, c04 7 %, les autres 5 % au plus |
| Keypoints comblés par interpolation | 0,02 % ; 0,03 s au plus |
| Longueur des bras et des jambes | ± 1,2 à 1,6 cm ; avant-bras ± 2,2 cm |
| Orteils en appui | 2 cm au-dessus du sol (chaussures à talon), à ± 1 cm |
| Erreur RMS des marqueurs OpenSim | 2,3 cm ; maximum 5,2 cm à 15,6 s |
| Taille estimée | 1,57 m |

**Calage musical** : premier temps à +3 ms de la première image, tempo mesuré dans
la bande son à 130,00 BPM. Instant zéro de l'animation = premier temps.

## Limites

- Passage au sol de 14,0 à 16,8 s (temps 31 à 36) : genou et main posés, corps
  partiellement masqué. Erreur OpenSim au-dessus de 4 cm de 15,5 à 16,4 s.
- Pantalon large : hanches et genoux moins précis (5 à 6 px) que les bras.
- Aucun keypoint de main ni de doigt : poignets orientés par leurs seuls voisins, alors
  que le Waack joue beaucoup des mains.
- Avant-bras : longueur variable de 10 %, effet probable du motion blur.
- Masse de 60 kg supposée, sans effet sur les angles.
- Première ligne du `.bvh` : pose par défaut d'OpenSim, à ignorer.

## Droits

[Conditions AIST](https://aistdancedb.ongaaccel.jp/terms_of_use/) : usage de
recherche, formulaire préalable, redistribution des vidéos interdite sans
autorisation. Vidéos conservées dans `data/`, hors du dépôt ; visage flouté dans la
planche. Caméras [AIST++](https://google.github.io/aistplusplus_dataset/), CC BY 4.0.
