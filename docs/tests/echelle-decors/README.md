# Échelle, lumière et position du mannequin dans les cinq décors

Test du 12 décembre 2026. Les reconstructions de superspl.at ne sont pas métriques. Pour chaque décor, cette note mesure un ou plusieurs objets de taille connue dans le nuage aligné, en déduit une échelle, puis la contrôle par un rendu du mannequin MPFB (1,66 m, échelle 1) placé dans le décor mis à l'échelle. Elle fixe aussi une direction de lumière et une position de mannequin. Les valeurs sont écrites dans la section `moteurs` de `assets/splats/<nom>.align.json`, seul fichier du dépôt modifié en dehors de `tools/echelle/` et de ce dossier.

## Conventions

- Repère monde : Y vers le haut (glTF, Godot, PlayCanvas), `monde = echelle × (Rz(180°) × brut + position)`.
- `lumiere.azimut_deg` : angle autour de +Y de la direction d'où vient la lumière, 0 = depuis +Z, 90 = depuis +X.
- `lumiere.elevation_deg` : élévation au-dessus de l'horizon.
- `lumiere.force_ombre` : 0 = pas d'ombre, 1 = ombre noire. Valeurs faibles pour un ciel diffus.
- `lumiere.penombre` : facultatif, web seulement ; flou ajouté par mètre entre le corps et le décor (1,1 par défaut, [note](../ombres-decors/README.md)).
- `mannequin.position` : coordonnées monde après mise à l'échelle. Le `y` vaut le sol local mesuré sous le mannequin, à quelques centimètres de 0.
- `mannequin.yaw_deg` : rotation autour de +Y du mannequin, qui regarde vers +Z à yaw 0. Le yaw retenu tourne la danseuse vers la caméra auteur : `atan2(cam.x − x, cam.z − z)`.

## Synthèse

| Décor | Référence(s) | Mesure à l'échelle 1 | Échelle | Incertitude | Lumière (élév. / azim. / force) | Mannequin `[x, y, z]` | yaw |
|---|---|---|---|---|---|---|---|
| Capitole (principal) | main du colosse 1,66 m ; rois barbares 3,15 m ; dalles de l'Hadrianeum ≈ 2 m ; tête 2,60 m | 1,40 ; 2,73 / 2,70 ; 1,80 ; 2,44 m | **1,15** | ± 0,05 (1,07–1,19 selon la référence) | 60° / −90° / 0,35 | `[-1.022, -0.045, 2.479]` | −135,4° |
| Panthéon | diamètre de la rotonde 43,3 m ; hauteur au bord de l'oculus ≈ 42,8 m | 24,15 ; 23,80 m | **1,79** | ± 0,02 | 80° / −143° / 0,5 | `[2.005, 0.025, -1.557]` | 127,4° |
| Salle de lecture | 2 tables 0,74 m ; assises 0,45 m | 1,650 / 1,665 ; 1,01 m | **0,445** | ± 0,015 | 70° / 180° / 0,5 ¹ | `[2.15, 0.015, 0.65]` | −145,0° |
| Appartement | table 0,75 ; plan de travail 0,91 ; assise 0,43 ; porte 2,0–2,1 m | 0,755 ; 0,945 ; 0,445 ; 1,98 m | **1,0** | ± 0,03 | 28° / −13,5° / 0,52 ¹ | `[-2.3, -0.025, -0.35]` | −157,9° |
| Petit jardin | treillage 1,8–2,4 m ; capucines 5–6 cm ; lis 9–13 cm | 4,19 ; 0,13 ; 0,22 m | **0,5** | ± 0,1 | 60° / 100° / 0,3 | `[0, 0.03, 0]` | 46,9° |

¹ Valeurs révisées le 12 décembre 2026 d'après les ombres réelles du décor ; les paragraphes « Lumière » de ces deux scènes, plus bas, décrivent le premier réglage ([ombre et lumière](../../ombres.md)).

