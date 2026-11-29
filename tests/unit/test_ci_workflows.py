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
    assert [p.name for p in WORKFLOWS] == ["ci.yml", "installer-e2e.yml", "release.yml"]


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


def test_ci_runs_the_browser_tests():
    # The browser tests (tests/browser, marker "browser") drive the Edge preinstalled on
    # windows-latest; the python job must not deselect them.
    steps = _load(WORKFLOWS[0].parent / "ci.yml")["jobs"]["python"]["steps"]
    commands = [step.get("run", "") for step in steps]
    pytest_runs = [c for c in commands if "-m pytest" in c]
    assert pytest_runs, "the python job runs pytest"
    for command in pytest_runs:
        assert " -m " not in command.split("-m pytest", 1)[1], f"pytest deselects markers: {command}"
        assert "tests/" not in command and "tests\\" not in command, f"pytest runs a subset: {command}"


def _on(path):
    data = _load(path)
    return data.get("on", data.get(True))


CHECKS = [p for p in WORKFLOWS if p.name != "release.yml"]


@pytest.mark.parametrize("path", CHECKS, ids=lambda p: p.name)
def test_workflows_run_on_pull_requests_only(path):
    # main only accepts squashed pull requests whose required checks passed on an up-to-date
    # branch (ruleset protect-main): a run after the merge would test the same tree again.
    assert set(_on(path)) == {"pull_request"}


def test_tests_are_skipped_only_when_nothing_but_specs_and_docs_changed():
    jobs = _load(WORKFLOWS[0].parent / "ci.yml")["jobs"]
    for name in ("python", "powershell"):
        assert jobs[name]["needs"] == "changes"
        condition = jobs[name]["if"]
        # Fail-safe: if the detection job fails, the tests run anyway.
        assert "always()" in condition and "needs.changes.result != 'success'" in condition
        assert "needs.changes.outputs.code == 'true'" in condition
    assert "needs" not in jobs["specs"] and "if" not in jobs["specs"], "specs always runs"


@pytest.mark.parametrize("changed, is_code", [
    ("openspec/changes/archive/x/spec.md", False), ("openspec/config.yaml", False), ("docs/games.md", False),
    ("analysis/2026-11-28-redesign.md", False), ("README.md", False), ("CHANGELOG.md", False),
    (".claude/skills/hub-core/SKILL.md", False),
    ("routers/servers.py", True), ("templates/base.html", True), ("locales/es.toml", True),
    (".github/workflows/ci.yml", True), ("setup/deploy.ps1", True), ("requirements.txt", True),
])
def test_the_changes_job_tells_code_from_docs(changed, is_code):
    script = _load(WORKFLOWS[0].parent / "ci.yml")["jobs"]["changes"]["steps"][1]["run"]
    assert ".github/scripts/Test-PushNeedsTests.ps1" in script
    patterns = re.findall(r"-Exclude '([^']+)'", script)
    assert len(patterns) == 1, "the job passes one -Exclude pattern to the decision script"
    # PowerShell's -notmatch is a case-insensitive .NET regex; the pattern means the same in Python.
    assert (not re.search(patterns[0], changed, re.IGNORECASE)) is is_code


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_only_the_changes_jobs_may_read_previous_runs(path):
    # The decision script asks for the conclusion of the workflow on the previous commit.
    for name, job in _load(path)["jobs"].items():
        if "permissions" in job:
            if path.name == "release.yml":
                continue           # test_only_the_release_job_can_write
            assert name == "changes", f"{name} widens the token"
            assert job["permissions"] == {"contents": "read", "actions": "read"}


# --- release.yml: a version is published from a tag (change panel-updates D2) -------------------

RELEASE = WORKFLOWS[0].parent / "release.yml"


def test_the_release_runs_only_for_version_tags():
    assert _on(RELEASE) == {"push": {"tags": ["v*"]}}


def test_only_the_release_job_can_write():
    jobs = _load(RELEASE)["jobs"]
    assert list(jobs) == ["release"]
    assert jobs["release"]["permissions"] == {"contents": "write"}


def _release_script() -> str:
    return "\n".join(step.get("run", "") for step in _load(RELEASE)["jobs"]["release"]["steps"])


def test_the_release_checks_the_tag_and_that_it_is_on_main():
    script = _release_script()
    assert r"'^v\d+\.\d+\.\d+$'" in script
    assert "merge-base --is-ancestor" in script and "origin/main" in script
    checkout = next(step for step in _load(RELEASE)["jobs"]["release"]["steps"] if "checkout" in step.get("uses", ""))
    assert checkout["with"]["fetch-depth"] == 0, "the ancestor check needs main's history"


def test_the_release_is_built_by_the_script_and_published_for_that_tag():
    script = _release_script()
    assert "setup\\build-release.ps1" in script or "setup/build-release.ps1" in script
    assert "gh release create" in script and "--verify-tag" in script and "--notes-file" in script
