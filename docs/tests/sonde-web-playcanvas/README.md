# Sonde : version web avec PlayCanvas 2.24.4 (11/12/2026)

Question : PlayCanvas peut-il porter la version web (ordinateur, smartphone,
WebXR) mieux que l'export web de Godot ([sonde Godot](../sonde-web-godot/README.md)) ?
Prototype dans `web/`, mesuré dans les mêmes conditions : Small Garden
(689 694 gaussiennes), 1280×720, vsync 60, orbite 6°/s, Pixel 7 émulé avec
CPU throttling ×4 et ×6, Chromium 140 et 159, Firefox 158, RTX 3080.
Tableau complet (45 configurations, mémoire, poids, temps GPU) : [mesures.md](mesures.md).

## Prototype (`web/`)

| fichier | rôle |
|---|---|
| `index.html` | page, import map vers `lib/`, interface (lecture/pause, VR, crédits, bandeau de mesures) |
| `src/main.js` | scène : décor gsplat, CesiumMan, caméra orbitale, soleil et ombre, WebXR, journal de mesures |
| `package.json`, `package-lock.json` | `playcanvas` **2.24.4** épinglé, aucune autre dépendance, pas de Vite |
| `scripts/vendor.mjs` | copie du moteur minifié et de 3 scripts ESM dans `lib/` (lancé par `npm install`) |
| `lib/playcanvas/` | `playcanvas.min.mjs`, `camera-controls.mjs`, `shadow-catcher.mjs`, `xr/xr-session.mjs`, licence MIT (2,9 Mo, à versionner) |
| `assets/decors/small-garden/` | `meta.json` + 7 WebP (13 Mo) |
| `assets/mannequins/CesiumMan.glb` | mannequin animé (0,44 Mo) |
| `assets-test/capitoline-lod/` | LOD de Capitoline (141 Mo, ignoré par Git, [build_capitoline_lod.sh](build_capitoline_lod.sh)) |

