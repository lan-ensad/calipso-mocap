# Ombre et lumière du mannequin dans les décors

Objectif : donner l'impression que le mannequin est vraiment dans le décor. Deux conditions : son ombre se pose sur les bons objets, et la lumière qu'il reçoit est celle de la pièce.

## 1. L'ombre

Un décor en gaussian splatting est un nuage de taches colorées : pas de surface, pas de depth buffer. Un *shadow catcher* classique, plan invisible posé au sol, ignore donc qu'une table se trouve devant lui, et dessine l'ombre par-dessus la table.

![Principe](tests/ombres-decors/principe.png)

Solution : poser la question au décor lui-même, à chaque image.

1. Depuis la lumière, photographier le mannequin seul : c'est la **shadow map**.
2. Pour chaque point visible du décor, chercher s'il est derrière le mannequin vu de la lumière.
3. Si oui, l'assombrir.

| | Web (PlayCanvas) | Godot |
|---|---|---|
| Qui pose la question | chaque gaussienne, avant d'être dessinée | chaque pixel, une fois le décor dessiné |
| Fichier | `web/src/ombre-splat.mjs` | `godot/shaders/shadow_screen.gdshader`, `godot/scripts/screen_shadow.gd` |

### Un shader par décor ?

Non : **un seul shader par moteur, commun aux cinq décors**. Il ne connaît aucun décor en particulier. Seuls quelques nombres changent, lus dans `assets/splats/<décor>.align.json`, section `lumiere` :

| Réglage | Sens | Exemple, Appartement |
|---|---|---|
| `azimut_deg` | direction d'où vient la lumière | −13,5° (baie vitrée) |
| `elevation_deg` | hauteur de la lumière | 28° |
| `force_ombre` | 0 = invisible, 1 = noire | 0,52 |
| `penombre` | flou qui grandit avec la distance | 0,4 |

## 2. La lumière reçue par le mannequin

Avant, une même lumière blanche fixe éclairait le mannequin dans tous les décors ; dans l'Appartement, elle venait du côté opposé aux fenêtres. Désormais, dans l'Appartement et la Salle de lecture, la lumière vient du décor :

1. **Photo à 360°** du décor, prise depuis la place du mannequin (`<décor>.env.png`, 45 ko). Les deux moteurs savent s'en servir comme lumière ambiante : mur crème à gauche, teinte crème sur le flanc gauche.
2. **Source principale** (soleil ou spots) lue sur les ombres déjà présentes dans le décor : direction des bandes de soleil sur le tapis, longueur de l'ombre de la banquette.
3. **Intensité** calée sur des objets blancs du décor (chaises, plateau de table, pilier).
4. **Creux du corps** (aisselles, menton, entrejambe) légèrement assombris, une fois pour toutes, dans le fichier du mannequin. Sans cela, un corps à contre-jour paraît découpé dans du carton.

![Avant, après](img/eclairage_avant_apres.jpg)

Contrôle : une sphère blanche placée à l'endroit du mannequin donne la même couleur dans les deux moteurs et dans le calcul, à 0,04 près, sur cinq directions.

Les trois autres décors gardent la lumière fixe. Petit jardin : le ciel manque dans la capture, la photo à 360° y est noire. Capitole et Panthéon : même procédé possible.

## 3. Ajouter ou corriger un décor

1. Dans `tools/echelle/ecrire_alignements.py`, remplir `lumiere` : direction lue sur les ombres du décor, puis `directe`, `environnement` et `environnement_gain`.
2. `python3 tools/echelle/ecrire_alignements.py`, puis `python3 tools/echelle/eclairage.py <décor>` : photo à 360° et mesures.
3. Caler l'intensité (`ETALONNAGE` dans `eclairage.py`) sur un objet blanc du décor.
4. `tools/sync_web_assets.sh --no-lod` et `tools/sync_godot_assets.sh`.

Aucun shader à toucher.

## 4. Exposition, teinte et mode rave

Bouton **Image** des deux applications : trois curseurs (exposition de −3 à +3 EV, teinte, force de la teinte) et une remise à zéro. Décor et mannequin reçoivent le même réglage.

Bouton **Rave** (touche R) : décor plongé dans le noir, quatre projecteurs mobiles colorés, faisceaux visibles, pulsation à 130 battements par minute. Deux projecteurs suivent le mannequin, deux balaient la salle.

