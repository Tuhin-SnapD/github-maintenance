"""Phase 5 & 6: Audit Dependabot alerts, CodeQL alerts, open PRs, and outdated Actions."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from github_client import GitHubClient, resolve_gh_token


def audit_repository_remote(client: GitHubClient, owner: str, repo_name: str) -> dict[str, Any]:
    """Query live dependency, PR, and security alert state for a repository."""
    pulls_resp = client.get(f"/repos/{owner}/{repo_name}/pulls?state=open&per_page=30")
    pulls = pulls_resp.data if isinstance(pulls_resp.data, list) else []
    dep_prs = [
        {
            "number": p.get("number"),
            "title": p.get("title"),
            "branch": p.get("head", {}).get("ref"),
        }
        for p in pulls
        if "dependabot" in (p.get("user", {}).get("login") or "").lower()
    ]

    dep_alerts_resp = client.get(
        f"/repos/{owner}/{repo_name}/dependabot/alerts?state=open&per_page=100"
    )
    severities = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    if isinstance(dep_alerts_resp.data, list):
        for alert in dep_alerts_resp.data:
            sev = (alert.get("security_advisory") or {}).get("severity", "low").lower()
            severities[sev] = severities.get(sev, 0) + 1
        dep_alerts_available = True
        dep_alert_count = len(dep_alerts_resp.data)
    else:
        dep_alerts_available = False
        dep_alert_count = None

    codeql_resp = client.get(
        f"/repos/{owner}/{repo_name}/code-scanning/alerts?state=open&per_page=100"
    )
    if isinstance(codeql_resp.data, list):
        codeql_count: int | None = len(codeql_resp.data)
    else:
        codeql_count = None

    return {
        "repository": repo_name,
        "open_dependabot_prs": len(dep_prs),
        "dependabot_prs": dep_prs,
        "dependabot_alerts_available": dep_alerts_available,
        "open_dependabot_alerts": dep_alert_count,
        "dependabot_severities": severities,
        "open_codeql_alerts": codeql_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit dependency and security status across eligible repositories."
    )
    parser.add_argument("--owner", default="Tuhin-SnapD")
    parser.add_argument("--inventory", default="configs/repository-inventory.json")
    parser.add_argument("--output", default="reports/dependency-audit-latest.json")
    args = parser.parse_args()

    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    eligible = [r for r in inv.get("repositories", []) if r.get("maintenance_eligible")]
    client = GitHubClient(token=resolve_gh_token())

    results = [audit_repository_remote(client, args.owner, r["name"]) for r in eligible]
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "owner": args.owner,
        "repositories_audited": len(results),
        "results": results,
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Dependency audit wrote {len(results)} records to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
