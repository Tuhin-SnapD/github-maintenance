"""Phase 7: Idempotent repository onboarding utility (dry-run by default)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml
from detect_stack import inspect_repository

CONTROL_PLANE = "Tuhin-SnapD/github-maintenance"

# Packages whose version is pinned by another requirement in the same manifest.
# A dependabot group that moves one of them on its own produces a set pip cannot
# resolve, so they stay out of the groups and get individual pull requests
# instead. Add to this list when a group bump cannot be made to resolve.
DEPENDABOT_GROUP_HOLD_BACK: dict[str, tuple[str, ...]] = {
    "pip": (
        "spacy",
        "spacy-legacy",
        "spacy-loggers",
        "thinc",
        "srsly",
        "weasel",
        "confection",
        "newspaper3k",
        "tinysegmenter",
        "mpmath",
    ),
}


def dependabot_groups(hold_back: tuple[str, ...]) -> dict[str, Any]:
    """Return the version-update and security-update groups for one ecosystem."""
    groups: dict[str, Any] = {
        "minor-and-patch": {
            "applies-to": "version-updates",
            "patterns": ["*"],
            "update-types": ["minor", "patch"],
        },
        "security-updates": {
            "applies-to": "security-updates",
            "patterns": ["*"],
        },
    }
    if hold_back:
        # A copy per group keeps yaml.safe_dump from emitting an anchor and alias.
        for group in groups.values():
            group["exclude-patterns"] = list(hold_back)
    return groups



def load_policy(policy_path: Path) -> dict[str, Any]:
    """Load maintenance-policy.yml."""
    if not policy_path.exists():
        return {}
    return yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}


def resolve_schedule_cron(repo_name: str, policy: dict[str, Any]) -> str:
    """Return staggered weekly cron expression for a repository."""
    tiers = policy.get("schedules", {}).get("tiers", {})
    for tier in tiers.values():
        if repo_name in tier.get("repos", []):
            return str(tier.get("cron", "15 3 * * 2"))
    # Deterministic fallback staggered across Tue/Thu/Sat
    day = (sum(ord(c) for c in repo_name) % 3) * 2 + 2
    hour = sum(ord(c) for c in repo_name) % 5 + 1
    return f"15 {hour} * * {day}"


def _sanitize_job_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw.lower()).strip("_")
    return cleaned or "ci"


def render_central_caller_workflow(
    repo_meta: dict[str, Any],
    detection: dict[str, Any],
    rules: dict[str, Any],
    policy: dict[str, Any],
) -> str | None:
    """Render minimal .github/workflows/central-ci.yml calling central reusable workflows."""
    units = [u for u in detection.get("units", []) if u.get("stack") in rules.get("stacks", {})]
    if not units:
        return None

    default_branch = repo_meta.get("default_branch", "main")
    cron = resolve_schedule_cron(repo_meta["name"], policy)
    ref = policy.get("onboarding", {}).get("default_ci_ref", "main")

    jobs: dict[str, Any] = {}
    primary_codeql_lang: str | None = None

    for idx, unit in enumerate(units):
        stack = unit["stack"]
        stack_rule = rules["stacks"][stack]
        wf_path = stack_rule["reusable_workflow"]
        wd = unit.get("working_directory", ".")

        if not primary_codeql_lang and stack_rule.get("codeql_language"):
            primary_codeql_lang = stack_rule["codeql_language"]

        if stack == "docker":
            df = unit.get("dockerfile", "Dockerfile")
            job_id = _sanitize_job_id(f"docker_{Path(df).name}")
            if job_id in jobs:
                job_id = f"{job_id}_{idx}"
            jobs[job_id] = {
                "name": f"Docker ({df})",
                "uses": f"{CONTROL_PLANE}/{wf_path}@{ref}",
                "with": {
                    "context": wd if wd != "." else ".",
                    "dockerfile": df,
                },
            }
            continue

        if stack == "iac":
            tf_dirs = " ".join(unit.get("terraform_dirs", []))
            ansible_pb = unit.get("ansible_playbook", "")
            jobs["iac_validate"] = {
                "name": "IaC Validation",
                "uses": f"{CONTROL_PLANE}/{wf_path}@{ref}",
                "with": {
                    "terraform-dirs": tf_dirs,
                    "ansible-playbook": ansible_pb,
                },
            }
            continue

        suffix = "" if wd == "." else f"_{wd}"
        job_id = _sanitize_job_id(f"{stack}{suffix}")
        if job_id in jobs:
            job_id = f"{job_id}_{idx}"

        with_inputs: dict[str, Any] = {"working-directory": wd}
        if stack in {"node", "react", "angular"} and unit.get("package_manager"):
            with_inputs["package-manager"] = unit["package_manager"]
        if stack in {"python", "django", "fastapi"} and unit.get("pinned_python"):
            with_inputs["python-version"] = str(unit["pinned_python"])

        jobs[job_id] = {
            "name": f"{stack.title()} CI" + ("" if wd == "." else f" ({wd})"),
            "uses": f"{CONTROL_PLANE}/{wf_path}@{ref}",
            "with": with_inputs,
        }

    # Add lightweight Trivy scan job; leave CodeQL disabled by default so repositories
    # using GitHub Default CodeQL Setup do not hit advanced/default SARIF conflicts.
    sec_wf = ".github/workflows/reusable-security-scan.yml"
    jobs["security_scan"] = {
        "name": "Security Scan",
        "uses": f"{CONTROL_PLANE}/{sec_wf}@{ref}",
        "permissions": {"contents": "read", "security-events": "write"},
        "with": {
            "codeql-language": "",
            "trivy-fs-scan": True,
            "fail-on-critical": False,
        },
    }

    workflow_doc = {
        "name": "Central CI",
        "on": {
            "push": {"branches": [default_branch]},
            "pull_request": {"branches": [default_branch]},
            "schedule": [{"cron": cron}],
            "workflow_dispatch": None,
        },
        "permissions": {"contents": "read"},
        "concurrency": {
            "group": "central-ci-${{ github.ref }}",
            "cancel-in-progress": True,
        },
        "jobs": jobs,
    }

    header = "# Managed by Tuhin-SnapD/github-maintenance (minimal caller entry point)\n"
    body = yaml.safe_dump(workflow_doc, sort_keys=False, default_flow_style=False)
    # Represent workflow_dispatch: null cleanly as empty mapping key
    body = body.replace("workflow_dispatch: null", "workflow_dispatch:")
    return header + body


def render_dependabot_config(detection: dict[str, Any], policy: dict[str, Any]) -> str:
    """Render .github/dependabot.yml for all detected package ecosystems + github-actions."""
    dep_policy = policy.get("dependabot", {})
    interval = dep_policy.get("schedule_interval", "weekly")
    pr_limit = int(dep_policy.get("open_pull_requests_limit", 5))
    gha_limit = int(dep_policy.get("github_actions_limit", 3))

    updates: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for unit in detection.get("units", []):
        eco = unit.get("package_manager")
        if not eco:
            continue
        # Dependabot groups npm, pnpm, yarn under "npm"
        dep_eco = "npm" if eco in {"npm", "pnpm", "yarn"} else eco
        wd = unit.get("working_directory", ".")
        directory = "/" if wd == "." else f"/{wd.strip('/')}"
        key = (dep_eco, directory)
        if key in seen:
            continue
        seen.add(key)
        entry: dict[str, Any] = {
            "package-ecosystem": dep_eco,
            "directory": directory,
            "schedule": {"interval": interval},
            "open-pull-requests-limit": pr_limit,
        }
        hold_back = DEPENDABOT_GROUP_HOLD_BACK.get(dep_eco)
        if hold_back is not None:
            entry["groups"] = dependabot_groups(hold_back)
        updates.append(entry)

    updates.append(
        {
            "package-ecosystem": "github-actions",
            "directory": "/",
            "schedule": {"interval": interval},
            "open-pull-requests-limit": gha_limit,
        }
    )

    header = "# Managed by Tuhin-SnapD/github-maintenance (never auto-merged)\n"
    doc = {"version": 2, "updates": updates}
    return header + yaml.safe_dump(doc, sort_keys=False, default_flow_style=False)


def plan_repository_onboarding(
    repo_meta: dict[str, Any],
    repo_dir: Path,
    rules: dict[str, Any],
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Produce an idempotent onboarding plan for one repository without mutating files."""
    detection = inspect_repository(repo_dir)
    existing_wfs = detection["existing_workflows"]
    existing_dep = detection["existing_dependabot"]

    custom_ci_wfs = [
        wf
        for wf in existing_wfs
        if wf not in {".github/workflows/central-ci.yml", ".github/workflows/deploy.yml"}
    ]
    preserve_custom = policy.get("onboarding", {}).get("preserve_custom_workflows", True)

    files_to_write: dict[str, str] = {}
    notes: list[str] = []

    if custom_ci_wfs and preserve_custom:
        notes.append(
            f"Preserving existing custom workflow(s): {', '.join(custom_ci_wfs)}. "
            "Review manually before consolidating into central-ci.yml."
        )
    else:
        ci_content = render_central_caller_workflow(repo_meta, detection, rules, policy)
        if ci_content:
            target = ".github/workflows/central-ci.yml"
            current = (
                (repo_dir / target).read_text(encoding="utf-8")
                if (repo_dir / target).exists()
                else None
            )
            if current == ci_content:
                notes.append(f"{target}: already up-to-date (idempotent skip).")
            else:
                files_to_write[target] = ci_content
        else:
            notes.append("No buildable code stacks detected; skipping central-ci.yml.")

    if existing_dep:
        notes.append(f"Preserving existing Dependabot config: {', '.join(existing_dep)}.")
    elif detection.get("units"):
        dep_content = render_dependabot_config(detection, policy)
        target = ".github/dependabot.yml"
        current = (
            (repo_dir / target).read_text(encoding="utf-8")
            if (repo_dir / target).exists()
            else None
        )
        if current == dep_content:
            notes.append(f"{target}: already up-to-date (idempotent skip).")
        else:
            files_to_write[target] = dep_content

    return {
        "repository": repo_meta["name"],
        "default_branch": repo_meta.get("default_branch", "main"),
        "stacks": detection["stacks"],
        "existing_workflows": existing_wfs,
        "planned_writes": sorted(files_to_write.keys()),
        "files": files_to_write,
        "notes": notes,
    }


