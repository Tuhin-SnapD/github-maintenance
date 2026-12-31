"""Comprehensive unit and structural integrity tests for github-maintenance."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import collect_health  # noqa: E402
import notify_alerts  # noqa: E402
from collect_health import compute_overall_status  # noqa: E402
from detect_stack import inspect_repository  # noqa: E402
from discover_repositories import classify_repository, reconcile_inventory  # noqa: E402
from notify_alerts import identify_actionable_alerts, sync_alert_issue  # noqa: E402
from onboard_repositories import (  # noqa: E402
    apply_plan_locally,
    plan_repository_onboarding,
    render_dependabot_config,
)


class _FakeHealthClient:
    """Stand-in for GitHubClient that answers every health read with an empty result."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        self.calls: list[str] = []

    def get(self, path: str) -> SimpleNamespace:
        self.calls.append(path)
        if "/actions/workflows" in path:
            data: object = {"workflows": []}
        elif "/actions/runs" in path:
            data = {"workflow_runs": []}
        else:
            data = []
        return SimpleNamespace(status=200, data=data, next_url=None, error=None)


def test_reusable_workflows_reside_in_dot_github_and_use_workflow_call() -> None:
    catalog = json.loads((ROOT / "reusable-workflows" / "catalog.json").read_text(encoding="utf-8"))
    for wf_rel in catalog["workflows"]:
        wf_path = ROOT / wf_rel
        assert wf_path.exists(), f"Missing reusable workflow: {wf_rel}"
        parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        # YAML parses `on:` as boolean True in PyYAML 1.1
        triggers = parsed.get("on") or parsed.get(True)
        assert isinstance(triggers, dict) and "workflow_call" in triggers
        assert "permissions" in parsed


def test_classification_excludes_forks_archived_and_non_owned() -> None:
    exempt = {"Tuhin-SnapD", "github-maintenance"}
    own_active = classify_repository(
        {"name": "codemind", "owner": {"login": "Tuhin-SnapD"}, "fork": False, "archived": False},
        owner="Tuhin-SnapD",
        exempt_repos=exempt,
    )
    assert own_active["maintenance_eligible"] is True
    assert own_active["exclusion_reason"] is None

    fork_repo = classify_repository(
        {"name": "airflow", "owner": {"login": "Tuhin-SnapD"}, "fork": True, "archived": False},
        owner="Tuhin-SnapD",
        exempt_repos=exempt,
    )
    assert fork_repo["maintenance_eligible"] is False
    assert "fork" in fork_repo["exclusion_reason"].lower()

    archived_repo = classify_repository(
        {"name": "ai-lab", "owner": {"login": "Tuhin-SnapD"}, "fork": False, "archived": True},
        owner="Tuhin-SnapD",
        exempt_repos=exempt,
    )
    assert archived_repo["maintenance_eligible"] is False
    assert "archived" in archived_repo["exclusion_reason"].lower()

    collab_repo = classify_repository(
        {"name": "Sensei", "owner": {"login": "ShubhGar"}, "fork": False, "archived": False},
        owner="Tuhin-SnapD",
        exempt_repos=exempt,
    )
    assert collab_repo["maintenance_eligible"] is False


def test_reconcile_inventory_counts() -> None:
    sample = [
        {
            "name": "codemind",
            "owner": {"login": "Tuhin-SnapD"},
            "fork": False,
            "archived": False,
            "private": False,
        },
        {
            "name": "airflow",
            "owner": {"login": "Tuhin-SnapD"},
            "fork": True,
            "archived": False,
            "private": False,
        },
        {
            "name": "yt_shorts_maker",
            "owner": {"login": "Tuhin-SnapD"},
            "fork": False,
            "archived": True,
            "private": True,
        },
        {
            "name": "Sensei",
            "owner": {"login": "ShubhGar"},
            "fork": False,
            "archived": False,
            "private": False,
        },
    ]
    inv = reconcile_inventory(sample, owner="Tuhin-SnapD", exempt_repos={"Tuhin-SnapD"})
    assert inv["summary"]["owned_repositories"] == 3
    assert inv["summary"]["owned_private_repositories"] == 1
    assert inv["summary"]["maintenance_eligible_repositories"] == 1


