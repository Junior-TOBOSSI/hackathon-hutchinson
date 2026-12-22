"""Prepare a Databricks workspace for ARGOS (Unity Catalog, Volume, launcher, weights, jobs).

Reads the workspace names from mlops.databricks.layout (argos.local.env or environment) and
checks, step by step, what exists. DEFAULT = CHECK ONLY (read-only). With ``--execute``,
``ARGOS_DATABRICKS_SETUP=1`` and ``--confirm <catalog>.<schema>`` it creates what is missing:

1. schema          ``<catalog>.<schema>``      (the catalog itself must exist: admin task)
2. Volume          ``<catalog>.<schema>.<volume>`` (datasets, code, weights, run outputs)
3. folders         MLflow experiment folders, launcher folder
4. launcher        notebook ``${LAUNCHER}`` (source: mlops/databricks_poc/remote/)
5. base weights    YOLO weights of each pipeline, uploaded from data/models (never replaced)
6. jobs            one training job per pipeline (mlops.training.install_job), never launched

Nothing is ever deleted or overwritten, except the pipeline code (same files as the
repository). No training is started: trainings are launched from Training Factory only.

    python -m mlops.scripts.setup_databricks                 # check
    $env:ARGOS_DATABRICKS_SETUP = '1'
    python -m mlops.scripts.setup_databricks --execute --confirm main.argos
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER_SOURCE = ROOT / "mlops" / "databricks_poc" / "remote" / "run_volume_script.py"
WEIGHTS_DIRS = [ROOT / "data" / "models"]


@dataclass
class Step:
    label: str
    state: str  # ok | missing | manual
    detail: str = ""
    apply: Callable[[], None] | None = None


def _exists(call: Callable[[], Any]) -> bool:
    try:
        call()
        return True
    except Exception as exc:  # noqa: BLE001 - only "does not exist" means absent
        name, message = type(exc).__name__, str(exc)
        if name in ("NotFound", "ResourceDoesNotExist") or "does not exist" in message.lower() \
                or "RESOURCE_DOES_NOT_EXIST" in message or "NOT_FOUND" in message:  # fmt: skip
            return False
        raise


def find_weights(name: str) -> Path | None:
    extra = os.environ.get("ARGOS_DBX_WEIGHTS_DIR")
    for folder in ([Path(extra)] if extra else []) + WEIGHTS_DIRS:
        found = sorted(folder.rglob(name)) if folder.is_dir() else []
        if found:
            return found[0]
    return None


def plan(w, layout, specs) -> list[Step]:
    """Every step with its current state, read-only. ``apply`` creates what is missing."""
    from databricks.sdk.service import catalog as uc
    from databricks.sdk.service import workspace as ws

    from mlops.training import install_job

    steps: list[Step] = []
    full_schema = f"{layout.catalog}.{layout.schema}"
    full_volume = f"{full_schema}.{layout.volume}"

    user = w.current_user.me()
    steps.append(Step("connexion", "ok", f"connecté ({user.user_name or user.display_name})"))

    if _exists(lambda: w.catalogs.get(layout.catalog)):
        steps.append(Step(f"catalogue {layout.catalog}", "ok"))
    else:
        steps.append(Step(f"catalogue {layout.catalog}", "manual",
                          "absent : à créer par un administrateur Unity Catalog"))  # fmt: skip

    if _exists(lambda: w.schemas.get(full_schema)):
        steps.append(Step(f"schéma {full_schema}", "ok"))
    else:
        steps.append(
            Step(
                f"schéma {full_schema}",
                "missing",
                "à créer",
                lambda: w.schemas.create(
                    name=layout.schema,
                    catalog_name=layout.catalog,
                    comment="ARGOS: models and tables",
                ),
            )
        )

    if _exists(lambda: w.volumes.read(full_volume)):
        steps.append(Step(f"volume {full_volume}", "ok", layout.volume_root))
    else:
        steps.append(Step(f"volume {full_volume}", "missing", f"à créer ({layout.volume_root})",
                          lambda: w.volumes.create(catalog_name=layout.catalog,
                                                   schema_name=layout.schema, name=layout.volume,
                                                   volume_type=uc.VolumeType.MANAGED)))  # fmt: skip

    folders = sorted({layout.experiments_root, layout.poc_root,
                      layout.launcher.rsplit("/", 1)[0] or "/"})  # fmt: skip
    for folder in folders:
        if _exists(lambda f=folder: w.workspace.get_status(f)):
            steps.append(Step(f"dossier {folder}", "ok"))
        else:
            steps.append(Step(f"dossier {folder}", "missing", "à créer",
                              lambda f=folder: w.workspace.mkdirs(f)))  # fmt: skip

    def import_launcher() -> None:
        w.workspace.import_(layout.launcher, overwrite=False,
                            content=base64.b64encode(LAUNCHER_SOURCE.read_bytes()).decode(),
                            format=ws.ImportFormat.SOURCE, language=ws.Language.PYTHON)  # fmt: skip

    if _exists(lambda: w.workspace.get_status(layout.launcher)):
        steps.append(Step(f"lanceur {layout.launcher}", "ok"))
    else:
        steps.append(Step(f"lanceur {layout.launcher}", "missing", "à importer", import_launcher))

    installable = [s for s in specs if "launcher" in s.job and "code_root" in s.job]
    for remote in sorted({s.job["base_weights"] for s in installable if s.job.get("base_weights")}):
        name = remote.rsplit("/", 1)[-1]
        if _exists(lambda r=remote: w.files.get_metadata(r)):
            steps.append(Step(f"poids {name}", "ok", remote))
            continue
        local = find_weights(name)
        if local is None:
            steps.append(Step(f"poids {name}", "manual",
                              f"introuvable : déposer {name} (poids publics Ultralytics) "
                              "dans data/models ou ARGOS_DBX_WEIGHTS_DIR"))  # fmt: skip
        else:
            steps.append(Step(f"poids {name}", "missing", f"à envoyer depuis {local.name}",
                              lambda r=remote, p=local: w.files.upload(
                                  r, io.BytesIO(p.read_bytes()), overwrite=False)))  # fmt: skip

    for spec in installable:
        state = install_job.report(w, spec)
        if state["job_exists"]:
            steps.append(Step(f"job {state['job']}", "ok", f"pipeline {spec.id}"))
        else:
            steps.append(Step(f"job {state['job']}", "missing",
                              f"à créer ({state['code_files']} fichiers de code), jamais lancé",
                              lambda s=spec: install_job.install(w, s, log=print)))  # fmt: skip
    return steps


SYMBOL = {"ok": "OK      ", "missing": "À CRÉER ", "manual": "MANUEL  "}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--confirm", default="")
    args = ap.parse_args(argv)

    from mlops.databricks.layout import Layout, load_local_env

    load_local_env()
    layout = Layout.from_env()
    from mlops.api.routes import default_connector
    from mlops.training.specs import load_specs

    print(f"Espace Databricks : profil {os.environ.get('DATABRICKS_CONFIG_PROFILE', 'ARGOS')}")
    for key, value in layout.variables().items():
        print(f"  {key:<17} {value}")
    w = default_connector().w
    steps = plan(w, layout, load_specs(layout=layout))
    for step in steps:
        print(f"[{SYMBOL[step.state]}] {step.label}{' : ' + step.detail if step.detail else ''}")
    todo = [s for s in steps if s.state == "missing"]
    manual = [s for s in steps if s.state == "manual"]
    if not todo:
        print("Rien à créer." + (" Actions manuelles ci-dessus." if manual else " Espace prêt."))
        return 1 if manual else 0
    target = f"{layout.catalog}.{layout.schema}"
    if not args.execute:
        print(f"VÉRIFICATION SEULE : {len(todo)} élément(s) à créer. Pour les créer : "
              f"ARGOS_DATABRICKS_SETUP=1 et --execute --confirm {target}")  # fmt: skip
        return 0
    if os.environ.get("ARGOS_DATABRICKS_SETUP") != "1" or args.confirm != target:
        print(f"REFUSÉ : il faut ARGOS_DATABRICKS_SETUP=1 et --confirm {target}")
        return 3
    for step in todo:
        print(f"→ {step.label}")
        step.apply()
    print("Terminé. Aucun entraînement n'a été lancé (Training Factory uniquement).")
    return 1 if manual else 0


if __name__ == "__main__":
    sys.exit(main())