Lancer : `cd web && npm install && python3 ../tools/serve_web.py . --gzip`, puis
http://localhost:8060/. Paramètres d'URL (détail en tête de `src/main.js`) :
`device=webgpu|webgl2`, `sort=cpu|gpu`, `decor=small-garden|capitoline-lod`,
`budget=<n>`, `scale=<s>` (0,6 par défaut, caméra auteur comprise, mannequin à
l'échelle 1), `cam=author`, `spin=<°/s>`, `play`, `dpr=<r>`, `ui=0`, `hud=0`,
`input=0`, `mannequin=0`, `gpuprof`, `src=<chemin>` (variante du fichier de décor).

Déploiement GitHub Pages : dossier statique, chemins relatifs, **aucun en-tête
COOP/COEP nécessaire** (vérifié : lignes `g-*`, mêmes chiffres). Pages ne sert
qu'à la racine ou `docs/` d'une branche : publier `web/` par
`git subtree push --prefix web origin gh-pages`, ou par un workflow Actions
(`upload-pages-artifact`, chemin `web`), hors périmètre de cette sonde.

## Avantages présumés : vérification

| point | constat |
|---|---|
| SOG natif | Oui : `meta.json` + WebP chargés tels quels, décodage 0,19 à 0,25 s (0,6 à 0,9 s en throttling ×4 à ×6), contre 10,5 s (60 s à ×6) pour le `.sog` brut dans Godot. Coordonnées gardées brutes (pas de recentrage comme GDGS) : o = (1,1761 ; −6,0622 ; 1,1628) s'applique directement. |
| Sorting GPU en WebGPU | Oui, mode `auto` : culling + projection + radix sort en 0,9 ms GPU pour 690 k (RTX 3080). Fallback WebGL2 : sorting CPU **dans un Web Worker**, 8 ms au bureau, main thread libre. Sous Linux, WebGPU exige des flags (Chromium 140 et 159 : `--enable-unsafe-webgpu --enable-features=Vulkan`, sinon SwiftShader logiciel) ou `dom.webgpu.enabled` (Firefox 158). |
| LOD streaming | Oui : `lod-meta.json` de splat-transform (6 niveaux). Premier rendu à 0,6–1,7 s avec 156 k splats (3,5 Mo reçus), budget respecté (0,59 / 0,97 / 1,99 M). Mais avec les chunks par défaut (512 k, 21 chunks), 75 à 134 Mo partent dès les premières secondes, même à l'arrêt ; en chunks de 128 k (73 chunks) : −20 à −30 % de données, −25 % de mémoire GPU, fps min ×6 de 15 à 34. Pics de 0,2 à 0,6 s en throttling ×6 pendant l'arrivée des chunks. |
| WebXR intégré | Oui (`XrManager`, scripts `xr-session`, `xr-controllers`, `xr-navigation`, `xr-menu`). **WebXR + WebGPU exige `XRGPUBinding`**, absent des navigateurs testés : la page choisit WebGL2 d'office quand un casque est détecté, donc sorting CPU en worker dans le casque. |

## Comparaison avec Godot web (mêmes lignes de configuration)

Godot : meilleure variante complète de la sonde (threads, `.pck` « lean » 111 Mo
ou blob 77 Mo). « sorting » Godot = sorting GDScript complet sur le main thread ;
PlayCanvas = sorting du worker (médiane), entre parenthèses sorting exécuté sur le main
thread sous throttling (`--inline-workers`), « GPU » = passes GPU.

| configuration | Godot web | PlayCanvas WebGL2 | PlayCanvas WebGPU |
|---|---|---|---|
| téléchargé (gzip) | 87 Mo (wasm 9,6 + pck 77) | 14,1 Mo (moteur 0,75) | 14,1 Mo |
| ordinateur Chromium 140 : 1er rendu / fps méd–min / sorting | 2,5 s / 60–50 / 220 ms | 0,65 s / 60–58,5 / 7,9 ms | 0,93 s / 60–60 / 0,9 ms GPU |
| ordinateur, à l'arrêt : fps méd–min | – | 60–56,7 | 60–60 |
| ordinateur : mémoire | wasm 553 Mo + JS 87 Mo + vmem 148 Mo | 61 Mo (JS + worker) + vmem 72 Mo | 28 Mo + vmem 103 Mo |
| Pixel 7 ×1 : 1er rendu / fps / sorting | 2,8 s / 60–40 / 223 ms | 0,79 s / 60–58 / 7,9 ms | 0,94 s / 60–59,5 / GPU |
| Pixel 7 ×4 | 8,4 s / 60–39 / 908 ms | 1,14 s / 60–59 / 8,4 (32,6) ms | 1,05 s / 60–60 / GPU |
| Pixel 7 ×6 | 11,9 s / 58–50 / 1 339 ms | 1,66 s / 60–58 / 8,3 (50) ms | 1,67 s / 60–60 / 0,85 ms GPU |
| Firefox 158 système | sorting 179 ms | 1,48 s / 60–60 / 7,7 ms (défaut) | 1,44 s / 60–60 (pref. à activer) |
| sans COOP/COEP (GitHub Pages) | service worker requis, sinon 4,8 i/s | 0,60 s / 60–60 | 0,69 s / 60–59,5 |
| Capitoline 5 M, LOD budget 1 M, ×6 | non testé (pas de LOD) | 1,48 s / 57–16 / 10,7 (57) ms | 1,35 s / 60–20 / GPU |

## Visuel

![Affiche, PlayCanvas WebGL2, WebGPU, Godot](planche_playcanvas_vs_superspl.png)

- **Orientation** identique à l'affiche, WebGL2 et WebGPU identiques (écart RMS 1,3 %).
- **Couleurs** : luminance +24 % par rapport à l'affiche (35,8 → 44,5), comme
  Godot Compatibility (45,3). superspl.at utilisant PlayCanvas, l'écart vient
  probablement de la vignette ; à trancher par une capture du viewer
  superspl.at à la même caméra. Traînées magenta sur la grille en fer, à gauche
  hors cadrage de l'affiche (spherical harmonics), à comparer au viewer.
- **Mannequin** : 1,529 m (AABB skinnée), pieds au sol (décalage +0,020 m),
  occlusion correcte (fleurs devant les jambes, splats derrière masqués).
- **Ombre** : visible au sol seulement après passage du shadow catcher dans
  un layer rendu après les splats (`drawBucket` insuffisant). Elle assombrit
  aussi la végétation placée devant, comme dans Godot.

![Ombre, Capitoline LOD, Pixel 7 émulé](vues.jpg)

## WebXR

- Bouton « Entrer en VR » masqué sans `immersive-vr` (vérifié dans Chromium et
  Firefox). Avec un `navigator.xr` simulé : bouton visible, WebGL2 choisi
  d'office, clic → `requestSession('immersive-vr', {requiredFeatures:
  ['local-floor'], optionalFeatures: ['hand-tracking']})`, échec signalé
  proprement. Avec `?device=webgpu` forcé : bouton masqué (pas de `XRGPUBinding`).
- Origine XR au sol : `XrSession` place le camera rig à l'aplomb de la
  caméra orbitale, à y = 0, dans le reference space `local-floor`.
- Lecture/pause dans le casque : événement `select` (gâchette ou pincement).
  PlayCanvas fournit aussi `XrMenu` (menu 3D, paume ou bouton de manette) mais
  il exige une police MSDF absente du package npm, et `XrControllers` charge les
  modèles de manettes depuis jsDelivr.
- Test à faire sur casque : `tools/serve_web.py web --https` (ou `adb reverse
  tcp:8060 tcp:8060`), ouvrir la page dans le Meta Quest Browser, vérifier le
  bouton, le sol, la gâchette et les i/s (`[perf] … xr=true` via le remote
  debugging de Chrome).

## Limites et verrous

- Smartphone **approché** : le throttling CDP ne ralentit ni le worker de sorting ni
  le GPU. Coût GPU réel non mesuré (2,4 à 3,0 ms par image sur RTX 3080 ; un GPU
  de téléphone est vraisemblablement 15 à 30 fois plus lent en fill rate) :
  test sur un vrai Android indispensable avant de fixer le budget et le `dpr`.
- **iOS** non testé : WebGPU présent dans Safari 26, pas d'`immersive-vr` sur
  iPhone ; fallback WebGL2 en place.
- **Quest** : WebGL2 + sorting en worker sur processeur mobile (estimation 30 à
  60 ms de sorting pour 690 k), rendu stéréo : budget de 500 à 750 k conseillé
  (Small Garden à la limite, LOD Capitoline à 600 k). WebGPU dans le casque
  bloqué tant que `XRGPUBinding` manque.
- **LOD pour mobile** : chunks de 128 k mesurés meilleurs que 512 k (voir
  mesures.md) ; essayer aussi `-H 1` (SH réduites) et un
  `lodRangeMin` plus élevé sur mobile, pour réduire encore le volume reçu.
- Firefox de bureau : pas de WebXR, WebGPU derrière une préférence sous Linux.
- Réseau réel non simulé : 14 Mo à 20 Mbit/s ≈ 6 s, contre ≈ 35 s pour 87 Mo.
- Les constantes d'alignement sont recopiées dans `main.js` : lire
  `assets/splats/*.align.json` au chargement éviterait la double saisie.

## Recommandation

**PlayCanvas pour la version web**, Godot gardé pour l'application de bureau
et l'APK casque :

- 6 fois moins de données que Godot (14 Mo contre 87 Mo), premier rendu 4 à
  7 fois plus rapide (0,6–1,7 s contre 2,5–11,9 s), sorting CPU environ 27 fois
  plus rapide à throttling égal (220 → 7,9 ms ; 1 339 → 50 ms) et hors du main
  thread, sorting GPU sous la milliseconde, mémoire environ 6 fois plus faible
  (≈ 0,13 Go contre ≈ 0,8 Go) ;
- fonctionne sans COOP/COEP ni service worker sur GitHub Pages ;
- éditeur du format SOG et de splat-transform : SOG, LOD streaming et sorting GPU
  arrivent d'abord dans ce moteur ; scripts prêts (caméra orbitale, ombre, XR).

Babylon.js 9 n'a pas été mesuré : rien ne justifie une sonde de plus tant
que PlayCanvas passe le test sur un vrai téléphone et sur Quest. Coût à
assumer : deux scènes à maintenir (Godot et web), réduit en partageant les
fichiers d'alignement et le GLB.