Contrôle indirect par la hauteur de la caméra auteur après mise à l'échelle : 3,09 m (Capitole), 3,20 m (Panthéon), 1,84 m (salle de lecture), 1,10 m (appartement), 1,25 m (jardin). Ces hauteurs restent plausibles pour une prise de vue à la main ou une caméra virtuelle d'auteur.

## Méthode et reproduction

Scripts dans `tools/echelle/` (Python 3, numpy, scipy, matplotlib ; Blender 5.3 headless pour les rendus) :

| Script | Rôle |
|---|---|
| `sog.py` | Décodage SOG v2 (positions, échelles, couleur, opacité, normales des gaussiennes) et passage au repère monde de la section `moteurs`. |
| `cartes.py`, `coupe.py` | Cartes vues de dessus (sol, mobilier, hauteur maximale) et élévations orthographiques d'une boîte, avec grille métrique, pour repérer les objets. |
| `mesures.py` | Mesures reproductibles et figures `*_mesures.jpg`. Sommets par centile élevé dans une boîte serrée, plateaux et sols par pic d'histogramme (pas de 5 mm), cercle ajusté pour le Panthéon. Les bases lues sur un profil (socle, corniche) sont notées en clair. |
| `lumiere.py` | Régression du shading `L = k0 + k·n` sur les gaussiennes plates d'une zone : direction dominante de la lumière et caractère directionnel `|k|/k0`. |
| `espace_libre.py`, `placement.py` | Carte de distance au plus proche obstacle entre 0,3 et 1,9 m au-dessus du sol local, visibilité depuis la caméra auteur, occultation, yaw. |
| `ecrire_alignements.py` | Valeurs retenues, sol local et yaw recalculés, écriture de `moteurs` (JSON `indent=1`, `ensure_ascii=False`). |
| `controle_blender.py`, `rendus_controle.py` | Rendus EEVEE (8 samples, 640 × 640) depuis la caméra auteur et une caméra de contrôle. L'ombre du mannequin vient d'une seconde passe : plan blanc au sol, décor masqué, puis assombrissement du rendu. Les gaussiennes ne projettent pas d'ombre, sinon la coquille de ciel masquerait le soleil. |

Commandes :

```sh
cd tools/echelle
python3 mesures.py ../../docs/tests/echelle-decors        # tableau des mesures + figures
python3 lumiere.py capitoline-courtyard -11 9.5 0.4 5 -6.55 -3.5 -0.8 1.6 2.2
python3 espace_libre.py capitoline-courtyard 1.15 /tmp/carte.png -1.022 2.479
python3 ecrire_alignements.py --sec                        # affiche sans écrire
python3 rendus_controle.py /tmp/rendus                     # 10 rendus, ≈ 10 s chacun
```

Sources des dimensions : fiches des Musei Capitolini (main droite MC 786 : 166 cm ; tête scu 757 : 260 cm ; roi barbare prisonnier MC 773 : 315 cm) ; judaism-and-rome.org pour les dalles de provinces de l'Hadrianeum (≈ 2 m) ; diamètre et hauteur du Panthéon donnés par l'exercice (43,3 m) ; normes de mobilier courantes.

## Cour du Capitole (décor principal)

![Mesures Capitole](capitole_mesures.jpg)

| Référence | Réel | Mesuré (éch. 1) | Échelle |
|---|---|---|---|
| Main droite du colosse de Constantin, piédestal → bout de l'index levé | 1,66 m | 2,71 − 1,31 = 1,40 m | 1,19 |
| Roi barbare prisonnier, portique du fond (deux statues), corniche du piédestal → tête | 3,15 m | 2,73 et 2,70 m | 1,155 et 1,165 |
| Dalles de provinces de l'Hadrianeum, mur sud (trois dalles) | ≈ 2,0 m | 1,77 / 1,77 / 1,87 m | 1,11 |
| Tête du colosse, bas du buste → sommet | 2,60 m | 4,62 − 2,18 = 2,44 m | 1,07 |
| Pied du colosse (contrôle) | « plus de 2 m » | ≈ 1,75–1,9 m | > 1,05–1,14 |

