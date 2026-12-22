# Livraison Safety pour l'intégration ARGOS

> Pour l'équipe d'intégration (RUN). Ce paquet contient tout ce qu'il faut pour brancher le vrai modèle Safety (EPI et téléphone) dans ARGOS. Le travail est sur la branche `EPI`, uniquement dans `usecases/safety/` : **ne pas fusionner la branche telle quelle** (elle part d'un ancien `main`), reprendre les fichiers listés ci-dessous.

## 1. Ce qui est livré

| Fichier | Rôle |
|---|---|
| `usecases/safety/yolo_analyzer.py` | Analyseur réel `YoloSafetyAnalyzer` (interface `Analyzer`, contrat `SafetyDetails` respecté) |
| `usecases/safety/station_issues.py` | Traduction d'un résultat Safety en problèmes ARGOS (`StationIssue` d'argos-ui) |
| `usecases/safety/config.yaml` | Réglages (modèles, EPI obligatoires, seuils, lissage). Le faux analyseur reste par défaut |
| `usecases/safety/tests/test_yolo_logic.py` | 21 tests des règles métier, sans modèle |
| `usecases/safety/tests/test_station_issues.py` | 17 tests de la traduction vers ARGOS |
| `usecases/safety/notebooks/` | Préparation des données, entraînement, évaluation, aperçu webcam (outils, hors plateforme) |
| `usecases/safety/notebooks/safety_demo.py` | Démo locale : webcam + vrai modèle -> écran opérateur argos-ui (flux vidéo floutée, production simulée) |
| `archive/notes-equipe/usecases/safety/AGENTS.md` | Journal du groupe : décisions prises et questions ouvertes |

Les tests de contrat (`tests/test_contract.py`) passent avec le faux analyseur et avec le vrai.

## 2. Les modèles (hors Git)

Le dépôt est public : **les poids ne sont pas dans Git**. Ils sont transmis à part (clé USB ou dossier partagé). Vérifier l'empreinte après copie : `shasum -a 256 <fichier>`.

| Fichier, à placer dans `data/models/` | Rôle | SHA-256 |
|---|---|---|
| `safety/sh17_ours_yolo26s_640.pt` | **Modèle EPI retenu : YOLO26s**, 9 classes | dans `SHA256SUMS` du paquet privé (`MODELS.md`) |
| `safety/sh17_ours_yolo26n_640.pt` | Modèle léger pour Raspberry Pi 5 sans accélérateur : YOLO26n | dans `SHA256SUMS` du paquet privé |
| `safety/sh17_ours_yolov8s_640.pt` (22 Mo) | Ancien modèle de référence : YOLOv8s | `4928624ec4a0e0db210df4d0422550f791e1aff2699822b55c12a55beae33b8e` |
| `safety/sh17_ours_yolov8n_640.pt` (6 Mo) | Modèle EPI de repli, plus léger : YOLOv8n | `4699f7439d39423cad3f27b60b570182acc4aa8fae5d185588961cfd7458e84e` |
| `yolov8n_coco.pt` (6 Mo) | Téléphones : modèle COCO générique, classe `cell phone` | `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36` |

Classes du modèle EPI : `person, face, helmet, glasses, gloves, shoes, head, hands, foot`.

## 3. Activer l'analyseur

Dans `usecases/safety/config.yaml` :

```yaml
analyzer_class: usecases.safety.yolo_analyzer:YoloSafetyAnalyzer
params:
  weights: data/models/safety/sh17_ours_yolo26s_640.pt
```

Dépendance : `pip install -e ".[safety]"` (Ultralytics). Fonctionnement 100 % local : régler `YOLO_OFFLINE=1` et `yolo settings sync=False` (pas de télémétrie).

Mesures : ~80 ms par image sur un ordinateur portable (modèle EPI + téléphone).

## 4. Afficher les problèmes dans ARGOS

argos-ui attend, dans `StationLive.issues`, des objets `StationIssue` (`argos-ui/src/api/types.ts`). À l'endroit où `StationLive` est construit pour un poste :

```python
from usecases.safety.station_issues import StationIssueTracker

tracker = StationIssueTracker(station_id="C3·P06")   # un par poste, gardé en mémoire
issues = tracker.update(safety_result,                # AnalysisResult du dernier passage
                        idle_phone=bool(analyzer.last_idle_phones),
                        person_states=analyzer.last_states)  # chaussures comprises
station_live["issues"] += issues
```

Exemple de sortie :

```json
{"id": "C3·P06:safety:gloves", "category": "SECURITE_EPI",
 "label": "Gants absents", "instruction": "Mettez vos gants", "since": "2026-11-27T08:00:00+00:00"}
```

