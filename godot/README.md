# Application bureau (Godot 4.8 + GDGS)

Cinq décors gaussian splatting au choix, mannequin MPFB animé par cinq prises
de mocap (trois CALIPSO : `trial1`, `trial2` et `enchainement` qui les raccorde ;
un saut Qualisys ; une danse Waack AIST), ombre portée, caméra en orbite autour du
mannequin au lancement, vol libre au choix, mode rave en musique, trois niveaux de
qualité dont un automatique par défaut ([Niveaux de qualité](#niveaux-de-qualité)),
casque de réalité virtuelle par OpenXR ([Casque VR](#casque-vr-openxr)).
Planche : [docs/img/godot_5_decors.jpg](../docs/img/godot_5_decors.jpg).

## Préparer et lancer

```bash
tools/sync_godot_assets.sh          # JSON, GLB, .sog regroupés et réduits par qualité + import Godot (idempotent)
godot --path godot                  # Forward+ (backend GDGS Compute)
godot --path godot -- --bench=8     # mesure des 5 décors en orbite, puis arrêt
godot --path godot -- --qualite=basse --bench=8   # idem en qualité basse
godot --path godot --xr-mode on     # casque VR (SteamVR ou autre runtime OpenXR)
godot --path godot -- --xr-simule   # rendu stéréo dans la fenêtre, sans casque
```

Le script de synchronisation est à relancer après toute mise à jour de
`assets/splats/*.align.json`, des GLB ou des décors. Les quatre gros `.sog`
(59 à 75 Mo) et leurs copies réduites (`assets/decors/basse/`, `moyenne/`) sont
ignorés par Git et régénérés par ce script.

Interface : menus déroulants « Décor », « Mouvement » et « Qualité » en haut à gauche,
boutons pour le reste (vue auteur, vol/orbite, Image, Rave en arc-en-ciel, son,
plein écran), même disposition que sur le web. En bas, barre de lecture : bouton
lecture/pause à gauche d'une timeline image par image (glisser ; après un clic sur
la barre, ← et → avancent ou reculent d'une image) et compteur d'images. Prises
lues en boucle dès le lancement. La danse Waack et le mode rave vont ensemble :
choisir l'une active l'autre, choisir une autre prise arrête la rave. Commandes :
Espace lecture/pause · 1 à 5 décors · T prise suivante · C vue auteur · F retour au
mannequin · O vol ou orbite · R rave party · M son · P ou F11 plein écran (Échap
pour en sortir) · V casque VR ou retour à l'écran (Windows, Linux). Boutons et menus d'au moins 48 px. Navigation sur le modèle de superspl.at :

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
`--bench=<s>`, `--cpu-decode`, `--xr-simule`, `--qualite=auto|basse|moyenne|haute` (pour ce lancement,
sans l'enregistrer), `--echelle-3d=<0,25 à 1>` (échelle du rendu 3D, à la place de celle du niveau), `--ombre=ecran|plan|aucune`, `--exposition=<EV>`, `--teinte=<°>`, `--force=<%>`, `--rave`, `--calme`, `--muet`, et celles de l'instrumentation (`--shot=<png>`,
`--shot-frames=<n>`, `--quit-after=<s>`). Capture et arrêt programmé attendent
la fin du chargement du décor.

## Organisation

| Fichier | Rôle |
|---|---|
| `scenes/main.tscn`, `scripts/main.gd` | scène d'intégration, interface, raccourcis, banc `--bench` |
| `scripts/decor_config.gd` | lecture de `assets/decors/<id>.align.json` (section `moteurs`), valeurs par défaut, fichier `.sog` de chaque niveau |
| `scripts/decor_stage.gd` | chargement asynchrone, un seul décor en mémoire, file de demandes, rechargement au changement de qualité |
| `scripts/quality.gd` | niveaux de qualité, choix au lancement, réglages enregistrés (`user://reglages.cfg`) |
| `scripts/vr_rig.gd` | casque VR : origine XR, tête, manettes, aide et messages dans le casque |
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
| **`.sog` d'origine, décodage GPU (retenu)** | **≈ 14** | **72 Mo** | **285 Mo** | **zip sans compression, quelques secondes pour les 5** | **1,6 à 3 s dans un thread secondaire + 0,5 à 0,7 s d'upload GDGS (2 à 4 s avant les [correctifs](#correctifs-de-laddon-gdgs))** |

Principe : le `.sog` (WebP sans perte) est embarqué tel quel (importer
`keep`), décodé à l'ouverture du décor : WebP par libwebp en parallèle, puis
compute shader sur un RenderingDevice local qui produit directement le
layout GDGS (60 flottants par gaussienne : covariance, opacité, SH
jusqu'au degré 3). Rendu fidèle : SH complètes, aucune décimation.

Mesures initiales, avant les niveaux de qualité et les correctifs de l'addon
(RTX 3080 Laptop 16 Go, 1280 × 720, Forward+, orbite 20°/s, vsync
désactivée, GPU partagé avec deux autres agents : fps donnés pour
31 % puis 52 % d'occupation du GPU avant lancement, projet puis export) :

| Décor | Gaussiennes | SH | Chargement (thread) | Upload GDGS (bloquant) | fps |
|---|---|---|---|---|---|
| Capitoline | 4 998 324 | 3 | 2,0 à 3,2 s | 2,9 à 3,7 s | 44 / 33 |
| Small Garden | 689 694 | 3 | 0,5 à 0,8 s | 0,4 s | 174 / 109 |
| Reading Room | 5 722 544 | 0 | 2,3 à 3,0 s | 2,7 à 3,1 s | 74 / 52 |
| Pantheon | 3 999 998 | 3 | 1,6 s | 1,7 à 2,2 s | 65 / 40 |
| Apartment 07 | 4 993 222 | 3 | 1,9 à 4,0 s | 2,5 à 3,5 s | 72 / 43 |

Mémoire pour un décor de 5 M (Capitoline), avant correctifs : VRAM 2,6 Go
(nvidia-smi ; 4,5 Go comptés par le RenderingDevice, buffers de transfert
compris) ; RAM 1,65 Go de données moteur et ≈ 2,4 Go de mémoire driver
conservée après la création des buffers GDGS (tableaux de zéros envoyés par
l'addon) ; RSS affichée 6,6 Go (mappings driver comptés deux fois), baisse de
la mémoire disponible du système ≈ 4,7 Go. Après correctifs : 2,5 Go comptés
par Godot, RSS 2,5 Go (pointe 4,8 Go au décodage), baisse de la mémoire
disponible ≈ 2,3 Go. Libérée au changement de décor (un seul décor chargé).

Export Linux x86_64 : binaire 76 Mo + PCK 497 Mo (décors d'origine 285 Mo,
copies réduites 192 Mo), aucun fichier au-delà de 2 Go.

## Niveaux de qualité

Menu « Qualité » : « Qualité auto » (par défaut) ou un niveau fixe, enregistré
pour les lancements suivants. Changer de niveau recharge le décor affiché, sans
déplacer la caméra.

| Niveau | Fichiers | Gaussiennes | Rendu 3D | Machine visée |
|---|---|---|---|---|
| basse | `assets/decors/basse/<id>.sog` (57 Mo pour les 4) | 1 M au plus | 75 %, FSR 1 | 2 Go de mémoire vidéo, 8 Go de RAM |
| moyenne | `assets/decors/moyenne/<id>.sog` (135 Mo) | 2,5 M au plus | 100 % | 4 Go de mémoire vidéo, 16 Go de RAM |
| haute | `assets/decors/<id>.sog` | 4 à 5,7 M (d'origine) | 100 % | 8 Go de mémoire vidéo, 16 Go de RAM |

Le Jardin (0,7 M) n'a pas de copie : le fichier d'origine sert aux trois niveaux.
Copies produites par `tools/sync_godot_assets.sh` : `splat-transform -d <n>`
(simplification uniforme, en PLY) puis réécriture en SOG v2, celle que lit
`sog_loader.gd` (40 s à 2 min par copie). Même repère que l'original, donc même
alignement JSON. Empreinte `<id>.sog.build` (hash de l'original, cible, version
de l'outil) : une copie n'est refaite que si l'une change ; `--check-levels`
vérifie sans rien écrire (appelé par `tools/export_godot.sh`). Cibles :
variables `COUNT_MOYENNE` et `COUNT_BASSE`.

**Mode automatique.** Godot ne donne ni la taille de la mémoire vidéo ni sa
marge : départ en qualité basse, sûre avec 2 Go, puis mesure 2 s après
l'apparition du décor, sur 4 s, des images par seconde et du temps GPU par
image (`viewport_get_measured_render_time_gpu`, passes compute GDGS comprises).

- Montée d'un niveau si le temps GPU reste sous 10 ms : la moyenne coûte
  2 à 2,3 fois la basse, soit ≈ 22 ms (45 i/s) attendus.
- Descente d'un niveau sous 30 i/s ou au-delà de 25 ms (débordement de la
  mémoire vidéo, carte faible) ; le niveau quitté devient le plafond, y compris
  aux lancements suivants (`qualite_auto_max`).
- Plafond : moyenne ; basse avec un GPU intégré (Apple Silicon compris) ou
  moins de 12 Go de RAM. La qualité haute ne se choisit que dans le menu.
- Niveau atteint enregistré (`qualite_auto`) : la relance part de ce niveau.
  Choisir « Qualité auto » dans le menu efface le plafond et relance la mesure.

Niveau choisi à la main : sous 24 i/s, un message propose un niveau plus bas
(une fois par niveau). Pas de mesure pendant `--bench`, ni interface masquée.

Mesures (RTX 3080 Laptop, 1280 × 720, vsync désactivée, vue par défaut, temps
GPU de l'image entière ; VRAM comptée par Godot ; RAM de données moteur ;
gel = création des buffers GDGS et envoi) :

| Décor | Basse | Moyenne | Haute |
|---|---|---|---|
| Capitole | 4,0 ms · 0,69 Go · 0,35 Go · 0,14 s | 8,7 ms · 1,38 Go · 0,72 Go · 0,31 s | 15,3 ms · 2,52 Go · 1,35 Go · 0,60 s |
| Jardin | 4,1 ms · 0,55 Go | 4,8 ms · 0,55 Go | 4,8 ms · 0,55 Go |
| Salle de lecture | 4,0 ms · 0,70 Go | 8,0 ms · 1,39 Go | 16,0 ms · 2,86 Go · 1,54 Go · 0,73 s |
| Panthéon | 4,3 ms · 0,69 Go | 9,4 ms · 1,38 Go | 13,6 ms · 2,06 Go |
| Appartement | 4,0 ms · 0,70 Go | 8,3 ms · 1,39 Go | 13,6 ms · 2,53 Go |

Baisse de la mémoire disponible du système (Capitole) : 1,06 Go en basse,
1,54 Go en moyenne, 2,26 Go en haute. Écart visuel faible à distance de la vue
auteur ; la basse est un peu plus douce (décimation et rendu à 75 %).

### Correctifs de l'addon GDGS

Deux modifications marquées `Patched (CALIPSO)`, à reporter après une mise à
jour de l'addon :

- `runtime/render/compute/gaussian_gpu_state_cache.gd` : un seul état de rendu,
  redimensionné sur place. L'addon gardait un état complet par taille de
  fenêtre (jusqu'à 4), chacun avec sa copie de tous les buffers par gaussienne
  (≈ 476 octets, 2,4 Go pour 5 M). Seuls les buffers des tuiles, les deux
  textures et leurs deux descriptor sets sont recréés ; les anciens sont
  libérés trois rendus plus tard (images en vol, ombre en screen space).
- `runtime/render/compute/gaussian_rendering_device_context.gd` : buffers sans
  données créés vides puis mis à zéro sur le GPU (`buffer_clear`), au lieu de
  tableaux de zéros construits en GDScript et envoyés au GPU.

Effet mesuré, Capitole en qualité haute, fenêtre redimensionnée en 1600 × 900,
1000 × 600, puis plein écran (1920 × 2160), mémoire vidéo selon nvidia-smi :

| | Addon d'origine | Corrigé |
|---|---|---|
| Mémoire vidéo ajoutée | +2,7 / +5,0 / +7,5 Go | +0,3 / 0 / +1,0 Go (swapchain) |
| Gel à chaque redimensionnement | 2,1 à 2,8 s | aucun |
| Gel à l'apparition du décor | 2,5 s | 0,7 s |

## Casque VR (OpenXR)

Casques reliés au PC par un runtime OpenXR : HTC Vive et Valve Index par
SteamVR, Quest par Link ou Air Link, Windows Mixed Reality. Windows et Linux ;
pas de runtime OpenXR sous macOS.

Lancement : bouton « VR » (ou touche V), qui relance l'application avec
l'option Godot `--xr-mode on` sur le même décor et la même prise ; OpenXR ne
démarre qu'avec l'application (extensions Vulkan choisies à la création du
device). Démarrer SteamVR et brancher le casque avant. Sans runtime ou sans
casque, l'application reste à l'écran et l'indique. Bouton « Écran » ou touche V
pour revenir à l'écran.

| Manette | Action |
|---|---|
| Pavé (ou stick) gauche | marcher, dans la direction du regard |
| Bord du pavé droit (ou stick droit) | tourner de 30° |
| Gâchette droite | lecture / pause |
| Poignée droite | prise suivante |
| Poignée gauche | décor suivant |
| Gâchette gauche | rave |
| Menu (ou B / Y) | revenir devant le mannequin, aide affichée à nouveau |

Correspondance par l'action map OpenXR par défaut de Godot (`trigger_click`,
`grip_click`, `primary`, `menu_button`), valable pour les profils Vive, Index,
Touch et WMR. Aide (30 s) sur la manette gauche, messages (décor, prise,
lecture) face au visiteur.

- Placement : à chaque décor, tête du visiteur posée au sol à 2,2 m du
  mannequin, du côté de la caméra auteur, tournée vers lui ; la position dans
  l'espace de jeu (stage) est compensée. Échelle réelle : décors et mannequin
  en mètres.
- Qualité : basse par défaut (deux vues à 90 Hz), sans adaptation automatique ;
  `--qualite=` reste possible. Échelle 3D en bilinéaire (FSR réservé à l'écran).
- Rendu stéréo : le compositor GDGS rend chaque œil avec sa projection (décalage
  de l'œil compris) ; un seul état de rendu pour les deux yeux, donc pas de
  mémoire vidéo en plus.
- Effets en screen space coupés (ombre portée sur le décor, éclairage rave des
  décors) : la profondeur GDGS ne garde que le dernier œil. L'ombre passe par le
  plan au sol ; projecteurs et faisceaux de la rave restent.
- Fenêtre : la vue de l'œil gauche, sans interface 2D ; l'accompagnateur pilote
  au clavier (Espace, 1 à 5, T, R, C ou F pour replacer le visiteur, V).

Mesures en simulation (`--xr-simule`, deux vues de 960 × 1080, RTX 3080
Laptop, vsync désactivée) : 133 i/s en basse, 58 en moyenne ; 0,70 Go de
mémoire vidéo en basse, comme en mono. Capture `--shot` : l'œil droit est
écrit à côté (`<nom>_droite.png`).

## Fin de prise

Reprise en boucle, avec un crossfade : la fin d'une prise ne rejoint pas son début
(trial2 commence accroupi et finit debout). Option `--arret` : arrêt sur la
dernière image, « Lecture » relance depuis le début. Toute discontinuité (changement de prise,
reprise) passe par un crossfade de pose de 0,5 s (skeleton modifier), y
compris en pause ; le changement de prise conserve l'état lecture/pause et
repart au début de la nouvelle prise.

## Export

Presets dans `export_presets.cfg`, deux par plateforme : `.sog` (copies réduites
des sous-dossiers comprises) et JSON ajoutés par filtre d'inclusion, CesiumMan
exclu, musique AIST incluse. Version : `config/version` dans `project.godot`.

| Variante | Presets | Décors | Archive Linux |
|---|---|---|---|
| light | `Linux light`, `Windows light`, `macOS light` | copies basse et moyenne, Jardin d'origine ; les quatre originaux exclus (`exclude_filter`, liste à tenir à jour) | ≈ 250 Mo |
| full | `Linux`, `Windows`, `macOS` | les trois niveaux, originaux compris | ≈ 520 Mo |

Dans la version light, « Qualité haute » est grisée dans le menu (originaux
absents) et un réglage « haute » enregistré se replie sur la moyenne.
L'export échoue si une copie réduite manque ou ne correspond plus à son
original, et si le PCK d'une variante ne contient pas les bons décors (lecture
de sa table de fichiers).

| Preset | Sortie | Détail | Essai |
|---|---|---|---|
| Linux | `calipso-mocap.x86_64` + `.pck` | x86_64, Vulkan | archive extraite : décors, prises, rave, musique |
| Windows | `calipso-mocap.exe` + `.pck` | x86_64, Vulkan, sans signature ni ressources Windows (icône, version : `rcedit` requis) | archive extraite, sous Wine 11 : décor, prise, capture |
| macOS | `calipso-mocap.app` dans un `.zip` | universel x86_64 + arm64, signature ad hoc intégrée à Godot, sans notarisation | M2 : ralentissement très important (mémoire partagée, GPU intégré ; [README › Télécharger](../README.md#télécharger)) |

L'export macOS universel exige l'import ETC2/ASTC des textures
(`rendering/textures/vram_compression/import_etc2_astc`, activé) en plus de
S3TC/BPTC ; seules les textures du format de chaque plateforme partent dans son PCK.

```bash
tools/export_godot.sh                 # 3 plateformes × light et full, archives et SHA256SUMS dans build/release/
tools/export_godot.sh linux light     # une plateforme, une variante
tools/publish_release.sh --notes-only # notes de la release (choix light / full, liens, tailles), sans publier
tools/publish_release.sh              # release GitHub v<version> (README racine, « Publier une version »)
```

Godot nomme le bundle macOS d'après `config/name` ; le script le renomme
`calipso-mocap.app` (la signature scelle `Contents/`, pas le nom du bundle).

## Limites

- Envoi GDGS encore bloquant : 0,15 s en basse, 0,5 à 0,7 s pour 5 M (envoi
  des données et table d'indices remplie en GDScript par l'addon).
- Taille de la mémoire vidéo inconnue de Godot : le mode automatique déduit la
  marge de la fluidité mesurée et plafonne à la qualité moyenne.
- Qualité basse visée pour 2 Go de mémoire vidéo et 8 Go de RAM d'après les
  mesures ci-dessus, pas encore essayée sur une telle machine.
- Renderer Compatibility : pas de RenderingDevice, décodeur GDGS en GDScript
  (≈ 45 s par décor de 5 M).
- Casque VR : pas encore essayé avec un vrai casque (simulation stéréo
  seulement, aucun runtime OpenXR sur la machine de développement). Chaque œil
  refait projection et tri GDGS : coût double, d'où la qualité basse ; pas
  d'interface dans le casque hors aide et messages.
- Ombre : sans le depth buffer GDGS (Mobile, Compatibility, donc APK casque),
  retour au plan au sol, dont l'ombre passe par-dessus meubles et plantes
  ([note](../docs/tests/ombres-decors/README.md)). `screen_shadow.gd` lit des
  champs internes de GDGS 3.3 : à vérifier après une mise à jour de l'addon.
- APK casque : backend Raster (sorting en GDScript) et mémoire mobile : décors
  réduits à quelques centaines de milliers de gaussiennes.
