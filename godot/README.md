# Application bureau (Godot 4.8 + GDGS)

Cinq décors gaussian splatting au choix, mannequin MPFB animé par deux prises
de mocap CALIPSO, ombre portée, caméra orbitale. Planche :
[docs/img/godot_5_decors.jpg](../docs/img/godot_5_decors.jpg).

## Préparer et lancer

```bash
tools/sync_godot_assets.sh          # JSON, GLB, .sog regroupés + import Godot (idempotent)
godot --path godot                  # Forward+ (backend GDGS Compute)
godot --path godot -- --bench=8     # mesure des 5 décors en orbite, puis arrêt
```

Le script de synchronisation est à relancer après toute mise à jour de
`assets/splats/*.align.json`, des GLB ou des décors. Les quatre gros `.sog`
(59 à 75 Mo) sont ignorés par Git et régénérés par ce script.

Commandes : Espace lecture/pause · C vue auteur · 1 à 5 décors · T prise
suivante · souris (orbite, déplacement, zoom) · tactile (1 doigt orbite,
2 doigts déplacement, pincer zoom). Boutons d'au moins 48 px.

Options après `--` : `--decor=<id|1-5>`, `--take=trial1|trial2`, `--time=<s>`,
`--cam=author|default|close`, `--play`, `--loop`, `--hide-ui`, `--spin=<°/s>`,
`--bench=<s>`, `--cpu-decode`, et celles de l'instrumentation (`--shot=<png>`,
`--shot-frames=<n>`, `--quit-after=<s>`). Capture et arrêt programmé attendent
la fin du chargement du décor.

## Organisation

| Fichier | Rôle |
|---|---|
| `scenes/main.tscn`, `scripts/main.gd` | scène d'intégration, interface, raccourcis, banc `--bench` |
| `scripts/decor_config.gd` | lecture de `assets/decors/<id>.align.json` (section `moteurs`), valeurs par défaut |
| `scripts/decor_stage.gd` | chargement asynchrone, un seul décor en mémoire, file de demandes |
| `scripts/sog_loader.gd`, `shaders/sog_decode.glsl` | décodage du `.sog` au lancement (GPU), repli sur le décodeur GDGS |
| `scripts/mannequin.gd`, `scripts/pose_fade.gd` | prises de mocap, fondu de pose, fin de prise |
| `scripts/orbit_camera.gd` | orbite, poses auteur / défaut / rapprochée |
| `scripts/instrumentation.gd` | `[perf]`, `--shot`, arrêt programmé |

Alignement, sans constante dans le code : `monde = echelle × (R × brut + position)`.
Le nœud `Decor` porte `echelle`, le nœud splat porte `R` et `position + R·centre`.
Caméra auteur : `echelle × camera_auteur`. Lumière (`lumiere`) et mannequin
(`mannequin`) lus s'ils existent ; sinon élévation 55°, azimut −40°, force
d'ombre 0,7, mannequin à l'origine, lacet 0 (signalé dans la console).

Recentrage GDGS : le décodeur GPU ne recentre pas (centre nul). La voie de
secours (décodeur GDGS, renderer Compatibility) recentre ; le barycentre est
alors retrouvé au chargement (premier point brut moins premier point recentré)
et compensé. Contrôle sur Small Garden : (0,245456 ; −7,113723 ; −1,1529),
valeur identique à l'ancienne saisie manuelle ; images des deux voies
identiques (RMSE 0,06 %).

## Verrou de taille des gros décors

| Voie | Octets / gaussienne | Capitoline (5,0 M) | 5 décors | Préparation | Chargement 5 M |
|---|---|---|---|---|---|
| Import GDGS (`.res`) | ≈ 490 | 2,4 Go | ≈ 10 Go | ≈ 45 s de GDScript par décor (6,2 s mesurées pour 0,69 M) | lecture de 2,4 Go |
| Blob Zstd (sonde web) | ≈ 112 | ≈ 560 Mo | ≈ 2,2 Go | idem | décompression |
| **`.sog` d'origine, décodage GPU (retenu)** | **≈ 14** | **72 Mo** | **285 Mo** | **zip sans compression, quelques secondes pour les 5** | **2 à 3 s en fil secondaire + 2 à 4 s d'envoi GDGS** |