Échelle retenue : 1,15, médiane des cinq références, incertitude ± 0,05. La tête reste en retrait. Sa hauteur publiée est ambiguë : 2,60 m au musée, 2,97 m (dont 1,74 m du menton au sommet) dans d'autres sources. Avec 2,97 m, la tête donnerait 1,22, et le rapport menton–sommet / hauteur totale mesuré (0,58) concorde avec ces chiffres. La main et les statues barbares, dont les hauteurs viennent des fiches du musée et dont les bases sont nettes, concordent à 1,16–1,19. L'échelle 1,15 se place entre ces valeurs et celles des reliefs.

![Contrôle Capitole](capitole_controle.jpg)

À droite, barres rouges à l'échelle 1,15 : 1,66 m posée sur le piédestal de la main (elle dépasse l'index de 5 cm), 2,60 m posée sous le buste (elle s'arrête 0,2 m sous le sommet du crâne, d'où l'écart de la tête). À cette échelle, le piédestal de la tête (2,5 m sous le buste) dépasse le mannequin de 1,66 m d'environ 0,85 m, et l'index de la main culmine à 3,1 m.

Lumière : aucune ombre portée, ni au sol ni sur les murs ; la cour est entièrement à l'ombre sous un ciel clair. La régression du shading donne, pour les fragments du mur nord, une lumière venant d'en haut (élévation 61°) et de la cour (`|k|/k0 = 0,46`). Pour les reliefs du mur sud, l'élévation vaut 65°, toujours du côté de la cour. Il s'agit donc d'un éclairage zénithal par l'ouverture du ciel, sans azimut propre. Direction retenue : élévation 60°, azimut −90° (depuis −X, à droite et en arrière de la caméra auteur), force 0,35. L'ombre courte part vers la gauche de l'image.

Mannequin : au centre du médaillon du dallage en X, obtenu en recoupant trois estimations : cercle ajusté sur le bord du disque blanc, barycentre du disque, croisement des axes des deux bandes ajustées par RANSAC (écart 0,15 m). Zone dégagée sur plus de 7 m, à 8,1 m de la caméra auteur, en bas à gauche du centre de l'image (≈ 12 % de la hauteur d'image). Sol local à −4,5 cm : la cour est légèrement en pente (de −0,05 à +0,2 m d'un bout à l'autre).

![Espace libre Capitole](capitole_espace-libre.jpg)

## Panthéon

![Mesures Panthéon](pantheon_mesures.jpg)

- Diamètre : cercles ajustés aux parois sur cinq tranches de 2 à 11 m, rayons 12,03 à 12,11 m, D = 24,15 m → 43,3 / 24,15 = 1,793.
- Hauteur : bord intérieur de l'oculus à 23,80 m (médiane des gaussiennes de la coupole à 2,3–2,8 m de l'axe). En réel, la sphère de 21,65 m de rayon coupée à r ≈ 4,5 m place ce bord à ≈ 42,8 m → 1,80. Le rayon de l'oculus vaut ≈ 2,45 m, soit ≈ 8,8 m de diamètre réel, ce qui concorde.
- Contrôle : le haut de la foule fantôme (centile 98) se situe à 0,95 m → 1,70 m à l'échelle 1,79.

Échelle retenue : 1,79 ± 0,02.

![Contrôle Panthéon](pantheon_controle.jpg)

Lumière : la seule source est l'oculus. Aucune tache solaire n'apparaît sur la coupole ni sur les murs, donc le ciel est sans soleil direct. Le shading des parois donne une élévation de 62° et `|k|/k0 = 0,24` (lumière douce). Au centre, sous l'oculus, la lumière vient presque du zénith. Direction retenue : élévation 80°, azimut −143° (léger décalage vers la droite de la caméra auteur pour une ombre courte), force 0,5.

