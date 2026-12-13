# Mesures : version web PlayCanvas 2.24.4 (11/12/2026)

Conditions identiques à la [sonde Godot](../sonde-web-godot/mesures.md) : RTX 3080
Laptop, session X ouverte, navigateurs fenêtrés, vsync 60 Hz, décor Small Garden
(689 694 gaussiennes, SOG v2 dégroupé), caméra auteur, orbite lente de 6°/s autour
de la cible auteur (`?cam=author&spin=6&input=0`), 20 s de mesure après le premier
rendu, serveur `tools/serve_web.py --gzip` en local. Charge machine : 1,4 à 3,7
(Firefox de l'utilisateur actif, pas de Pose2Sim). Matrice : [matrices.txt](matrices.txt),
lancement : [mesurer.sh](mesurer.sh), tableau : [resumer.py](resumer.py).

Préfixes : `c` ordinateur Chromium 140 (Playwright 1.55), `c159` Chromium 159 snap,
`g` sans COOP/COEP (comme GitHub Pages), `m1/m4/m6` Pixel 7 émulé (412×839, DPR
2,625, rendu plafonné à DPR 2 soit 824×1678) avec CPU throttling ×1/×4/×6, `L`
Capitoline Courtyard en LOD (budget de splats en suffixe), `-inline` sorting exécuté
sur le main thread (`web_check.py --inline-workers`), `-prof` profiling GPU
(`?gpuprof`). WebGPU : `--enable-unsafe-webgpu --enable-features=Vulkan`
(`web_check.py --webgpu`), adaptateur `nvidia/ampere` vérifié.

Colonnes : **Mo reçus** au premier rendu (→ 10 s plus tard pour le LOD), moteur,
code et mannequin compris (gzip) ; **décor ms** = chargement + décodage du SOG
(ou de `lod-meta.json`) ; **1er rendu s** depuis la navigation ; **1re fenêtre ms
max** = pire image des 2 premières secondes ; **tris/s** et **tri ms** = sorting du
worker CPU (médiane), « GPU » = passes GPU de culling, projection et radix sort ;
**GPU ms/img** = durée GPU d'une image (timestamp-query ou
EXT_disjoint_timer_query) ; **JS Mo** = heap JS du main thread
(`performance.memory`) ; **vmem Mo** = mémoire GPU allouée par le moteur ;
**entrées** = clics ou molette réels reçus pendant la mesure (mesures concernées
refaites).

