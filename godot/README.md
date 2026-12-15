# Application bureau (Godot 4.8 + GDGS)

Cinq décors gaussian splatting au choix, mannequin MPFB animé par cinq prises
de mocap (trois CALIPSO : `trial1`, `trial2` et `enchainement` qui les raccorde ;
un saut Qualisys ; une danse Waack AIST), ombre portée, caméra en orbite autour du
mannequin au lancement, vol libre au choix, mode rave en musique. Planche :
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

Interface : menus déroulants « Décor » et « Mouvement » en haut à gauche,
boutons pour le reste (vue auteur, vol/orbite, Image, Rave en arc-en-ciel, son,
plein écran), même disposition que sur le web. En bas, barre de lecture : bouton
lecture/pause à gauche d'une timeline image par image (glisser ; après un clic sur
la barre, ← et → avancent ou reculent d'une image) et compteur d'images. Prises
lues en boucle dès le lancement. La danse Waack et le mode rave vont ensemble :
choisir l'une active l'autre, choisir une autre prise arrête la rave. Commandes :
Espace lecture/pause · 1 à 5 décors · T prise suivante · C vue auteur · F retour au
mannequin · O vol ou orbite · R rave party · M son · P ou F11 plein écran (Échap
pour en sortir). Boutons et menus d'au moins 48 px. Navigation sur le modèle de superspl.at :

| Geste | Vol | Orbite (par défaut) |
|---|---|---|
| Glisser (un doigt) | regarder autour de soi | tourner autour du point |
| ZQSD ou flèches, A / E | se déplacer, descendre / monter ; Maj : plus vite | revenir au vol |
| Molette (pincer) | avancer, reculer | s'approcher, s'éloigner |
| Clic (toucher) | aller au point visé | choisir le point |
| Double-clic | tourner autour du point | |
| Clic droit (deux doigts) | se décaler | se décaler |

Options après `--` : `--decor=<id|1-5>`, `--take=trial1|trial2|enchainement|saut|waack`,
`--time=<s>`, `--cam=author|default|close`, `--nav=vol` (démarrer en vol), `--pause`, `--arret`, `--hide-ui`, `--spin=<°/s>`,
`--bench=<s>`, `--cpu-decode`, `--ombre=ecran|plan|aucune`, `--exposition=<EV>`, `--teinte=<°>`, `--force=<%>`, `--rave`, `--calme`, `--muet`, et celles de l'instrumentation (`--shot=<png>`,
`--shot-frames=<n>`, `--quit-after=<s>`). Capture et arrêt programmé attendent
la fin du chargement du décor.

## Organisation

| Fichier | Rôle |
|---|---|
| `scenes/main.tscn`, `scripts/main.gd` | scène d'intégration, interface, raccourcis, banc `--bench` |
| `scripts/decor_config.gd` | lecture de `assets/decors/<id>.align.json` (section `moteurs`), valeurs par défaut |
| `scripts/decor_stage.gd` | chargement asynchrone, un seul décor en mémoire, file de demandes |
| `scripts/sog_loader.gd`, `shaders/sog_decode.glsl` | décodage du `.sog` au lancement (GPU), fallback sur le décodeur GDGS |
| `scripts/mannequin.gd`, `scripts/pose_fade.gd` | prises de mocap, crossfade de pose, fin de prise |
| `scripts/screen_shadow.gd`, `shaders/shadow_screen.gdshader` | ombre du mannequin posée sur le décor, d'après le depth buffer GDGS (Forward+) |
| `scripts/ambiance.gd`, `shaders/rave_screen.gdshader`, `shaders/beam.gdshader` | exposition, teinte, mode rave (Forward+) ([fiche](../docs/ombres.md)) |
| `shaders/shadow_catcher.gdshader` | plan au sol, fallback quand ce depth buffer manque (Mobile, Compatibility) |
| `scripts/musique.gd`, `scripts/speaker_button.gd` | boucle du mode rave, horloge de la danse et des lumières, bouton haut-parleur |
| `scripts/orbit_camera.gd` | navigation : vol, orbite, trajets animés, poses auteur / défaut / rapprochée |
| `scripts/instrumentation.gd` | `[perf]`, `--shot`, arrêt programmé |

