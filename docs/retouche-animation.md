# Retouche de l'animation dans Blender

La chaîne automatique (Pose2Sim, puis retargeting scripté) donne une animation
mesurée, mais pas forcément crédible partout. Les défauts restants sont :

- l'aine qui s'écrase en flexion profonde ;
- la cuisse qui traverse le ventre en fin de `trial1` ;
- quelques glissements de pieds ;
- un corps qui frôle le sol.

Ces défauts se corrigent à la main : weight painting, poses corrigées.

Avant cette étape, chaque relance du script recréait l'humain et écrasait le
`.blend`. Désormais, le personnage, l'animation automatique et les retouches
manuelles sont séparés : un script peut être relancé sans détruire le travail
fait à la main.

## Fichiers

| Fichier | Contenu | Produit par | Retouche manuelle |
|---|---|---|---|
| `blender/mannequin.blend` | humain MPFB habillé (combinaison, peau et yeux texturés, réunis dans l'objet `mannequin`), squelette `game_engine` (53 os), weights (4 influences par vertex), action « amplitudes » | `retarget/build_mannequin.py --tenue …` (jamais écrasé sans `--force` ; commande exacte : [README](../README.md#reproduire)) | weight painting, corps et tenue |
| `blender/animation/<prise>.blend` | mannequin **lié** (library override), squelette source, stack d'animation, markers, textes `LISEZMOI` et `outils_retouche.py` | `tools/retarget.sh <prise>` (crée, ou rouvre et met à jour) | poses, sol, pieds |
| `assets/mannequins/mpfb_<prise>.glb` | GLB final (mannequin et animation `<prise>`) | `tools/export_animation.sh <prise>` | – |
| `assets/mannequins/mpfb_<prise>.metrics.json` | échelle, contact au sol, glissement, layers, GLB | solveur puis export | – |

Le mannequin est lié depuis un seul fichier. Des weights repeints dans
`mannequin.blend` valent donc pour toutes les prises, au prochain export.

## Stack d'animation

Le squelette `mannequin_rig` de chaque fichier de travail porte trois layers.
Ils sont visibles dans le NLA Editor, et chacun peut être coupé pour comparer.

| Layer (de bas en haut) | Action | Mode | Contenu | Régénéré par le script |
|---|---|---|---|---|
| track `mocap` (verrouillée) | `<prise>_mocap` | Remplacer | sortie du solveur, une keyframe par image | oui |
| track `nettoyage_auto` | `<prise>_auto` | Combiner | corps relevé où il traverse le sol, foot locking sur les appuis | oui |
| action active | `<prise>_retouches` | Combiner | retouches manuelles | **non, conservée** |

En mode Combiner, un layer ne contient que des corrections. Les rotations
se composent avec celles du dessous, les positions s'ajoutent. La mocap reste
intacte en dessous.

L'export échantillonne à chaque image la stack évaluée par Blender (mode
`SCENE` de l'exporter glTF), en une seule animation nommée d'après la prise.
Ce que montre le viewport est donc ce que jouent Godot et PlayCanvas. Contrôle :
positions des articulations relues dans le GLB réimporté, identiques à
l'évaluation dans Blender (écart de 0,0 mm, retouches comprises).

## Nettoyage automatique

Le module `retarget/outils_retouche.py` sert à deux usages : il est appelé par
le solveur, et il fournit le panneau de Blender. Le solveur l'applique au layer
`nettoyage_auto`. Toutes les mesures portent sur les vertices du mesh déformé.

- **Corps sous le sol** : sur les images où un point du corps passe sous
  z = 0 (corps allongé, réceptions de saut), le bassin est relevé de la profondeur
  de pénétration. La correction est entière sur ces images, avec une transition
  lissée autour.
- **Foot locking** : une phase d'appui est détectée quand la semelle est à
  moins de 3 cm du sol et que son centre avance à moins de 0,3 m/s, pendant au moins
  5 images.
  - Le centre de la semelle est maintenu à sa position médiane sur la phase.
  - Le décalage est reporté sur la cheville, et la jambe est résolue par IK
    analytique à 2 os. Le plan du genou est conservé, le pied garde son orientation.
  - Un fondu de 3 images est appliqué aux bords de chaque phase.
  - Le genou reste plié d'au moins 15° (ou autant que dans la mocap, si elle le
    plie moins). Quand le corps s'éloigne du pied verrouillé, le pied cède de
    quelques millimètres. Sans cette limite, la jambe se tendait à fond puis se
    repliait d'un coup à la fin de l'appui (`trial2`, genou droit : 3,6° puis
    16,4° d'une image à l'autre).
  - Une phase où le pied s'écarte de plus de 15 cm de sa médiane est laissée telle
    quelle : c'est un déplacement réel, pas un glissement. Elle est alors signalée
    dans la timeline.

