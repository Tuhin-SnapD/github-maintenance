"""Phase 10: Actionable failure and vulnerability notifications (never notifies on success)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from github_client import GitHubClient, resolve_gh_token

ALERT_LABEL = "maintenance-alert"


def identify_actionable_alerts(health: dict[str, Any]) -> list[dict[str, Any]]:
    """Filter repositories needing alerts (failures, vulns, missing CI, Dependabot errors)."""
    alerts: list[dict[str, Any]] = []
    for repo in health.get("repositories", []):
        reasons: list[str] = []
        if repo.get("build_status") in {"failure", "timed_out", "startup_failure"}:
            reasons.append(f"Build failing (`{repo['build_status']}`)")
        if repo.get("dependabot_ci_failures", 0) > 0:
            reasons.append(f"{repo['dependabot_ci_failures']} Dependabot PR CI failure(s)")
        sev = repo.get("dependabot_severities") or {}
        if sev.get("critical", 0) + sev.get("high", 0) > 0:
            crit = sev.get("critical", 0)
            high = sev.get("high", 0)
            reasons.append(f"Security vulnerabilities: {crit} critical, {high} high")
        if (repo.get("codeql_alerts") or 0) > 0:
            reasons.append(f"{repo['codeql_alerts']} open CodeQL finding(s)")
        if not repo.get("onboarded_ci"):
            reasons.append("No functioning CI workflow configured")

        if reasons:
            alerts.append(
                {
                    "repository": repo["repository"],
                    "url": repo["url"],
                    "overall_status": repo["overall_status"],
                    "reasons": reasons,
                }
            )
    return alerts


def format_alert_issue_body(alerts: list[dict[str, Any]], generated_at: str) -> str:
    """Format an actionable GitHub issue body with direct repository links."""
    lines = [
        "## Actionable Repository Maintenance Alerts",
        "",
        f"Collected at: `{generated_at}`",
        "",
        "Only failures, security vulnerabilities, Dependabot CI breakages, "
        "and missing CI are listed below.",
        "",
        "| Repository | Status | Actionable Findings |",
        "|---|---|---|",
    ]
    for a in alerts:
        joined = "; ".join(a["reasons"])
        lines.append(
            f"| [{a['repository']}]({a['url']}) | **{a['overall_status']}** | {joined} |"
        )
    lines.append("")
    return "\n".join(lines)


def sync_alert_issue(
    client: GitHubClient, control_repo: str, health: dict[str, Any], dry_run: bool = False
) -> str:
    """Open or update an alert issue when findings exist; never notify on clean/success."""
    alerts = identify_actionable_alerts(health)
    if not alerts:
        return "no_alerts_clean"
    body = format_alert_issue_body(alerts, health.get("generated_at", "unknown"))
    if dry_run:
        return f"dry_run:{len(alerts)}_alerts"

    existing_resp = client.get(f"/repos/{control_repo}/issues?state=open&labels={ALERT_LABEL}")
    issues = existing_resp.data if isinstance(existing_resp.data, list) else []
    title = f"[Portfolio Alert] {len(alerts)} repositories require maintenance attention"

    if issues:
        issue_num = issues[0]["number"]
        client.patch(f"/repos/{control_repo}/issues/{issue_num}", {"title": title, "body": body})
        return f"updated_issue_{issue_num}"

    resp = client.post(
        f"/repos/{control_repo}/issues",
        {"title": title, "body": body, "labels": [ALERT_LABEL]},
    )
    if resp.status in (200, 201) and isinstance(resp.data, dict):
        return f"created_issue_{resp.data.get('number')}"
    # Retry without labels in case label doesn't exist yet
    resp2 = client.post(f"/repos/{control_repo}/issues", {"title": title, "body": body})
    return f"created_issue_{resp2.status}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Send actionable alerts for failing or vulnerable repositories."
    )
    parser.add_argument("--health", default="dashboard/data.json")
    parser.add_argument("--repo", default="Tuhin-SnapD/github-maintenance")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    health = json.loads(Path(args.health).read_text(encoding="utf-8"))
    client = GitHubClient(token=resolve_gh_token())
    result = sync_alert_issue(client, args.repo, health, dry_run=args.dry_run)
    print(f"Notification sync result: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
