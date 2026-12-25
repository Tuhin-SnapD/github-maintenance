"""Phase 10: Actionable failure and vulnerability notifications (never notifies on success)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from github_client import ApiResponse, GitHubClient, resolve_gh_token

ALERT_LABEL = "maintenance-alert"
# Statuses worth retrying: a secondary rate limit answers 403, and a token
# without issue-write scope answers it too, so the retry also covers that case
# being reported instead of silently swallowed.
RETRY_STATUS = {0, 403, 429, 500, 502, 503, 504}
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 2.0


def _write_with_retry(
    client: GitHubClient,
    method: str,
    path: str,
    payload: dict[str, Any],
    attempts: int = RETRY_ATTEMPTS,
    delay: float | None = None,
) -> ApiResponse:
    """Send one write and retry the statuses a transient failure answers with."""
    wait = RETRY_DELAY_SECONDS if delay is None else delay
    response = ApiResponse(status=0, data=None, error="no attempt made")
    for attempt in range(1, attempts + 1):
        response = client.patch(path, payload) if method == "PATCH" else client.post(path, payload)
        if response.status in (200, 201) or response.status not in RETRY_STATUS:
            return response
        if attempt < attempts:
            print(
                f"::warning::{method} {path} returned {response.status} "
                f"({response.error or 'no body'}); retrying in {wait * attempt:.0f}s.",
                flush=True,
            )
            time.sleep(wait * attempt)
    return response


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
    """Open or update an alert issue when findings exist; never notify on clean/success.

    A returned string starting with ``failed_`` means the write did not land and
    the caller must fail the run instead of reporting success.
    """
    alerts = identify_actionable_alerts(health)
    if not alerts:
        return "no_alerts_clean"
    body = format_alert_issue_body(alerts, health.get("generated_at", "unknown"))
    if dry_run:
        return f"dry_run:{len(alerts)}_alerts"

    existing_resp = client.get(f"/repos/{control_repo}/issues?state=open&labels={ALERT_LABEL}")
    issues = existing_resp.data if isinstance(existing_resp.data, list) else []
    # /issues returns pull requests too; only a real issue is the alert thread.
    issues = [issue for issue in issues if "pull_request" not in issue]
    title = f"[Portfolio Alert] {len(alerts)} repositories require maintenance attention"

    if issues:
        issue_num = issues[0]["number"]
        updated = _write_with_retry(
            client,
            "PATCH",
            f"/repos/{control_repo}/issues/{issue_num}",
            {"title": title, "body": body},
        )
        if updated.status in (200, 201):
            return f"updated_issue_{issue_num}"
        return f"failed_update_issue_{issue_num}_{updated.status}"

    created = _write_with_retry(
        client,
        "POST",
        f"/repos/{control_repo}/issues",
        {"title": title, "body": body, "labels": [ALERT_LABEL]},
    )
    if created.status in (200, 201) and isinstance(created.data, dict):
        return f"created_issue_{created.data.get('number')}"
    # Retry without labels in case label doesn't exist yet
    retried = _write_with_retry(
        client, "POST", f"/repos/{control_repo}/issues", {"title": title, "body": body}
    )
    if retried.status in (200, 201) and isinstance(retried.data, dict):
        return f"created_issue_{retried.data.get('number')}"
    return f"failed_create_issue_{retried.status}"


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
    if result.startswith("failed_"):
        actionable = len(identify_actionable_alerts(health))
        print(
            f"::error::The alert issue write did not land ({result}). {actionable} repositories "
            "have actionable findings and nobody was told about them.",
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
