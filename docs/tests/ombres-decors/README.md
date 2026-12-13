# Ombre du mannequin par-dessus les meubles et les plantes : évaluation et intégration

Note technique. Version courte et lumière du mannequin : [ombre et lumière](../../ombres.md).

Test du 12 décembre 2026. Défaut signalé : l'ombre du mannequin passait par-dessus les tables et les chaises (Salle de lecture), les meubles (Appartement) et les plantes (Petit jardin). Cette note chiffre le défaut, compare trois corrections et décrit les deux retenues, **intégrées le jour même** : B pour le web, C pour Godot.

## Résultat

- Cause : l'ombre était dessinée sur un plan au sol **après** le décor, et les gaussiennes n'écrivent pas dans le depth buffer. Rien n'indiquait au plan qu'une table se trouvait devant lui.
- Sur dix vues des trois scènes, 48 % de la surface d'ombre tombait sur un volume qui ne la reçoit pas ; 98 à 99 % dans les vues où un meuble ou un massif s'interpose.
- B et C suppriment cette ombre fantôme et font monter l'ombre sur les volumes qui la reçoivent vraiment. Aucun fichier à produire par décor, aucune modification de PlayCanvas ni de GDGS, les cinq décors couverts.

![Web : ancien plan, A, B](web_variantes.jpg)

## Pourquoi pas un shadow catcher

Un shadow catcher est une surface invisible qui n'affiche que l'ombre reçue. Deux conditions : connaître la surface qui reçoit, et savoir ce qui passe devant. Un décor en meshes fournit les deux, un décor en gaussiennes aucune : ni surface, ni depth buffer.

![Principe](principe.png)

Les trois procédés gardent l'idée du shadow catcher et diffèrent sur la surface utilisée :

- **A** fabrique la surface manquante, un mesh tiré des gaussiennes : c'est le shadow catcher classique ;
- **B** prend les gaussiennes elles-mêmes comme surface : le décor est son propre shadow catcher ;
- **C** prend le depth buffer du décor à chaque pixel : un shadow catcher en screen space.

## Comment une gaussienne reçoit l'ombre (web, `web/src/ombre-splat.mjs`)

À chaque image :

1. **Shadow map.** Une caméra placée du côté de la lumière rend le seul mannequin dans une texture de 512 × 512. Chaque texel garde la distance entre la lumière et le premier point du corps rencontré.
2. **Tri.** Chaque gaussienne est projetée dans cette shadow map. Loin de la silhouette, rien ne change : pas de calcul supplémentaire.
3. **Point du décor.** Pour les autres, le shader cherche, sous chaque pixel, le point où le rayon de vue coupe le plan moyen de la gaussienne.
4. **Question à la lumière.** Ce point est projeté dans la shadow map. Mannequin plus proche de la lumière que lui : point à l'ombre.
5. **Couleur.** La gaussienne est assombrie **avant** son blending dans l'image. Le sorting des splats, qui place déjà la table devant le sol, place alors aussi la table devant l'ombre.

La pénombre vient des mipmaps de la shadow map : ombre nette sous le pied, plus floue quand le corps s'éloigne du décor.

Dans Godot (`godot/shaders/shadow_screen.gdshader`), même question posée une seule fois par pixel : GDGS fournit le depth buffer du décor, le shader en déduit le point visible et y déplace le calcul d'éclairage de Godot (`LIGHT_VERTEX`).

## Procédés comparés

| | Principe | Fantôme restant | Coût | Données par décor | Limites |
|---|---|---|---|---|---|
| Ancien | plan au sol dessiné après les splats | référence | – | aucune | ombre jamais masquée, jamais déformée par un volume |
| **A** Proxy mesh | voxels de 3 cm tirés des gaussiennes (`splat-transform --collision-mesh`) ; le mesh masque l'ombre et la reçoit | 0 à 14 % ¹ | 0 à +0,7 ms | 5 à 11 Mo, 280 000 à 590 000 triangles | contour à ± 3 cm, fichier à régénérer à chaque changement de position ou d'échelle |
| **B** Gaussiennes réceptrices (web) | shadow map du seul mannequin, lue dans le shader des splats (`gsplatModifyVS` / `gsplatModifyPS`) | 0 à 30 % ¹ | +0,4 à +1,5 ms | aucune | occupe le seul hook du shader splat |
| **C** Screen space (Godot) | fullscreen quad relisant le depth buffer écrit par GDGS | non chiffré, contrôle visuel | 0 à −3 i/s | aucune | depth buffer à une seule valeur par pixel ; lit des champs internes de GDGS 3.3 ; Forward+ seulement |

¹ Assombrissement mesuré dans les pixels où l'ancienne ombre était fausse, hors `jardin_C` (95 %). Ce reste n'est pas une erreur résiduelle : dans ces vues, l'ombre tombe réellement sur le volume (flanc de la table basse, treillage). Là où elle ne doit pas apparaître (`lecture_A`, `lecture_C`, `appart_B`, `jardin_A`), il vaut 0 à 2 %.

Carte d'assombrissement par vue : bleu = ombre sur le sol, rouge = ombre sur un volume à plus de 10 cm du sol. Dans la colonne « plan », tout le rouge est faux.

