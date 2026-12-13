"""Phase 2 & 7: Technology stack, package manager, workflow, and hygiene detection."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
    "target",
}

SECRET_PATTERNS = [
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub Token", re.compile(r"gh[pousr]_[A-Za-z0-9_]{30,}")),
    ("Private Key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
]


def read_text_smart(path: Path) -> tuple[str, str]:
    """Read text file handling UTF-8 and UTF-16 BOMs without failing."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    return raw.decode("utf-8", errors="replace"), "utf-8"


def load_rules(rules_path: Path) -> dict[str, Any]:
    """Load stack-detection-rules.json."""
    return json.loads(rules_path.read_text(encoding="utf-8"))


def _detect_node_stack(pkg_path: Path, repo_dir: Path) -> dict[str, Any]:
    """Inspect package.json to classify React/Next/Angular/Node and lockfile."""
    text, _ = read_text_smart(pkg_path)
    rel_dir = pkg_path.parent.relative_to(repo_dir).as_posix()
    try:
        pkg = json.loads(text)
    except json.JSONDecodeError:
        return {"stack": "node", "working_directory": rel_dir, "package_manager": "npm"}

    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    if "@angular/core" in deps or (pkg_path.parent / "angular.json").exists():
        stack = "angular"
    elif any(k in deps for k in ("react", "next", "react-scripts")):
        stack = "react"
    else:
        stack = "node"

    if (pkg_path.parent / "pnpm-lock.yaml").exists():
        pm = "pnpm"
    elif (pkg_path.parent / "yarn.lock").exists() and not (
        pkg_path.parent / "package-lock.json"
    ).exists():
        pm = "yarn"
    else:
        pm = "npm"

    scripts = pkg.get("scripts", {})
    return {
        "stack": stack,
        "working_directory": rel_dir,
        "package_manager": pm,
        "has_dual_lockfile": (pkg_path.parent / "package-lock.json").exists()
        and (pkg_path.parent / "yarn.lock").exists(),
        "has_tests": bool(scripts.get("test") and "no test specified" not in scripts["test"]),
        "has_build": "build" in scripts,
        "has_lint": "lint" in scripts,
    }


def _detect_python_unit(directory: Path, repo_dir: Path) -> dict[str, Any] | None:
    """Inspect a directory for Python/Django/FastAPI manifests."""
    rel_dir = directory.relative_to(repo_dir).as_posix()
    manifests = [
        name
        for name in ("pyproject.toml", "requirements.txt", "setup.py", "Pipfile")
        if (directory / name).exists()
    ]
    has_manage = (directory / "manage.py").exists()
    if not manifests and not has_manage:
        return None

    combined_text = ""
    utf16_files: list[str] = []
    for name in manifests:
        txt, enc = read_text_smart(directory / name)
        combined_text += "\n" + txt
        if enc == "utf-16":
            utf16_files.append((directory / name).relative_to(repo_dir).as_posix())

    lowered = combined_text.lower()
    if has_manage or "django" in lowered:
        stack = "django"
    elif "fastapi" in lowered:
        stack = "fastapi"
    else:
        stack = "python"

    # Skip stub backend/package.json-only wrappers handled separately
    return {
        "stack": stack,
        "working_directory": rel_dir,
        "package_manager": "pip",
        "manifests": [(directory / m).relative_to(repo_dir).as_posix() for m in manifests],
        "utf16_manifests": utf16_files,
        "pinned_python": (directory / ".python-version").read_text(encoding="utf-8").strip()
        if (directory / ".python-version").exists()
        else None,
    }