| | `trial1` avant | `trial1` après | `trial2` avant | `trial2` après |
|---|---|---|---|---|
| Appuis à ±1 cm du sol | 97,5 % | 98,0 % | 98,7 % | 97,8 % |
| Vitesse médiane du pied posé (G / D) | 0,087 / 0,102 m/s | 0,001 / 0,012 m/s | 0,099 / 0,095 m/s | 0,000 / 0,000 m/s |
| Glissement cumulé, pied à moins de 2 cm (G / D) | 1,01 / 1,72 m | 0,52 / 1,33 m | 1,22 / 1,27 m | 0,55 / 0,72 m |
| Images où le corps passe sous −1 cm | 3 | 0 | 13 | 0 |
| Phases d'appui verrouillées (G / D) | – | 4 / 4 | – | 6 / 5 |
| Images où le pli minimal du genou fait céder le pied | – | 44 | – | 9 |

Le glissement cumulé restant ne vient pas des phases d'appui. Il se concentre
sur les images de réception, où le pied arrive encore en mouvement, et sur la fin
de `trial1` (assise au sol, où les jambes glissent réellement).

![Contact au sol de trial1 après nettoyage](img/retarget_trial1_contact.png)

## Retoucher une prise

### 1. Ouvrir le fichier de travail

Ouvrir `blender/animation/trial1.blend` dans Blender 5.3. Blender signale que
le fichier contient un script : choisir « Autoriser l'exécution ». À défaut,
exécuter une fois le texte `outils_retouche.py` (Text Editor, bouton
Exécuter). L'onglet **CALIPSO** apparaît dans la sidebar (touche N) du
viewport.

Les markers `auto·` de la timeline marquent les sauts et les phases non
verrouillées. Ils sont régénérés à chaque relance. Les markers posés à la main
restent.

### 2. Corriger une pose

1. Sélectionner `mannequin_rig`, passer en mode Pose et se placer sur l'image voulue.
2. Tourner l'os, puis insérer une keyframe (I). La keyframe va dans `<prise>_retouches`, et
   Blender la calcule pour que la pose obtenue soit celle qui est affichée.
3. Pour une correction étalée dans le temps, poser une keyframe neutre avant et après
   la zone : Alt+R sur l'os, puis I.

Exemple : la cuisse droite qui traverse le ventre en fin de `trial1`. Écarter
`thigh_r` sur les dernières images, avec une keyframe neutre une seconde avant.

### 3. Sol et pieds : onglet CALIPSO

Les outils agissent sur la preview range (Ctrl+Alt+P dans la timeline) ou, à
défaut, sur toute la scène. Ils écrivent dans le layer de retouches, et
s'annulent par Ctrl+Z.

Le layer `nettoyage_auto` a déjà traité toute la prise. Lancés sur la prise
entière sans autre changement, les outils trouvent donc peu à faire. Ils
répondent alors « rien à corriger » et n'écrivent aucune keyframe. Ils servent
surtout :
- après une pose corrigée à la main, qui a fait glisser un pied ou l'a enfoncé
  dans le sol ;
- sur une plage choisie, avec des seuils différents de ceux du nettoyage
  automatique.

Chaque bouton affiche le résultat en bas du panneau : images modifiées et
amplitude de la correction.

| Bouton | Effet |
|---|---|
| Mesurer | Semelle la plus basse, images où le corps passe sous le sol, glissement des pieds. Ne modifie rien. |
| Semelles au sol | Pose la semelle la plus basse à z = 0 sur chaque image où les pieds portent le corps. Laissées telles quelles : les images de saut (« Ignorer les envols ») et celles où une autre partie du corps est plus basse que les semelles (genou, main, assise). Le corps n'est jamais descendu sous le sol. |
| Rien sous le sol | Relève le corps là où il traverse le sol. |
| Verrouiller les pieds | Immobilise les pieds sur leurs appuis détectés (gauche, droit ou les deux). Seuils réglables : hauteur et vitesse d'appui, écart max, pli minimal du genou. Compter environ 10 s pour la prise entière. |
| Clés neutres (pinceau, ligne des retouches) | Retire du layer les keyframes sans effet (rotation nulle, décalage nul). Le résultat ne change pas (écart inférieur au millimètre) et le layer redevient éditable à la main. |
| Réglages par défaut (flèche, en bas) | Rétablit les seuils d'origine. |

Les réglages ne s'appliquent qu'au prochain clic sur un bouton : déplacer un
curseur ne change rien à l'écran. Ils sont enregistrés dans le fichier. Une
hauteur d'appui trop faible ou une vitesse trop basse empêchent toute détection
d'appui ; le message le signale alors.

Les réglages communs sont le fondu (images de transition aux bords de la plage) et
le lissage.

#### Mettre à jour les outils dans un fichier ouvert

Le texte `outils_retouche.py` embarqué dans le fichier de travail est une
copie. `tools/retarget.sh` la remplace à chaque relance. Pour charger une
version plus récente du dépôt sans relancer, coller dans la console Python de
Blender :

```python
t = bpy.data.texts["outils_retouche.py"]; t.from_string(open(bpy.path.abspath("//../../retarget/outils_retouche.py"), encoding="utf-8").read()); t.as_module().register()
```

Le panneau est remplacé aussitôt. La nouvelle copie est conservée au prochain
enregistrement.

#### Main posée au sol : `retarget/retouche_bras.py`