Alignement, sans constante dans le code : `monde = echelle × (R × brut + position)`.
Le nœud `Decor` porte `echelle`, le nœud splat porte `R` et `position + R·centre`.
Lumière du mannequin : `lumiere.directe` et panorama `<id>.env.png` s'ils existent
(Appartement, Salle de lecture), sinon éclairage fixe de la scène
([fiche](../docs/ombres.md)).
Caméra auteur : `echelle × camera_auteur`. Lumière (`lumiere`) et mannequin
(`mannequin`) lus s'ils existent ; sinon élévation 55°, azimut −40°, force
d'ombre 0,7, mannequin à l'origine, lacet 0 (signalé dans la console).

Recentrage GDGS : le décodeur GPU ne recentre pas (centre nul). Le
fallback (décodeur GDGS, renderer Compatibility) recentre ; le barycentre est
alors retrouvé au chargement (premier point brut moins premier point recentré)
et compensé. Contrôle sur Small Garden : (0,245456 ; −7,113723 ; −1,1529),
valeur identique à l'ancienne saisie manuelle ; images des deux voies
identiques (RMSE 0,06 %).

## Verrou de taille des gros décors

| Voie | Octets / gaussienne | Capitoline (5,0 M) | 5 décors | Préparation | Chargement 5 M |
|---|---|---|---|---|---|
| Import GDGS (`.res`) | ≈ 490 | 2,4 Go | ≈ 10 Go | ≈ 45 s de GDScript par décor (6,2 s mesurées pour 0,69 M) | lecture de 2,4 Go |
| Blob Zstd (sonde web) | ≈ 112 | ≈ 560 Mo | ≈ 2,2 Go | idem | décompression |
| **`.sog` d'origine, décodage GPU (retenu)** | **≈ 14** | **72 Mo** | **285 Mo** | **zip sans compression, quelques secondes pour les 5** | **2 à 3 s dans un thread secondaire + 2 à 4 s d'upload GDGS** |

