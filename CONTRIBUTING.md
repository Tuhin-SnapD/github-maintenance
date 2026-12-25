# Contributing

This is a personal tool for one GitHub account, but the workflows and scripts are ordinary Python and YAML, and issues are open for anything listed in the tracker. The useful contributions here are fixes with a test, not features.

## Getting set up

```bash
git clone https://github.com/Tuhin-SnapD/github-maintenance.git
cd github-maintenance
pip install -r requirements.txt   # PyYAML, pytest, ruff
ruff check scripts tests
pytest tests -q
```

Python 3.11 or newer. The scripts read the GitHub token from `GH_TOKEN` or `GITHUB_TOKEN`; without one they still run, but every API call answers 401 and the collectors will refuse to write.

## What a change needs

1. **A test that fails before it and passes after.** `tests/test_platform.py` is the only test file and covers pure functions plus structural checks (the reusable workflow catalog, the publish guard). A new behaviour needs a case there; a new workflow needs a structural assertion.
2. **`ruff check scripts tests` clean.** The config in `pyproject.toml` selects `E, F, I, UP, B` at 100 columns.
3. **No new secrets.** Tokens come from `GH_TOKEN` or `secrets.*`. Nothing prints a token, and nothing logs a response body that could carry one.
4. **Failures must be loud.** Every collector and notifier in this repository is expected to exit non-zero rather than write a plausible-looking but wrong file, or report success on a write that did not land. If you touch `collect_health.py`, `notify_alerts.py` or `discover_repositories.py`, keep that property and add the test for it.

## Workflows

- Reusable pipelines live in `.github/workflows/reusable-*.yml`, must declare `on: workflow_call` and a `permissions:` block, and must be listed in `reusable-workflows/catalog.json` — a test asserts both.
- The scheduled workflows use the built-in `GITHUB_TOKEN` wherever they can, so a personal access token expiry cannot silence them.
- Never add `continue-on-error: true` to a step that produces data another step publishes.

## Pull requests

- One concern per pull request, with the reason in the body and the verification you actually ran.
- Squash merges only.
- If your change alters what the dashboard publishes, say so in the body: repository counts and status counts are the point of the page, and a silent change there is a bug even when the code is right.

## Reporting a problem

Open an issue with the file and function, what happens now, what you expected, and the command or run that shows it. Run links (`https://github.com/Tuhin-SnapD/github-maintenance/actions/runs/<id>`) are the most useful evidence for anything workflow-related.