Quand une main est posée au sol, la mocap peut faire tourner le bras sur
lui-même. L'épaule passe près d'une singularité des angles d'OpenSim, ou le
coude est presque tendu : la rotation du bras et la pronation ne sont alors plus
définies. Le coude pivote autour de l'axe épaule-poignet et la main tourne sur
place. Le script corrige une plage d'appui donnée, en ligne de commande, fichier
fermé dans Blender :

```bash
blender -b blender/animation/enchainement.blend --python retarget/retouche_bras.py -- \
    --cote d --debut 350 --fin 385 --fondu 6      # --essai : rapport sans enregistrer
tools/export_animation.sh enchainement
```

Sur la plage, la fonction `lock_hand` de `outils_retouche.py` :
- immobilise la main à sa position médiane, paume au sol, doigts tournés à
  l'opposé du bassin (`--cap` pour imposer une direction) ;
- abaisse le poignet jusqu'au sol. Si l'épaule est trop haute pour le bras, la
  main s'incline doigts vers le bas ;
- fait tourner le coude autour de l'axe épaule-poignet à vitesse constante,
  entre ses valeurs aux bords de la plage ;
- reporte la moitié de la torsion de la main sur l'avant-bras, comme le solveur.

Les corrections vont dans le layer de retouches, avec un fondu aux bords. Les
images hors de la plage ne changent pas. Sur `enchainement`, main droite de 350
à 385 (images 110 à 145 de `trial2`), la vitesse maximale du bras passe de 42,5
à 10° par image. Le pivot du coude ne fait plus de tour complet, et aucune
partie du corps ne passe sous le sol.

### 4. Weight painting

![Action « amplitudes » de mannequin.blend](img/mannequin_amplitudes.jpg)

1. Ouvrir `blender/mannequin.blend`. L'action « amplitudes » parcourt 21 poses
   extrêmes (accroupi, assis, écarts, bras levés, torsions des avant-bras,
   tronc, tête), repérées dans la timeline.
2. Sélectionner le squelette, puis le mesh (mesh actif), et passer en
   mode Weight Paint. Ctrl+clic sur un os sélectionne son vertex group.
3. Ne pas modifier les groupes `body`, `helper-*` et `body_eyes` : ce sont les
   masques MPFB, pas des os.
4. Avant d'enregistrer, appliquer Poids > Limiter le total (4), puis Poids >
   Normaliser tout. Les moteurs n'utilisent que 4 influences par vertex, et
   l'export signale les vertices qui en ont davantage.
5. Dans le fichier de travail : Outliner, affichage « Fichier Blender », clic
   droit sur `mannequin.blend` > Recharger.

Zones à reprendre en priorité :

| Zone | Vertex groups |
|---|---|
| Aine et fessiers en flexion profonde | `thigh_*`, `pelvis`, `spine_01` |
| Aisselles, bras levés | `clavicle_*`, `upperarm_*`, `spine_03` |
| Poignets en torsion | `lowerarm_*`, `hand_*` |

Les moteurs déforment par skinning linéaire : le dual quaternion de Blender ne
passe pas dans le glTF. Les corrections doivent donc se faire dans les weights,
pas dans le mode de déformation.

### 5. Exporter

Enregistrer le fichier de travail, puis :

```bash
tools/export_animation.sh trial1      # GLB + métriques, fichier de travail lu sans être modifié
tools/sync_godot_assets.sh            # copie dans godot/assets/
tools/sync_web_assets.sh              # copie dans web/assets/
```

## Relancer la chaîne automatique

`tools/retarget.sh trial1` rouvre le fichier de travail existant. Il régénère :
- les layers `mocap` et `nettoyage_auto` ;
- le squelette source ;
- les markers `auto·` ;
- les textes embarqués.

Il conserve l'action de retouches et le reste de la scène, et garde une copie
de sauvegarde `.blend1`. Le fichier doit être fermé dans Blender pendant la
relance. Options utiles :
- `--no-foot-lock` : sans foot locking ;
- `--no-auto` : layer automatique vide ;
- `--knee-min 10` : pli minimal du genou pendant le foot locking (15° par défaut) ;
- `--reset-retouches` : vide le layer de retouches. Le travail manuel est
  perdu, hormis la copie `.blend1`.

Après une relance, les retouches s'appliquent sur la nouvelle mocap comme des
corrections relatives. Elles restent valables tant que le solveur ne change pas
profondément la pose.

## Limites

- Les objets `mannequin`, `mannequin_rig` et la collection `mannequin` de
  `mannequin.blend` ne doivent pas être renommés : le lien en dépend.
- Le foot locking bloque la position horizontale, pas la rotation.
  Un pivot sur la pointe devient un pivot autour du centre de la semelle.
- Les outils écrivent une keyframe par image, mais seulement là où ils corrigent
  quelque chose. Les keyframes neutres sont retirées aussitôt. Pour retoucher ensuite
  à la main, mieux vaut travailler en dehors des plages corrigées, ou après coup
  dans le Graph Editor.
- Le pli minimal du genou laisse le pied céder de quelques millimètres en fin
  d'appui, quand la jambe de la mocap est presque tendue (fin de `trial1` : pied
  droit à 1,2 cm/s en vitesse médiane).
