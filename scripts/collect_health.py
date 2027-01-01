"""Phase 8: Collect live GitHub Actions, tests, security, and dependency health metrics."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from github_client import GitHubClient, resolve_gh_token
from trawl import map_items

UNAVAILABLE_SECURITY = "unavailable"
UNAVAILABLE_SHARE_LIMIT = 0.5


def is_public_repository(repo: dict[str, Any]) -> bool:
    """Return whether a repository may appear in the published health payload.

    ``dashboard/data.json`` is served from GitHub Pages, so it may only carry
    public repositories. Inventory entries written by ``discover_repositories``
    always set ``visibility``; the ``private`` fallback covers hand-edited files.
    """
    visibility = repo.get("visibility")
    if visibility is None:
        return not repo.get("private", False)
    return str(visibility).lower() == "public"


def split_by_visibility(
    repositories: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split eligible repositories into the publishable and private sets."""
    public = [r for r in repositories if is_public_repository(r)]
    private = [r for r in repositories if not is_public_repository(r)]
    return public, private


def compute_overall_status(
    *,
    onboarded_ci: bool,
    latest_build_conclusion: str | None,
    critical_or_high_alerts: int,
    open_codeql_alerts: int,
    pending_dep_prs: int,
    medium_or_low_alerts: int,
    warnings: list[str],
) -> str:
    """Apply strict GREEN / YELLOW / RED / GREY status definitions."""
    if latest_build_conclusion in {"failure", "timed_out", "startup_failure", "action_required"}:
        return "RED"
    if critical_or_high_alerts > 0:
        return "RED"
    if not onboarded_ci:
        if open_codeql_alerts > 0 or pending_dep_prs > 0 or medium_or_low_alerts > 0:
            return "YELLOW" if not critical_or_high_alerts else "RED"
        return "GREY"
    if pending_dep_prs > 0 or medium_or_low_alerts > 0 or open_codeql_alerts > 0 or warnings:
        return "YELLOW"
    if latest_build_conclusion == "success":
        return "GREEN"
    return "GREY"


