"""Job installer: definition built from the pipeline file (no job to copy), code files only."""

from types import SimpleNamespace

from mlops.training.install_job import code_files, job_definition


def test_job_definition_is_built_from_the_pipeline_without_schedule_or_retry():
    spec = SimpleNamespace(
        id="workstation-industrial",
        name="Poste 5S",
        job={
            "name": "argos-workstation-training",
            "script": "/Volumes/c/s/v/runs/code/run.py",
            "launcher": "/Shared/X/run_volume_script",
        },
        compute={"environment": ["numpy==1.26.4", "ultralytics==8.4.219"]},
    )
    d = job_definition(spec)
    assert d["name"] == "argos-workstation-training" and d["max_concurrent_runs"] == 1
    assert "schedule" not in d and "trigger" not in d
    task = d["tasks"][0]
    assert task["max_retries"] == 0 and task["environment_key"] == "default"
    assert task["notebook_task"] == {
        "notebook_path": "/Shared/X/run_volume_script",
        "base_parameters": {"script": "/Volumes/c/s/v/runs/code/run.py", "args": "[]"},
    }
    env = d["environments"][0]
    assert env["environment_key"] == "default"
    assert env["spec"] == {
        "environment_version": "3",
        "dependencies": ["numpy==1.26.4", "ultralytics==8.4.219"],
    }


def test_only_code_files_of_the_runner_are_uploaded():
    files = [f.as_posix() for f in code_files("mlops/pipelines/workstation/run_pipeline.py")]
    assert any(f.endswith("mlops/pipelines/workstation/run_pipeline.py") for f in files)
    assert any(f.endswith("kit/usecases/workstation/model.py") for f in files)
    assert any(f.endswith("mlops/__init__.py") for f in files)
    assert not any(f.endswith((".pyc", ".pt", ".jpg", ".png", ".zip", ".sqlite3")) for f in files)


def test_workstation_job_uploads_the_shared_modules_it_imports():
    """SCI-03: the runner imports visionhub and the Quality runner; they are uploaded too."""
    import pytest

    from mlops.training.install_job import ROOT, code_files
    from mlops.training.specs import load_specs

    spec = next(s for s in load_specs() if s.id == "workstation-industrial")
    rel = spec.job["script"].removeprefix(spec.job["code_root"] + "/")
    names = {f.relative_to(ROOT).as_posix() for f in code_files(rel, spec.job["code_extra"])}
    for needed in (
        "visionhub/config.py",
        "visionhub/contracts.py",
        "mlops/pipelines/quality_industrial/run_pipeline.py",
        "mlops/pipelines/workstation/kit/usecases/workstation/model.py",
    ):
        assert needed in names
    assert not any(n.endswith((".pt", ".png", ".csv")) for n in names)
    assert any(d.startswith("pydantic-settings") for d in spec.compute["environment"])
    with pytest.raises(ValueError):
        code_files(rel, ["../outside.py"])
