# Usage de l'IA

Assistant utilisé : Claude Code (modèle Claude Opus 5.5), dans l'éditeur VSCodium.
Principe : délégation des tâches de recherche, d'inspection et de script ;
validation humaine de chaque choix technique et relecture de chaque fichier
produit.

## Vendredi 11 décembre 2026

| Tâche confiée | Production de l'IA | Vérification / décision humaine |
|---|---|---|
| Analyse de l'énoncé | Découpage en étapes, liste des verrous, plan sur 5 jours | Plan à valider |
| Vérification des capacités de Pose2Sim | Lecture du README : pas de 3D monoculaire, sorties `.trc` / `.mot` / `.osim` uniquement, squelette Blender non riggé | À recouper avec la documentation |
| Récupération des données | `tools/fetch_data.sh` ; repérage du format SOG et des URL CDN de SuperSplat ; contrôle des licences (CC BY 4.0, téléchargement autorisé) | Relecture du script |
| Inspection des données CALIPSO | Caractéristiques des vidéos (ffprobe), ordre des caméras dans `.qca` et `.toml` | — |
| Lecture du code source de Pose2Sim | Constat : appariement caméras/vidéos par numéro de série, calibration lue depuis le `.toml` le plus récent | — |
| Organisation du dossier | Arborescence, `tools/prepare_mocap.sh`, documentation initiale | — |
| Analyse de la session Blender | Pilotage de Blender par l'extension MCP de Blender Lab (lecture du protocole dans son code source) ; diagnostic des unités (mm) et des extensions | Choix humain : passage en mètres |
| Choix des outils splat | Comparaison splat-transform / Simpogramm ; découverte de l'import SPZ natif de Blender 5.3 | Installation humaine de splat-transform et de l'extension MCP dans Blender 5.3 |
| Intégration des décors | `convert_splats.sh`, `build_splat_lib.py`, `build_splat_libs.sh`, `link_splat_libs.py` ; diagnostic du retournement 3DGS, du refus SPZ v4 sans SH, du faux sol des intérieurs | Choix humain : les 5 décors liés, un seul actif ; validation par planches de rendus comparées aux vignettes des auteurs |
| Choix des moteurs | Comparaisons Godot / Unity / web (PlayCanvas, three.js + Spark, Babylon.js), recherche de l'état 2026 des outils | Choix humain : Godot 4.8 (mise à jour demandée), addon GDGS imposé, MPFB comme mannequin |
| Installation des outils | Godot 4.8 et modèles d'export (sommes SHA-512 vérifiées), entrée de menu ; environnement `uv` de Pose2Sim, versions figées | Installation humaine de MPFB, Pose2Sim_Blender et d'une installation pip globale de Pose2Sim |
| Tests en parallèle (sous-agents Claude Code) | Agent 1 : scène Godot complète et validée dans 3 renderers ; agent 2 : sonde export web Godot (35 configurations mesurées, correctif GDGS) ; agent 3 : sonde web PlayCanvas ; agent 4 : retargeting BVH → MPFB scripté et validé | Lancement des agents à la demande ; relecture des comptes rendus et contrôle des captures avant toute décision |
| Mocap Pose2Sim | `tools/run_pose2sim.sh`, diagnostic de l'éditeur de pose bloquant, analyse de la qualité (reprojection, sol, BVH) | Lancement humain de `trial1` ; validation de la planche de mouvement |
| Intégration (sous-agents, nuit du 11 au 12) | Agent A : mesures d'échelle des 5 décors, lumière, placement du mannequin ; agent B : Godot 5 décors × 2 prises, décodage GPU du `.sog`, export Linux ; agent C : web PlayCanvas 5 décors en LOD × 2 prises, workflow Pages | Décisions humaines préalables : décor Capitole par défaut, sélecteurs, échelle mesurée par décor ; contrôle des planches et correction de la hauteur du mannequin dans Godot avant commit |
| Documentation | `docs/pipeline.md`, journal, sources | Relecture |
