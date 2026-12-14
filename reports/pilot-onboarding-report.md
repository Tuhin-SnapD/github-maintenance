# Phase C & D — Pilot Onboarding & Live Validation Report

**Control Plane:** [`Tuhin-SnapD/github-maintenance`](https://github.com/Tuhin-SnapD/github-maintenance)  
**Dashboard:** [`https://tuhin-snapd.github.io/github-maintenance/`](https://tuhin-snapd.github.io/github-maintenance/)  
**Date:** 2026-12-13

## 1. Live Pilot Onboarding Pull Requests (Feature Branches, Non-Destructive)

| Repository | PR | Stacks Onboarded | Workflows Called | Observed GitHub Actions Result |
|---|---|---|---|---|
| `codemind` | [`Tuhin-SnapD/codemind#1`](https://github.com/Tuhin-SnapD/codemind/pull/1) | `fastapi`, `docker` | `reusable-fastapi-ci`, `reusable-docker-ci` (`Dockerfile`, `Dockerfile.sandbox`), `reusable-security-scan` | **PASSED** (`49130340503`, 1m 12s) |
| `GoProxy` | [`Tuhin-SnapD/GoProxy#1`](https://github.com/Tuhin-SnapD/GoProxy/pull/1) | `go`, `docker` | `reusable-go-ci`, `reusable-docker-ci` (`Dockerfile`, `Dockerfile.backend`), `reusable-security-scan` | **PASSED** (`49130349741`, 1m 01s) |
| `Traceveil` | [`Tuhin-SnapD/Traceveil#1`](https://github.com/Tuhin-SnapD/Traceveil/pull/1) | `python` | `reusable-python-ci`, `reusable-security-scan` | **PASSED** (`49130360926`, 29s) |

## 2. Control Plane Self-Validation

- `Portfolio Health Platform CI` (`main`): **PASSED** (`49130323624`, Ruff + Pytest `6 passed` + onboarding `--dry-run`).
- Dependabot active on `github-maintenance`: PR [`actions/upload-pages-artifact` 3 → 5](https://github.com/Tuhin-SnapD/github-maintenance/actions/runs/49130200993) **PASSED** CI without auto-merge.

## 3. Rollout Plan for Remaining Eligible Repositories (14 Remaining)

### Batch 2 — Clean Pilot Candidates (No Custom `ci.yml` Conflict)
- `paisa-rs` (`rust`, `react` with `pnpm`)
- `shardx` (`go`, `react`)
- `reconai` (`fastapi`, `react`, `docker`)
- `Self-Healing-Kubernetes-Monitor` (`python`, `docker`)
- `Real-Time-Stock-Trading-Simulator` (`python` — note UTF-16 `requirements.txt` handled safely by `reusable-python-ci`)
- `Lead-Management-System` (`django` on `master`)
- `CNN` (`python`)
- `Portfolio` (`react`)
- `NewsMelt-Advance-News-Finder` (`python`)
- `PricePilot-Intelligent-Pricing-Dashboard` (`django`, `react` — note UTF-16 `requirements.txt` + open PR #31)
- `Todos-List` (`python`, `react` — note dual lockfiles `package-lock.json` & `yarn.lock`)
- `Tuhin-SnapD.github.io` (`node` — preserves existing `deploy.yml`; adds `central-ci.yml` + `dependabot.yml`)

### Batch 3 — Custom Workflow Review Required (Preserved by Default)
- `MeetingMind`: Existing `.github/workflows/ci.yml` preserved. Onboarding tool generates `.github/dependabot.yml` only; review `ci.yml` before consolidating (`backend` currently runs `compileall` only; `frontend` PR #37 fails on Vite 8).
- `One-Click-Multi-Cloud-Provisioner`: Existing `.github/workflows/ci.yml` preserved. Onboarding tool generates `.github/dependabot.yml` only; review open PR #1 (`master` branch trigger) and missing root `requirements.txt` before migrating to `reusable-python-ci` + `reusable-iac-ci`.

### Excluded Repositories (Never Onboarded)
- **Forks (2):** `Tuhin-SnapD/airflow`, `Tuhin-SnapD/confluent-kafka-python`
- **Collaborator (1):** `ShubhGar/Sensei`
- **Archived (40):** 39 public + 1 private (`Tuhin-SnapD/yt_shorts_maker`)
- **Exempt Profile Repo (1):** `Tuhin-SnapD/Tuhin-SnapD`

## 4. Rollout Command (Safe PR-Only Execution)

```bash
python scripts/onboard_repositories.py --apply --create-pr --workspace-dir <clones_dir> --repos paisa-rs shardx reconai Self-Healing-Kubernetes-Monitor
```
