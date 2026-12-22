"""Where ARGOS lives in a Databricks workspace: ONE place, read from the environment.

Every Databricks name used by the code (Unity Catalog schema and Volume, MLflow experiment
folders, launcher notebook) is built from these variables. The defaults are the hackathon
workspace, so nothing changes there; another workspace (Hutchinson's) only sets them, in
``hovis.local.env`` at the repository root (never versioned) or in the environment.

- ``DATABRICKS_CONFIG_PROFILE``  CLI profile, OAuth login (default ``ARGOS``)
- ``ARGOS_DBX_CATALOG``          Unity Catalog catalog (``workspace``)
- ``ARGOS_DBX_SCHEMA``           schema of models and tables (``argos_poc``)
- ``ARGOS_DBX_VOLUME``           Volume of datasets, code, weights, runs (``images``)
- ``ARGOS_DBX_RUNS_DIR``         folder of code, weights and run outputs (``runs/hovis``)
- ``ARGOS_DBX_EXPERIMENTS_ROOT`` MLflow experiments (``/Shared/HOVIS``)
- ``ARGOS_DBX_POC_ROOT``         synthetic POC experiments (``/Shared/ARGOS-POC``)
- ``ARGOS_DBX_LAUNCHER``         launcher notebook of the jobs
                                 (``/Shared/ARGOS-POC/run_volume_script``)

Pipeline files (``mlops/pipelines/*/pipeline.yaml``) name them as ``${CATALOG}``,
``${SCHEMA}``, ``${VOLUME_ROOT}``, ``${RUNS_ROOT}``, ``${EXPERIMENTS_ROOT}``, ``${POC_ROOT}``
and ``${LAUNCHER}``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL_ENV = ROOT / "hovis.local.env"
_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")
_PLACEHOLDER = re.compile(r"\$\{([A-Z_]+)\}")

DEFAULTS = {
    "ARGOS_DBX_CATALOG": "workspace",
    "ARGOS_DBX_SCHEMA": "argos_poc",
    "ARGOS_DBX_VOLUME": "images",
    "ARGOS_DBX_RUNS_DIR": "runs/hovis",
    "ARGOS_DBX_EXPERIMENTS_ROOT": "/Shared/HOVIS",
    "ARGOS_DBX_POC_ROOT": "/Shared/ARGOS-POC",
    "ARGOS_DBX_LAUNCHER": "/Shared/ARGOS-POC/run_volume_script",
}
# Names of the hackathon workspace, as written before this module existed.
LEGACY_UC_PREFIX = "workspace.argos_poc."
LEGACY_VOLUME_ROOT = "/Volumes/workspace/argos_poc/images"


def load_local_env(path: Path = LOCAL_ENV) -> None:
    """``KEY=VALUE`` lines of hovis.local.env, for command-line tools. Values already in the
    environment win (the launch scripts and the shell have the last word)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if re.fullmatch(r"[A-Z_][A-Z0-9_]*", key):
            os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Layout:
    catalog: str
    schema: str
    volume: str
    runs_dir: str
    experiments_root: str
    poc_root: str
    launcher: str

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Layout:
        env = dict(os.environ if env is None else env)

        def get(key: str) -> str:
            return (env.get(key) or DEFAULTS[key]).strip()

        layout = cls(
            catalog=get("ARGOS_DBX_CATALOG"),
            schema=get("ARGOS_DBX_SCHEMA"),
            volume=get("ARGOS_DBX_VOLUME"),
            runs_dir=get("ARGOS_DBX_RUNS_DIR").strip("/"),
            experiments_root=get("ARGOS_DBX_EXPERIMENTS_ROOT").rstrip("/"),
            poc_root=get("ARGOS_DBX_POC_ROOT").rstrip("/"),
            launcher=get("ARGOS_DBX_LAUNCHER"),
        )
        layout.validate()
        return layout

    def validate(self) -> None:
        for label, value in (("catalog", self.catalog), ("schema", self.schema),
                             ("volume", self.volume)):  # fmt: skip
            if not _NAME.match(value):
                raise ValueError(f"invalid Unity Catalog {label} name: {value!r}")
        if any(part in ("", ".", "..") for part in self.runs_dir.split("/")):
            raise ValueError(f"invalid ARGOS_DBX_RUNS_DIR: {self.runs_dir!r}")
        for label, value in (("experiments root", self.experiments_root),
                             ("POC root", self.poc_root), ("launcher", self.launcher)):  # fmt: skip
            if not value.startswith("/") or ".." in value.split("/"):
                raise ValueError(f"invalid workspace path for the {label}: {value!r}")

    @property
    def volume_root(self) -> str:
        return f"/Volumes/{self.catalog}/{self.schema}/{self.volume}"

    @property
    def runs_root(self) -> str:
        return f"{self.volume_root}/{self.runs_dir}"

    def uc(self, name: str) -> str:
        """Fully qualified Unity Catalog name in the configured schema."""
        return f"{self.catalog}.{self.schema}.{name}"

    def variables(self) -> dict[str, str]:
        return {
            "CATALOG": self.catalog,
            "SCHEMA": self.schema,
            "VOLUME_ROOT": self.volume_root,
            "RUNS_ROOT": self.runs_root,
            "EXPERIMENTS_ROOT": self.experiments_root,
            "POC_ROOT": self.poc_root,
            "LAUNCHER": self.launcher,
        }

    def substitute(self, text: str) -> str:
        """``${NAME}`` placeholders of a pipeline file; an unknown name is an error."""
        values = self.variables()

        def one(match: re.Match) -> str:
            if match.group(1) not in values:
                raise ValueError(f"unknown placeholder ${{{match.group(1)}}}")
            return values[match.group(1)]

        return _PLACEHOLDER.sub(one, text)

    def localize(self, value: str | None) -> str | None:
        """A name written for the hackathon workspace, moved to the configured one."""
        if value is None:
            return None
        if value.startswith(LEGACY_UC_PREFIX):
            return self.uc(value.removeprefix(LEGACY_UC_PREFIX))
        if value.startswith(LEGACY_VOLUME_ROOT):
            return self.volume_root + value.removeprefix(LEGACY_VOLUME_ROOT)
        return value
