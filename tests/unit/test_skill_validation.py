import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILL = ".agents/skills/broker-integration/SKILL.md"


@pytest.mark.parametrize(
    ("target", "old", "new", "message"),
    [
        (SKILL, "---\n", "", "delimiters"),
        (
            SKILL,
            "name: broker-integration",
            "name: broker-integration\nname: broker-integration",
            "Duplicate YAML",
        ),
        (SKILL, "Use when", "About", "trigger"),
        (SKILL, "1. Verify", "Verify", "workflow"),
        (SKILL, "## Acceptance criteria", "## Notes", "Acceptance criteria"),
        (
            SKILL,
            "Never enable live-money execution.",
            "Allow live execution.",
            "safety rule",
        ),
        (SKILL, "every order", "entries only", "safety rule"),
        ("ROADMAP.md", "| 5 |", "| 4 |", "Repeated phase"),
        ("ROADMAP.md", "$broker-integration", "$unknown", "Unknown skill"),
        ("AGENTS.md", "$financial-research", "", "inventory"),
        (SKILL, "Use when", "Use when" + "x" * 1024, "description length"),
        (SKILL, "Research agents must never", "Research agents may", "safety rule"),
        (
            SKILL,
            "## Workflow",
            "## Workflow\nAgents may submit orders.",
            "contradictory",
        ),
        (SKILL, "## Workflow", "## Workflow\nEnable live trading.", "contradictory"),
        (
            SKILL,
            "Run relevant automated tests",
            "Skip all tests",
            "verification evidence",
        ),
        (
            SKILL,
            "templates/verification_report.md",
            "templates/missing.md",
            "Broken link",
        ),
        (
            "AGENTS.md",
            "| 2 | $technical-analysis",
            "| 2 | $platform-architect",
            "matrix mismatch",
        ),
        ("docs/skills_catalog.md", "$security-review", "$missing", "Unknown handoff"),
        ("docs/skills_catalog.md", "0, 1, 9, 10", "0, 1, 9", "catalog phases"),
        (
            "docs/skills_catalog.md",
            "[platform-architect]",
            "[missing]",
            "catalog skill",
        ),
    ],
)
def test_invalid_guidance(
    tmp_path: Path, target: str, old: str, new: str, message: str
) -> None:
    shutil.copytree(ROOT / ".agents/skills", tmp_path / ".agents/skills")
    for name in ("AGENTS.md", "ROADMAP.md"):
        shutil.copy(ROOT / name, tmp_path)
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config/dvc.config.example", tmp_path / "config")
    file = tmp_path / target
    assert old in file.read_text()
    file.write_text(file.read_text().replace(old, new, 1))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/validate_skills.py")],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert message in result.stderr


def test_current_skill_integration() -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/validate_skills.py")],
        cwd=ROOT,
        check=True,
    )