def test_onboarding_dry_run_idempotency_and_custom_workflow_preservation(tmp_path: Path) -> None:
    repo_dir = tmp_path / "demo-api"
    repo_dir.mkdir()
    (repo_dir / "pyproject.toml").write_text(
        '[project]\ndependencies=["fastapi>=0.115"]\n', encoding="utf-8"
    )
    (repo_dir / "Dockerfile").write_text("FROM python:3.12-slim\n", encoding="utf-8")

    rules = json.loads(
        (ROOT / "configs" / "stack-detection-rules.json").read_text(encoding="utf-8")
    )
    policy = yaml.safe_load(
        (ROOT / "configs" / "maintenance-policy.yml").read_text(encoding="utf-8")
    )
    meta = {"name": "demo-api", "default_branch": "main"}

    # Dry-run should not write files
    plan1 = plan_repository_onboarding(meta, repo_dir, rules, policy)
    assert ".github/workflows/central-ci.yml" in plan1["planned_writes"]
    assert ".github/dependabot.yml" in plan1["planned_writes"]
    assert apply_plan_locally(plan1, repo_dir, dry_run=True) == []
    assert not (repo_dir / ".github" / "workflows" / "central-ci.yml").exists()

    # Apply writes files once; repeated run is a no-op
    written = apply_plan_locally(plan1, repo_dir, dry_run=False)
    assert len(written) == 2
    plan2 = plan_repository_onboarding(meta, repo_dir, rules, policy)
    assert plan2["planned_writes"] == []

    # Custom workflow preservation
    custom_repo = tmp_path / "custom-repo"
    (custom_repo / ".github" / "workflows").mkdir(parents=True)
    (custom_repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: Custom\n", encoding="utf-8"
    )
    (custom_repo / "go.mod").write_text("module example\ngo 1.23\n", encoding="utf-8")
    custom_plan = plan_repository_onboarding(
        {"name": "custom-repo", "default_branch": "main"}, custom_repo, rules, policy
    )
    assert ".github/workflows/central-ci.yml" not in custom_plan["planned_writes"]
    assert ".github/dependabot.yml" in custom_plan["planned_writes"]


def test_detect_stack_handles_utf16_requirements_and_pnpm_monorepo(tmp_path: Path) -> None:
    repo_dir = tmp_path / "hybrid"
    (repo_dir / "backend").mkdir(parents=True)
    (repo_dir / "frontend").mkdir(parents=True)
    (repo_dir / "backend" / "manage.py").write_text("import django\n", encoding="utf-8")
    (repo_dir / "backend" / "requirements.txt").write_bytes("Django==5.2.2\n".encode("utf-16"))
    (repo_dir / "frontend" / "package.json").write_text(
        '{"dependencies":{"react":"^18.3.0"}}', encoding="utf-8"
    )
    (repo_dir / "frontend" / "pnpm-lock.yaml").write_text(
        "lockfileVersion: '9.0'\n", encoding="utf-8"
    )

    det = inspect_repository(repo_dir)
    assert "django" in det["stacks"]
    assert "react" in det["stacks"]
    assert "pnpm" in det["ecosystems"]
    dep_yml = yaml.safe_load(render_dependabot_config(det, {}))
    ecosystems = {(u["package-ecosystem"], u["directory"]) for u in dep_yml["updates"]}
    assert ("pip", "/backend") in ecosystems
    assert ("npm", "/frontend") in ecosystems
    assert ("github-actions", "/") in ecosystems