Mannequin : sous l'oculus, sur le disque central du dallage, dans la zone entourée de poteaux à cordon et sans foule. C'est le seul sol dégagé (≈ 0,5–1 m libre, quelques gaussiennes résiduelles). Limite : la caméra auteur est basse et tournée vers la coupole. Le mannequin y occupe ≈ 6 % de la hauteur d'image et la foule fantôme du premier plan le masque en partie (zoom ci-dessus). Pour le rendre lisible depuis cette caméra, retirer la foule à l'intégration, par exemple les gaussiennes entre 0,15 et 2 m au-dessus du sol hors de la zone centrale, ou ajouter une caméra de contrôle.

![Espace libre Panthéon](pantheon_espace-libre.jpg)

## Salle de lecture

![Mesures salle de lecture](salle-lecture_mesures.jpg)

| Référence | Réel | Mesuré (éch. 1) | Échelle |
|---|---|---|---|
| Table 1 (plateau − sol) | 0,74 ± 0,02 m | 1,692 − 0,043 = 1,650 m | 0,448 |
| Table 2 | 0,74 ± 0,02 m | 1,712 − 0,048 = 1,665 m | 0,444 |
| Assise de chaise (trois chaises) | 0,45 ± 0,02 m | 1,011 m | 0,445 |
| Plafond (contrôle) | 2,5–3,0 m | 6,27 m | → 2,79 m |

Échelle retenue : 0,445 ± 0,015 (incertitude dominée par la norme de hauteur de table).

![Contrôle salle de lecture](salle-lecture_controle.jpg)

Lumière : corniches lumineuses et suspensions au plafond, baie vitrée côté +X. Le shading du mobilier donne une lumière surtout zénithale (élévation 77°, `|k|/k0 = 0,48`), sans azimut marqué. La baie mettrait le mannequin à contre-jour depuis la caméra auteur. Direction retenue : élévation 65°, azimut 170° (côté caméra, plafonniers), force 0,4.

Mannequin : sol dégagé à gauche de la table proche, au premier plan gauche de l'image auteur, à 2,5 m de la caméra. Limite : la pièce est meublée et n'offre aucun disque libre de 1,5 m dans le champ. Ici, le rayon libre vaut ≈ 0,6–0,7 m.

![Espace libre salle de lecture](salle-lecture_espace-libre.jpg)

## Appartement

![Mesures appartement](appartement_mesures.jpg)

| Référence | Réel | Mesuré (éch. 1) | Échelle |
|---|---|---|---|
| Table de salle à manger | 0,72–0,76 m | 0,755 m | 0,99 |
| Plan de travail de cuisine | 0,90–0,92 m | 0,945 m | 0,96 |
| Assise du canapé | 0,40–0,45 m | 0,445 m | 0,97 |
| Passage de porte intérieure | 2,00–2,10 m (× 0,73–0,80 m) | 1,98 × 0,74 m | 1,01–1,06 |
| Plafond (contrôle) | 2,5–2,8 m | 2,72 m | — |

Échelle retenue : 1,0 ± 0,03. La scène est déjà métrique, probablement un rendu d'architecte (Spirula Studio, LichtFeld Studio).

![Contrôle appartement](appartement_controle.jpg)

Lumière : grandes baies voilées derrière le canapé (+Z) et corniches lumineuses. Le shading du mobilier est presque uniforme (`|k|/k0 = 0,08`), sans direction marquée. Direction retenue pour la lisibilité : élévation 55°, azimut 140° (arrière gauche de la caméra auteur), force 0,25. L'ombre faible part derrière le mannequin, vers la droite.

Mannequin : sol libre entre l'îlot de cuisine, les chaises de salle à manger et la table basse, à 1,5 m devant la caméra auteur, en plein cadre (≈ 55 % de la hauteur d'image). Rayon libre ≈ 0,7 m en comptant la table basse (0,28 m de haut), aucun disque libre de 1,5 m dans le champ.

![Espace libre appartement](appartement_espace-libre.jpg)

