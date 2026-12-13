# Usage de l'IA

Assistant utilisé : Claude Code (modèle Claude Opus 5.5), dans l'éditeur VSCodium.
Principe : délégation des tâches de recherche, d'inspection et de script ;
validation humaine de chaque choix technique et relecture de chaque fichier
produit.

## Vendredi 11 décembre 2026

| Tâche confiée | Production de l'IA | Vérification / décision humaine |
|---|---|---|
| Analyse de l'exercice | Découpage en étapes, liste des verrous, plan sur 5 jours | Plan à valider |
| Vérification des capacités de Pose2Sim | Lecture du README : pas de 3D monoculaire, sorties `.trc` / `.mot` / `.osim` uniquement, squelette Blender non riggé | À recouper avec la documentation |
| Récupération des données | `tools/fetch_data.sh` ; repérage du format SOG et des URL CDN de SuperSplat ; contrôle des licences (CC BY 4.0, téléchargement autorisé) | Relecture du script |
| Inspection des données CALIPSO | Caractéristiques des vidéos (ffprobe), ordre des caméras dans `.qca` et `.toml` | — |
| Lecture du code source de Pose2Sim | Constat : appariement caméras/vidéos par numéro de série, calibration lue depuis le `.toml` le plus récent | — |
| Organisation du dossier | Arborescence, `tools/prepare_mocap.sh`, documentation initiale | — |
| Analyse de la session Blender | Pilotage de Blender par l'extension MCP de Blender Lab (lecture du protocole dans son code source) ; diagnostic des unités (mm) et des extensions | Choix humain : passage en mètres |
| Choix des outils splat | Comparaison splat-transform / Simpogramm ; découverte de l'import SPZ natif de Blender 5.3 | Installation humaine de splat-transform et de l'extension MCP dans Blender 5.3 |
| Intégration des décors | `convert_splats.sh`, `build_splat_lib.py`, `build_splat_libs.sh`, `link_splat_libs.py` ; diagnostic du retournement 3DGS, du refus SPZ v4 sans SH, du faux sol des intérieurs | Choix humain : les 5 décors liés, un seul actif ; validation par planches de rendus comparées aux vignettes des auteurs |
| Choix des moteurs | Comparaisons Godot / Unity / web (PlayCanvas, three.js + Spark, Babylon.js), recherche de l'état 2026 des outils | Choix humain : Godot 4.8 (mise à jour demandée), addon GDGS imposé, MPFB comme mannequin |
| Installation des outils | Godot 4.8 et export templates (sommes SHA-512 vérifiées), entrée de menu ; environnement `uv` de Pose2Sim, versions figées | Installation humaine de MPFB, Pose2Sim_Blender et d'une installation pip globale de Pose2Sim |
| Tests en parallèle (sous-agents Claude Code) | Agent 1 : scène Godot complète et validée dans 3 renderers ; agent 2 : sonde export web Godot (35 configurations mesurées, correctif GDGS) ; agent 3 : sonde web PlayCanvas ; agent 4 : retargeting BVH → MPFB scripté et validé | Lancement des agents à la demande ; relecture des comptes rendus et contrôle des captures avant toute décision |
| Mocap Pose2Sim | `tools/run_pose2sim.sh`, diagnostic de l'éditeur de pose bloquant, analyse de la qualité (reprojection, sol, BVH) | Lancement humain de `trial1` ; validation de la planche de mouvement |
| Intégration (sous-agents, nuit du 11 au 12) | Agent A : mesures d'échelle des 5 décors, lumière, placement du mannequin ; agent B : Godot 5 décors × 2 prises, décodage GPU du `.sog`, export Linux ; agent C : web PlayCanvas 5 décors en LOD × 2 prises, workflow Pages | Décisions humaines préalables : décor Capitole par défaut, sélecteurs, échelle mesurée par décor ; contrôle des planches et correction de la hauteur du mannequin dans Godot avant commit |
| Retouche de l'animation | Séparation mannequin maître / fichiers de travail / retouches (library override, NLA tracks, layer Combiner), export de la stack évaluée, nettoyage automatique (sol, foot locking par IK), panneau Blender, action « amplitudes », guide ; diagnostic du panneau « sans effet » et correctifs (pli minimal du genou, appuis hors pieds, keyframes neutres) | Demande humaine (pouvoir faire le weight painting, corriger les déformations, recoller au sol) ; weight painting et retouches de poses laissés à la main |
| Ombres sur les décors | Diagnostic, trois procédés prototypés et mesurés (proxy mesh, gaussiennes réceptrices, screen space), intégration des deux retenus, note d'évaluation ; recentrage du mannequin dans le petit jardin | Demande humaine (défaut repéré dans trois scènes, position du mannequin) ; choix humain des procédés B (web) et C (Godot) |
| Lumière du mannequin | Mesure de la lumière dans deux décors (panorama, ombres réelles, objets blancs), intégration Godot et web contrôlée sur une sphère blanche, ambient occlusion du corps dans le GLB ; fiche `docs/ombres.md` ; essai de relighting hors projet | Demande humaine (incohérence repérée dans l'Appartement et la Salle de lecture) |
| Réglages d'image et mode rave | Curseurs exposition et teinte, projecteurs mobiles, faisceaux ; web et Godot, interface testée par scripts ; garde-fou contre les éclats rapides | Demande et idée humaines |
| Nouvelles sources de mouvement et de musique (2 sous-agents en parallèle) | Agent Pose2Sim : saut Qualisys, calibration extraite des `.qtm`, comparaison à PRISMA et aux plateformes ; agent AIST : sélection de danses, conditions d'utilisation, sans téléchargement ; session principale : musiques liées à Chaillot et à la danse électro, contrôle des deux rapports | Téléchargement Qualisys fait à la main ; validation humaine exigée avant tout téléchargement AIST ; choix de la danse et du morceau |
| Saut et danse sur le mannequin (2 sous-agents) | Agent retargeting : sources autres que CALIPSO, saut Qualisys ; agent AIST : téléchargement des 9 vues, calibration raffinée, synchronisation, Pose2Sim ; session principale : évaluation, retargeting de la danse, intégration | Choix humain de la danse ; accord donné pour le téléchargement des vidéos |
| Musique de la rave | Boucle de 64 temps, rythme original de fallback, calage des lumières et de la danse mesuré image par image | Choix humain du morceau et du passage, fichier fourni ; demandes sur le son et l'icône ; écoute à faire |
| Navigation façon superspl.at | Étude des gestes du viewer, réécriture pour le web et Godot, banc d'essai souris, clavier et tactile | Demande humaine |
| Rave du site web alignée sur Godot | Comparaison des deux applications à vue et instant identiques, réécriture du shader, mesures de coût, tests des enchaînements rave et prises | Défaut repéré à l'usage ; comportement de la rave et des boucles décidé par l'humain |
| Habillage et affinage des prises (2 sous-agents en parallèle) | Agent habillage : recherche et choix de la tenue dans les packs MakeHuman, script de construction habillée, textures générées, essais web et Godot sur copies ; agent affinage : diagnostic face aux vidéos, appuis lus dans les keypoints triangulés, captures face et profil à chaque tour ; session principale : partage des fichiers entre agents, intégration, vérification | Demandes humaines (tenue lycra MPFB, défauts de sol repérés à l'usage, captures face et profil) ; couleur de la tenue à valider |
| Documentation | `docs/pipeline.md`, sources | Relecture |
