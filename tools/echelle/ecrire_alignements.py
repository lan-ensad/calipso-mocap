#!/usr/bin/env python3
"""Écrire échelle, lumière et position du mannequin dans la section « moteurs » des alignements.

Usage : tools/echelle/ecrire_alignements.py [--sec]   (--sec : afficher sans écrire)

Valeurs retenues d'après tools/echelle/mesures.py (échelles), lumiere.py
(ombrage du décor) et espace_libre.py / placement.py (position). Pour chaque
décor, le sol local sous le mannequin (y) et le yaw qui le tourne vers la
caméra auteur sont recalculés ici, dans le repère monde mis à l'échelle.

Conventions (repère monde, Y vers le haut) :
  lumiere.azimut_deg     angle autour de +Y de la direction d'où vient la lumière,
                         0 = depuis +Z, 90 = depuis +X ;
  lumiere.elevation_deg  élévation au-dessus de l'horizon ;
  mannequin.position     coordonnées monde après mise à l'échelle (y = sol local) ;
  mannequin.yaw_deg      rotation autour de +Y du mannequin, qui regarde vers +Z.
Seuls les champs echelle, echelle_note, lumiere et mannequin de « moteurs » changent.
"""
import json
import math
import sys

import numpy as np

import sog

DECORS = {
    "capitoline-courtyard": {
        "echelle": 1.15,
        "echelle_note": (
            "main droite du colosse de Constantin (MC 786, 166 cm) mesurée 1,40 m → 1,19 ; "
            "rois barbares du portique du fond (MC 773, 315 cm) 2,73 et 2,70 m → 1,16 ; "
            "dalles de provinces de l'Hadrianeum (≈ 2 m) ≈ 1,80 m → 1,11 ; "
            "tête du colosse (scu 757, 260 cm) 2,44 m → 1,07, en retrait (hauteur publiée ambiguë : "
            "2,60 m au musée, 2,97 m ailleurs) ; retenu 1,15 ± 0,05 (médiane des cinq références)"),
        "lumiere": {"elevation_deg": 60, "azimut_deg": -90, "force_ombre": 0.35,
                    "note": "cour entièrement à l'ombre : aucune ombre portée au sol ni sur les murs, ciel clair "
                            "au-dessus ; l'ombrage des fragments et des reliefs indique une lumière zénithale venue "
                            "de l'ouverture de la cour ; azimut choisi à droite de la caméra auteur pour une ombre "
                            "courte et lisible vers la gauche, force faible (ciel diffus)"},
        "mannequin": {"xz": (-1.022, 2.479),
                      "note": "centre du médaillon du dallage en X (cercle ajusté sur le bord du disque blanc, "
                              "R ≈ 0,88 m, recoupé par le barycentre du disque et le croisement des axes des bandes), "
                              "dégagé sur plus de 7 m, à 8,1 m de la caméra auteur, en bas à gauche du centre de "
                              "l'image ; sol local légèrement sous y = 0"},
    },
    "pantheon-interior": {
        "echelle": 1.79,
        "echelle_note": (
            "diamètre intérieur de la rotonde (43,3 m) mesuré 24,15 m (cercles ajustés sur 5 tranches de 2 à 11 m, "
            "rayons 12,03–12,11 m) → 1,793 ; hauteur sol – bord de l'oculus (≈ 42,8 m) 23,80 m → 1,80 ; "
            "contrôle : sommet de la foule 0,95 m → 1,70 m ; retenu 1,79 ± 0,02"),
        "lumiere": {"elevation_deg": 80, "azimut_deg": -143, "force_ombre": 0.5,
                    "note": "seule source : l'oculus (ciel sans soleil direct, aucune tache solaire sur la coupole ni "
                            "les murs) ; lumière quasi zénithale au centre de la rotonde, légère inclinaison vers la "
                            "droite de la caméra auteur pour une ombre courte lisible"},
        "mannequin": {"xz": (2.005, -1.557),
                      "note": "sous l'oculus, dans la zone centrale sans foule (cordon autour des grilles "
                              "d'évacuation), seul sol dégagé ; vu de la caméra auteur, basse et tournée vers la "
                              "coupole, le mannequin est petit (≈ 6 % de la hauteur d'image) et en partie masqué par "
                              "la foule fantôme du premier plan"},
    },
    "reading-room": {
        "echelle": 0.445,
        "echelle_note": (
            "tables mesurées 1,650 et 1,665 m (réel 0,74 ± 0,02 m) → 0,448 et 0,444 ; assises de chaise 1,01 m "
            "(0,45 ± 0,02 m) → 0,445 ; contrôle : plafond 6,27 m → 2,79 m ; retenu 0,445 ± 0,015"),
        "lumiere": {"elevation_deg": 65, "azimut_deg": 170, "force_ombre": 0.4,
                    "note": "éclairage intérieur : corniches lumineuses et suspensions au plafond, baie vitrée côté +X ; "
                            "l'ombrage du mobilier indique une lumière surtout zénithale (élévation ≈ 75°), sans "
                            "azimut marqué ; azimut choisi côté caméra auteur pour éclairer la face du mannequin "
                            "(la baie le mettrait à contre-jour), ombre courte derrière lui ; ombres douces"},
        "mannequin": {"xz": (2.15, 0.65),
                      "note": "sol dégagé à gauche de la table proche (premier plan gauche de l'image auteur), à 2,5 m "
                              "de la caméra ; libre sur ≈ 0,7 m de rayon seulement : pièce meublée, aucun disque libre "
                              "de 1,5 m dans le champ"},
    },
    "apartment-07": {
        "echelle": 1.0,
        "echelle_note": (
            "table 0,755 m (0,75) → 0,99 ; plan de travail 0,945 m (0,90–0,92) → 0,96 ; assise du canapé 0,445 m "
            "(0,43) → 0,97 ; passage de porte 1,98 × 0,74 m (2,00–2,10) → 1,01–1,06 ; scène déjà métrique "
            "(rendu d'architecte probable) ; retenu 1,0 ± 0,03"),
        "lumiere": {"elevation_deg": 55, "azimut_deg": 140, "force_ombre": 0.25,
                    "note": "lumière diffuse : grandes baies voilées derrière le canapé (+Z) et corniches lumineuses ; "
                            "ombrage du mobilier presque uniforme (|k|/k0 ≈ 0,1), pas de direction marquée ; azimut "
                            "choisi à l'arrière gauche de la caméra auteur pour éclairer la face du mannequin, ombre "
                            "faible portée derrière lui vers la droite"},
        "mannequin": {"xz": (-2.3, -0.35),
                      "note": "sol libre entre l'îlot de cuisine, les chaises de salle à manger et la table basse, "
                              "à 1,5 m devant la caméra auteur, en plein cadre ; libre sur ≈ 0,7 m de rayon, table "
                              "basse comprise (aucun disque libre de 1,5 m dans le champ)"},
    },
    "small-garden": {
        "echelle": 0.5,
        "echelle_note": (
            "treillage en fer forgé 4,19 m (modèles courants 1,8–2,4 m) → 0,43–0,57 ; fleurs de capucine "
            "0,09–0,16 m (5–6 cm) → 0,35–0,55 ; fleurs de lis orangé 0,20–0,25 m (9–13 cm) → 0,45–0,55 ; "
            "retenu 0,5 ± 0,1, faute d'objet normalisé (estimation la moins sûre des cinq) ; remplace "
            "l'estimation visuelle provisoire de 0,6"),
        "lumiere": {"elevation_deg": 60, "azimut_deg": 100, "force_ombre": 0.3,
                    "note": "ciel couvert : aucune ombre portée, feuillage éclairé surtout par le dessus ; direction "
                            "choisie pour une ombre lisible depuis la caméra auteur"},
        "mannequin": {"xz": (-1.08, -0.09),
                      "note": "plate-bande de terre nue à gauche de l'image auteur, à 3,7 m de la caméra, libre sur "
                              "≈ 1,2 m de rayon"},
    },
}