![Carte d'assombrissement](carte_assombrissement.jpg)

## Mesures

RTX 3080 Laptop, 1280 × 720, vsync désactivée, prise en lecture, vue rapprochée (cas défavorable). Machine partagée : écarts inférieurs à 0,5 ms non significatifs.

| ms GPU par image, version intégrée | WebGL2 plan | WebGL2 B | WebGPU plan | WebGPU B |
|---|---|---|---|---|
| Salle de lecture | 2,01 | 2,50 | 1,60 | 2,00 |
| Appartement | 3,06 | 4,54 | 2,66 | 3,93 |
| Petit jardin | 1,08 | 1,50 | 4,07 ² | 1,51 |

² Mesure perturbée par la charge de la machine.

| i/s Godot (Forward+, prototype) | Sans ombre | Plan | C |
|---|---|---|---|
| Salle de lecture | 112 | 110 à 111 | 109 |
| Appartement | 128 | 126 | 125 à 126 |
| Petit jardin | 267 | 256 à 257 | 253 à 255 |

Ombre identique entre WebGL2 et WebGPU : 96 à 99 % de pixels communs dans les vues où elle dépasse 2 000 pixels. Changements de décor et redimensionnements de la fenêtre Godot : aucune erreur sur les cinq décors.

![Détail Godot et web](detail_godot_web.jpg)

## Pièges rencontrés

- **Reflets sous le sol.** Un sol brillant est reconstruit en partie par des gaussiennes placées sous lui, comme une image miroir : 76 % de la surface opaque sous le mannequin se trouve à plus d'un mètre sous le sol dans l'Appartement, 85 % au Panthéon. Une ombre calculée à leur position réelle se disperse et disparaît. Correction, en B comme en C : ramener ces points sur le plan du sol, le long du rayon de vue.
- **Grandes gaussiennes.** Une valeur d'ombre par gaussienne suffit dans la Salle de lecture (rayon courant de 3 cm), pas dans l'Appartement (6 cm) ni au Panthéon (11 cm, jusqu'à 40 cm). D'où un calcul par fragment, sur le plan moyen de chaque gaussienne.
- **PlayCanvas, WebGPU avec sorting CPU.** Une texture déclarée sous le même nom dans les deux stages du shader perd son sampler (image noire). Un nom par stage.
- **Godot, `Texture2DRD`.** Vider puis remplir la texture change sa ressource interne, que le matériau ne suit pas : la rebrancher à chaque changement.

## Réglages et fallback

| | Web | Godot |
|---|---|---|
| Choix de l'ombre | `?ombre=splat` (défaut), `plan`, `aucune` | `--ombre=ecran` (défaut), `plan`, `aucune` |
| Fallback automatique | non | plan au sol si le depth buffer GDGS manque : renderers Mobile et Compatibility, donc futur APK casque |
| Réglage par décor | `lumiere.force_ombre`, `lumiere.penombre` (facultatif, 1,1 par défaut ; Panthéon 0,5) | `lumiere.force_ombre` |

## Limites et points non testés

- **VR web non testée.** Le shader tient compte des deux vues côte à côte, mais aucun essai en casque, réel ou émulé, n'a été fait. En cas d'ombre décalée dans un œil : `?ombre=plan`.
- **Smartphone non testé** : surcoût mesuré sur carte graphique de bureau seulement.
- Export Windows : preset existant, non construit.
- Panthéon : ombre correcte mais pâle sur le web, voilée par la brume de gaussiennes au-dessus du disque central.
- Le mannequin ne reçoit toujours pas l'ombre des meubles. Le mesh du procédé A pourrait servir à cela.

## Petit jardin : mannequin au centre

Le mannequin passe de `[-1.08, -0.015, -0.09]`, sur le pavé en bordure du décor, à `[0, 0.03, 0]`, l'origine de l'alignement, dans les deux moteurs.

![Avant, après](jardin_centrage.jpg)

Le centre géométrique exact, 0,45 m plus loin, est occupé par les massifs : jambes et prise au sol y disparaissent. Contrepartie de la nouvelle position : rayon libre de 0,20 m seulement, donc des gestes qui traversent le feuillage, et une prise « Au sol » en grande partie cachée par les fleurs depuis la vue de départ.

## Reproduire

Banc d'essai dans une copie de `web/` (`$B`), jamais dans `web/` :

```sh
mkdir -p $B/src $B/proxy3cm && ln -s "$PWD/web/assets" "$PWD/web/lib" $B/ && cp web/index.html $B/ && cp web/src/*js $B/src/
patch $B/src/main.js docs/tests/ombres-decors/banc.js.patch      # modes proxy et hauteur, accès pour les captures
python3 docs/tests/ombres-decors/proxy.py . $B/proxy3cm 0.03 0.1 reading-room apartment-07 small-garden   # procédé A
tools/serve_web.py $B --port 8071 &
cd docs/tests/ombres-decors
for m in aucune plan proxy splat hauteur; do python3 capture.py 8071 $B/img/f_$m vues.json --param ombre=$m; done
python3 mesure_ombre.py $B/img plan proxy splat $B/carte.jpg --carte
python3 relighting.py $B        # essai de relighting, préparation en tête du script
python3 perf.py 8071            # --webgpu ; écran allumé et session déverrouillée
```
