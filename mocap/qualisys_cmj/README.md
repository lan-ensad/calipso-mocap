# Saut vertical (CMJ) : données d'exemple Qualisys

Passage de Pose2Sim sur la prise « Dynamic 1 » du jeu *markerless example data
for PRISMA* de Qualisys : un homme saute sur place, bras libres. 9 caméras Miqus
vidéo, 85 i/s, 436 images (5,1 s).

![Keypoints Pose2Sim (vert) et centres articulaires de référence (rouge)](planche.jpg)

## Origine de la calibration

Aucun fichier de calibration n'est livré avec les vidéos, mais **les `.qtm` la
contiennent**. Il ne s'agit donc pas d'une estimation : position, orientation,
focales, centre optique, distorsion et recadrage sont ceux calculés par QTM le
16 avril 2026 à 07:48, neuf minutes avant la prise (07:57).

`scripts/extraire_calibration.py` lit ces valeurs et écrit
`calibration/Calib_qualisys.toml` (valeurs brutes dans `calibration_qtm.json`).
Le format `.qtm` n'étant pas documenté, deux points ont été déduits :

- le sens des champs, par comparaison avec le `.qca.txt` de la session CALIPSO ;
- l'ordre des lignes de la matrice de rotation (permuté par rapport au `.qca`).

Contrôles effectués :

| Contrôle | Résultat |
|---|---|
| Résidu de calibration enregistré par QTM | 0,61 à 1,37 mm selon la caméra |
| Bords des plateformes de force (coins lus dans le `.c3d`) projetés dans les 9 vues | écart médian 1,4 px (≈ 5 mm), 95e centile 3,5 px, jeu entre plaques compris |
| Numéros de série et numéros de caméra | identiques à ceux des noms de vidéos |
| Synchronisation | 436 images partout ; meilleur accord avec le `.c3d` sans décalage |

Les caméras 14 (23606) et 18 (21548) sont montées sur le côté. OpenCV ignore
l'orientation EXIF : sans correction, le sujet apparaîtrait couché. Les deux
vidéos sont redressées, sous le même nom, et leur calibration tournée d'autant.

## Reproduire

```sh
tools/prepare_mocap_qualisys.sh            # calibration, liens, 2 vidéos redressées
cd mocap/qualisys_cmj/dynamic1
../../../.venv/bin/python -c 'from Pose2Sim import Pose2Sim; Pose2Sim.runAll(do_calibration=False, do_synchronization=False)'

# Évaluation (depuis mocap/qualisys_cmj)
SRC="../../data/raw/qualisys/Joe Doe_02/2026-09-25_CMJ/Dynamic 1.c3d"
T=dynamic1/pose-3d/dynamic1_0-435_filt_butterworth.trc
M=dynamic1/kinematics/dynamic1_0-435_filt_butterworth_LSTM.mot
PY=../../.venv/bin/python
$PY scripts/verifier_calibration.py "$SRC" calibration/Calib_qualisys.toml dynamic1/videos
$PY scripts/evaluer.py "$SRC" "$T" "$M"
$PY scripts/planche.py "$SRC" "$T" calibration/Calib_qualisys.toml dynamic1/videos planche.jpg
```

Durée sur 16 cœurs : 10 min 40 s pour la pose 2D, 40 s pour la suite.

Réglages différents de CALIPSO (`Config.toml`) : seuil de triangulation de 8 px
au lieu de 15, distorsion prise en compte, masse mesurée par les plateformes.

## Qualité mesurée

Le `.c3d` ne contient aucun marqueur, mais la cinématique calculée par Qualisys
(PRISMA, sans marqueurs elle aussi) et les forces au sol à 425 Hz. Comparaison
dans le même repère, sans recalage.

| Mesure | Valeur |
|---|---|
| Reprojection moyenne | 5,2 px (≈ 20 mm) ; CALIPSO : 8,6 px |
| Caméras exclues | 0,16 en moyenne ; 23606 à 6 %, les autres à 3 % au plus |
| Écart aux centres articulaires PRISMA | 20 mm en moyenne (9 mm à la cheville, 33 mm à la hanche droite) |
| … dont écart variable, biais constant retiré | 13 mm RMS |
| Erreur RMS des marqueurs OpenSim | 2,8 cm |
| Flexion du genou, écart RMS à PRISMA | 3° (`.trc`), 4° (OpenSim) ; maximum 113° et 108° contre 115° |
| Vol (pieds décollés) | 2,15 à 2,61 s ; plateformes : 2,16 à 2,62 s |
| Hauteur du saut | 23,2 cm (hanches depuis l'envol) ; PRISMA 25,0 ; plateformes 26,6 (temps de vol) et 24,2 (impulsion) |
| Taille estimée | 1,75 m |

## Limites

- PRISMA reste une estimation vidéo, pas une ground truth : l'écart mesure un
  accord entre deux méthodes. Seules les plateformes sont une mesure physique.
- Biais d'environ 16 mm vers le bas aux hanches : définitions différentes
  du centre articulaire entre RTMPose et PRISMA.
- Fiche du sujet peu fiable (1,83 m, 67 kg, « Joe Doe ») : 62 kg mesurés au sol.
- Convention de distorsion non vérifiable dans ces images. Effet sur la 3D :
  0,6 mm en moyenne, 3 mm au plus.
- `_LSTM.trc` : marqueurs synthétiques, réseau entraîné à 60 i/s, ici à 85 i/s.
- « Static 1 » n'est pas une prise distincte : même horodatage, mêmes 51
  premières images. Non traitée.
- Le filtrage de Pose2Sim perd la dernière image (435 sur 436). Première ligne
  du `.bvh` : pose par défaut d'OpenSim, à ignorer, comme pour CALIPSO.
- Vidéos et licence : conditions de réutilisation du jeu d'exemple non fournies
  avec les fichiers. Visage flouté dans la planche.