def inspect_repository(repo_dir: Path) -> dict[str, Any]:
    """Perform full deterministic stack, tooling, and hygiene inspection of a local repo."""
    if not repo_dir.is_dir():
        raise FileNotFoundError(f"Repository directory not found: {repo_dir}")

    all_files: list[Path] = []
    for item in repo_dir.rglob("*"):
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        if item.is_file():
            all_files.append(item)

    rel_paths = [p.relative_to(repo_dir).as_posix() for p in all_files]
    workflows = sorted(
        r for r in rel_paths if r.startswith(".github/workflows/") and r.endswith((".yml", ".yaml"))
    )
    dependabot = sorted(
        r for r in rel_paths if r in {".github/dependabot.yml", ".github/dependabot.yaml"}
    )
    dockerfiles = sorted(r for r in rel_paths if Path(r).name.startswith("Dockerfile"))
    tf_dirs = sorted({Path(r).parent.as_posix() for r in rel_paths if r.endswith(".tf")})
    ansible_playbooks = sorted(
        r for r in rel_paths if "ansible" in r and r.endswith((".yml", ".yaml")) and "playbook" in r
    )
    has_tests = any(
        Path(r).name.startswith("test_")
        or Path(r).name.endswith(("_test.go", ".test.ts", ".test.js"))
        or "/tests/" in f"/{r}"
        or "/test/" in f"/{r}"
        for r in rel_paths
    )

    units: list[dict[str, Any]] = []
    seen_dirs: set[Path] = set()

    # Check root and immediate/nested manifest directories
    for p in sorted(all_files):
        parent = p.parent
        if p.name == "go.mod":
            units.append(
                {
                    "stack": "go",
                    "working_directory": parent.relative_to(repo_dir).as_posix(),
                    "package_manager": "gomod",
                }
            )
        elif p.name == "Cargo.toml":
            # Only root workspace Cargo.toml rather than every workspace member crate
            text, _ = read_text_smart(p)
            if "[workspace]" in text or parent == repo_dir:
                units.append(
                    {
                        "stack": "rust",
                        "working_directory": parent.relative_to(repo_dir).as_posix(),
                        "package_manager": "cargo",
                    }
                )
        elif p.name in {"pom.xml", "build.gradle", "build.gradle.kts"} and parent == repo_dir:
            units.append(
                {
                    "stack": "java",
                    "working_directory": ".",
                    "package_manager": "maven" if p.name == "pom.xml" else "gradle",
                }
            )
        elif p.name == "composer.json" and parent == repo_dir:
            units.append(
                {
                    "stack": "php",
                    "working_directory": ".",
                    "package_manager": "composer",
                }
            )
        elif p.name == "package.json":
            # Ignore Todos-List backend/package.json stub that just runs python app.py
            text, _ = read_text_smart(p)
            if '"main": "app.py"' in text and (parent / "requirements.txt").exists():
                continue
            units.append(_detect_node_stack(p, repo_dir))
        elif (
            p.name in {"pyproject.toml", "requirements.txt", "manage.py", "setup.py"}
            and parent not in seen_dirs
        ):
            seen_dirs.add(parent)
            # Avoid duplicate python unit when pyproject.toml is at root
            unit = _detect_python_unit(parent, repo_dir)
            if unit:
                units.append(unit)

    if dockerfiles:
        for df in dockerfiles:
            units.append(
                {
                    "stack": "docker",
                    "working_directory": Path(df).parent.as_posix(),
                    "dockerfile": df,
                    "package_manager": "docker",
                }
            )

    if tf_dirs or ansible_playbooks:
        units.append(
            {
                "stack": "iac",
                "working_directory": ".",
                "terraform_dirs": tf_dirs,
                "ansible_playbook": ansible_playbooks[0] if ansible_playbooks else "",
                "package_manager": "terraform" if tf_dirs else None,
            }
        )

    # Hygiene checks: UTF-16 manifests, outdated actions, secret patterns (location only)
    outdated_actions: list[str] = []
    for wf in workflows:
        wf_text, _ = read_text_smart(repo_dir / wf)
        for used in re.findall(r"uses:\s*([^\s#]+)", wf_text):
            if any(
                used.startswith(prefix)
                for prefix in (
                    "actions/checkout@v2",
                    "actions/checkout@v3",
                    "actions/setup-python@v3",
                    "actions/setup-python@v4",
                    "actions/setup-node@v3",
                    "hashicorp/setup-terraform@v1",
                    "hashicorp/setup-terraform@v2",
                    "aws-actions/configure-aws-credentials@v1",
                    "aws-actions/configure-aws-credentials@v2",
                    "google-github-actions/auth@v1",
                )
            ):
                outdated_actions.append(f"{wf}: {used}")

    secret_findings: list[dict[str, str]] = []
    for p in all_files:
        if p.stat().st_size > 300_000 or p.suffix.lower() in {
            ".png",
            ".jpg",
            ".ico",
            ".pdf",
            ".lock",
        }:
            continue
        txt, _ = read_text_smart(p)
        for label, pat in SECRET_PATTERNS:
            match = pat.search(txt)
            if match:
                token_preview = match.group(0)
                is_example = "EXAMPLE" in token_preview
                secret_findings.append(
                    {
                        "file": p.relative_to(repo_dir).as_posix(),
                        "type": label,
                        "example_placeholder": is_example,
                    }
                )

    stacks_ordered = list(dict.fromkeys(u["stack"] for u in units))
    ecosystems = list(
        dict.fromkeys(u["package_manager"] for u in units if u.get("package_manager"))
    )

    return {
        "repository": repo_dir.name,
        "stacks": stacks_ordered or (["docs-only"] if rel_paths == ["README.md"] else ["unknown"]),
        "units": units,
        "ecosystems": ecosystems,
        "existing_workflows": workflows,
        "existing_dependabot": dependabot,
        "dockerfiles": dockerfiles,
        "has_tests": has_tests,
        "outdated_actions": outdated_actions,
        "secret_findings": secret_findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Detect stack and CI/Dependabot configuration needs."
    )
    parser.add_argument("path", help="Local path to repository clone")
    args = parser.parse_args()
    result = inspect_repository(Path(args.path))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