| config | rendu | canevas | Mo reçus | décor ms | 1er rendu s | 1re fenêtre ms max | fps méd | fps min | ms max | tris/s | tri ms | GPU ms/img | M splats | JS Mo | vmem Mo | COI | err | entrées |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| c-webgl2-orbit | webgl2-cpu-sort | 1280x720 | 14.1 | 245 | 0.65 | 71 | 60.0 | 58.5 | 42 | 60.0 | 7.9 | - | 0.69 | 35 | 72 | oui | 0 | 0 |
| c-webgl2-static | webgl2-cpu-sort | 1280x720 | 14.1 | 224 | 0.62 | 57 | 60.0 | 56.7 | 48 | 0.0 | 11.1 | - | 0.69 | 36 | 72 | oui | 0 | 0 |
| c-webgl2-prof | webgl2-cpu-sort | 1280x720 | 14.1 | 235 | 0.83 | 66 | 60.0 | 58.9 | 36 | 60.0 | 8.1 | 2.77 | 0.69 | 37 | 72 | oui | 0 | 0 |
| c-webgpu-orbit | webgpu-gpu-sort | 1280x720 | 14.1 | 199 | 0.93 | 51 | 60.0 | 60.0 | 30 | 0.0 | - | - | 0.69 | 35 | 103 | oui | 0 | 0 |
| c-webgpu-static | webgpu-gpu-sort | 1280x720 | 14.1 | 183 | 0.87 | 56 | 60.0 | 60.0 | 21 | 0.0 | - | - | 0.69 | 30 | 103 | oui | 0 | 0 |
| c-webgpu-prof | webgpu-gpu-sort | 1280x720 | 14.1 | 225 | 0.63 | 60 | 60.0 | 59.5 | 33 | 0.0 | 0.9 GPU | 2.36 | 0.69 | 32 | 103 | oui | 0 | 0 |
| c-webgpu-cpusort | webgpu-cpu-sort | 1280x720 | 14.1 | 189 | 0.95 | 35 | 60.0 | 59.5 | 36 | 60.0 | 8.3 | - | 0.69 | 36 | 73 | oui | 0 | 0 |
| c159-webgl2-orbit | webgl2-cpu-sort | 1280x720 | 14.1 | 347 | 0.83 | 165 | 60.0 | 56.4 | 50 | 60.0 | 7.5 | - | 0.69 | 38 | 72 | oui | 0 | 0 |
| c159-webgpu-orbit | webgpu-gpu-sort | 1280x720 | 14.1 | 261 | 0.82 | 370 | 60.0 | 59.5 | 30 | 0.0 | - | - | 0.69 | 30 | 103 | oui | 0 | 0 |
| g-webgl2-orbit | webgl2-cpu-sort | 1280x720 | 14.1 | 234 | 0.60 | 48 | 60.0 | 59.9 | 29 | 60.0 | 7.4 | - | 0.69 | 44 | 72 | non | 0 | 0 |
| g-webgpu-orbit | webgpu-gpu-sort | 1280x720 | 14.1 | 183 | 0.69 | 54 | 60.0 | 59.5 | 37 | 0.0 | - | - | 0.69 | 34 | 103 | non | 0 | 0 |
| m1-webgl2-orbit | webgl2-cpu-sort | 824x1678 | 14.1 | 231 | 0.79 | 62 | 60.0 | 57.8 | 35 | 60.0 | 7.9 | - | 0.69 | 35 | 72 | oui | 0 | 0 |
| m4-webgl2-orbit | webgl2-cpu-sort | 824x1678 | 14.1 | 635 | 1.14 | 141 | 59.8 | 58.7 | 35 | 59.3 | 8.4 | - | 0.69 | 38 | 72 | oui | 0 | 0 |
| m6-webgl2-orbit | webgl2-cpu-sort | 824x1678 | 14.1 | 862 | 1.66 | 181 | 60.0 | 58.2 | 43 | 57.5 | 8.3 | - | 0.69 | 37 | 72 | oui | 0 | 0 |
| m6-webgl2-static | webgl2-cpu-sort | 824x1678 | 14.1 | 939 | 1.73 | 195 | 59.9 | 56.8 | 64 | 0.0 | 11.9 | - | 0.69 | 40 | 72 | oui | 0 | 0 |
| m6-webgl2-dpr1 | webgl2-cpu-sort | 412x839 | 14.1 | 899 | 1.73 | 174 | 60.0 | 42.5 | 370 | 58.5 | 8.2 | - | 0.69 | 42 | 72 | oui | 0 | 0 |
| m4-webgl2-inline | webgl2-cpu-sort | 824x1678 | 14.1 | 607 | 1.18 | 118 | 47.9 | 37.4 | 300 | 23.9 | 32.6 | - | 0.69 | 55 | 72 | oui | 0 | 0 |
| m6-webgl2-inline | webgl2-cpu-sort | 824x1678 | 14.1 | 868 | 1.80 | 172 | 31.0 | 28.4 | 146 | 15.5 | 50.0 | - | 0.69 | 53 | 72 | oui | 0 | 0 |
| m1-webgpu-orbit | webgpu-gpu-sort | 824x1678 | 14.1 | 192 | 0.94 | 44 | 60.0 | 59.5 | 40 | 0.0 | - | - | 0.69 | 33 | 103 | oui | 0 | 0 |
| m4-webgpu-orbit | webgpu-gpu-sort | 824x1678 | 14.1 | 576 | 1.05 | 137 | 60.0 | 59.9 | 30 | 0.0 | - | - | 0.69 | 32 | 103 | oui | 0 | 0 |
| m6-webgpu-orbit | webgpu-gpu-sort | 824x1678 | 14.1 | 889 | 1.67 | 223 | 60.0 | 59.9 | 25 | 0.0 | - | - | 0.69 | 34 | 103 | oui | 0 | 0 |
| m6-webgpu-prof | webgpu-gpu-sort | 824x1678 | 14.1 | 849 | 1.51 | 215 | 60.0 | 59.9 | 40 | 0.0 | 0.8 GPU | 3.04 | 0.69 | 39 | 103 | oui | 0 | 0 |
| g-m6-auto-orbit | webgpu-gpu-sort | 824x1678 | 14.1 | 782 | 1.41 | 187 | 60.0 | 59.5 | 35 | 0.0 | - | - | 0.69 | 31 | 103 | non | 0 | 0 |
| L-c-webgpu-2M | webgpu-gpu-sort | 1280x720 | 3.5 → 134.2 | 36 | 0.93 | 58 | 60.0 | 59.5 | 30 | 0.0 | - | - | 1.99 | 131 | 366 | oui | 0 | 0 |
| L-c-webgpu-1M | webgpu-gpu-sort | 1280x720 | 3.5 → 97.1 | 36 | 0.84 | 55 | 60.0 | 59.0 | 48 | 0.0 | - | - | 0.97 | 106 | 248 | oui | 0 | 0 |
| L-c-webgpu-1M-prof | webgpu-gpu-sort | 1280x720 | 3.5 → 97.1 | 50 | 0.92 | 68 | 60.0 | 59.9 | 32 | 0.0 | 0.5 GPU | 2.20 | 0.97 | 106 | 275 | oui | 0 | 0 |
| L-c-webgl2-1M | webgl2-cpu-sort | 1280x720 | 8.2 → 97.1 | 48 | 0.93 | 102 | 59.5 | 58.3 | 49 | 57.4 | 10.8 | - | 0.97 | 129 | 224 | oui | 0 | 0 |
| L-c-webgl2-600k | webgl2-cpu-sort | 1280x720 | 4.3 → 88.1 | 48 | 0.60 | 68 | 59.4 | 58.3 | 66 | 59.0 | 7.0 | - | 0.59 | 101 | 160 | oui | 0 | 0 |
| L-m4-webgl2-1M | webgl2-cpu-sort | 824x1678 | 3.5 → 97.1 | 180 | 1.01 | 132 | 58.9 | 43.2 | 91 | 46.4 | 10.6 | - | 0.99 | 134 | 225 | oui | 0 | 0 |
| L-m6-webgl2-1M | webgl2-cpu-sort | 824x1678 | 3.5 → 96.1 | 224 | 1.48 | 177 | 57.5 | 16.0 | 591 | 35.2 | 10.7 | - | 0.97 | 134 | 224 | oui | 0 | 0 |
| L-m6-webgl2-600k | webgl2-cpu-sort | 824x1678 | 3.5 → 80.5 | 242 | 1.52 | 176 | 56.4 | 20.9 | 637 | 54.0 | 6.9 | - | 0.59 | 102 | 193 | oui | 0 | 0 |
| L-m6-webgl2-1M-inline | webgl2-cpu-sort | 824x1678 | 3.5 → 88.5 | 229 | 1.53 | 179 | 20.4 | 11.3 | 436 | 10.2 | 56.9 | - | 0.99 | 221 | 225 | oui | 0 | 0 |
| L-m6-webgl2-600k-inline | webgl2-cpu-sort | 824x1678 | 3.5 → 80.5 | 232 | 1.59 | 181 | 33.8 | 12.0 | 165 | 16.7 | 40.3 | - | 0.57 | 174 | 188 | oui | 0 | 0 |
| L-m4-webgpu-1M | webgpu-gpu-sort | 824x1678 | 3.5 → 97.1 | 170 | 0.98 | 124 | 60.0 | 43.4 | 90 | 0.0 | - | - | 0.99 | 122 | 272 | oui | 0 | 0 |
| L-m6-webgpu-1M | webgpu-gpu-sort | 824x1678 | 3.5 → 96.1 | 233 | 1.35 | 165 | 59.9 | 20.5 | 129 | 0.0 | - | - | 0.97 | 116 | 248 | oui | 0 | 0 |