def test_generated_dependabot_groups_hold_back_pinned_packages(tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    (repo_dir / "backend").mkdir(parents=True)
    (repo_dir / "backend" / "manage.py").write_text("import django\n", encoding="utf-8")
    (repo_dir / "backend" / "requirements.txt").write_text("Django==5.2.2\n", encoding="utf-8")

    dep_yml = yaml.safe_load(render_dependabot_config(inspect_repository(repo_dir), {}))
    by_ecosystem = {u["package-ecosystem"]: u for u in dep_yml["updates"]}
    pip_entry = by_ecosystem["pip"]
    excluded = set(pip_entry["groups"]["minor-and-patch"]["exclude-patterns"])
    assert {"spacy", "thinc", "srsly", "weasel", "tinysegmenter", "mpmath"} <= excluded
    assert excluded == set(pip_entry["groups"]["security-updates"]["exclude-patterns"])
    # The rendered file must stay plain YAML: no anchors or aliases.
    rendered = render_dependabot_config(inspect_repository(repo_dir), {})
    assert "&id" not in rendered and "*id" not in rendered


def test_policy_changes_trigger_dashboard_refresh() -> None:
    path = ROOT / ".github/workflows/dashboard-update.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    triggers = workflow.get("on") or workflow[True]
    assert "configs/maintenance-policy.yml" in triggers["push"]["paths"]


def test_pilot_repositories_come_from_the_schedule() -> None:
    policy = {"schedules": {"tiers": {"tier_1_core": {"repos": ["north"]}}}}
    assert collect_health.pilot_repositories(policy) == {"north"}


@pytest.mark.parametrize("override", [False, True])
def test_health_priority_follows_the_selected_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: bool
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(collect_health, "GitHubClient", _FakeHealthClient)
    monkeypatch.setattr(collect_health, "resolve_gh_token", lambda: "")
    configs = tmp_path / "configs"
    configs.mkdir()
    repositories = [
        {"name": name, "url": f"https://example.org/{name}", "maintenance_eligible": True}
        for name in ("north", "south", "west")
    ]
    (configs / "repository-inventory.json").write_text(
        json.dumps({"repositories": repositories}), encoding="utf-8"
    )
    (configs / "maintenance-policy.yml").write_text(
        "schedules: {tiers: {tier_1_core: {repos: [north]}}}", encoding="utf-8"
    )
    argv = ["collect_health.py"]
    if override:
        Path("other.yml").write_text(
            "schedules: {tiers: {first: {repos: [south]}, second: {repos: [west]}}}",
            encoding="utf-8",
        )
        argv.extend(["--policy", "other.yml"])
    monkeypatch.setattr(sys, "argv", argv)

    assert collect_health.main() == 0
    payload = json.loads(Path("dashboard/data.json").read_text(encoding="utf-8"))
    priorities = {r["repository"]: r["priority"] for r in payload["repositories"]}
    if override:
        assert priorities == {"north": "standard", "south": "pilot", "west": "pilot"}
    else:
        assert priorities == {"north": "pilot", "south": "standard", "west": "standard"}


@pytest.mark.parametrize(
    "policy",
    [
        None,
        "schedules: [",
        "{}",
        "schedules: {tiers: {a: {repos: north}}}",
        "schedules: {tiers: {a: {repos: [north]}, a: {repos: [south]}}}",
        "schedules: {tiers: {a: {repos: [north], repos: [south]}}}",
        "schedules: {tiers: {yes: {repos: [north]}, true: {repos: [south]}}}",
    ],
)
def test_bad_policy_stops_before_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, policy: str | None
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["collect_health.py"])
    monkeypatch.setattr(collect_health, "GitHubClient", _FakeHealthClient)
    monkeypatch.setattr(collect_health, "resolve_gh_token", lambda: pytest.fail("token lookup"))
    Path("configs").mkdir()
    Path("configs/repository-inventory.json").write_text('{"repositories": []}', encoding="utf-8")
    if policy is not None:
        Path("configs/maintenance-policy.yml").write_text(policy, encoding="utf-8")
    dashboard = Path("dashboard/data.json")
    dashboard.parent.mkdir()
    dashboard.write_bytes(b'{"previous": true}')

    assert collect_health.main() == 1
    assert dashboard.read_bytes() == b'{"previous": true}'


def test_private_repository_never_reaches_published_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inventory = {
        "summary": {"owned_repositories": 2, "maintenance_eligible_repositories": 2},
        "repositories": [
            {
                "name": "public-repo",
                "url": "https://github.com/Tuhin-SnapD/public-repo",
                "maintenance_eligible": True,
                "visibility": "public",
            },
            {
                "name": "secret-repo",
                "url": "https://github.com/Tuhin-SnapD/secret-repo",
                "maintenance_eligible": True,
                "visibility": "private",
            },
        ],
    }
    inventory_path = tmp_path / "inventory.json"
    inventory_path.write_text(json.dumps(inventory), encoding="utf-8")
    output_path = tmp_path / "data.json"

    monkeypatch.setattr(collect_health, "GitHubClient", _FakeHealthClient)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "collect_health.py",
            "--inventory",
            str(inventory_path),
            "--output",
            str(output_path),
        ],
    )

    assert collect_health.main() == 0
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert [r["repository"] for r in payload["repositories"]] == ["public-repo"]
    assert payload["skipped_private_repositories"] == 1
    assert "secret-repo" not in output_path.read_text(encoding="utf-8")


class _FakeIssueClient:
    """Stand-in for GitHubClient that records issue writes and can refuse them."""

    def __init__(
        self,
        issues: list[dict[str, object]] | None = None,
        patch_status: int = 200,
        post_status: int = 201,
        post_number: int = 7,
    ) -> None:
        self.issues = issues or []
        self.patch_status = patch_status
        self.post_status = post_status
        self.post_number = post_number
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def get(self, path: str) -> SimpleNamespace:
        return SimpleNamespace(status=200, data=self.issues, next_url=None, error=None)

    def patch(self, path: str, payload: dict[str, object]) -> SimpleNamespace:
        self.calls.append(("PATCH", path, payload))
        return SimpleNamespace(
            status=self.patch_status, data={}, next_url=None, error="refused by test"
        )

    def post(self, path: str, payload: dict[str, object]) -> SimpleNamespace:
        self.calls.append(("POST", path, payload))
        data = {"number": self.post_number} if self.post_status in (200, 201) else None
        return SimpleNamespace(
            status=self.post_status, data=data, next_url=None, error="refused by test"
        )