Principe : le `.sog` (WebP sans perte) est embarqué tel quel (importer
`keep`), décodé à l'ouverture du décor : WebP par libwebp en parallèle, puis
compute shader sur un RenderingDevice local qui produit directement le
layout GDGS (60 flottants par gaussienne : covariance, opacité, SH
jusqu'au degré 3). Rendu fidèle : SH complètes, aucune décimation.

Mesures (RTX 3080 Laptop 16 Go, 1280 × 720, Forward+, orbite 20°/s, vsync
désactivée, GPU partagé avec deux autres agents : fps donnés pour
31 % puis 52 % d'occupation du GPU avant lancement, projet puis export) :

| Décor | Gaussiennes | SH | Chargement (thread) | Upload GDGS (bloquant) | fps |
|---|---|---|---|---|---|
| Capitoline | 4 998 324 | 3 | 2,0 à 3,2 s | 2,9 à 3,7 s | 44 / 33 |
| Small Garden | 689 694 | 3 | 0,5 à 0,8 s | 0,4 s | 174 / 109 |
| Reading Room | 5 722 544 | 0 | 2,3 à 3,0 s | 2,7 à 3,1 s | 74 / 52 |
| Pantheon | 3 999 998 | 3 | 1,6 s | 1,7 à 2,2 s | 65 / 40 |
| Apartment 07 | 4 993 222 | 3 | 1,9 à 4,0 s | 2,5 à 3,5 s | 72 / 43 |

Mémoire pour un décor de 5 M (Capitoline) : VRAM 2,6 Go (nvidia-smi ;
4,5 Go comptés par le RenderingDevice, buffers de transfert compris) ; RAM
1,65 Go de données moteur et ≈ 2,4 Go de mémoire driver conservée après la
création des buffers GDGS (tableaux de zéros envoyés par l'addon) ; RSS
affichée 6,6 Go (mappings driver comptés deux fois), baisse de la mémoire
disponible du système ≈ 4,7 Go. Stable dans le temps, libérée au changement
de décor (un seul décor chargé).

Export Linux x86_64 : binaire 76 Mo + PCK 287 Mo (363 Mo), aucun fichier
au-delà de 2 Go.

## Fin de prise

Reprise en boucle, avec un crossfade : la fin d'une prise ne rejoint pas son début
(trial2 commence accroupi et finit debout). Option `--arret` : arrêt sur la
dernière image, « Lecture » relance depuis le début. Toute discontinuité (changement de prise,
reprise) passe par un crossfade de pose de 0,5 s (skeleton modifier), y
compris en pause ; le changement de prise conserve l'état lecture/pause et
repart au début de la nouvelle prise.

## Export

Presets dans `export_presets.cfg`, communs aux trois plateformes : `.sog` et
JSON ajoutés par filtre d'inclusion, CesiumMan exclu, musique AIST incluse. Version : `config/version` dans `project.godot`.

| Preset | Sortie | Détail | Essai |
|---|---|---|---|
| Linux | `calipso-mocap.x86_64` + `.pck` | x86_64, Vulkan | archive extraite : décors, prises, rave, musique |
| Windows | `calipso-mocap.exe` + `.pck` | x86_64, Vulkan, sans signature ni ressources Windows (icône, version : `rcedit` requis) | archive extraite, sous Wine 11 : décor, prise, capture |
| macOS | `calipso-mocap.app` dans un `.zip` | universel x86_64 + arm64, signature ad hoc intégrée à Godot, sans notarisation | M2 : ralentissement très important (mémoire partagée, GPU intégré ; [README › Télécharger](../README.md#télécharger)) |

L'export macOS universel exige l'import ETC2/ASTC des textures
(`rendering/textures/vram_compression/import_etc2_astc`, activé) en plus de
S3TC/BPTC ; seules les textures du format de chaque plateforme partent dans son PCK.

```bash
tools/export_godot.sh                 # trois exports, archives et SHA256SUMS dans build/release/
tools/export_godot.sh linux           # une plateforme
tools/publish_release.sh              # release GitHub v<version> (README racine, « Publier une version »)
```

Godot nomme le bundle macOS d'après `config/name` ; le script le renomme
`calipso-mocap.app` (la signature scelle `Contents/`, pas le nom du bundle).

## Limites

- Upload GDGS bloquant (2 à 4 s pour 5 M) : création des buffers avec des
  tableaux de zéros en GDScript, dans l'addon (non modifié).
- Redimensionner la fenêtre crée un nouvel état GPU GDGS par taille (jusqu'à 4).
- Renderer Compatibility : pas de RenderingDevice, décodeur GDGS en GDScript
  (≈ 45 s par décor de 5 M).
- VR OpenXR : le backend Compute de GDGS ne rend qu'une vue ; 5 M de
  gaussiennes en stéréo à 90 Hz dépassent la marge mesurée (44 à 74 fps en
  mono, 33 à 52 sous forte charge) : décors décimés (`splat-transform`) et rendu multiview à prévoir.
- Ombre : sans le depth buffer GDGS (Mobile, Compatibility, donc APK casque),
  retour au plan au sol, dont l'ombre passe par-dessus meubles et plantes
  ([note](../docs/tests/ombres-decors/README.md)). `screen_shadow.gd` lit des
  champs internes de GDGS 3.3 : à vérifier après une mise à jour de l'addon.
- APK casque : backend Raster (sorting en GDScript) et mémoire mobile : décors
  réduits à quelques centaines de milliers de gaussiennes.
