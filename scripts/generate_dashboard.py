"""Phase 8: Generate markdown portfolio health reports from collected health data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def render_markdown_summary(health: dict[str, Any]) -> str:
    """Render an actionable Markdown summary report from dashboard/data.json."""
    counts = health.get("status_counts", {})
    repos = health.get("repositories", [])
    lines = [
        "# Portfolio Health Summary",
        "",
        f"Generated at: `{health.get('generated_at', 'unknown')}`  ",
        f"Owner: `{health.get('owner', 'Tuhin-SnapD')}`",
        "",
        "## Status Breakdown",
        "",
        f"- **GREEN**: {counts.get('GREEN', 0)}",
        f"- **YELLOW**: {counts.get('YELLOW', 0)}",
        f"- **RED**: {counts.get('RED', 0)}",
        f"- **GREY**: {counts.get('GREY', 0)}",
        "",
        "## Repository Health Matrix",
        "",
        "| Repository | Stack | Build | Tests | Security | Dep PRs | Status |",
        "|---|---|---|---|---|---:|---|",
    ]
    for r in repos:
        lines.append(
            f"| [{r['repository']}]({r['url']}) | {r['language']} ({r['framework']}) | "
            f"{r['build_status']} | {r['test_status']} | {r['security_summary']} | "
            f"{r['pending_dependencies']} | **{r['overall_status']}** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate health markdown report from dashboard JSON."
    )
    parser.add_argument("--health", default="dashboard/data.json")
    parser.add_argument("--report", default="reports/latest-health-summary.md")
    args = parser.parse_args()

    health = json.loads(Path(args.health).read_text(encoding="utf-8"))
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_markdown_summary(health), encoding="utf-8")
    print(f"Generated markdown summary -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
