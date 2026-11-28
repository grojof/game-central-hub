"""The GitHub Actions workflows parse and follow design D9 (Windows only, read-only token, actions
pinned by commit SHA). GitHub rejects an invalid workflow without running any job, so this is the
only early warning: a `: ` inside an unquoted command once broke the whole CI file."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.yml"))
SHA_PIN = re.compile(r"^[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}$")


def _load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} is not a YAML mapping"
    return data


def test_there_is_a_ci_workflow():
    assert [p.name for p in WORKFLOWS] == ["ci.yml", "installer-e2e.yml"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_is_valid_yaml_with_jobs(path):
    data = _load(path)
    assert data.get("jobs"), "no jobs"
    # PyYAML reads the bare key `on` as the boolean True.
    assert "on" in data or True in data


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_token_is_read_only(path):
    assert _load(path).get("permissions") == {"contents": "read"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_runs_on_windows(path):
    for name, job in _load(path)["jobs"].items():
        assert job.get("runs-on") == "windows-latest", name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_by_commit_sha(path):
    for name, job in _load(path)["jobs"].items():
        for step in job.get("steps", []):
            if "uses" in step:
                assert SHA_PIN.match(step["uses"]), f"{name}: {step['uses']} is not pinned to a commit SHA"


def test_ci_has_the_required_jobs():
    jobs = _load(WORKFLOWS[0].parent / "ci.yml")["jobs"]
    assert {"python", "powershell", "specs"} <= set(jobs)
    for name in ("python", "powershell", "specs"):
        assert jobs[name].get("name") == name, "the job name is the required status check name"
