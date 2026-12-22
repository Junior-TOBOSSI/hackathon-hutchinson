# Brancher ARGOS sur un espace Databricks

L'espace **AI Leader** d'ARGOS (jeux de données, entraînements, registre des modèles, déploiement, surveillance) s'appuie sur Databricks :
- **Unity Catalog** pour les modèles et les jeux de données ;
- **MLflow** pour le suivi des entraînements ;
- **Jobs serverless** pour les calculs.

Tout le reste d'ARGOS (postes, superviseur, analyse en ligne) fonctionne **sans Databricks**.

Ce guide installe ARGOS dans **votre** espace. Tous les noms utilisés par le code (catalogue, schéma, volume, dossiers, notebook lanceur) viennent d'un seul fichier de réglages : aucune ligne de code n'est à modifier.

## 1. Prérequis

| Élément | Détail |
|---|---|
| Espace Databricks | avec **Unity Catalog** et le **calcul serverless** pour les jobs (environnement version 3, Python 3.12) |
| Catalogue | un catalogue existant où vous pouvez créer un schéma (ex. `main`) ; sa création relève d'un administrateur |
| Droits | créer un schéma, un volume, des jobs, des dossiers dans l'espace de travail, des modèles dans le schéma |
| Poste local | Windows, Python 3.11, le **CLI Databricks** (`winget install Databricks.DatabricksCLI`) |
| Environnement Python | `.venv-mlops` (voir le [README](../README.md#installation)) |

## 2. Connexion (une fois par poste)

```powershell
databricks auth login --host https://<votre-espace>.cloud.databricks.com --profile ARGOS
databricks current-user me --profile ARGOS          # vérification
```

La connexion se fait dans le navigateur (OAuth). ARGOS ne stocke ni mot de passe ni jeton : il utilise le profil du CLI.

## 3. Réglages

Copiez [`argos.local.env.example`](../argos.local.env.example) en `argos.local.env` à la racine du dépôt. Ce fichier n'est jamais versionné. Adaptez ensuite les valeurs :

| Variable | Rôle | Exemple |
|---|---|---|
| `DATABRICKS_CONFIG_PROFILE` | profil du CLI | `ARGOS` |
| `ARGOS_DBX_CATALOG` | catalogue Unity Catalog (doit exister) | `main` |
| `ARGOS_DBX_SCHEMA` | schéma des modèles et des tables | `argos` |
| `ARGOS_DBX_VOLUME` | volume des jeux de données, du code et des sorties | `data` |
| `ARGOS_DBX_RUNS_DIR` | dossier du volume pour le code, les poids et les sorties | `runs` |
| `ARGOS_DBX_EXPERIMENTS_ROOT` | dossier des expériences MLflow | `/Shared/ARGOS` |
| `ARGOS_DBX_POC_ROOT` | expériences de la démonstration synthétique | `/Shared/ARGOS/poc` |
| `ARGOS_DBX_LAUNCHER` | notebook lanceur des jobs | `/Shared/ARGOS/run_volume_script` |
| `ARGOS_TRAINING_REMOTE` | `1` autorise les lancements d'entraînement | `0` |

Avec ces réglages, les modèles s'appellent par exemple `main.argos.quality_industrial_binary`. Les fichiers d'un entraînement vont dans `/Volumes/main/argos/data/runs/…`.

Sans `argos.local.env`, ARGOS utilise des noms par défaut (catalogue `workspace`, schéma `argos_poc`, volume `images`, dossier `/Shared/ARGOS`). Ces valeurs par défaut sont définies dans [`mlops/databricks/layout.py`](../mlops/databricks/layout.py).

## 4. Installation de l'espace

Le script vérifie chaque élément, puis crée ce qui manque. **Par défaut, il ne fait que vérifier.**

```powershell
.venv-mlops\Scripts\python.exe -m mlops.scripts.setup_databricks
```

Exemple de résultat :

```
[OK      ] connexion : connecté (prenom.nom@hutchinson.com)
[OK      ] catalogue main
[À CRÉER ] schéma main.argos : à créer
[À CRÉER ] volume main.argos.data : à créer (/Volumes/main/argos/data)
[À CRÉER ] dossier /Shared/ARGOS : à créer
[À CRÉER ] lanceur /Shared/ARGOS/run_volume_script : à importer
[À CRÉER ] poids yolo26n.pt : à envoyer depuis yolo26n.pt
[MANUEL  ] poids yolo26n-cls.pt : introuvable : déposer yolo26n-cls.pt (poids publics Ultralytics) …
[À CRÉER ] job argos-quality-industrial-binary-training : à créer (… fichiers de code), jamais lancé
```

Pour créer les éléments manquants, il faut trois confirmations explicites :

```powershell
$env:ARGOS_DATABRICKS_SETUP = '1'
.venv-mlops\Scripts\python.exe -m mlops.scripts.setup_databricks --execute --confirm main.argos
```

Ce que fait le script :

1. **Schéma** et **volume** : création s'ils manquent. Le catalogue, lui, n'est jamais créé.
2. **Dossiers** de l'espace de travail : expériences et lanceur.
3. **Notebook lanceur** : importé depuis [`mlops/databricks_poc/remote/run_volume_script.py`](../mlops/databricks_poc/remote/run_volume_script.py). Il exécute un script Python stocké dans le volume.
4. **Poids de base** des pipelines : envoyés depuis `data/models`, sans jamais remplacer un fichier existant. `yolo26n-cls.pt` (poids publics Ultralytics, pipeline Quality) n'est pas fourni dans le dépôt : déposez-le dans `data/models` ou dans le dossier indiqué par `ARGOS_DBX_WEIGHTS_DIR`.
5. **Un job d'entraînement par pipeline**, avec son code envoyé dans le volume. Chaque job tourne en serverless CPU, sans planification, sans relance automatique et une exécution à la fois. **Aucun job n'est lancé.**

Rien n'est supprimé. Relancer le script ne crée que ce qui manque.

## 5. Jeux de données

Il y a deux façons de publier un jeu de données :
- **depuis l'interface** : AI Leader, puis Jeux de données, puis Ajouter un dataset ;
- **pour un jeu préparé localement** (plis industriels Quality, sections Workstation), avec `mlops.datasets_prep.publish_industrial`.

Les deux chemins appliquent les mêmes garanties :
- version immuable ;
- vérification SHA-256 de chaque fichier ;
- manifeste écrit en dernier ;
- verrou de publication.

```powershell
.venv-mlops\Scripts\python.exe -m mlops.datasets_prep.publish_industrial --prepared <dossier>          # vérification
$env:ARGOS_INDUSTRIAL_TRANSFER = '1'
.venv-mlops\Scripts\python.exe -m mlops.datasets_prep.publish_industrial --prepared <dossier> --execute --confirm <famille>/<version>
```

## 6. Premier entraînement

1. Dans `argos.local.env`, mettez `ARGOS_TRAINING_REMOTE=1`, puis relancez ARGOS.
2. AI Leader, puis **Entraînement**, puis **Nouvel entraînement** : choisir le pipeline, le jeu de données et sa version, puis vérifier l'environnement (serverless CPU) et les contrôles.
3. Confirmer. Le job démarre, et son suivi, ses métriques et ses artefacts apparaissent dans le détail de l'entraînement.
4. Le modèle produit est enregistré comme **candidat** : il n'est jamais approuvé, promu ni déployé automatiquement.

Un entraînement ne peut être lancé que de cette façon (`TrainingService.launch`) : contrôles de compatibilité, clé d'idempotence (pas de double lancement) et journal d'audit.

## 7. Dépannage

| Symptôme | Cause probable |
|---|---|
| « cannot configure default credentials » ou « refresh token is invalid » | session CLI expirée : relancer `databricks auth login --profile ARGOS` |
| « Lancements désactivés » dans Nouvel entraînement | `ARGOS_TRAINING_REMOTE` n'est pas à `1` |
| Pipeline « non exécutable : Job Databricks » | job absent : relancer le script d'installation |
| Job en échec dès le démarrage : fichier introuvable | poids de base absents du volume (étape 4) |
| Le monitoring n'affiche pas de dérive | aucun entrepôt SQL actif (`ARGOS_DBX_WAREHOUSE_ID`) ; ARGOS n'en démarre jamais automatiquement |