**Danse et musique.** Le mannequin passe à la danse Waack ([capture](../mocap/aist_waack/README.md), 64 temps à 130 BPM), sur une boucle de 64 temps au même tempo. Danse et lumières suivent l'horloge de la musique : écart de 8 ms sur le web, 17 ms dans Godot, raccord de boucle compris à 30 ms près. Son coupé (haut-parleur ou touche M), la musique continue en silence et tout reste calé.

**Entrer et sortir.** La rave passe toujours à la prise 4 (Waack). Choisir une autre prise arrête la rave et la musique ; le bouton Rave, lui, ramène à la prise d'avant.

![Réglages et rave](img/ambiance_rave.jpg)

| | Web | Godot |
|---|---|---|
| Code | `web/src/ambiance.mjs`, shader dans `ombre-splat.mjs` | `godot/scripts/ambiance.gd`, `shaders/rave_screen.gdshader`, `shaders/beam.gdshader` |
| Au lancement | `?exposition=1&teinte=200&force=50`, `?rave=1` | `--exposition=1 --teinte=200 --force=50`, `--rave` |
| Ombres du mannequin en rave | une par projecteur | une par projecteur |
| Coût de la rave (RTX 3080, 1920 × 1080) | 0 à 4 ms par image | 2 à 8 % d'images par seconde |
| Disponible | WebGL2 et WebGPU | réglages partout, rave avec Forward+ seulement |

- **Principe.** Pas besoin du mesh de la partie suivante : chaque point du décor est éclairé selon sa position dans les faisceaux. En contrepartie, les meubles ne projettent pas d'ombre et ne bloquent pas la lumière.
- **Sécurité.** Épilepsie photosensible : pulsation douce à 2,2 éclats par seconde, sous la limite recommandée de 3, et aucun stroboscope. Sur le web, pulsation supprimée et mouvements ralentis si le système demande moins d'animations ; dans Godot, option `--calme`.
- **Ombres colorées.** Une ombre n'éteint que son projecteur : elle prend la couleur des autres. Sur le web, quatre shadow maps, et un éclairage calculé par pixel pour les gaussiennes touchées par un faisceau ; les fragments à moins de 4 % d'opacité sont ignorés pendant la rave pour en limiter le coût.
- **Limite.** Dans Godot, caméra placée dans l'épaisseur d'un mur ou derrière un voile de gaussiennes : image presque noire, car le shader éclaire ce voile et non la scène.
- **Réglages.** Chorégraphie, couleurs et tempo sont des constantes en tête de `ambiance.mjs` et `ambiance.gd`, à garder accordées.

## 5. Changer la lumière du décor lui-même (relighting)

La lumière d'origine est **baked** dans les gaussiennes : couleur de l'objet et éclairage y sont mélangés. Trois niveaux de difficulté :

| Souhait | Difficulté | Moyen |
|---|---|---|
| Teinte, exposition, ambiance générale | facile, fait (partie 4) | multiplier les couleurs |
| Projecteurs sans ombre des meubles | facile, fait (mode rave) | éclairer chaque point selon sa position |
| Lampes avec ombres et relief des meubles | moyen, essai concluant sur le web | mesh simplifié du décor (5 à 11 Mo), qui reçoit les lampes et transmet leur lumière aux gaussiennes |
| Effacer le soleil d'origine, changer l'heure de façon réaliste | difficile | séparer matière et lumière : encore du domaine de la recherche |

![Essai de relighting](img/relighting_essai.jpg)

Essai réalisé avec le script fourni par PlayCanvas, hors du projet : les meubles et le mannequin projettent de nouvelles ombres, 190 à 265 images par seconde sur une RTX 3080. Deux défauts : murs bosselés, car le mesh est approximatif, et taches de soleil d'origine toujours visibles sous la nouvelle lumière. Un résultat propre demanderait de lisser le mesh, et de fusionner cet effet avec celui des ombres, qui utilisent le même hook de shader. Dans Godot, l'addon GDGS propose un relighting par gaussienne, à préparer dans l'éditeur ; non essayé, et à adapter au chargement direct des fichiers `.sog`.

## Pour aller plus loin

Mesures, variantes comparées et limites : [évaluation des ombres](tests/ombres-decors/README.md).