def collect_repo_health(
    client: GitHubClient,
    owner: str,
    repo_meta: dict[str, Any],
    priority_repos: set[str] | None = None,
) -> dict[str, Any]:
    """Collect real health metrics from GitHub REST API without fabricating check data."""
    name = repo_meta["name"]
    now_iso = datetime.now(UTC).isoformat()

    # Check workflows defined in .github/workflows
    wfs_resp = client.get(f"/repos/{owner}/{name}/actions/workflows")
    all_wfs = (wfs_resp.data or {}).get("workflows", []) if isinstance(wfs_resp.data, dict) else []
    custom_wfs = [
        w
        for w in all_wfs
        if (w.get("path") or "").startswith(".github/workflows/") and w.get("state") == "active"
    ]
    onboarded_ci = len(custom_wfs) > 0

    runs_resp = client.get(f"/repos/{owner}/{name}/actions/runs?per_page=10")
    runs = (
        (runs_resp.data or {}).get("workflow_runs", []) if isinstance(runs_resp.data, dict) else []
    )

    # Separate real CI runs from GitHub dynamic Graph/CodeQL Setup/Dependabot runs
    ci_runs = [r for r in runs if r.get("event") != "dynamic"]
    dep_ci_failures = [
        r
        for r in ci_runs
        if r.get("conclusion") == "failure" and "dependabot" in (r.get("head_branch") or "")
    ]
    latest_ci = ci_runs[0] if ci_runs else None
    latest_any = runs[0] if runs else None

    build_status = (
        latest_ci.get("conclusion")
        if latest_ci
        else ("not_configured" if not onboarded_ci else "no_runs")
    )
    last_build_at = (latest_ci or latest_any or {}).get("created_at")

    # Pull requests (Dependabot count)
    pulls_resp = client.get(f"/repos/{owner}/{name}/pulls?state=open&per_page=50")
    pulls = pulls_resp.data if isinstance(pulls_resp.data, list) else []
    dep_prs = [p for p in pulls if "dependabot" in (p.get("user", {}).get("login") or "").lower()]

    # Dependabot alerts
    dep_alerts_resp = client.get(f"/repos/{owner}/{name}/dependabot/alerts?state=open&per_page=100")
    severities = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    dep_alerts_total: int | None = None
    if isinstance(dep_alerts_resp.data, list):
        dep_alerts_total = len(dep_alerts_resp.data)
        for alert in dep_alerts_resp.data:
            sev = (alert.get("security_advisory") or {}).get("severity", "low").lower()
            severities[sev] = severities.get(sev, 0) + 1

    # CodeQL alerts
    codeql_resp = client.get(f"/repos/{owner}/{name}/code-scanning/alerts?state=open&per_page=100")
    codeql_total: int | None = len(codeql_resp.data) if isinstance(codeql_resp.data, list) else None

    warnings: list[str] = []
    if not onboarded_ci:
        warnings.append("Missing CI workflow")
    if dep_ci_failures:
        warnings.append(f"{len(dep_ci_failures)} Dependabot PR CI failure(s)")

    crit_high = severities["critical"] + severities["high"]
    med_low = severities["medium"] + severities["low"]
    overall = compute_overall_status(
        onboarded_ci=onboarded_ci,
        latest_build_conclusion=latest_ci.get("conclusion") if latest_ci else None,
        critical_or_high_alerts=crit_high,
        open_codeql_alerts=codeql_total or 0,
        pending_dep_prs=len(dep_prs),
        medium_or_low_alerts=med_low,
        warnings=warnings,
    )

    # Derive test status honestly from CI status + presence of CI
    if not onboarded_ci:
        test_status = "unverified"
    elif latest_ci is None:
        test_status = "pending"
    elif latest_ci.get("conclusion") == "success":
        test_status = "passing"
    else:
        test_status = "failing"

    if dep_alerts_total is None and codeql_total is None:
        security_summary = UNAVAILABLE_SECURITY
    elif crit_high > 0:
        dep_n = dep_alerts_total or 0
        cql_n = codeql_total or 0
        security_summary = f"{crit_high} critical/high ({dep_n} Dependabot, {cql_n} CodeQL)"
    elif (dep_alerts_total or 0) > 0 or (codeql_total or 0) > 0:
        security_summary = f"{dep_alerts_total or 0} Dependabot, {codeql_total or 0} CodeQL"
    else:
        security_summary = "clean"

    return {
        "repository": name,
        "url": repo_meta["url"],
        "language": repo_meta.get("primary_language") or "Unknown",
        "framework": repo_meta.get("framework") or "Unknown",
        "priority": "pilot" if (priority_repos and name in priority_repos) else "standard",
        "onboarded_ci": onboarded_ci,
        "workflows": [w.get("path") for w in custom_wfs],
        "build_status": build_status,
        "test_status": test_status,
        "security_summary": security_summary,
        "dependabot_alerts": dep_alerts_total,
        "dependabot_severities": severities,
        "codeql_alerts": codeql_total,
        "pending_dependencies": len(dep_prs),
        "dependabot_ci_failures": len(dep_ci_failures),
        "last_commit": repo_meta.get("pushed_at") or repo_meta.get("updated_at"),
        "last_build": last_build_at,
        "last_health_check": now_iso,
        "overall_status": overall,
        "warnings": warnings,
    }


def find_unavailable_security(records: list[dict[str, Any]]) -> list[str]:
    """Return repositories whose security data could not be read at all."""
    return [r["repository"] for r in records if r.get("security_summary") == UNAVAILABLE_SECURITY]


class _PolicyLoader(yaml.SafeLoader):
    """Check explicit field names before YAML merges are expanded or keys overwritten."""

    def compose_mapping_node(self, anchor: str | None) -> yaml.MappingNode:
        node = super().compose_mapping_node(anchor)
        seen: set[object] = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode):
                raise ValueError("Expected scalar field names in the policy")
            # PyYAML resolves e.g. yes and true to the same key. Merge keys are directives.
            name = key.value if key.tag == "tag:yaml.org,2002:merge" else self.construct_object(key)
            if name in seen:
                raise ValueError("Duplicate policy field")
            seen.add(name)
        return node


