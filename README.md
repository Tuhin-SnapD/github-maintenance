# github-maintenance

A control plane I run for my own GitHub account: it watches every repository I own, keeps CI and dependency updates in one place, and publishes a health dashboard so a broken build or an unpatched vulnerability shows up without me checking 140 repositories by hand.

It is an internal tool for one account, not a product. Nothing here is designed to be installed by someone else, though the reusable workflows in `.github/workflows/reusable-*.yml` are ordinary `workflow_call` pipelines that any repository can call.

**Live dashboard:** https://tuhin-snapd.github.io/github-maintenance/

![The health dashboard, showing status counts, filters and the per-repository table](docs/dashboard.png)

## What it does

- **Reusable CI** — 13 `workflow_call` pipelines (Python, Django, FastAPI, Node, React, Angular, Go, Rust, Java, PHP, Docker, IaC, CodeQL + Trivy) that a repository calls with a few lines instead of copying a workflow.
- **Weekly audit** — `scheduled-audit.yml` re-discovers the repository inventory, collects CI, test, dependency and security state, writes `dashboard/data.json`, and opens or updates one alert issue listing only the repositories with actionable findings. It never notifies on success.
- **Audit watchdog** — `audit-watchdog.yml` runs daily, dispatches a retry the day after a failed audit, keeps a seven-day staleness backstop, and comments on the alert issue when a retry does not restore the audit. It uses the built-in `GITHUB_TOKEN`, not the audit token, so an expired token cannot silence the audit without turning this workflow red.
- **Dashboard** — a static page published to GitHub Pages. It republishes after every successful audit, on a Wednesday schedule, and on changes to the dashboard or the collectors. It refuses to publish an empty, truncated, or non-public repository set.
- **Onboarding** — `scripts/onboard_repositories.py` plans a caller workflow and a Dependabot config for a repository, dry-run by default, and can open a pull request instead of pushing.

## Running it locally

```bash
pip install -r requirements.txt
ruff check scripts tests
pytest tests -q
```

The scripts talk to the GitHub API with `GH_TOKEN` (or `GITHUB_TOKEN`). Reads need `repo` and `security_events`; opening the alert issue needs `issues: write` on this repository.

```bash
# Reconcile the repository inventory
python scripts/discover_repositories.py --owner Tuhin-SnapD --output configs/repository-inventory.json

# Collect health for the public eligible repositories
python scripts/collect_health.py --owner Tuhin-SnapD --inventory configs/repository-inventory.json --output dashboard/data.json

# Dependency and CodeQL audit
python scripts/audit_dependencies.py --owner Tuhin-SnapD --inventory configs/repository-inventory.json --output reports/dependency-audit-latest.json

# Markdown summary from the collected data
python scripts/generate_dashboard.py --health dashboard/data.json --report reports/latest-health-summary.md

# Alert issue: opens or updates one issue when findings exist, closes nothing on success
python scripts/notify_alerts.py --health dashboard/data.json --repo Tuhin-SnapD/github-maintenance

# Onboarding: dry run, then apply and open a PR against a local clone
python scripts/onboard_repositories.py --dry-run --workspace-dir /path/to/clones
python scripts/onboard_repositories.py --apply --create-pr --workspace-dir /path/to/clones --repos GoProxy
```

To refresh the dashboard by hand, run the `Update & Publish Health Dashboard` workflow; it needs `Actions: write` on the token.

## Layout

| Path | What is in it |
|---|---|
| `.github/workflows/reusable-*.yml` | 13 reusable CI pipelines, catalogued in `reusable-workflows/catalog.json` |
| `.github/workflows/scheduled-audit.yml` | Weekly audit, alert issue, artifacts |
| `.github/workflows/audit-watchdog.yml` | Daily freshness check, retry, escalation comment |
| `.github/workflows/dashboard-update.yml` | Inventory refresh, collection, publish to Pages |
| `.github/workflows/portfolio-health.yml` | CI for this repository: Ruff, pytest, onboarding dry run |
| `scripts/` | Discovery, stack detection, health collection, dependency audit, alerts, onboarding |
| `configs/` | `maintenance-policy.yml` (eligibility, tiers, notification policy), inventory, stack rules |
| `dashboard/` | The static page and the `data.json` it renders |
| `reports/` | Generated summaries and the earlier portfolio audit reports |
| `tests/` | Unit and structural tests, including the reusable workflow catalog and the publish guards |

## Scope and limits

- One owner, one account. The owner is a flag on every script, but nothing here is multi-tenant.
- Private repositories are deliberately excluded from the published dashboard and from the audit payload, because `dashboard/data.json` is served publicly. There is no private-only path yet.
- The dashboard is a snapshot from the last run, not live telemetry. `generated_at` in `data.json` is the truth.
- `configs/repository-inventory.json` in this repository is a working copy. The workflows regenerate it per run; the committed version is not authoritative.
- MIT licensed. The reusable workflows and the scripts are meant to be copied and adapted.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues labelled `good first issue` are the ones with a bounded fix and a test that proves it.
