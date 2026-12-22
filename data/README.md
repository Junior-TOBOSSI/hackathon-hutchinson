# Données et modèles

Ce dossier contient les données et les poids utilisés par ARGOS. Il est versionné depuis le 2026-11-27, **avec l'accord de Hutchinson**.

Les poids (`models/`) et les vidéos (`raw/safety/videos/`) passent par **Git LFS** : exécutez `git lfs install` avant de cloner, puis `git lfs pull`. Sinon, ces fichiers arrivent sous forme de petits fichiers texte appelés « pointeurs ».

## Contenu

| Dossier | Contenu | Origine |
|---|---|---|
| `raw/quality/702/` | 839 photos de pièces (OK, NOK) | Hutchinson |
| `raw/workstation/poste_*_5s_11/` | 5 jeux pilotes, un par poste de travail : une photo de référence, 5 photos conformes, 5 anomalies et `labels.csv` | groupe Poste de travail ; **images synthétiques**, libellés indicatifs (voir le `README.txt` de chaque jeu) |
| `processed/workstation/<poste>/` | résultats de l'évaluation du groupe : `results.csv`, aperçus, photos annotées | calculés par `usecases.workstation.evaluate` |
| `raw/safety/videos/` | vidéos de démonstration de l'analyse EPI | équipe |
| `models/quality/qualite702_v1/` | modèle Qualité utilisé au poste (`modele.pt`) et sa configuration (seuil) | groupe Qualité |
| `models/workstation/` | `yolo26n.pt` (détecteur COCO), et en option `yoloe-26s-seg.pt`, `yolo26n-seg.pt`, `mobileclip2_b.ts` | poids publics Ultralytics / Apple |
| `models/safety/` | `sh17_ours_yolo26s_640.pt` (retenu), `sh17_ours_yolov8s_640.pt` | groupe Sécurité, entraînés sur SH17 |
| `models/yolov8n_coco.pt` | détecteur COCO de la démo EPI (personnes, téléphone) | poids publics Ultralytics |

Les jeux d'entraînement et de test publiés pour l'espace AI Leader vivent dans le volume Databricks, pas ici. Ils sont préparés localement par `mlops/datasets_prep/`, puis publiés avec leur manifeste et leurs empreintes SHA-256 (voir [docs/databricks.md](../docs/databricks.md)).

## Règles

1. **On ne modifie jamais `raw/`** : toute transformation produit des fichiers dans `processed/` ou dans un dossier de préparation.
2. **Les photos de test ne servent jamais à entraîner ni à régler un seuil.** Elles mesurent les résultats finaux.
3. **Toute nouvelle donnée de l'usine** doit être validée par Hutchinson avant d'être ajoutée au dépôt.
4. **Images de personnes** (cas Sécurité) : on n'en conserve aucune. L'analyse en direct floute les visages et n'enregistre rien.
5. **Licences** : les poids Ultralytics sont sous AGPL-3.0, et les modèles EPI dérivent du jeu SH17 (CC BY-NC-SA 4.0, sans usage commercial). Voir le [README principal](../README.md#licences-et-composants-tiers).
