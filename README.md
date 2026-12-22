<p align="center">
  <img src="argos-ui/public/img/argos-logo-dark.png" alt="ARGOS" height="72">
</p>

<h1 align="center">ARGOS — vision industrielle au poste de production</h1>

<p align="center">
  Hackathon ESIGELEC × Hutchinson, sujet « AI &amp; Industrial Vision »
</p>

ARGOS surveille un poste de production avec une caméra et des modèles de vision qui tournent **sur place, sans cloud**. Il répond à trois questions :

| Cas d'usage | Question | Modèle |
|---|---|---|
| **Qualité** | La pièce est-elle conforme ? | classifieur YOLO26n-cls entraîné sur les photos de pièces Hutchinson (OK / NOK) |
| **Poste de travail (5S)** | Le poste est-il rangé comme sa référence ? | normalité statistique apprise sur des photos conformes, alignement SIFT/RANSAC, zones, détecteur YOLO26 |
| **Sécurité (EPI)** | L'opérateur porte-t-il ses EPI ? Utilise-t-il un téléphone ? | détecteur YOLO26s entraîné sur le jeu public SH17, visages floutés |

Chaque résultat devient une décision **conforme / à vérifier / anomalie**, affichée sur trois écrans :
- l'**Opérateur**, au poste ;
- le **Superviseur** (team leader), pour toute la cellule, avec des alertes qui restent affichées jusqu'à leur traitement ;
- l'**AI Leader**, pour piloter le cycle de vie des modèles sur Databricks : jeux de données versionnés, entraînements, registre, déploiement, surveillance, réentraînement.

---

## Sommaire

