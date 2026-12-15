# Affinage des prises trial1 et trial2 (13/12)

Retour d'origine : « Le model ne colle pas toujours au sol, certaine animation sont un peu
approximative ». Boucle suivie : diagnostic, correction, mesure, garder ou revenir en arrière.
Prises `saut` et `waack` inchangées (vérifiées à l'identique, voir plus bas).

## Méthode de diagnostic

- **Vidéos sources.** Projection du mannequin (stack complète du fichier de travail) dans les
  six vues CALIPSO calibrées, avec les détections 2D HALPE_26 et les keypoints triangulés.
  Repère : BVH/TRC (Y vers le haut) = calibration (Z vers le haut) permutée par Pose2Sim
  (`zup2yup`). Contrôle : les keypoints triangulés se reprojettent à 5 à 6 px des détections,
  comme l'annonce Pose2Sim à la triangulation. Mesure tirée de ces vues : écart médian en pixels
  entre articulations du mannequin et détections (confiance ≥ 0,5).
- **Appuis réels.** Hauteur des keypoints triangulés au-dessus du sol du labo (sol à 0 :
  talons et orteils à 2 à 3,5 cm debout, chevilles à 8,5 à 9,5 cm) comparée au point le
  plus bas de chaque région du mesh du mannequin (mains, coudes, bassin, dos, tête,
  pieds).
- **Applications.** Captures de la copie web (Chromium sans son, entrées coupées) et de la
  copie Godot (`--audio-driver Dummy`, entrées désactivées par `--shot`) dans le Panthéon,
  la salle de lecture, l'appartement, le Capitole et le jardin.
- **Suivi face / profil.** À chaque tour : rendus orthographiques fixes (caméras à hauteur
  du bassin, cadrage identique d'un tour à l'autre), sol, grille de 10 cm, parties sous le
  sol en rouge. Outils réutilisables : `retarget/validation/suivi_face_profil.py` (Blender)
  et `retarget/validation/planche_suivi.py` (planche avant / après).

## Défauts trouvés

| Prise | Images | Défaut vu | Gravité | Cause |
|---|---|---|---|---|
| trial1 | 2-6, 39-56, 155-158, 175-178, 188-193 | Pied droit 1 à 3 cm au-dessus du sol en appui (54 % des images où le pied réel est posé) | moyenne, visible sur tout le début | Cinématique OpenSim : cheville droite 1,3 cm plus haute que la gauche alors que les deux pieds réels sont à la même hauteur ; l'épinglage posait la semelle la plus basse, l'autre restait en l'air |
| trial1 | 213-222 | Pied gauche 2 à 5 cm en l'air | faible | Même cause |
| trial1 | 240-248 | Assise finale : bassin 14 cm au-dessus du sol, la danseuse est assise par terre | moyenne (fin de prise, sous le crossfade de boucle) | Épinglage par les seules semelles |
| trial2 | 0-12 | Mannequin accroupi 15 cm au-dessus du sol, la danseuse s'assoit par terre | forte | Épinglage par les seules semelles ; pieds OpenSim 10 cm sous le sol en début de prise |
| trial2 | 19-96 | Allongée : coudes et mains 4 à 10 cm au-dessus du sol, tête 4 cm, corps entier relevé de 5 à 9 cm aux images 82-96 | forte | Épinglage par les semelles (pied gauche passé sous le sol dans la source) ; sujet plus épais que le mannequin (vêtements amples) : articulations à la bonne hauteur, peau au-dessus du sol |
| trial2 | 139-187 | Assise : fesses 2 à 7 cm au-dessus du sol | moyenne | Idem |
| trial2 | 126-128, 140-141 | Coude droit qui saute, main qui tourne de 40 à 60° en une image | moyenne | Bascules de l'IK OpenSim (rotation de l'humérus, pronation) ; plancher des mains recalculé image par image |
| trial1 | 67-137 | Petits sauts | aucun défaut | Sauts réels : envol visible sur les vidéos (ombres détachées des pieds) |

Ce que la mesure de 98 % d'appuis à ±1 cm ne montrait pas : elle ne porte que sur la semelle
la plus basse, sur les images d'appui de la source. Un pied en l'air à côté d'un pied posé,
un corps assis ou allongé porté par autre chose que les pieds, une main posée : rien de cela
n'y entre.