Principe : le `.sog` (WebP sans perte) est embarqué tel quel (importeur
`keep`), décodé à l'ouverture du décor : WebP par libwebp en parallèle, puis
shader de calcul sur un RenderingDevice local qui produit directement la
disposition GDGS (60 flottants par gaussienne : covariance, opacité, SH
jusqu'au degré 3). Rendu fidèle : harmoniques complètes, aucune décimation.

Mesures (RTX 3080 Laptop 16 Go, 1280 × 720, Forward+, orbite 20°/s, synchro
verticale désactivée, GPU partagé avec deux autres agents : fps donnés pour
31 % puis 52 % d'occupation du GPU avant lancement, projet puis export) :

| Décor | Gaussiennes | SH | Chargement (fil) | Envoi GDGS (bloquant) | fps |
|---|---|---|---|---|---|
| Capitoline | 4 998 324 | 3 | 2,0 à 3,2 s | 2,9 à 3,7 s | 44 / 33 |
| Small Garden | 689 694 | 3 | 0,5 à 0,8 s | 0,4 s | 174 / 109 |
| Reading Room | 5 722 544 | 0 | 2,3 à 3,0 s | 2,7 à 3,1 s | 74 / 52 |
| Pantheon | 3 999 998 | 3 | 1,6 s | 1,7 à 2,2 s | 65 / 40 |
| Apartment 07 | 4 993 222 | 3 | 1,9 à 4,0 s | 2,5 à 3,5 s | 72 / 43 |

Mémoire pour un décor de 5 M (Capitoline) : VRAM 2,6 Go (nvidia-smi ;
4,5 Go comptés par le RenderingDevice, tampons de transfert compris) ; RAM
1,65 Go de données moteur et ≈ 2,4 Go de mémoire pilote conservée après la
création des tampons GDGS (tableaux de zéros envoyés par l'addon) ; RSS
affichée 6,6 Go (mappages pilote comptés deux fois), baisse de la mémoire
disponible du système ≈ 4,7 Go. Stable dans le temps, libérée au changement
de décor (un seul décor chargé).

Export Linux x86_64 : binaire 76 Mo + PCK 287 Mo (363 Mo), aucun fichier
au-delà de 2 Go.

## Fin de prise

Arrêt sur la dernière image : chaque prise est une performance complète dont
la fin ne rejoint pas le début (trial2 commence accroupi et finit debout).
« Lecture » relance depuis le début. Toute discontinuité (changement de prise,
reprise) passe par un fondu de pose de 0,5 s (modificateur de squelette), y
compris en pause ; le changement de prise conserve l'état lecture/pause et
repart au début de la nouvelle prise. `--loop` : reprise automatique avec le
même fondu.

## Export

Préréglages dans `export_presets.cfg` : Linux (essayé, `build/linux/`) et
Windows (préréglage seul, sans signature). PCK séparé, `.sog` et JSON ajoutés
par filtre d'inclusion, CesiumMan exclu.

```bash
godot --headless --path godot --export-release "Linux" build/linux/calipso-mocap.x86_64
```

## Limites

- Envoi GDGS bloquant (2 à 4 s pour 5 M) : création des tampons avec des
  tableaux de zéros en GDScript, dans l'addon (non modifié).
- Redimensionner la fenêtre crée un nouvel état GPU GDGS par taille (jusqu'à 4).
- Renderer Compatibility : pas de RenderingDevice, décodeur GDGS en GDScript
  (≈ 45 s par décor de 5 M).
- VR OpenXR : le backend Compute de GDGS ne rend qu'une vue ; 5 M de
  gaussiennes en stéréo à 90 Hz dépassent la marge mesurée (44 à 74 fps en
  mono, 33 à 52 sous forte charge) : décors décimés (`splat-transform`) et rendu multivue à prévoir.
- APK casque : backend Raster (tri en GDScript) et mémoire mobile : décors
  réduits à quelques centaines de milliers de gaussiennes.