def apply_plan_locally(plan: dict[str, Any], repo_dir: Path, dry_run: bool = True) -> list[str]:
    """Write planned files only when dry_run=False. Returns written relative paths."""
    if dry_run:
        return []
    written: list[str] = []
    for rel_path, content in plan["files"].items():
        target = repo_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_text(encoding="utf-8") == content:
            continue
        target.write_text(content, encoding="utf-8")
        written.append(rel_path)
    return written


def open_onboarding_pr(plan: dict[str, Any], repo_dir: Path, branch_prefix: str) -> str:
    """Create a branch, commit onboarding files, push, and open a PR (no direct push)."""
    default_branch = plan["default_branch"]
    branch = f"{branch_prefix}/{plan['repository'].lower()}"
    subprocess.run(["git", "-C", str(repo_dir), "checkout", "-B", branch], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "add", ".github"], check=True)
    diff = subprocess.run(["git", "-C", str(repo_dir), "diff", "--cached", "--quiet"], check=False)
    if diff.returncode != 0:
        subprocess.run(
            [
                "git",
                "-C",
                str(repo_dir),
                "commit",
                "-m",
                "ci: onboard repository to central github-maintenance",
            ],
            check=True,
        )
    # Use SSH remote for workflow file pushes (OAuth tokens without workflow scope reject them)
    ssh_remote = f"git@github.com:Tuhin-SnapD/{plan['repository']}.git"
    subprocess.run(
        ["git", "-C", str(repo_dir), "push", "-f", "-u", ssh_remote, branch],
        check=True,
    )
    body = (
        f"Automated onboarding PR from `{CONTROL_PLANE}`.\n\n"
        f"- Detected stacks: `{', '.join(plan['stacks'])}`\n"
        f"- Files added/updated: `{', '.join(plan['planned_writes'])}`\n"
        "- Existing custom workflows preserved.\n"
        "- Dependabot auto-merge is disabled.\n"
    )
    pr = subprocess.run(
        [
            "gh",
            "pr",
            "create",
            "--repo",
            f"Tuhin-SnapD/{plan['repository']}",
            "--base",
            default_branch,
            "--head",
            branch,
            "--title",
            "ci: onboard to centralized github-maintenance workflows & Dependabot",
            "--body",
            body,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return pr.stdout.strip() or pr.stderr.strip()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent central CI onboarding tool (dry-run by default)."
    )
    parser.add_argument("--inventory", default="configs/repository-inventory.json")
    parser.add_argument("--rules", default="configs/stack-detection-rules.json")
    parser.add_argument("--policy", default="configs/maintenance-policy.yml")
    parser.add_argument(
        "--workspace-dir", default="", help="Directory containing local clones of repositories."
    )
    parser.add_argument(
        "--repos", nargs="*", default=[], help="Optional selective repository names."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate onboarding without writing files (default behavior).",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Write changes locally (disables dry-run)."
    )
    parser.add_argument(
        "--create-pr",
        action="store_true",
        help="Commit to feature branch and open PR (requires --apply).",
    )
    parser.add_argument("--report-out", default="", help="Optional JSON report path.")
    args = parser.parse_args()

    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    rules = json.loads(Path(args.rules).read_text(encoding="utf-8"))
    policy = load_policy(Path(args.policy))
    dry_run = not args.apply

    eligible = [r for r in inv.get("repositories", []) if r.get("maintenance_eligible")]
    if args.repos:
        selected = set(args.repos)
        eligible = [r for r in eligible if r["name"] in selected]

    plans: list[dict[str, Any]] = []
    workspace = Path(args.workspace_dir) if args.workspace_dir else None

    for repo_meta in eligible:
        name = repo_meta["name"]
        if not workspace or not (workspace / name).is_dir():
            plans.append(
                {
                    "repository": name,
                    "status": "skipped_no_local_clone",
                    "eligible": True,
                    "default_branch": repo_meta.get("default_branch", "main"),
                    "planned_writes": [],
                    "notes": [
                        "Pass --workspace-dir with cloned repos to generate/apply onboarding."
                    ],
                }
            )
            continue

        repo_dir = workspace / name
        plan = plan_repository_onboarding(repo_meta, repo_dir, rules, policy)
        written = apply_plan_locally(plan, repo_dir, dry_run=dry_run)
        pr_result = None
        if not dry_run and args.create_pr and written:
            prefix = policy.get("onboarding", {}).get("branch_prefix", "chore/onboard-central-ci")
            pr_result = open_onboarding_pr(plan, repo_dir, prefix)
        plans.append(
            {
                "repository": name,
                "mode": "dry-run" if dry_run else "apply",
                "stacks": plan["stacks"],
                "existing_workflows": plan["existing_workflows"],
                "planned_writes": plan["planned_writes"],
                "written_files": written,
                "pr_result": pr_result,
                "notes": plan["notes"],
            }
        )

    output = {"dry_run": dry_run, "count": len(plans), "plans": plans}
    if args.report_out:
        Path(args.report_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_out).write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")

    mode_label = "DRY-RUN" if dry_run else "APPLY"
    print(f"Onboarding {mode_label} processed {len(plans)} eligible repositories.")
    for p in plans:
        writes = p.get("planned_writes", [])
        notes = p.get("notes", [])
        print(f"  - {p['repository']}: writes={writes} notes={notes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