def local_floor(p, x, z, r=0.5):
    """Sol local : pic (pas de 1 cm) des gaussiennes à moins de 0,4 m de y = 0 dans un rayon r."""
    s = (np.hypot(p[:, 0] - x, p[:, 2] - z) < r) & (np.abs(p[:, 1]) < 0.4)
    h, e = np.histogram(p[s, 1], bins=np.arange(-0.4, 0.41, 0.01))
    hs = np.convolve(h, np.ones(3) / 3, "same")
    i = int(np.argmax(hs))
    return float((e[i] + e[i + 1]) / 2)


def main():
    dry = "--sec" in sys.argv
    for name, d in DECORS.items():
        s = d["echelle"]
        w = sog.load_world(name, echelle=s, min_opacity=0.3)
        x, z = d["mannequin"]["xz"]
        y = local_floor(w["p"], x, z)
        cam = sog.camera_world(w["align"], s)[0]
        yaw = math.degrees(math.atan2(cam[0] - x, cam[2] - z))
        path = sog.ROOT / "assets" / "splats" / f"{name}.align.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        m = data["moteurs"]
        m["echelle"] = s
        m["echelle_note"] = d["echelle_note"]
        m["lumiere"] = d["lumiere"]
        m["mannequin"] = {"position": [round(x, 3), round(y, 3), round(z, 3)], "yaw_deg": round(yaw, 1),
                          "note": d["mannequin"]["note"]}
        print(f"{name}: échelle {s}, mannequin {m['mannequin']['position']}, yaw {m['mannequin']['yaw_deg']}°, "
              f"caméra auteur (monde) {np.round(cam, 3).tolist()}")
        if not dry:
            path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
