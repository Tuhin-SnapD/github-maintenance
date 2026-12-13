# GitHub Maintenance — Centralized Repository Health Platform

Central control plane for automated CI/CD, dependency updates, security scanning, inventory reconciliation, and portfolio health monitoring for [`Tuhin-SnapD`](https://github.com/Tuhin-SnapD).

## Architecture

- **`.github/workflows/reusable-*.yml`**: 13 least-privilege reusable `workflow_call` pipelines covering Python, Django, FastAPI, Node.js, React/Next.js, Angular, Go, Rust, Java, PHP, Docker, IaC (Terraform/Ansible), and Security (CodeQL + Trivy).
- **`.github/workflows/portfolio-health.yml`**: Self-validation CI for `github-maintenance` (Ruff, Pytest, dry-run integrity check).
- **`.github/workflows/scheduled-audit.yml`**: Weekly staggered Monday audit refreshing inventory, CI/security metrics, dependency audits, and opening/updating actionable GitHub alert issues only on failures or vulnerabilities.
- **`.github/workflows/dashboard-update.yml`**: Weekly Wednesday telemetry refresh and GitHub Pages deployment of `dashboard/`.
- **`scripts/`**:
  - `discover_repositories.py` — Full paginated GitHub API discovery & reconciliation (`configs/repository-inventory.json`).
  - `detect_stack.py` — Stack, monorepo, lockfile, Docker, IaC, UTF-16 manifest, and outdated-action detection.
  - `onboard_repositories.py` — Idempotent, dry-run-by-default onboarding utility generating minimal caller workflows and `.github/dependabot.yml` via feature-branch PRs without overwriting custom workflows.
  - `audit_dependencies.py` — Collects live Dependabot alerts, open Dependabot PRs, and CodeQL findings.
  - `collect_health.py` — Aggregates live CI runs, tests, security, and dependency PR counts into `dashboard/data.json`.
  - `generate_dashboard.py` — Generates `reports/latest-health-summary.md`.
  - `notify_alerts.py` — Actionable issue notifications for failures/security findings only (never notifies on success).
- **`configs/`**: `repository-inventory.json`, `maintenance-policy.yml`, `stack-detection-rules.json`.
- **`dashboard/`**: Static dark-mode GitHub Pages health dashboard (`index.html`, `app.js`, `styles.css`, `data.json`).
- **`reports/`**: Reconciliation, technical repository audit, cost optimization, and pilot onboarding reports.

## Quick Usage

```bash
pip install -r requirements.txt
pytest tests -v

# Reconcile inventory via authenticated GitHub API
python scripts/discover_repositories.py --owner Tuhin-SnapD --output configs/repository-inventory.json

# Dry-run onboarding against local clones
python scripts/onboard_repositories.py --dry-run --workspace-dir /path/to/clones

# Apply & open feature-branch PRs selectively (never pushes to default branch)
python scripts/onboard_repositories.py --apply --create-pr --workspace-dir /path/to/clones --repos Traceveil GoProxy

# Collect live portfolio health for dashboard
python scripts/collect_health.py --owner Tuhin-SnapD --inventory configs/repository-inventory.json --output dashboard/data.json
```

## Safety Guarantees

- Never modifies application source code or deletes existing files.
- Never overwrites custom `.github/workflows/*.yml` without explicit review.
- Never enables Dependabot auto-merge.
- Never pushes directly to existing application default branches; always uses feature branches and Pull Requests.
- Dry-run mode is enabled by default in `onboard_repositories.py`.