## Petit jardin

![Mesures jardin](jardin_mesures.jpg)

| Référence | Réel | Mesuré (éch. 1) | Échelle |
|---|---|---|---|
| Treillage en fer forgé (sol au pied → fleurons) | 1,8–2,4 m (modèles courants) | 4,19 m | 0,43–0,57 |
| Fleurs de capucine (amas orange isolés) | 5–6 cm | 0,09–0,16 m (médiane 0,13) | 0,35–0,55 |
| Fleurs de lis orangé | 9–13 cm | 0,20–0,25 m | 0,45–0,55 |

Échelle retenue : 0,5 ± 0,1. Aucun objet normalisé n'est mesurable : la brique ou le pavé de bordure repéré au sol est trop bruité. C'est l'estimation la moins sûre des cinq. Elle remplace l'estimation visuelle provisoire de 0,6, qui reste dans la fourchette haute. Les épis jaunes, pris jusqu'ici pour des lysimaques de 60–90 cm, donneraient 0,25–0,35. Leur espèce et leur pied restent incertains, d'où leur exclusion.

![Contrôle jardin](jardin_controle.jpg)

Lumière : ciel couvert, aucune ombre portée ; les surfaces tournées vers le haut sont plus claires (luminance médiane 0,36 contre 0,22 pour les faces verticales). Direction retenue pour une ombre lisible depuis la caméra auteur : élévation 60°, azimut 100°, force 0,3.

Mannequin : au centre du jardin, à l'origine de l'alignement (zone dégagée la plus proche du centre de l'emprise, à 0,45 m du centre géométrique occupé par les massifs), à 2,7 m de la caméra. Hauteur imposée à 0,03 m, niveau de la terre sous le trèfle : le pic de densité utilisé pour les autres décors (0,225 m) y mesure le dessus du feuillage. Position révisée le 12 décembre 2026 ; la première, une plate-bande nue en `[-1.08, -0.015, -0.09]`, plaçait le mannequin au bord du décor ([avant / après](../ombres-decors/jardin_centrage.jpg)). Le rendu Blender ci-dessus montre encore cette première position.

![Espace libre jardin](jardin_espace-libre.jpg)

## Limites

- Capitole : les références divergent de 1,07 (tête) à 1,19 (main), soit ± 5 % autour de 1,15. Les hauteurs publiées sont parfois ambiguës, et les dalles de l'Hadrianeum ne sont connues qu'à « ≈ 2 m » près.
- Les bases des fragments (dessus de piédestal, bas du buste, corniche) sont lues sur des profils de largeur, à ± 2–3 cm près à l'échelle 1, soit ± 1–2 % sur l'échelle.
- Panthéon : depuis la caméra auteur, le mannequin reste peu visible derrière la foule fantôme (voir plus haut).
- Salle de lecture et appartement : aucun disque libre de 1,5 m n'existe dans le champ de la caméra auteur. Le rayon libre retenu est de 0,6–0,7 m, et la danse (≈ 0,5 m de déplacement) peut frôler le mobilier.
- Jardin : échelle à ± 20 % faute d'objet normalisé. Sol irrégulier, le `y` du mannequin vaut le sol local.
- Lumières : seul le Capitole et le Panthéon ont une direction physiquement déduite, et encore seulement en élévation. Les azimuts sont choisis pour la lisibilité de l'ombre depuis la caméra auteur, en restant compatibles avec l'éclairage diffus observé.
- Rendus de contrôle : view transform AgX de Blender, ombre posée sur un plan au sol sans masquage par les gaussiennes (sur le rendu de contrôle de l'appartement, elle passe sur la table basse). Ces rendus ne présagent pas du rendu de Godot ni de PlayCanvas.
- `tools/align_to_engines.py` régénère la section `moteurs` en ne conservant que `echelle` et `echelle_note`. Le relancer effacerait `lumiere` et `mannequin` ; relancer ensuite `tools/echelle/ecrire_alignements.py`.