| Résultat de l'analyseur | Problème ARGOS |
|---|---|
| casque `absent` | `SECURITE_EPI` · Casque absent · Mettez votre casque |
| lunettes `absent` | `SECURITE_EPI` · Lunettes absentes · Mettez vos lunettes |
| gants `absent` | `SECURITE_EPI` · Gants absents · Mettez vos gants |
| chaussures `absent` | `SECURITE_EPI` · Chaussures de sécurité non détectées · Vérifiez vos chaussures de sécurité |
| `phone = true` | `COMPORTEMENT` · Téléphone en main · Rangez votre téléphone |
| téléphone vu sur le poste, loin de toute main ou tête (`analyzer.last_idle_phones`, passé en `idle_phone=True`) | `POSTE` · Téléphone sur le poste · Rangez le téléphone (2 images sur 3) |
| `uncertain` (partie du corps non visible) | aucun problème affiché |

Règles appliquées : rien n'est affiché si l'image est « conforme » (score lissé < 0,4) ; un seul problème par type pour le poste ; `since` garde l'heure de début tant que le problème dure ; un problème ne se termine qu'après **5 s** sans être vu (`hold_s`) : une détection qui clignote reste un seul épisode, le chef d'équipe n'est pas alerté plusieurs fois ; aucune personne n'est identifiée.

**Cases de l'écran opérateur** (`checks` de `StationLive`) : `station_checks(issues)` renvoie la partie Safety, `{"securite": ..., "poste": ...}` :
- `securite = false` dès qu'il y a un problème `SECURITE_EPI` **ou** `COMPORTEMENT` : argos-ui classe le téléphone en main en « Sécurité · comportement » ;
- `poste = false` dès qu'il y a un problème `POSTE` (téléphone posé).

```python
station_live["checks"].update(station_checks(station_live["issues"]))
```

**Pictogrammes des EPI** (proposition pour argos-ui) : `station_ppe(analyzer.last_states, issues)` renvoie l'état de chaque EPI obligatoire du poste, `{"helmet": "absent" | "present" | "uncertain", ...}`, chaussures comprises. « absent » seulement s'il y a un problème en cours, donc toujours d'accord avec la liste. Envoyé par la démo dans un champ facultatif `safetyPpe` : l'écran opérateur affiche alors 4 pictogrammes (rouge manquant, vert porté, gris non visible) au lieu du seul texte.

**Délai d'affichage et anti-spam** : l'analyse prend ~0,1 s par image et le lissage ~0,5 s (à 4 images/s). argos-ui interroge le serveur toutes les **2 s**, volontairement, pour ne pas faire clignoter les alertes : on garde ce réglage. L'image caméra peut être un flux MJPEG (adresse fixe dans `frontSnapshotUrl`), fluide quel que soit ce rafraîchissement. Délai total d'une alerte : 1 à 3 s.

**Image affichée (si ARGOS montre la caméra)** : pixelliser les visages **avant** tout encodage, avec `analyzer.last_privacy` (visages, têtes, personnes dès 0,10 de confiance) et non `last_detections` (0,25, réservé aux règles). Aucune image ne doit être enregistrée.

## 4 bis. Écran opérateur (argos-ui) : patch proposé

`usecases/safety/archive/notes-equipe/usecases/safety/argos-ui-operateur.patch` contient les modifications de l'écran opérateur testées en démo. Il s'applique sur la branche `interface` : `git apply usecases/safety/archive/notes-equipe/usecases/safety/argos-ui-operateur.patch`. À relire et valider par l'équipe interface avant de l'appliquer.

