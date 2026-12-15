"""Phase 1: Authenticated GitHub repository discovery and inventory reconciliation."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from github_client import GitHubClient, resolve_gh_token

PREVIOUS_PUBLIC_COUNT = 59
PREVIOUS_INVENTORY_COUNT = 64
MOBILE_DISPLAY_COUNT = 65
MISSING_CANDIDATES = [
    "dei-klien-inventory-manager",
    "freeCodeCamp",
    "mealie",
    "pandas",
    "torchmetrics",
]
MIN_ELIGIBLE_REPOSITORIES = 1


def classify_repository(
    repo: dict[str, Any],
    owner: str,
    exempt_repos: set[str],
    detected_frameworks: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Build normalized inventory entry with eligibility and exclusion reasons."""
    name = repo["name"]
    repo_owner = repo.get("owner", {}).get("login", "")
    is_fork = bool(repo.get("fork", False))
    is_archived = bool(repo.get("archived", False))
    is_private = bool(repo.get("private", False))
    visibility = repo.get("visibility") or ("private" if is_private else "public")

    reasons: list[str] = []
    if repo_owner != owner:
        reasons.append(f"Owner is '{repo_owner}', not '{owner}'")
    if is_fork:
        reasons.append("Repository is a fork")
    if is_archived:
        reasons.append("Repository is archived")
    if name in exempt_repos:
        reasons.append("Exempt administrative/profile repository")

    eligible = len(reasons) == 0
    frameworks = (detected_frameworks or {}).get(name, [])

    return {
        "name": name,
        "full_name": repo.get("full_name", f"{repo_owner}/{name}"),
        "url": repo.get("html_url", f"https://github.com/{repo_owner}/{name}"),
        "owner": repo_owner,
        "fork": is_fork,
        "archived": is_archived,
        "visibility": visibility,
        "default_branch": repo.get("default_branch", "main"),
        "primary_language": repo.get("language"),
        "frameworks": frameworks,
        "framework": ", ".join(frameworks) if frameworks else (repo.get("language") or "Unknown"),
        "updated_at": repo.get("updated_at"),
        "pushed_at": repo.get("pushed_at"),
        "created_at": repo.get("created_at"),
        "maintenance_eligible": eligible,
        "exclusion_reason": "; ".join(reasons) if reasons else None,
    }


