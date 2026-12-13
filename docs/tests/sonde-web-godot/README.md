# Sonde : export web Godot 4.8 + GDGS (11/12/2026)

Question : un même projet Godot peut-il produire la version web
(navigateur ordinateur et smartphone, WebXR) ? Mesures sur une copie du projet,
décor Small Garden (689 694 gaussiennes), Chromium 140 et Firefox 158, RTX 3080,
smartphone approché par émulation Pixel 7 et CPU throttling ×4 / ×6.

## Résultats

- **Rendu** : backend Raster fonctionnel en WebGL2 après un correctif d'une ligne
  dans GDGS ([gdgs-web-selector.patch](gdgs-web-selector.patch)) : les export
  templates web n'ont pas de RenderingDevice, l'appel statique empêchait la
  compilation de `GaussianSplatNode`.
- **Threads indispensables** : 60 i/s avec threads, 4,2 à 4,8 i/s sans (le sorting
  CPU bloque chaque image).
- **GitHub Pages** : cross-origin isolation par service worker ; le shell HTML
  de Godot 4.8 bloque la première visite, corrigé par
  [web_shell.html](web_shell.html) ([diff](web_shell.diff)).
- **Poids** : ressource importée 340 Mo ; blob Zstd d'un seul tenant
  ([make_variants.gd](make_variants.gd)) 77 Mo avec SH complètes,
  38 Mo en `-H 1` ; `.sog` brut décodé à l'exécution 14 Mo mais 10,5 s de
  décodage (60 s en CPU throttling ×6). Moteur `.wasm` : 31,8 Mo (9,6 Mo en gzip).
- **Smartphone (estimation)** : sorting d'environ 1 s à 690 k, mémoire totale
  0,8 à 1,1 Go ; coût GPU mobile non mesuré.
- **WebXR** : interface présente dans l'export ; rendu stéréo du Raster non testé
  faute de casque.

Tableau complet (35 configurations) : [mesures.md](mesures.md). Sonde :
[probe.gd](probe.gd), presets : [export_presets.cfg](export_presets.cfg).
Outils réutilisables : `tools/serve_web.py`, `tools/web_check.py`.

## Conclusion

Version web Godot viable sur navigateur d'ordinateur, incertaine sur smartphone
(sorting GDScript, mémoire, backend en bêta). Orientation retenue à confirmer :
Godot pour le bureau et la VR, web séparé (Babylon.js 9, lecture native du SOG,
sorting hors GDScript).