def _failing_health() -> dict[str, object]:
    return {
        "generated_at": "2026-12-25T00:00:00Z",
        "repositories": [
            {
                "repository": "bad",
                "url": "https://github.com/Tuhin-SnapD/bad",
                "onboarded_ci": True,
                "build_status": "failure",
                "dependabot_ci_failures": 0,
                "dependabot_severities": {"critical": 0, "high": 0},
                "codeql_alerts": 0,
                "overall_status": "RED",
            }
        ],
    }


def test_alert_issue_update_reports_a_refused_write() -> None:
    notify_alerts.RETRY_DELAY_SECONDS = 0
    health = _failing_health()

    accepted = _FakeIssueClient(issues=[{"number": 6}])
    assert sync_alert_issue(accepted, "o/r", health) == "updated_issue_6"

    refused = _FakeIssueClient(issues=[{"number": 6}], patch_status=403)
    assert sync_alert_issue(refused, "o/r", health) == "failed_update_issue_6_403"
    assert sum(1 for call in refused.calls if call[0] == "PATCH") == notify_alerts.RETRY_ATTEMPTS


def test_alert_issue_create_reports_failure_and_skips_pull_requests() -> None:
    notify_alerts.RETRY_DELAY_SECONDS = 0
    health = _failing_health()

    assert sync_alert_issue(_FakeIssueClient(issues=[]), "o/r", health) == "created_issue_7"

    refused = _FakeIssueClient(issues=[], post_status=403)
    assert sync_alert_issue(refused, "o/r", health) == "failed_create_issue_403"

    # /issues returns pull requests too; a labelled PR must not be treated as the
    # alert thread, so this must take the create path rather than PATCH the PR.
    pr_only = _FakeIssueClient(issues=[{"number": 9, "pull_request": {"url": "x"}}])
    assert sync_alert_issue(pr_only, "o/r", health) == "created_issue_7"
    assert all(call[0] == "POST" for call in pr_only.calls)


def test_notify_main_fails_when_the_write_does_not_land(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notify_alerts.RETRY_DELAY_SECONDS = 0
    health_path = tmp_path / "data.json"
    health_path.write_text(json.dumps(_failing_health()), encoding="utf-8")
    monkeypatch.setattr(
        notify_alerts,
        "GitHubClient",
        lambda **kwargs: _FakeIssueClient(issues=[{"number": 6}], patch_status=403),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["notify_alerts.py", "--health", str(health_path), "--repo", "o/r"],
    )
    assert notify_alerts.main() == 1


def test_health_status_and_notifications() -> None:
    assert (
        compute_overall_status(
            onboarded_ci=True,
            latest_build_conclusion="success",
            critical_or_high_alerts=0,
            open_codeql_alerts=0,
            pending_dep_prs=0,
            medium_or_low_alerts=0,
            warnings=[],
        )
        == "GREEN"
    )

    assert (
        compute_overall_status(
            onboarded_ci=True,
            latest_build_conclusion="success",
            critical_or_high_alerts=0,
            open_codeql_alerts=0,
            pending_dep_prs=2,
            medium_or_low_alerts=0,
            warnings=[],
        )
        == "YELLOW"
    )

    assert (
        compute_overall_status(
            onboarded_ci=True,
            latest_build_conclusion="failure",
            critical_or_high_alerts=0,
            open_codeql_alerts=0,
            pending_dep_prs=0,
            medium_or_low_alerts=0,
            warnings=[],
        )
        == "RED"
    )

    assert (
        compute_overall_status(
            onboarded_ci=False,
            latest_build_conclusion=None,
            critical_or_high_alerts=0,
            open_codeql_alerts=0,
            pending_dep_prs=0,
            medium_or_low_alerts=0,
            warnings=[],
        )
        == "GREY"
    )

    clean_health = {
        "generated_at": "2026-12-13T00:00:00Z",
        "repositories": [
            {
                "repository": "ok",
                "url": "https://github.com/Tuhin-SnapD/ok",
                "onboarded_ci": True,
                "build_status": "success",
                "dependabot_ci_failures": 0,
                "dependabot_severities": {"critical": 0, "high": 0},
                "codeql_alerts": 0,
                "overall_status": "GREEN",
            }
        ],
    }
    assert identify_actionable_alerts(clean_health) == []
    assert (
        sync_alert_issue(None, "Tuhin-SnapD/github-maintenance", clean_health, dry_run=True)
        == "no_alerts_clean"
    )  # type: ignore[arg-type]