def pilot_repositories(policy: object) -> set[str]:
    """Return repository names from every scheduled tier, rejecting malformed policies."""
    schedules = policy.get("schedules") if isinstance(policy, dict) else None
    tiers = schedules.get("tiers") if isinstance(schedules, dict) else None
    if not isinstance(tiers, dict):
        raise ValueError("Expected a schedules.tiers mapping")

    pilots: set[str] = set()
    for tier in tiers.values():
        repos = tier.get("repos") if isinstance(tier, dict) else None
        if not isinstance(repos, list) or not all(
            isinstance(name, str) and name and name == name.strip() for name in repos
        ):
            raise ValueError("Expected a list of repository names in each tier")
        pilots.update(repos)
    return pilots


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect live GitHub portfolio health metrics.")
    parser.add_argument("--owner", default="Tuhin-SnapD")
    parser.add_argument("--inventory", default="configs/repository-inventory.json")
    parser.add_argument("--policy", default="configs/maintenance-policy.yml")
    parser.add_argument("--output", default="dashboard/data.json")
    parser.add_argument(
        "--concurrency", type=int, default=4, help="repositories collected in parallel"
    )
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="seconds allowed per repository"
    )
    args = parser.parse_args()

    try:
        policy = yaml.load(Path(args.policy).read_text(encoding="utf-8"), Loader=_PolicyLoader)
        pilot_set = pilot_repositories(policy)
    except (OSError, ValueError, yaml.YAMLError):
        print(
            f"::error::Cannot load repository tiers from {args.policy}. "
            "Check for duplicate keys, schedules.tiers and the repos list in each tier.",
            flush=True,
        )
        return 1

    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    eligible = [r for r in inv.get("repositories", []) if r.get("maintenance_eligible")]
    eligible, private_eligible = split_by_visibility(eligible)
    if private_eligible:
        listed = ", ".join(str(r.get("name", "?")) for r in private_eligible[:5])
        print(
            f"::notice::Skipping {len(private_eligible)} private repositories ({listed}): "
            "dashboard/data.json is published to GitHub Pages and may only carry public "
            "repositories.",
            flush=True,
        )

    client = GitHubClient(token=resolve_gh_token())
    # One repository failing used to abort the whole collection, and a slow one
    # held up every repository after it. Collect them with a bounded fan-out so a
    # single bad repository is reported and the rest still land, in inventory order.
    report = map_items(
        lambda repo: collect_repo_health(client, args.owner, repo, priority_repos=pilot_set),
        eligible,
        concurrency=args.concurrency,
        timeout=args.timeout,
        retries=1,
    )
    records = [outcome.value for outcome in report.outcomes if outcome.ok]
    if report.failures:
        names = [
            "{} ({}: {})".format(
                eligible[outcome.index].get("name", "?"),
                outcome.error["type"],
                outcome.error["message"],
            )
            for outcome in report.failures
        ]
        listed = "; ".join(names[:5]) + ("..." if len(names) > 5 else "")
        print(
            f"::warning::Health collection failed for {len(names)} of {report.total} "
            f"repositories: {listed}",
            flush=True,
        )
        if len(report.failures) > len(eligible) * UNAVAILABLE_SHARE_LIMIT:
            print(
                "::error::Too many repositories failed to collect; refusing to publish.",
                flush=True,
            )
            return 1

    unavailable = find_unavailable_security(records)
    if unavailable:
        listed = ", ".join(unavailable[:5]) + ("..." if len(unavailable) > 5 else "")
        if len(unavailable) > len(records) * UNAVAILABLE_SHARE_LIMIT:
            print(
                f"::error::Security data unavailable for {len(unavailable)} of {len(records)} "
                f"repositories ({listed}). An expired or under-scoped GH_TOKEN is the usual "
                "cause; refusing to publish a degraded dashboard.",
                flush=True,
            )
            return 1
        print(
            f"::warning::Security data unavailable for {len(unavailable)} of {len(records)} "
            f"repositories ({listed}); continuing with the rest.",
            flush=True,
        )

    counts = {"GREEN": 0, "YELLOW": 0, "RED": 0, "GREY": 0}
    for rec in records:
        counts[rec["overall_status"]] = counts.get(rec["overall_status"], 0) + 1

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "owner": args.owner,
        "inventory_summary": inv.get("summary", {}),
        "skipped_private_repositories": len(private_eligible),
        "status_counts": counts,
        "repositories": records,
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"Collected health for {len(records)} of {report.total} public repositories in "
        f"{report.duration_ms:.0f} ms at concurrency {report.concurrency} -> {out} ({counts}); "
        f"{len(private_eligible)} private repositories skipped."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