## Corrections

Gardées (solveur, options propres aux prises CALIPSO dans `tools/retarget.sh`) :

1. **`--appuis <TRC>`** : appuis réels lus dans les keypoints triangulés par Pose2Sim (TRC filtré
   avant marker augmentation). Poids d'appui en rampe sur la hauteur réelle : tronc (hanches 18 → 9 cm,
   épaules 20 → 12 cm), mains (poignet 16 → 7 cm), pieds (point le plus bas 6 → 4,5 cm et pied
   immobile, moins de 0,3 à 0,5 m/s). Assise genoux pliés (ajout du 15/12) : hanches à
   15-21 cm, au-dessus de la rampe du tronc, mais 30 à 60 cm derrière les talons. Les pieds
   ne peuvent pas porter le corps, seules les fesses le peuvent. Poids : hanches basses
   (28 → 22 cm) × hanches derrière les talons, dans l'axe des pieds (18 → 28 cm). Les
   accroupis, hanches aussi basses mais 6 à 17 cm derrière les talons, restent à 0
   (vérifié sur les vidéos). Plages ajoutées : trial2 13-24, 98-138, 188-191 ; trial1
   inchangée. Tronc porteur : point le plus bas du tronc (fesses, dos,
   tête) posé à z = 0 au lieu des semelles ; deux pieds posés : semelle la plus haute épinglée ;
   haut du corps relevé s'il passe sous le sol (coudes) ; chevilles relevées par IK là où une
   semelle passe sous le sol, descendues là où un pied posé reste au-dessus ; mains descendues
   jusqu'au plancher de la main quand le poignet réel est au sol.
2. **`--lisser-mains 2`** : correction verticale des mains lissée dans le temps (écart type
   2 images), sans jamais laisser la main sous le sol.
