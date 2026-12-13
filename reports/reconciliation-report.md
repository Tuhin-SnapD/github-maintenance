# Phase 1 — Repository Reconciliation Report

**GitHub Account:** [`Tuhin-SnapD`](https://github.com/Tuhin-SnapD)  
**Reconciliation Date:** 2026-12-13  
**Control Plane Target:** `Tuhin-SnapD/github-maintenance` (verified HTTP `404` before creation)

## 1. Count Reconciliation (59 vs 60 vs 61 vs 64 vs 65)

| Source / Query | Count | Explanation |
|---|---:|---|
| GitHub `/user` `public_repos` / public owner query | **59** | 59 public owned repositories (39 archived + 20 active). |
| Authenticated `/user/repos?affiliation=owner` | **60** | 59 public owned + **1 private archived repository** (`Tuhin-SnapD/yt_shorts_maker`, created `2026-12-02`). |
| Authenticated `/user/repos?affiliation=owner,collaborator,organization_member` | **61** | 60 owned + **1 collaborator repository** (`ShubhGar/Sensei`, excluded because owner is `ShubhGar`). |
| Previous authenticated owner inventory | **64** | 59 public owned + 5 repositories that are no longer present (`404`). |
| GitHub Mobile display | **65** | 60 owned (including private `yt_shorts_maker`) + the 5 previously present repositories (or 64 + 1 collaborator `ShubhGar/Sensei`). |

## 2. Investigation of the 5 Absent Repositories

All five repositories returned **HTTP 404** when queried under `Tuhin-SnapD/<repo>` and are absent from `/user/repos`:

| Repository | API Status (`Tuhin-SnapD/<repo>`) | Evidence Found |
|---|---|---|
| `freeCodeCamp` | `404 Not Found` | Closed PR authored by `Tuhin-SnapD` against `freeCodeCamp/freeCodeCamp` — former contribution fork. |
| `mealie` | `404 Not Found` | Closed PR authored by `Tuhin-SnapD` against `mealie-recipes/mealie` — former contribution fork. |
| `pandas` | `404 Not Found` | Closed PR authored by `Tuhin-SnapD` against `pandas-dev/pandas` — former contribution fork. |
| `torchmetrics` | `404 Not Found` | Not in owned/collaborator repos; consistent with cleaned-up upstream fork. |
| `dei-klien-inventory-manager` | `404 Not Found` | Not in `Tuhin-SnapD`, `ShubhGar`, or public GitHub repository search; removed, renamed, or access revoked. |

## 3. Classification of Active Owned Repositories (20 Total)

### Excluded Active Forks (2)
- `Tuhin-SnapD/airflow` (`fork=true`, upstream PR open on `apache/airflow`) — **Excluded**
- `Tuhin-SnapD/confluent-kafka-python` (`fork=true`, upstream PR open on `confluentinc/confluent-kafka-python`) — **Excluded**

### Excluded Collaborator Repository (1)
- `ShubhGar/Sensei` (`owner=ShubhGar`) — **Excluded**

### Exempt Profile Repository (1)
- `Tuhin-SnapD/Tuhin-SnapD` (`README.md` only; no buildable code) — **Exempt from code CI/Dependabot**

### Maintenance-Eligible Original Active Repositories (17)
1. `CNN`
2. `codemind`
3. `GoProxy`
4. `Lead-Management-System`
5. `MeetingMind`
6. `NewsMelt-Advance-News-Finder`
7. `One-Click-Multi-Cloud-Provisioner`
8. `paisa-rs`
9. `Portfolio`
10. `PricePilot-Intelligent-Pricing-Dashboard`
11. `Real-Time-Stock-Trading-Simulator`
12. `reconai`
13. `Self-Healing-Kubernetes-Monitor`
14. `shardx`
15. `Todos-List`
16. `Traceveil`
17. `Tuhin-SnapD.github.io`

### Archived Repositories (40 Total: 39 Public + 1 Private `yt_shorts_maker`)
All 40 archived repositories remain recorded in `configs/repository-inventory.json` with `maintenance_eligible: false`.
