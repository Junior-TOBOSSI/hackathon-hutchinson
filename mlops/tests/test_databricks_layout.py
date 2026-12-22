"""Databricks workspace names in ONE place (mlops.databricks.layout): the hackathon workspace
by default, any other workspace through the environment. No Databricks call is made."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from mlops.databricks.layout import DEFAULTS, Layout, load_local_env
from mlops.databricks.settings import DatabricksSettings
from mlops.scripts import setup_databricks
from mlops.training.specs import load_specs

OTHER = {
    "ARGOS_DBX_CATALOG": "main",
    "ARGOS_DBX_SCHEMA": "argos",
    "ARGOS_DBX_VOLUME": "data",
    "ARGOS_DBX_RUNS_DIR": "runs",
    "ARGOS_DBX_EXPERIMENTS_ROOT": "/Shared/ARGOS",
    "ARGOS_DBX_POC_ROOT": "/Shared/ARGOS/poc",
    "ARGOS_DBX_LAUNCHER": "/Shared/ARGOS/run_volume_script",
}
HACKATHON_NAMES = ("argos_poc", "/Shared/HOVIS", "/Shared/ARGOS-POC", "/Volumes/workspace")


@pytest.fixture
def clean_env(monkeypatch):
    for key in [*DEFAULTS, "ARGOS_DBX_MODELS_FILE", "ARGOS_DBX_EXPERIMENTS",
                "ARGOS_DBX_MONITORING_TABLE"]:  # fmt: skip
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_defaults_are_the_hackathon_workspace(clean_env):
    layout = Layout.from_env()
    assert layout.volume_root == "/Volumes/workspace/argos_poc/images"
    assert layout.runs_root == "/Volumes/workspace/argos_poc/images/runs/hovis"
    specs = {s.id: s for s in load_specs(layout=layout)}
    q = specs["quality-industrial-binary"]
    assert q.job["script"] == (
        "/Volumes/workspace/argos_poc/images/runs/hovis/code/"
        "mlops/pipelines/quality_industrial/run_pipeline.py"
    )
    assert q.job["launcher"] == "/Shared/ARGOS-POC/run_volume_script"
    assert q.mlflow == {
        "experiment": "/Shared/HOVIS/quality-industrial-binary",
        "registered_model": "workspace.argos_poc.quality_industrial_binary",
    }
    settings = DatabricksSettings.from_env()
    assert settings.monitoring_table == "workspace.argos_poc.drift_report"
    assert settings.experiments == ("/Shared/ARGOS-POC/quality-demo",)
    assert {m.uc_name for m in settings.models} >= {"workspace.argos_poc.quality_industrial"}


def test_another_workspace_moves_every_name(clean_env):
    for key, value in OTHER.items():
        clean_env.setenv(key, value)
    layout = Layout.from_env()
    dumped = json.dumps([s.model_dump() for s in load_specs(layout=layout)])
    settings = DatabricksSettings.from_env()
    dumped += json.dumps([m.model_dump() for m in settings.models])
    dumped += settings.monitoring_table + "".join(settings.experiments)
    for old in HACKATHON_NAMES:
        assert old not in dumped, old
    specs = {s.id: s for s in load_specs(layout=layout)}
    ws = specs["workstation-industrial"]
    assert ws.job["base_weights"] == "/Volumes/main/argos/data/runs/weights/yolo26n.pt"
    assert ws.registered_model_for({"station": "press_cell"}) == "main.argos.workstation_press_cell"
    assert settings.monitoring_table == "main.argos.drift_report"
    assert {m.uc_name for m in settings.models if m.argos_use_case == "workstation"} == set(
        ws.registered_models()
    )
    poc = next(m for m in settings.models if m.id == "quality-poc")
    assert poc.dataset_root == "/Volumes/main/argos/data"


@pytest.mark.parametrize(
    "key,value",
    [
        ("ARGOS_DBX_SCHEMA", "argos; DROP"),
        ("ARGOS_DBX_CATALOG", "a.b"),
        ("ARGOS_DBX_RUNS_DIR", "../x"),
        ("ARGOS_DBX_LAUNCHER", "relative/path"),
    ],
)
def test_invalid_names_are_refused(clean_env, key, value):
    clean_env.setenv(key, value)
    with pytest.raises(ValueError):
        Layout.from_env()


def test_unknown_placeholder_is_an_error():
    with pytest.raises(ValueError, match="unknown placeholder"):
        Layout.from_env({}).substitute("x: ${NOPE}")


def test_local_env_file_never_overrides_the_environment(tmp_path, clean_env):
    f = tmp_path / "hovis.local.env"
    f.write_text("# comment\nARGOS_DBX_SCHEMA=from_file\nARGOS_DBX_VOLUME = vol\n", "utf-8")
    clean_env.setenv("ARGOS_DBX_SCHEMA", "from_env")
    load_local_env(f)
    layout = Layout.from_env()
    assert layout.schema == "from_env" and layout.volume == "vol"


# ------------------------------------------------------------------ setup script (fake workspace)


class NotFound(Exception):
    pass


class FakeWorkspace:
    """Records every mutation; ``present`` names what already exists."""

    def __init__(self, present=()):
        self.present = set(present)
        self.created = []
        miss = self._miss
        self.current_user = SimpleNamespace(
            me=lambda: SimpleNamespace(user_name="u@x", display_name="u")
        )
        self.catalogs = SimpleNamespace(get=lambda n: miss(f"catalog:{n}"))
        self.schemas = SimpleNamespace(
            get=lambda n: miss(f"schema:{n}"),
            create=lambda **k: self.created.append(("schema", k["catalog_name"], k["name"])),
        )
        self.volumes = SimpleNamespace(
            read=lambda n: miss(f"volume:{n}"),
            create=lambda **k: self.created.append(("volume", k["name"])),
        )
        self.workspace = SimpleNamespace(
            get_status=lambda p: miss(f"ws:{p}"),
            mkdirs=lambda p: self.created.append(("folder", p)),
            import_=lambda path, **k: self.created.append(("launcher", path, k["overwrite"])),
        )
        self.files = SimpleNamespace(
            get_metadata=lambda p: miss(f"file:{p}"),
            upload=lambda p, data, overwrite: self.created.append(("file", p, overwrite)),
        )
        self.jobs = SimpleNamespace(
            list=lambda name: [1] if f"job:{name}" in self.present else [],
            run_now=lambda **k: pytest.fail("a job was launched"),
        )
        self.api_client = SimpleNamespace(
            do=lambda m, path, body: self.created.append(("job", body["name"])) or {"job_id": 7}
        )

    def _miss(self, key):
        if key not in self.present:
            raise NotFound(f"{key} does not exist")
        return True


def test_setup_creates_only_what_is_missing_and_never_launches(clean_env, tmp_path):
    for key, value in OTHER.items():
        clean_env.setenv(key, value)
    layout = Layout.from_env()
    specs = load_specs(layout=layout)
    w = FakeWorkspace(present={"catalog:main", "schema:main.argos"})
    steps = setup_databricks.plan(w, layout, specs)
    states = {s.label: s.state for s in steps}
    assert states["catalogue main"] == "ok" and states["schéma main.argos"] == "ok"
    assert states["volume main.argos.data"] == "missing"
    assert w.created == []  # planning is read-only
    for step in steps:
        if step.state == "missing":
            step.apply()
    kinds = [c[0] for c in w.created]
    assert ("volume", "data") in w.created and "schema" not in kinds
    assert ("launcher", "/Shared/ARGOS/run_volume_script", False) in w.created
    jobs = {c[1] for c in w.created if c[0] == "job"}
    assert jobs == {s.job["name"] for s in specs if "launcher" in s.job}
    weights = [c for c in w.created if c[0] == "file" and "/weights/" in c[1]]
    assert weights and all(c[2] is False for c in weights)  # never overwritten


def test_missing_catalog_and_weights_are_manual_steps(clean_env, monkeypatch, tmp_path):
    monkeypatch.setattr(setup_databricks, "WEIGHTS_DIRS", [tmp_path])  # no local weights
    layout = Layout.from_env()
    steps = setup_databricks.plan(FakeWorkspace(), layout, load_specs(layout=layout))
    manual = [s.label for s in steps if s.state == "manual"]
    assert "catalogue workspace" in manual
    assert any(label.startswith("poids ") for label in manual)


def test_execute_needs_the_triple_guard(clean_env, monkeypatch):
    w = FakeWorkspace(present={"catalog:workspace"})
    monkeypatch.setattr("mlops.api.routes.default_connector", lambda: SimpleNamespace(w=w))
    monkeypatch.delenv("HOVIS_DATABRICKS_SETUP", raising=False)
    assert setup_databricks.main([]) == 0 and w.created == []
    assert setup_databricks.main(["--execute", "--confirm", "workspace.argos_poc"]) == 3
    monkeypatch.setenv("HOVIS_DATABRICKS_SETUP", "1")
    assert setup_databricks.main(["--execute", "--confirm", "other.schema"]) == 3
    assert w.created == []