3. **`--lisser-bras 1.5`** (trial2 seulement) : orientation source de l'humérus et de la main
   lissée (quaternions), écart à la source 36° au plus (image 128, bascule de l'IK).

Écartées :

- **Cinématique Pose2Sim sans marker augmentation LSTM** (trial2, essai dans le scratchpad) :
  reprojection OpenSim meilleure (pieds 18,8 → 12,4 px, poignets 13,5 → 10,4 px), mais
  poignets du mannequin 16,7 → 24,0 px et tête et dos allongés plus loin du sol
  (6,8 et 3,8 cm). `mocap/calipso` inchangé.
- **Bras compris dans la région du tronc** : coudes plus bas que le dos sur le mannequin
  allongé, dos et tête relevés à 5 et 6 cm. Remplacé par le relèvement du haut du corps.
- **Lissage des mains étendu sur 2 écarts types** : mains posées plus hautes (médiane 1,4 et
  1,6 cm, p90 2,8 et 3,4 cm, main en l'air visible à l'image 195). Ramené à 1 écart type
  (médiane 1,2 et 1,4 cm, p90 2,3 et 2,8 cm).
- **`--lisser-bras` sur trial1** : écart à la source de 71° à l'image 109, en plein balancé
  rapide des bras (mouvement réel, vidéos à l'appui). Non appliqué.

## Mesures avant / après

Appuis réels : images où le point réel est au sol d'après la triangulation. Hauteur du
mannequin : point le plus bas de la région. Reprojection : écart médian (px) aux détections
2D, toutes caméras ; pour comparaison, keypoints triangulés 5,5 à 14 px, OpenSim 13 à 23 px.

### trial1

| Mesure | Avant | Après |
|---|---|---|
| Pied droit posé (réel) au-dessus de 1 cm | 54,3 % | 3,2 % |
| Pied gauche posé (réel) au-dessus de 1 cm | 13,7 % | 4,9 % |
| Hauteur p90 du pied posé, G / D | 1,5 / 2,3 cm | 0,6 / 0,2 cm |
| Appuis à ±1 cm (critère source) | 98,0 % | 99,0 % |
| Semelle d'appui p95 | 0,7 cm | 0,3 cm |
| Glissement des pieds réellement posés, G / D | 0,46 / 0,55 m | 0,42 / 0,49 m |
| Glissement, toutes images semelle < 2 cm, G / D | 0,52 / 1,33 m | 0,89 / 1,56 m |
| Corps sous -1 cm | aucune image | aucune image |
| Bassin, assise finale 246-248 (médiane) | 13,8 cm | 3,6 cm |
| Reprojection pieds / genoux / hanches / bras / poignets | 14,2 / 14,8 / 23,7 / 26,2 / 24,3 | 15,6 / 17,3 / 22,8 / 29,2 / 27,5 |

### trial2

| Mesure | Avant | Après |
|---|---|---|
| Mains posées : hauteur médiane / p90, G | 1,5 / 9,2 cm | 1,2 / 2,3 cm |
| Mains posées : hauteur médiane / p90, D | 2,3 / 9,1 cm | 1,4 / 2,8 cm |
| Coudes au sol : p90, G / D | 9,3 / 9,6 cm | 1,9 / 3,3 cm |
| Bassin (assise, allongée) : médiane / p90 | 3,3 / 6,9 cm | 0,1 / 1,5 cm |
| Dos (allongée) : p90 | 6,4 cm | 2,8 cm |
| Tête (allongée) : médiane / p90 | 4,1 / 6,2 cm | 2,3 / 5,8 cm |
| Pieds posés (réel) au-dessus de 1 cm, G / D | 27,5 / 24,3 % | 5,5 / 4,5 % |
| Appuis à ±1 cm (critère source) | 97,8 % | 95,6 % |
| Glissement des pieds réellement posés, G / D | 0,28 / 0,29 m | 0,28 / 0,28 m |
| Glissement, toutes images semelle < 2 cm, G / D | 0,55 / 0,72 m | 0,90 / 1,16 m |
| Corps sous -1 cm | aucune image | aucune image |
| Accélération p99 du coude droit (réel : 29 m/s²) | 70 m/s² | 27 m/s² |
| Reprojection pieds / genoux / hanches / bras / poignets | 18,5 / 17,1 / 20,1 / 18,8 / 16,7 | 19,6 / 18,3 / 21,7 / 19,1 / 20,3 |

Lecture :

- Le glissement « toutes images » augmente parce que des pieds qui flottaient à 2-5 cm en
  bougeant comptent désormais comme posés ; sur les images où le pied réel est posé, le
  glissement baisse (trial1) ou ne change pas (trial2).
- Le critère « appuis à ±1 cm » de trial2 baisse : il suit les appuis de la source, qui
  comptent aussi des pieds en mouvement au ras du sol ; le critère réel (pied posé et
  immobile) passe de 27 % à 5 % d'images en l'air.
- La reprojection perd 1 à 4 px (moins de 1 cm à 4 m) : poser la peau du mannequin, plus
  mince que la danseuse habillée, sur le sol abaisse ses articulations sous celles de la
  danseuse ; trial1 descend aussi de 1 à 2 cm debout (deux pieds posés). Contact jugé plus
  visible que cet écart.
- Reprojection Pose2Sim non refaite (aucune nouvelle triangulation retenue).

## Images

Planches face / profil, avant (ligne du haut) et après (ligne du bas), cadrage fixe :

![trial1 face](trial1_face.jpg)
![trial1 profil](trial1_profil.jpg)
![trial1 bas des jambes](trial1_face_pieds.jpg)
![trial2 face](trial2_face.jpg)
![trial2 profil](trial2_profil.jpg)

Projection dans les vues CALIPSO (trial2, images 6 et 60 ; vert : avant, magenta : après,
cercles blancs : détections 2D, croix jaunes : keypoints triangulés) : à l'image 6, hanches
après plus proches des hanches triangulées (assise au sol).

![vidéos trial2](video_trial2_avant_apres.jpg)

Application web, Panthéon (gauche : avant, droite : après) : main posée à 7,1 s (trial2),
assise et main au sol en fin de trial1.

![web avant après](web_pantheon_avant_apres.jpg)

Application Godot après synchronisation (Panthéon, trial2 à 1,0, 4,4 et 7,1 s, trial1 à 9,9 s) :

![godot après](godot_pantheon_apres.jpg)

## Causes situées dans les moteurs (rapportées, non corrigées)

- **Godot, Panthéon : bas du corps masqué par le sol.** À 7,1 s de trial2 (assise), les
  pieds, les fesses et le bas des jambes disparaissent dans le disque de porphyre ; même
  chose sans ombre (`--ombre=aucune`), donc indépendant de l'ombre. Même alignement que le
  web (`moteurs.mannequin.position` = 2,005 ; 0,025 ; -1,557 dans les deux copies) et même
  GLB : dans PlayCanvas, au même instant, le corps repose sur le disque. Dans la salle de
  lecture, l'appartement et le Capitole, Godot montre l'assise posée. Piste : compositing
  des gaussiennes de sol du Panthéon (grandes et floues) avec la profondeur du mesh
  dans GDGS, à examiner dans `godot/scripts` ou l'extension. Ce défaut correspond mot pour
  mot à « ne colle pas au sol » vu dans Godot.

  ![godot sol](godot_pantheon_sol.jpg)

- **Jardin** : mannequin posé à y = 0,03 (terre sous le trèfle), pieds noyés dans la
  végétation du décor dès que la caméra descend : effet du décor, pas du mannequin.
- **Crossfade de boucle (0,5 s)** : trial1 finit assise (bassin à 0,25 m) et repart debout
  (0,9 m) ; trial2 part accroupie et finit debout. Le crossfade de pose des deux moteurs
  mélange rotations et position du bassin sans contrainte de pied : pieds probablement en
  l'air ou sous le sol pendant ce crossfade. Non mesuré ici ; hypothèse à vérifier.
- Recalage : aucun au web (`web/src/main.js`), `auto_ground` désactivé dans Godot
  (`godot/scripts/mannequin.gd`, journal « sans recalage ») : les deux moteurs affichent
  le GLB tel quel, pieds au sol, comme attendu.

## Défauts restants

- Tête allongée 2 à 6 cm au-dessus du sol (trial2, 47-80) : orientation OpenSim du cou et de
  la tête ; crâne du mannequin plus petit que tête et cheveux réels.
- Pied droit de trial2 en l'air aux images 190-194 : pied qui balaie le sol (2 à 3 m/s),
  exclu des appuis.
- Début de trial2 (images 1-5) : genoux plus rapides que le réel pendant que le corps
  descend s'asseoir (pieds relevés jusqu'à 15 cm par IK) ; sous le crossfade de boucle.
- Bras de trial1 : 3 px de reprojection en plus ; écart de proportions bras MPFB / danseuse
  (rapport 0,90) inchangé ; poignets rapides (images 69, 78, 107) comme la source.
- Pistes non explorées : modèle de pose `performance` (RTMPose plus précis, téléchargement
  nécessaire, non fait) pour réduire l'écart de 8,6 et 8,8 px et les exclusions de caméras
  36527 / 36529 (sujet en bord de champ) ; correction du coude au sol par le plan de flexion.

## Fichiers

- Solveur : `retarget/retarget_bvh_to_mpfb.py` (options `--appuis`, `--deux-pieds`,
  `--lisser-mains`, `--lisser-bras` ; rapport : section `appuis`, courbes par image
  `support_*` et `foot_raise_*`), `retarget/outils_retouche.py` (`rest_coords`,
  `torso_indices`, mesure de régions), `tools/retarget.sh` (options trial1 / trial2).
- Validation : `retarget/validation/suivi_face_profil.py`, `retarget/validation/planche_suivi.py`.
- Produits : `blender/animation/trial{1,2}.blend` (layer de retouches conservé, vide),
  `assets/mannequins/mpfb_trial{1,2}.{glb,metrics.json}`, copies `web/assets/mannequins`
  et `godot/assets/mannequins`, `docs/img/retarget_trial{1,2}_{planche,contact}.png`,
  `docs/img/retarget_trial1_deformations.png`.
- Non-régression : `saut` et `waack` relancés sur des copies, résultats identiques
  (contact, épinglage, glissement, courbes par image à 0,1 mm près).

Reproduire : `tools/retarget.sh trial1`, `tools/retarget.sh trial2`, puis
`tools/sync_web_assets.sh --no-lod` et `tools/sync_godot_assets.sh`. Planche de suivi :

```
blender -b blender/animation/trial2.blend --python retarget/validation/suivi_face_profil.py -- \
    /tmp/suivi_apres 5 30 60 90 115 140 175 195 --centre -0.009 -0.109
python3 retarget/validation/planche_suivi.py trial2_profil.jpg profil avant=/tmp/suivi_avant après=/tmp/suivi_apres
```