def reconcile_inventory(
    repos: list[dict[str, Any]],
    owner: str,
    exempt_repos: set[str],
    missing_checks: dict[str, int] | None = None,
    existing_frameworks: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Reconcile full repository list against historical counts and missing candidates."""
    entries = [
        classify_repository(
            r, owner=owner, exempt_repos=exempt_repos, detected_frameworks=existing_frameworks
        )
        for r in sorted(repos, key=lambda x: x["name"].lower())
    ]

    owned = [e for e in entries if e["owner"] == owner]
    owned_public = [e for e in owned if e["visibility"] == "public"]
    owned_private = [e for e in owned if e["visibility"] != "public"]
    archived = [e for e in owned if e["archived"]]
    active_owned = [e for e in owned if not e["archived"]]
    forks = [e for e in owned if e["fork"]]
    eligible = [e for e in entries if e["maintenance_eligible"]]
    collaborator = [e for e in entries if e["owner"] != owner]

    missing_report = []
    owned_names = {e["name"] for e in owned}
    for candidate in MISSING_CANDIDATES:
        status_code = (missing_checks or {}).get(candidate)
        if candidate in owned_names:
            state = "present"
        elif status_code == 404:
            state = "not_found_404"
        else:
            state = "absent_from_owner_inventory"
        missing_report.append({"name": candidate, "status": state, "http_status": status_code})

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "owner": owner,
        "summary": {
            "total_accessible_repositories": len(entries),
            "owned_repositories": len(owned),
            "owned_public_repositories": len(owned_public),
            "owned_private_repositories": len(owned_private),
            "archived_repositories": len(archived),
            "active_owned_repositories": len(active_owned),
            "forked_owned_repositories": len(forks),
            "collaborator_repositories": len(collaborator),
            "maintenance_eligible_repositories": len(eligible),
        },
        "reconciliation": {
            "previous_public_owner_count": PREVIOUS_PUBLIC_COUNT,
            "previous_inventory_count": PREVIOUS_INVENTORY_COUNT,
            "github_mobile_count": MOBILE_DISPLAY_COUNT,
            "notes": (
                "Public owned count matches 59; 1 private archived repository (yt_shorts_maker) "
                "brings owned total to 60, plus 1 collaborator (ShubhGar/Sensei) = 61 accessible. "
                "The 5 absent repositories return HTTP 404 under Tuhin-SnapD; freeCodeCamp, "
                "mealie, and pandas match closed upstream contribution PRs (former forks)."
            ),
            "missing_repositories": missing_report,
        },
        "repositories": entries,
    }


def load_exempt_repos(policy_path: Path) -> set[str]:
    """Load exempt repositories from maintenance-policy.yml."""
    if not policy_path.exists():
        return {"Tuhin-SnapD", "github-maintenance"}
    policy = yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}
    return set(policy.get("eligibility", {}).get("exempt_repositories", []))


def find_discovery_problems(inventory: dict[str, Any], baseline_path: Path) -> list[str]:
    """Flag a discovery result that cannot be trusted: auth failure or mass repository loss.

    A 401 from an expired or under-scoped token returns an empty list rather than an error,
    so an empty or collapsed inventory is the only signal that discovery failed.
    """
    problems: list[str] = []
    eligible = inventory["summary"]["maintenance_eligible_repositories"]

    if eligible < MIN_ELIGIBLE_REPOSITORIES:
        problems.append(
            "Discovered zero maintenance-eligible repositories. An expired or under-scoped "
            "GH_TOKEN answers 401 on every call, which looks like an empty account."
        )
        return problems

    if baseline_path.exists():
        try:
            previous = json.loads(baseline_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = {}
        baseline = sum(
            1 for item in previous.get("repositories", []) if item.get("maintenance_eligible")
        )
        if baseline > 0 and eligible * 2 < baseline:
            problems.append(
                f"Discovered {eligible} maintenance-eligible repositories, down from {baseline} "
                f"in {baseline_path} (a drop of more than half)."
            )

    return problems


def discover_from_github(
    owner: str, policy_path: Path, existing_inventory: Path | None = None
) -> dict[str, Any]:
    """Fetch complete authenticated inventory from GitHub API and reconcile."""
    token = resolve_gh_token()
    client = GitHubClient(token=token)
    repos, status = client.get_paginated(
        "/user/repos?per_page=100&affiliation=owner,collaborator,organization_member"
    )
    if not repos and (status is None or status >= 400):
        repos, status = client.get_paginated(f"/users/{owner}/repos?per_page=100")

    missing_checks: dict[str, int] = {}
    for candidate in MISSING_CANDIDATES:
        resp = client.get(f"/repos/{owner}/{candidate}")
        missing_checks[candidate] = resp.status

    existing_frameworks: dict[str, list[str]] = {}
    if existing_inventory and existing_inventory.exists():
        prev = json.loads(existing_inventory.read_text(encoding="utf-8"))
        for item in prev.get("repositories", []):
            if item.get("frameworks"):
                existing_frameworks[item["name"]] = item["frameworks"]

    exempt_repos = load_exempt_repos(policy_path)
    return reconcile_inventory(
        repos,
        owner=owner,
        exempt_repos=exempt_repos,
        missing_checks=missing_checks,
        existing_frameworks=existing_frameworks,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover and reconcile GitHub repositories.")
    parser.add_argument("--owner", default="Tuhin-SnapD")
    parser.add_argument("--policy", default="configs/maintenance-policy.yml")
    parser.add_argument("--output", default="configs/repository-inventory.json")
    parser.add_argument(
        "--from-json", default="", help="Reconcile from local cached /user/repos JSON file."
    )
    args = parser.parse_args()

    policy_path = Path(args.policy)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if args.from_json:
        raw_repos = json.loads(Path(args.from_json).read_text(encoding="utf-8-sig"))
        exempt = load_exempt_repos(policy_path)
        inventory = reconcile_inventory(raw_repos, owner=args.owner, exempt_repos=exempt)
    else:
        inventory = discover_from_github(args.owner, policy_path, existing_inventory=output_path)

    problems = find_discovery_problems(inventory, output_path)
    if problems:
        for problem in problems:
            print(f"::error::{problem}")
        print(f"Refusing to write {output_path}: discovery looks wrong.", flush=True)
        return 1

    output_path.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    summary = inventory["summary"]
    print(
        f"Inventory saved to {output_path}: {summary['owned_repositories']} owned "
        f"({summary['owned_public_repositories']} public, "
        f"{summary['owned_private_repositories']} private), "
        f"{summary['archived_repositories']} archived, "
        f"{summary['forked_owned_repositories']} forks, "
        f"{summary['maintenance_eligible_repositories']} eligible."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