1. [Architecture](#architecture)
2. [Installation](#installation)
3. [Lancer la démo](#lancer-la-démo)
4. [Espace AI Leader et Databricks](#espace-ai-leader-et-databricks)
5. [Résultats et limites](#résultats-et-limites)
6. [Organisation du dépôt](#organisation-du-dépôt)
7. [Tests et qualité](#tests-et-qualité)
8. [Sécurité et confidentialité](#sécurité-et-confidentialité)
9. [Licences et composants tiers](#licences-et-composants-tiers)
10. [Pistes pour la suite](#pistes-pour-la-suite)

---

## Architecture

```mermaid
flowchart LR
    subgraph Poste["Au poste (un serveur par poste)"]
        CAM["Caméra / photos / vidéo"] --> Q["Qualité"] & W["Poste 5S"] & S["EPI"]
        Q & W & S --> D["Décision<br/>conforme · à vérifier · anomalie"]
    end
    D --> C["Serveur de cellule<br/>agrégation, alertes"]
    C <--> UI["Interface ARGOS<br/>Opérateur · Superviseur · AI Leader"]
    C -- "cycle de vie des modèles" --> M["Serveur AI Leader"]
    M <--> DBX[("Databricks<br/>Unity Catalog · MLflow · Jobs")]
```

- **Au poste**, les modèles tournent sur CPU, hors ligne : aucune image ne quitte le site.
- **Databricks** ne sert qu'à l'espace AI Leader. Sans lui, tout le reste fonctionne.
- Tous les modèles respectent la même interface (`Analyzer`). Remplacer un modèle ne touche pas au reste du code.

Détails : [docs/architecture.md](docs/architecture.md) · contrats de données : [docs/integration-contracts.md](docs/integration-contracts.md) · moteur de production : [docs/production-engine.md](docs/production-engine.md) · référence des API : [docs/api/](docs/api/).

---

## Installation

Testée sous **Windows 10/11** (PowerShell).

| Prérequis | Version |
|---|---|
| Python | 3.11 |
| Node.js | 20 ou plus (24 recommandé) |
| Git et **Git LFS** | les poids des modèles et les vidéos sont stockés avec Git LFS |
| Mémoire | 8 Go de RAM ; prévoir environ 4 Go libres pour deux postes simulés |

```powershell
# 1. Récupérer le code ET les fichiers lourds (poids, vidéos)
git lfs install
git clone <url-du-dépôt> argos
cd argos
git lfs pull

# 2. Environnement des postes (modèles de vision, CPU)
python -m venv .venv
.venv\Scripts\python.exe -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m pip install -e ".[dev,quality,workstation,safety]"

# 3. Environnement de l'espace AI Leader (MLflow, Databricks), séparé
python -m venv .venv-mlops
.venv-mlops\Scripts\python.exe -m pip install -r mlops\requirements-lock.txt
.venv-mlops\Scripts\python.exe -m pip install -e . --no-deps

# 4. Interface
cd argos-ui
npm ci
cd ..
```

**Versions testées** : ultralytics 8.4.219, torch 2.5.1 (CPU), opencv 4.11, numpy 1.26.

**Pas d'envoi vers Ultralytics** : pour qu'aucune requête ne parte vers ses serveurs, définissez `YOLO_OFFLINE=1` et lancez `yolo settings sync=False`.

**Réglages locaux** : copiez [hovis.local.env.example](hovis.local.env.example) en `hovis.local.env`. Ce fichier n'est jamais versionné. Il sert surtout à l'espace AI Leader (voir plus bas).

---

## Lancer la démo

```powershell
.\demo\start.ps1 -Stations 2 -Mode auto -Workstations machine_cell -Videos video3 -VideoSpeed 0.5
```

L'interface s'ouvre sur **http://localhost:5173**. Chaque serveur démarre dans sa propre fenêtre. Pour tout arrêter, fermez ces fenêtres.

| Option | Effet |
|---|---|
| `-Stations 1..6` | nombre de postes actifs dans la cellule C3 (C3·P06, P01, P02…) |
| `-Mode auto` / `manuel` | une pièce NOK est mise au rebut sans arrêt de la ligne, ou attend la confirmation de l'opérateur |
| `-Workstations a,b` | poste de travail vérifié par chaque poste : `machine_cell_variant`, `press_cell`, `electrical_bench`, `machine_cell`, `cnc_cell` ; `:nok` = démarre avec un objet mal placé |
| `-Videos video1,video3` | une vidéo à la place de la webcam pour l'analyse EPI, un fichier par poste (`data/raw/safety/videos/`) |
| `-VideoSpeed 0.5` | vitesse de lecture des vidéos (de 0,1 à 4) |
| `-NoSafety` / `-NoAiLeader` | sans analyse EPI / sans serveur AI Leader |
| `-Here` | tous les serveurs dans le même terminal (Ctrl+C arrête tout) |

**Dans l'interface :**
- **Connexion** :
  - n'importe quel identifiant ouvre l'écran opérateur ;
  - `c.diaz@hutchinson.com` ouvre la vue superviseur.
- **Lancer un poste** : clic sur le logo ARGOS de son écran.
- **Raccourcis** :
  - **Ctrl+M** : opérateur ↔ superviseur ;
  - **Ctrl+P** : poste suivant ;
  - **Ctrl+O** : espace AI Leader.
- **Vidéo** : bouton caméra « Lancer la vidéo » sur un poste qui a une vidéo.

Toutes les commandes : [demo/COMMANDES.md](demo/COMMANDES.md) · déroulé et réglages : [demo/README.md](demo/README.md).

---

## Espace AI Leader et Databricks

L'espace AI Leader (Ctrl+O) pilote le cycle de vie des modèles :
- **Jeux de données** : versions immuables, vérification de chaque fichier par empreinte SHA-256, brouillons ;
- **Entraînement** : choix du pipeline, du jeu et de l'environnement (serverless CPU), puis suivi, métriques et téléchargement des artefacts ;
- **Registre** : versions candidates, approbation humaine, comparaison ;
- **Déploiement**, **Surveillance** et **Réentraînement**.

Il s'appuie sur votre espace Databricks. Le guide [docs/databricks.md](docs/databricks.md) décrit comment s'y connecter, régler les noms (catalogue, schéma, volume), puis installer l'espace avec le script `mlops.scripts.setup_databricks`. Ce script ne fait que vérifier tant qu'on ne lui donne pas les trois confirmations, et il ne lance jamais d'entraînement.

**Garde-fous :**
- **Lancement manuel uniquement** : un entraînement ne part que depuis l'interface, après des contrôles et avec une clé anti-doublon. Il faut aussi `HOVIS_TRAINING_REMOTE=1` dans `hovis.local.env`.
- **Pas de planificateur** : le réentraînement automatique est désactivé.
- **Décision humaine** : un nouveau modèle reste **candidat**. Il n'est jamais approuvé, promu ni déployé automatiquement.

Documentation détaillée du module : [mlops/README.md](mlops/README.md).

---

## Résultats et limites

Les chiffres ci-dessous viennent des mesures des groupes. **Les données industrielles et les données synthétiques sont distinguées.**

| Cas d'usage | Données | Mesure | Résultat |
|---|---|---|---|
| Qualité, modèle 3 classes v1 (au poste) | photos de pièces Hutchinson | validation, seuil choisi sur ces mêmes photos (optimiste) | 67/67 NOK arrêtées, 0/103 OK rejetées |
| Qualité, modèle binaire réentraîné via ARGOS | photos Hutchinson, pli 0, **test indépendant** (167 photos) | exactitude · rappel NOK · faux rejets | **77,8 %** · **85,1 %** · 28,0 % |
| Poste de travail 5S | jeux pilotes **synthétiques** (4 postes × 10 photos) | validation croisée | 19/20 anomalies signalées, 0/20 fausse alerte |
| EPI | jeu public SH17, validation (810 images) | mAP50 moyen YOLO26s | 0,70 (gants 0,62, lunettes 0,68, chaussures 0,65, casque 0,68) |

**Limites à connaître :**
- **Qualité** : le test indépendant donne encore **28 % de faux rejets**. Il faut plus de photos et un réglage du seuil avec l'atelier.
- **Poste de travail 5S** : ce sont des jeux **pilotes synthétiques**, aux libellés indicatifs. Ils démontrent la méthode, ce n'est **pas un chiffre de performance**. Une seule anomalie est manquée (objet manquant sur `machine_cell`), parce qu'elle est indiscernable des photos conformes.
- **EPI** : sur une image isolée, environ un EPI sur deux n'est pas vu (rappel de 0,45 à 0,60). Trois mécanismes limitent les fausses alertes :
  - un EPI n'est déclaré absent que si la partie du corps qu'il protège est visible ;
  - une alerte demande que le problème soit vu sur 2 des 3 dernières images ;
  - une preuve faible donne « à vérifier », pas « anomalie ».

  **Le taux de fausses alertes sur l'atelier n'est pas encore mesuré.** Le jeu SH17 n'autorise pas l'usage commercial : en production, il faut réentraîner sur des images de l'usine.
- **Temps d'analyse** sur un PC portable, en CPU : environ 80 ms par image pour l'EPI, environ 0,5 s par photo de poste.

Détails par cas d'usage : [usecases/quality](usecases/quality/README.md) · [usecases/workstation](usecases/workstation/README.md) · [usecases/safety](usecases/safety/README.md) ([questions du client](usecases/safety/REPONSES_CLIENT.md)).

---

## Organisation du dépôt

```
argos-ui/            interface React : écrans Opérateur, Superviseur, AI Leader
demo/                lancement de la démo : serveurs de poste et de cellule, scripts PowerShell
usecases/
  quality/           modèle Qualité (YOLO26n-cls) et ses tests
  workstation/       modèle Poste de travail 5S, définition des postes (stations/*.yaml)
  safety/            modèle EPI / téléphone, outils d'entraînement et d'évaluation
visionhub/           socle : contrats de données, décision, registre des modèles, API, moteur de production
mlops/               espace AI Leader : jeux de données, entraînements, registre, déploiement, surveillance
  pipelines/         un dossier par pipeline d'entraînement (pipeline.yaml + code du groupe)
  scripts/           installation de l'espace Databricks
data/                photos, vidéos et poids des modèles (Git LFS), voir data/README.md
docs/                architecture, contrats, référence des API, guide Databricks
tests/               tests du socle, dont le test de contrat des modèles
archive/             prototypes et notes de travail du hackathon, conservés pour traçabilité
```

**Ancien nom : HOVIS.** C'était le nom de code du projet pendant le hackathon. Il subsiste dans quelques noms techniques, laissés tels quels pour ne rien casser : variables `HOVIS_*`, en-têtes HTTP `X-HOVIS-*`, journaux de développement de `mlops/docs/`.

---

## Tests et qualité

```powershell
.venv\Scripts\python.exe -m pytest tests usecases            # socle et modèles (environnement des postes)
.venv-mlops\Scripts\python.exe -m pytest mlops/tests         # espace AI Leader
ruff check . ; ruff format --check .                          # lint et formatage
cd argos-ui ; npm run build ; node --test tests/*.test.ts     # interface
```

- **Résultat sur cette version** : tous les tests passent, avec 0 échec.
- **Test de contrat** (`tests/test_contract.py`) : il vérifie que chaque modèle déclaré respecte l'interface commune.
- **CI** : l'intégration continue GitHub (`.github/workflows/ci.yml`) lance le lint, les tests et la construction de l'interface.

---

## Sécurité et confidentialité

- **Aucune donnée ne quitte le site** : l'analyse au poste est locale. Seul l'espace AI Leader échange avec Databricks : jeux de données publiés volontairement, entraînements, modèles.
- **Visages** : ils sont floutés avant tout affichage. Aucune image de personne n'est enregistrée, et aucune personne n'est identifiée. Le contrat de données Sécurité ne contient aucun champ d'identité.
- **Aucun secret dans le dépôt** : la connexion Databricks passe par le CLI officiel (OAuth), et les réglages locaux restent dans `hovis.local.env`, non versionné.
- **Réseau** : tous les serveurs écoutent sur `127.0.0.1` uniquement. **Il n'y a pas d'authentification réelle** : la connexion à l'interface est une démonstration. C'est à prévoir avant tout déploiement en réseau.
- **Données Hutchinson** : elles sont versionnées dans `data/` avec l'accord de Hutchinson. Voir [data/README.md](data/README.md).

---

## Licences et composants tiers

| Composant | Licence | Conséquence |
|---|---|---|
| [Ultralytics](https://github.com/ultralytics/ultralytics) (YOLO26, YOLOv8, YOLOE) | **AGPL-3.0** | un usage en production impose soit de publier le code du service, soit une **licence commerciale Ultralytics** |
| Jeu de données [SH17](https://github.com/ahmadmughees/SH17dataset) (modèle EPI) | **CC BY-NC-SA 4.0** | pas d'usage commercial : réentraîner le modèle EPI sur des images de l'usine |
| MobileCLIP2 (`data/models/workstation/mobileclip2_b.ts`, option YOLOE) | licence Apple, à vérifier | optionnel : non utilisé par défaut |
| PyTorch, OpenCV, FastAPI, React, MLflow, SDK Databricks | licences permissives (BSD, Apache 2.0, MIT) | sans contrainte particulière |

**Licence du code ARGOS : à définir** entre l'ESIGELEC, l'équipe et Hutchinson. Le dépôt ne contient pas encore de fichier `LICENSE`.

---

## Pistes pour la suite

1. **Pilote sur site** :
   - mesurer les fausses alertes EPI et les faux rejets Qualité sur l'atelier ;
   - fixer les seuils avec les responsables production et sécurité.
2. **Données de l'usine** :
   - réentraîner le modèle EPI (ce qui lève la contrainte SH17) ;
   - compléter les photos Qualité (annotations 3 classes) ;
   - photographier les vrais postes pour le 5S.
3. **Industrialisation** :
   - authentification réelle et gestion des rôles ;
   - déploiement des modèles sur les PC des postes depuis le registre ;
   - remontée des retours opérateurs vers la surveillance des modèles.
4. **Licences** : choisir entre une licence commerciale Ultralytics et la publication du code (AGPL-3.0).
