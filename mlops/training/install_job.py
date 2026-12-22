"""Install the Databricks Job of a declared pipeline, in ANY workspace (no job to copy).

The job is built from the pipeline file, with the structure of the jobs proven during the
hackathon: one notebook task running the launcher notebook (``${LAUNCHER}``) on serverless
CPU (environment version 3) with the pipeline's pinned dependencies; manual trigger only (no
schedule), no retry, one run at a time. The pipeline code is uploaded to the ``code_root`` of
the Volume with the same layout as the repository. Workspace names come from
mlops.databricks.layout (hovis.local.env).

DEFAULT = DRY RUN (read-only). Changes happen only with ``--execute``,
``HOVIS_TRAINING_REMOTE_SETUP=1`` and ``--confirm <job name>``. Installing a job NEVER
launches it: launches go through TrainingService.launch (Training Factory) only.

    python -m mlops.training.install_job --pipeline quality-industrial-binary
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENT_VERSION = "3"  # serverless environment of the proven jobs (Python 3.12)
DEFAULT_TIMEOUT_S = 4 * 3600


def code_files(script_rel: str, extra: list[str] | None = None) -> list[Path]:
    """The runner's folder (recursively), the package __init__ files above it and the shared
    modules declared by ``job.code_extra`` (repository-relative files, never outside it)."""
    folder = ROOT / Path(script_rel).parent
    files = [
        p
        for p in folder.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.suffix not in (".pyc", ".pt", ".onnx", ".zip", ".jpg", ".png", ".sqlite", ".sqlite3")
    ]
    parent = folder
    while parent != ROOT:
        init = parent / "__init__.py"
        if init.is_file() and init not in files:
            files.append(init)
        parent = parent.parent
    for rel in extra or []:
        f = (ROOT / rel).resolve()
        if not f.is_relative_to(ROOT) or not f.is_file() or f.suffix != ".py":
            raise ValueError(f"code_extra must list Python files of the repository: {rel}")
        if f not in files:
            files.append(f)
    return sorted(files)


def job_definition(spec) -> dict[str, Any]:
    """Jobs API body (POST /api/2.2/jobs/create) of the pipeline's training job."""
    job = spec.job
    return {
        "name": job["name"],
        "description": (
            f"ARGOS - {spec.name}. Started only from Training Factory "
            "(TrainingService.launch); no schedule."
        ),
        "max_concurrent_runs": 1,
        "timeout_seconds": int(job.get("timeout_s", DEFAULT_TIMEOUT_S)),
        "tags": {"argos": "training", "argos_pipeline": spec.id},
        "environments": [
            {
                "environment_key": "default",
                "spec": {
                    "environment_version": ENVIRONMENT_VERSION,
                    "dependencies": list(spec.compute.get("environment", [])),
                },
            }
        ],
        "tasks": [
            {
                "task_key": "train",
                "environment_key": "default",
                "max_retries": 0,
                "timeout_seconds": int(job.get("timeout_s", DEFAULT_TIMEOUT_S)),
                "notebook_task": {
                    "notebook_path": job["launcher"],
                    # the request file is given at launch time by TrainingService.launch
                    "base_parameters": {"script": job["script"], "args": "[]"},
                },
            }
        ],
    }


def files_of(spec) -> tuple[str, list[Path]]:
    code_root = spec.job["code_root"]
    script_rel = spec.job["script"].removeprefix(code_root + "/")
    return code_root, code_files(script_rel, spec.job.get("code_extra"))


def exists(w, path: str | None) -> bool:
    if not path:
        return False
    try:
        w.files.get_metadata(path)
        return True
    except Exception:  # noqa: BLE001 - absent or unreadable
        return False


def report(w, spec) -> dict[str, Any]:
    """Read-only state of the pipeline's job in the workspace."""
    code_root, files = files_of(spec)
    return {
        "job": spec.job["name"],
        "job_exists": any(True for _ in w.jobs.list(name=spec.job["name"])),
        "launcher": spec.job["launcher"],
        "base_weights": spec.job.get("base_weights"),
        "base_weights_present": exists(w, spec.job.get("base_weights")),
        "script_present": exists(w, spec.job["script"]),
        "code_root": code_root,
        "code_files": len(files),
    }


def install(w, spec, log=print) -> int | None:
    """Uploads the code and creates the job if absent (an existing job is left unchanged).
    Never launches anything. Returns the job id when created."""
    code_root, files = files_of(spec)
    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        w.files.upload(f"{code_root}/{rel}", io.BytesIO(f.read_bytes()), overwrite=True)
    log(f"  {len(files)} code file(s) uploaded to {code_root}")
    if any(True for _ in w.jobs.list(name=spec.job["name"])):
        log(f"  job {spec.job['name']} already exists: definition left unchanged")
        return None
    job_id = w.api_client.do("POST", "/api/2.2/jobs/create", body=job_definition(spec))["job_id"]
    log(f"  job {spec.job['name']} created: {job_id} (NOT launched; use Training Factory)")
    return job_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pipeline", required=True)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--confirm", default="")
    args = ap.parse_args(argv)

    from mlops.databricks.layout import load_local_env

    load_local_env()
    from mlops.api.routes import default_connector
    from mlops.training.specs import load_specs

    spec = next((s for s in load_specs() if s.id == args.pipeline), None)
    if spec is None or "launcher" not in spec.job:
        print(f"unknown pipeline or no installable job: {args.pipeline}")
        return 2
    w = default_connector().w
    state = report(w, spec)
    print(f"pipeline {spec.id} -> job {state['job']}")
    for key in ("job_exists", "launcher", "base_weights", "base_weights_present",
                "script_present", "code_root", "code_files"):  # fmt: skip
        print(f"  {key}: {state[key]}")
    print(
        f"  environment: {len(spec.compute.get('environment', []))} pinned dependencies, "
        "serverless CPU, no schedule, no retry, max 1 concurrent run"
    )
    if not args.execute:
        print(
            "DRY RUN: nothing changed. Needs --execute, HOVIS_TRAINING_REMOTE_SETUP=1 and "
            f"--confirm {spec.job['name']}"
        )
        return 0
    if os.environ.get("HOVIS_TRAINING_REMOTE_SETUP") != "1" or args.confirm != spec.job["name"]:
        print(f"REFUSED: needs HOVIS_TRAINING_REMOTE_SETUP=1 and --confirm {spec.job['name']}")
        return 3
    install(w, spec)
    return 0


if __name__ == "__main__":
    sys.exit(main())