## LOD : chunks de 512 k (défaut) ou de 128 k

Même Capitoline, mêmes 6 niveaux, assemblés avec `--lod-chunk-count 128`
(73 chunks au lieu de 21, 143 Mo au total) et chargés par `?src=`. Charge
machine 4,2 à 4,7 pendant cette série (bureau de l'utilisateur actif) :
lignes `L128b`/`Lb` refaites dans les mêmes conditions pour comparer à charge égale.

| config | rendu | canevas | Mo reçus | décor ms | 1er rendu s | 1re fenêtre ms max | fps méd | fps min | ms max | tris/s | tri ms | GPU ms/img | M splats | JS Mo | vmem Mo | COI | err | entrées |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| L-c-webgpu-1M | webgpu-gpu-sort | 1280x720 | 3.5 → 97.1 | 36 | 0.84 | 55 | 60.0 | 59.0 | 48 | 0.0 | - | - | 0.97 | 106 | 248 | oui | 0 | 0 |
| L128-c-webgpu-1M | webgpu-gpu-sort | 1280x720 | 3.6 → 77.7 | 41 | 0.56 | 66 | 60.0 | 57.9 | 57 | 0.0 | - | - | 0.98 | 79 | 193 | oui | 0 | 0 |
| L-c-webgl2-600k | webgl2-cpu-sort | 1280x720 | 4.3 → 88.1 | 48 | 0.60 | 68 | 59.4 | 58.3 | 66 | 59.0 | 7.0 | - | 0.59 | 101 | 160 | oui | 0 | 0 |
| L128-c-webgl2-600k | webgl2-cpu-sort | 1280x720 | 5.7 → 54.7 | 64 | 0.80 | 59 | 60.0 | 59.3 | 36 | 59.3 | 7.7 | - | 0.59 | 75 | 118 | oui | 0 | 0 |
| Lb-m6-webgl2-1M | webgl2-cpu-sort | 824x1678 | 3.5 → 96.1 | 329 | 1.69 | 247 | 56.2 | 14.8 | 573 | 30.2 | 11.4 | - | 0.97 | 129 | 224 | oui | 0 | 0 |
| L128b-m6-webgl2-1M | webgl2-cpu-sort | 824x1678 | 3.6 → 77.7 | 246 | 1.66 | 199 | 54.5 | 34.2 | 220 | 29.1 | 11.2 | - | 0.98 | 81 | 153 | oui | 0 | 0 |
| L128-m6-webgl2-600k | webgl2-cpu-sort | 824x1678 | 3.6 → 63.0 | 254 | 1.63 | 191 | 56.5 | 33.6 | 641 | 35.5 | 7.4 | - | 0.59 | 72 | 128 | oui | 0 | 0 |
| L-m6-webgpu-1M | webgpu-gpu-sort | 824x1678 | 3.5 → 96.1 | 233 | 1.35 | 165 | 59.9 | 20.5 | 129 | 0.0 | - | - | 0.97 | 116 | 248 | oui | 0 | 0 |
| L128b-m6-webgpu-1M | webgpu-gpu-sort | 824x1678 | 3.6 → 75.3 | 250 | 1.58 | 186 | 55.4 | 34.5 | 606 | 0.0 | - | - | 0.98 | 77 | 190 | oui | 0 | 0 |

Total reçu en 20 s d'orbite (en-têtes Content-Length) : 132 Mo en chunks de
512 k contre 94 à 100 Mo en chunks de 128 k (budget 1 M), 83 Mo pour 600 k.
À l'arrêt, chunks de 512 k : 75 Mo (600 k) et 89 Mo (1 M), reçus en moins de
2 s en local.

## Firefox 158 système (snap)

Lancement hors Playwright (profil jetable, console sur stdout, fenêtre
1280×800, canvas 1280×715), mêmes paramètres d'URL.

| config | rendu | décor ms | 1er rendu s | fps méd | fps min | ms max | tris/s | tri ms | vmem Mo | err |
|---|---|---|---|---|---|---|---|---|---|---|
| f158-auto | webgl2-cpu-sort (WebGPU absent par défaut) | 615 | 1,48 | 60,0 | 60,0 | 23 | 60,0 | 7,7 | 72 | 0 |
| f158-webgpu (`dom.webgpu.enabled`) | webgpu-gpu-sort | 365 | 1,44 | 60,0 | 60,0 | 26 | – | GPU | 103 | 0 |

Pas de `navigator.xr` dans Firefox de bureau ; adaptateur WebGPU masqué par Firefox.

## Mémoire totale de la page

`performance.measureUserAgentSpecificMemory()` (page isolée, heap JS du main
thread + worker + canvas, hors mémoire GPU), après 12 s d'orbite :

| décor | WebGL2 (sorting CPU) | WebGPU (sorting GPU) |
|---|---|---|
| Small Garden | 61 Mo (main thread 35, worker 14, canvas 11) + vmem 72 Mo | 28 Mo + vmem 103 Mo |
| Capitoline LOD, budget 1 M | 185 Mo (main thread 94, worker 80) + vmem 224 Mo | 88 Mo + vmem 248 Mo |

Godot web (même décor complet, variantes avec threads) : heap wasm 553 à 581 Mo + heap JS 23 à 349 Mo + vmem 148 à 150 Mo.

## Temps GPU par passe (`?gpuprof`)

| config | culling + projection + sorting | dont radix sort OneSweep | autres passes (rendu) | image complète |
|---|---|---|---|---|
| c-webgpu-prof (1280×720, 690 k) | 0,91 ms | 0,25 ms | 1,01 ms | 2,36 ms |
| m6-webgpu-prof (824×1678, 690 k) | 0,85 ms | 0,22 ms | 1,37 ms | 3,04 ms |
| L-c-webgpu-1M-prof (1280×720, 0,97 M) | 0,52 ms | 0,22 ms | 1,39 ms | 2,20 ms |
| c-webgl2-prof (1280×720, 690 k) | sorting sur CPU (worker, 8,1 ms) | – | – | 2,77 ms |

## Poids à télécharger

| élément | brut | gzip (serve_web.py, GitHub Pages) |
|---|---|---|
| moteur `playcanvas.min.mjs` | 2,90 Mo | 0,75 Mo |
| scripts ESM (camera-controls, shadow-catcher, xr-session) + `main.js` + `index.html` | 0,07 Mo | 0,02 Mo |
| CesiumMan.glb | 0,44 Mo | 0,29 Mo |
| Small Garden (`meta.json` + 7 WebP) | 13,08 Mo | 13,07 Mo |
| **total Small Garden** | **16,49 Mo** | **14,13 Mo** |
| Capitoline LOD complet (6 niveaux, 21 chunks, 147 WebP) | 140,7 Mo | ≈ 140 Mo |
| Capitoline LOD reçu au premier rendu (niveau le plus grossier, moteur compris) | – | 3,5 Mo |
| Capitoline LOD reçu 10 s après le premier rendu (budget 0,6 / 1 / 2 M), chunks de 512 k | – | 80 à 88 / 96 à 97 / 134 Mo |
| idem, chunks de 128 k (budget 0,6 / 1 M) | – | 55 à 63 / 75 à 78 Mo |

Godot web : `.wasm` 31,8 Mo (9,6 Mo gzip) + `.pck` 77 Mo (blob) à 340 Mo.

## Notes

- Le CPU throttling par CDP ne ralentit ni les workers ni le GPU : en `m4`/`m6`
  sans `-inline`, le sorting (worker) garde sa vitesse de bureau. Les lignes
  `-inline` exécutent ce sorting sur le main thread sous throttling : temps de sorting réaliste
  pour un processeur lent (33 ms à ×4, 50 ms à ×6 pour 690 k), i/s pessimistes
  (le sorting bloque alors le rendu, ce qui n'arrive pas avec un vrai worker).
- `m6-webgl2-dpr1` : un pic isolé de 370 ms (fps min 42,5) dans une fenêtre,
  médiane inchangée ; non reproduit dans les autres mesures ×6.
- LOD en throttling ×6 : pics de 430 à 640 ms pendant l'arrivée des chunks
  (traitement sur le main thread), fps min 16 à 21, médiane 56 à 60.
- Résultats bruts (JSON, captures) : dossier `pc_results/` et `pc_shots/` du
  bloc-notes de la session, non versionnés.