| Changement | Fichiers |
|---|---|
| Jauge du shift : une seule barre (verte dans les temps, rouge en retard), heures en dessous, sans trait ni légende | `components/charts.tsx` |
| Revérification d'une pièce KO : bouton « Revérifier la pièce », confirmation, pièce requalifiée OK et tracée (`POST /stations/{id}/parts/{n}/requalify`) | `pages/Operateur.tsx`, `api/client.ts`, `api/types.ts` (`PartResult.requalified`) |
| État des EPI du poste, champ facultatif `safetyPpe` (casque, lunettes, gants, chaussures) | `api/types.ts`, `api/mock.ts` |
| Démo locale seulement : bouton « simuler une pièce NOK », visible quand le modèle qualité est « simulé » | `pages/Operateur.tsx`, `api/client.ts` |
| Graphique « Production de la cellule » : corrigé pour un shift qui passe minuit (shift C, 21 h → 5 h : axe 21 h … 5 h, plus de courbe qui repart en arrière) | `components/charts.tsx` |
| Team leader : postes en **cartes** (une par poste : sécurité OK/NOK, rythme, pièces OK, pièces NOK ; fond et contour selon l'état), détail au clic (avancement, alertes en cours, écran du poste, historique) ; champ poste : taper **ou choisir dans une liste** | `pages/TeamLeader.tsx` |
| Vocabulaire : **NOK** au lieu de KO dans tous les textes affichés (la valeur technique `verdict: 'KO'` ne change pas) | `pages/*.tsx`, `components/*`, `api/mock.ts` |
| Historique d'un poste : tout sur le **shift en cours** (plus de « shift B », « 13 h → 21 h », « depuis 15 h », « moyenne 1,7 % » écrits en dur), 3 cases sans doublon (production, NOK, sécurité), une seule liste des événements ; champs facultatifs `shift` et `elapsedMin` dans `StationDetail` | `pages/PosteDetail.tsx`, `api/types.ts` |
| Team leader : onglet **Sécurité** (événements du shift, postes concernés, alertes en cours, temps moyen de retour au vert, détail par EPI et par poste, jamais par personne) ; route `GET /cells/{id}/safety` (`CellSafety`) | `pages/TeamLeader.tsx`, `api/client.ts`, `api/types.ts`, `api/mock.ts` |
| Animations courtes : bandeau d'alerte qui glisse, chiffres qui défilent, carte qui repasse au vert (« ✓ Revenu conforme »), carte rouge qui pulse ; coupées si l'utilisateur réduit les animations | `components/ui.tsx`, `pages/*.tsx`, `theme.css` |
| Démo locale seulement : sélecteur de vue « Opérateur | Team leader » (sans se déconnecter), visible en mode démo ou avec `VITE_DEMO_VIEWS=true` | `App.tsx`, `vite-env.d.ts` |

Côté serveur, la démo `notebooks/safety_demo.py` fournit ces routes, et aussi celles de la vue manager : vue de la cellule (`/cells/{id}/overview`, poste C3·P06 réel, les 11 autres simulés et signalés comme tels), alertes (problèmes Safety du poste, signalements de l'opérateur, pièces requalifiées à confirmer), acquittement, décision, historique du poste (`/stations/{id}/detail`, épisodes Safety réels du shift). Une photo de pièce NOK peut être placée dans `argos-ui/public/img/piece-nok.jpg` pour la démo : **image industrielle, à ne jamais versionner**.

**Caméra masquée** : une main sur l'objectif (image sombre, uniforme, floue) signifie « personne au poste » ; les alertes Safety s'effacent et l'écran montre la pièce. Recommandation pour la production : alerter le team leader si la caméra reste masquée plus de 10 à 20 s.

## 5. Logique de décision (résumé)

- Un EPI est `absent` seulement si la partie du corps protégée est visible sans lui (main nue, tête, visage, corps entier sans chaussures). Sinon `uncertain`.
- Score : `0,4 + 0,6 × confiance de la preuve` ; chaussures déduites du corps entier : 0,5 (« à vérifier »).
- Lissage : le score retenu est la médiane des 3 dernières images : une image isolée ne déclenche rien, un problème vu sur 2 images sur 3 déclenche l'alerte (un téléphone en main est souvent manqué sur une image).
- **Opérateur seul** (`operator_only: true`) : seule la personne la plus grande de l'image (l'opérateur, au plus près de la caméra) est contrôlée ; une personne au fond, de passage, une affiche ou un reflet ne déclenchent pas d'alerte au poste. Mettre `false` pour un poste à plusieurs opérateurs.
- Le gilet n'est pas vérifié (`vest = uncertain`).
- Les événements Safety sont continus (pas une pièce par cycle).

## 6. Demandes à l'intégration

1. **Contrat** : ajouter `shoes: PPEState = PPEState.UNCERTAIN` à `PersonPPE` (`visionhub/contracts.py`). Rétrocompatible. Tant que ce n'est pas fait, les chaussures comptent dans le score et **s'affichent dans ARGOS** (via `person_states=analyzer.last_states`), mais ne sont pas enregistrées par le Core.
2. **Téléphone** : la branche `detection-telephone` contient un autre modèle de téléphone. Décider lequel garder pour éviter deux détections concurrentes. Le téléphone posé sur le poste relève normalement du groupe Workstation : se mettre d'accord pour ne pas le signaler deux fois.
3. **Remontée au Core** : vérifier que les inférences Safety continues sont bien transmises (point ouvert du document de passation, section 16).

## 7. Résultats (validation SH17, 810 images)

| Modèle | mAP50 moyen | Gants | Lunettes | Chaussures | Casque |
|---|---|---|---|---|---|
| **YOLO26s (retenu)** | **0,70** | **0,62** | **0,68** | **0,65** | **0,68** |
| YOLOv8s | 0,68 | 0,53 | 0,65 | 0,58 | 0,61 |
| YOLO26n (léger, Raspberry Pi) | 0,65 | 0,50 | 0,55 | 0,55 | 0,63 |
| YOLOv8n | 0,63 | 0,45 | 0,56 | 0,53 | 0,57 |

YOLO26s est le plus précis sur chacun des 4 EPI. Tableau complet et recette : `MODELS.md`. Les chiffres définitifs (jeu de test de 810 images jamais utilisées) sont à venir.

Données : SH17 (licence CC BY-NC-SA 4.0, prototype uniquement). En production, réentraîner sur les images de l'usine.
