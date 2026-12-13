# Phase 2 & 11 — Technical Audit & Cost Optimization Report

**Date:** 2026-12-13  
**Scope:** 18 active original owned repositories (`17` code repositories + `1` profile README repo `Tuhin-SnapD`).

## 1. Per-Repository Technical Findings

| Repository | Stack & Manifests | Existing CI / Dependabot | Tests / Local Verification | Key Findings & Risks |
|---|---|---|---|---|
| `codemind` | Python 3.12 FastAPI (`pyproject.toml`), Docker (`python:3.12-slim`), `alembic.ini` | None / None | `tests/` present; local `ruff check` **passed** | 1 open CodeQL alert; clean Dependabot. Ready for `reusable-fastapi-ci` + `reusable-docker-ci`. |
| `MeetingMind` | FastAPI (`backend/requirements.txt`, `python:3.11-slim`) + React/Vite (`frontend/package.json`, `node:18-alpine`) | `.github/workflows/ci.yml` / None | No `tests/` dir; CI **failing** on PR #37 (`vite` 5→8) | 98 Dependabot alerts (35 crit/high), 19 open Dependabot PRs, 2 CodeQL alerts; `node:18-alpine` EOL; `docs/setup/aws-bedrock.md` contains AWS doc placeholder `AKIAIOSFODNN7EXAMPLE` (not a real leak). |
| `shardx` | Go 1.25 (`go.mod`) + Next.js 16 canary (`package.json`, `package-lock.json`) | None / None | `internal/*_test.go`, `test/` present | Clean alerts; needs hybrid `reusable-go-ci` + `reusable-react-ci`. |
| `paisa-rs` | Rust 9-crate workspace (`Cargo.toml`, `Cargo.lock`) + Vite/React (`dashboard/package.json`, `pnpm-lock.yaml`) | None / None | Workspace unit/bench files present | 1 open CodeQL alert; uses `pnpm` in `dashboard/`. |
| `GoProxy` | Go 1.21 (`go.mod`, `Makefile`) + Docker (`golang:1.21-alpine`, `alpine:latest`) | None / None | No `_test.go` files; local `go build` **passed** | `go 1.21` EOL; `alpine:latest` unpinned tag in Dockerfiles. |
| `Self-Healing-Kubernetes-Monitor` | Python Flask 3.1 (`requirements.txt`), Docker (`python:3.11-slim`), `k8s-manifests/` | None / None | `test_comprehensive.py` present | 4 open CodeQL alerts; runtime version not pinned. |
| `PricePilot-Intelligent-Pricing-Dashboard` | Django 5.2 (`price-optimiser-backend/requirements.txt`, `manage.py`) + CRA React (`price-optimiser-frontend/package.json`) | None / None | `comprehensive_test_suite.py` present | **UTF-16 BOM** `requirements.txt` (open PR #31); 100 Dependabot alerts (58 crit/high), 3 open Dependabot PRs. |
| `NewsMelt-Advance-News-Finder` | Python ML (`requirements.txt`, `setup.py`, PyTorch + spaCy) | None / None | No `tests/` dir | 100 Dependabot alerts (47 crit/high), 14 open Dependabot PRs; heavy ML deps require pip cache. |
| `One-Click-Multi-Cloud-Provisioner` | Python (`setup.py`, `pytest.ini`, `tests/`) + Terraform (`terraform/`) + Ansible (`ansible/`) | `.github/workflows/ci.yml` / None | Local `pytest` failed collection (`tabulate` missing; root `requirements.txt` absent) | `ci.yml` targets `[main, develop]` instead of `master` (open PR #1), uses outdated `setup-python@v4`, `setup-terraform@v2`, `configure-aws-credentials@v2`, `google-github-actions/auth@v1`; `.coverage`/`.pytest_cache` committed. |
| `Real-Time-Stock-Trading-Simulator` | Python Flask 2.3 (`requirements.txt`, `setup.py`, `Makefile`) | None / None | `tests/` present | **UTF-16 BOM** `requirements.txt`; 1 open CodeQL alert. |
| `Traceveil` | Python >=3.10 (`pyproject.toml`, zero required deps) | None / None | Local `pytest tests` **passed (1 passed)** | Clean alerts; ready for `reusable-python-ci`. |
| `reconai` | Python 3.12 FastAPI (`pyproject.toml`, `backend/tests/`) + React/Vite (`frontend/`), Docker (`node:22-alpine`, `python:3.12-slim`) | None / None | `backend/tests/` present | Clean alerts; ready for `reusable-fastapi-ci` + `reusable-react-ci` + `reusable-docker-ci`. |
| `Lead-Management-System` | Django 5.2 (`manage.py`, `requirements.txt`, `.python-version=3.12`, default `master`) | None / None | `leads/tests/` present | Clean alerts; `db.sqlite3` committed in root. |
| `Portfolio` | Next.js 14 (`package.json`, `package-lock.json`, `netlify.toml` Node 20) | None / None | No test script | 58 Dependabot alerts (34 crit/high), 9 CodeQL alerts, 4 open Dependabot PRs. |
| `Todos-List` | CRA React 17 (`package.json`, `package-lock.json` + `yarn.lock`) + Flask (`backend/requirements.txt`) | None / None | CRA test script | Dual lockfiles (`package-lock.json` + `yarn.lock`); 100 Dependabot alerts (58 crit/high), 1 CodeQL alert, 6 open PRs. |
| `CNN` | Python ML (`requirements.txt`, `src/`, `scripts/`, MNIST dataset) | None / None | No `tests/` dir | Clean alerts; avoid downloading heavy datasets during CI. |
| `Tuhin-SnapD.github.io` | Vite + Phaser.js (`package.json`, `package-lock.json`) | `.github/workflows/deploy.yml` / None | No test script | `deploy.yml` passing, but uses EOL Node 18; 16 Dependabot alerts (6 high), 5 open PRs. |
| `Tuhin-SnapD` | Profile `README.md` only | None / None | N/A | Exempt from CI/Dependabot. |

## 2. Phase 11 — Cost & Resource Optimization Analysis

All 17 eligible repositories are **public**, where standard `ubuntu-latest` GitHub-hosted runners receive unlimited minutes on public repositories; however, optimizing consumption remains critical for fast feedback and staying well under the **2,000 min/month** free-tier private baseline:

- **Single-version LTS defaults instead of broad matrices:** Defaults (`Python 3.12`, `Node 20`, `Go from go.mod`, `Rust stable`) run ~1–3 min per push instead of 3×–4× matrix expansion.
- **Built-in dependency caching:** `setup-python` (`cache: pip`), `setup-node` (`cache: npm|pnpm|yarn`), `setup-go` (`cache: true`), `Swatinem/rust-cache@v2`, and Docker GHA layer cache (`type=gha`) reduce repeat runtimes by ~50–70%.
- **Concurrency cancellation:** `cancel-in-progress: true` on all PR/push workflows immediately aborts superseded commits.
- **Staggered weekly crons:** Tier 1 (`Mon 02:15 UTC`), Tier 2 (`Wed 03:15 UTC`), Tier 3 (`Fri 04:15 UTC`), and central audit (`Mon 02:30 UTC`) / dashboard (`Wed 03:00 UTC`) eliminate Monday 00:00 UTC queue spikes.
- **Short artifact retention:** `retention-days: 7` on audit artifacts prevents storage bloat.
- **Estimated weekly scheduled footprint:** ~17 repos × ~2.5 min avg = **~42.5 runner-minutes/week (~170 min/month)** across scheduled runs—<9% of a 2,000-minute private-tier budget even if repositories were private.
