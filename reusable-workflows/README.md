# Reusable Workflows Catalog

GitHub Actions requires reusable (`workflow_call`) workflows invoked across repositories to live directly inside `.github/workflows/` of the source repository (`Tuhin-SnapD/github-maintenance/.github/workflows/<workflow>.yml@main`).

This directory holds the machine-readable catalog (`catalog.json`) and usage documentation for all 13 centralized reusable workflows.

## Available Workflows

| Stack | Workflow Path | Purpose |
|---|---|---|
| Python | `.github/workflows/reusable-python-ci.yml` | Setup Python (with pip cache & UTF-16 BOM handling), Ruff lint, `compileall`, `pytest` |
| Django | `.github/workflows/reusable-django-ci.yml` | Setup Python, install requirements, Ruff lint, `manage.py check`, `manage.py test` |
| FastAPI | `.github/workflows/reusable-fastapi-ci.yml` | Setup Python, install `pyproject.toml`/requirements, Ruff lint, `compileall`, `pytest` |
| Node.js | `.github/workflows/reusable-node-ci.yml` | Setup Node + npm/pnpm/yarn cache, lint, test, build |
| React / Next.js | `.github/workflows/reusable-react-ci.yml` | Setup Node + npm/pnpm/yarn cache, TypeScript `tsc --noEmit`, lint, test, build |
| Angular | `.github/workflows/reusable-angular-ci.yml` | Setup Node + npm cache, lint, headless test, `ng build` |
| Go | `.github/workflows/reusable-go-ci.yml` | Setup Go from `go.mod`, `go mod verify`, `go vet`, `go test -race`, `go build` |
| Rust | `.github/workflows/reusable-rust-ci.yml` | Setup Rust (`rustfmt`, `clippy`), Cargo cache, `fmt --check`, `clippy`, `cargo test`, `cargo check` |
| Java | `.github/workflows/reusable-java-ci.yml` | Setup JDK 21 (Temurin), Maven/Gradle wrapper verify/check/build |
| PHP | `.github/workflows/reusable-php-ci.yml` | Setup PHP 8.3 + Composer validate/install, PHPUnit/composer test |
| Docker | `.github/workflows/reusable-docker-ci.yml` | Buildx validation build (`push: false`) + Trivy CRITICAL/HIGH image scan |
| IaC | `.github/workflows/reusable-iac-ci.yml` | Terraform `fmt`/`init`/`validate` + Ansible `ansible-playbook --syntax-check` |
| Security | `.github/workflows/reusable-security-scan.yml` | CodeQL analysis + Trivy filesystem/misconfig/secret SARIF upload |
