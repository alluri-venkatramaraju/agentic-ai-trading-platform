"""Check structural invariants. Domain meaning still requires human review."""

import re
from pathlib import Path

import yaml

POLICY = (
    "Research agents must never access brokerage credentials, submit or cancel orders, or modify risk limits.",
    "Paper trading and offline simulation only. Never enable live-money execution.",
    "Reject live brokerage endpoints and live credentials. Require independent risk validation for every order. Never give agents order access.",
    "Do not access external accounts, provision paid resources, commit, push, deploy or submit paper orders without explicit approval for that action.",
)
NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"


def require(ok: bool, reason: str) -> None:
    """Raise a validation error for a failed repository invariant.

    Parameters
    ----------
    ok : bool
        Condition that must hold for validation to continue.
    reason : str
        Diagnostic to report if the condition fails.
    """
    if not ok:
        raise ValueError(reason)


def links(path: Path, text: str) -> None:
    """Check that relative Markdown file targets exist.

    Parameters
    ----------
    path : Path
        Source file whose parent resolves relative references.
    text : str
        Markdown content whose local file references are checked.
    """
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if "://" not in target and not target.startswith("#"):
            require(
                (path.parent / target.split("#")[0]).is_file(),
                f"Broken link in {path}: {target}",
            )


def validate(path: Path) -> None:
    """Check one skill against metadata, workflow and safety requirements.

    Check the skill directory name, front matter, required sections, safety
    clauses and local file links.

    Parameters
    ----------
    path : Path
        Local file to read.
    """
    match = re.fullmatch(r"---\n(.+?)\n---\n(.+)", path.read_text(), re.DOTALL)
    if match is None:
        raise ValueError("Missing front matter delimiters")
    header, body = match.groups()
    node = yaml.compose(header, Loader=yaml.SafeLoader)
    meta = yaml.safe_load(header)
    if not isinstance(node, yaml.MappingNode) or not isinstance(meta, dict):
        raise TypeError("Expected a YAML mapping")
    require(len(node.value) == len(meta), "Duplicate YAML keys")
    require(meta.get("name") == path.parent.name, "Name differs from directory")
    require(
        len(path.parent.name) <= 64 and bool(re.fullmatch(NAME, path.parent.name)),
        "Invalid skill name",
    )
    desc = meta.get("description")
    require(
        isinstance(desc, str) and 1 <= len(desc) <= 1024, "Invalid description length"
    )
    require(
        isinstance(desc, str)
        and desc.startswith("Use when ")
        and len(desc.split()) > 4,
        "Missing invocation trigger",
    )
    parts = re.split(r"^## (.+)$", body, flags=re.MULTILINE)
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    require(len(sections) == len(parts[1::2]), "Duplicate section")
    for title in (
        "Before starting",
        "Workflow",
        "Constraints",
        "Acceptance criteria",
        "Verification and deliverables",
    ):
        require(bool(sections.get(title, "").strip()), f"Missing {title}")
    require("Required inputs include " in sections["Before starting"], "Missing inputs")
    steps = re.findall(r"^(\d+)\. \S", sections["Workflow"], re.MULTILINE)
    require(
        len(steps) >= 2 and list(map(int, steps)) == list(range(1, len(steps) + 1)),
        "Invalid workflow",
    )
    links(path, body)
    evidence = sections["Verification and deliverables"]
    require(
        all(
            token in evidence
            for token in (
                "Expected output:",
                "automated tests",
                "actual results",
                "skipped or blocked",
                "verification_report.md",
            )
        ),
        "Missing verification evidence",
    )
    for rule in POLICY:
        require(
            "- " + rule in sections["Constraints"].splitlines(),
            f"Missing safety rule {rule}",
        )

    # Catch common direct overrides even if the required policy is still present.
    override = re.search(
        r"^(?:[-*] |\d+\. )?(?:(?:allow|enable|permit) live(?:-money)? (?:trading|execution)|(?:research )?agents (?:can|may|must) (?:submit|cancel|modify risk|access brokerage))\b",
        body,
        re.IGNORECASE | re.MULTILINE,
    )
    require(override is None, "Explicit contradictory safety instruction")


def matrix(path: Path, expected: set[str]) -> dict[int, list[str]]:
    """Parse the phase table and verify complete skill coverage.

    Parameters
    ----------
    path : Path
        Local file to read.
    expected : set[str]
        Registered skill names from the project instructions.

    Returns
    -------
    dict[int, list[str]]
        Phase numbers mapped to ordered skill names with the lead first.
    """
    phases: dict[int, list[str]] = {}
    roadmap = path.name == "ROADMAP.md"
    for line in path.read_text().splitlines():
        if not re.match(r"^\|\s*\d+\s*\|", line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        require(
            len(cells) == (6 if roadmap else 3) and all(cells), f"Incomplete row {line}"
        )
        phase = int(cells[0])
        lead, support = cells[2:4] if roadmap else cells[1:3]
        require(phase not in phases, f"Repeated phase {phase}")
        names = [lead, *support.split()]
        require(
            len(names) == len(set(names)) and "$testing-engineer" in names,
            f"Invalid routing for phase {phase}",
        )
        for name in names:
            require(
                name.startswith("$") and name[1:] in expected, f"Unknown skill {name}"
            )
        phases[phase] = names
    require(set(phases) == set(range(11)), "Expected phases 0 through 10")
    require(
        {n[1:] for names in phases.values() for n in names} == expected,
        "Missing phase assignments",
    )
    return phases


def catalog(expected: set[str], phases: dict[int, list[str]]) -> None:
    """Cross-check catalog references and phase membership.

    Parameters
    ----------
    expected : set[str]
        Registered skill names from the project instructions.
    phases : dict[int, list[str]]
        Validated mapping of phase numbers to lead and supporting skills.
    """
    path = Path("docs/skills_catalog.md")
    text = path.read_text()
    links(path, text)
    seen: set[str] = set()
    for line in text.splitlines():
        if not line.startswith("| ["):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        require(len(cells) == 6 and all(cells), "Incomplete catalog entry")
        name = cells[0].split("]")[0][1:]
        require(
            name in expected
            and name not in seen
            and cells[0] == f"[{name}](../.agents/skills/{name}/SKILL.md)",
            f"Invalid catalog skill {name}",
        )
        seen.add(name)
        for dep in cells[4].split():
            require(
                dep.startswith("$") and dep[1:] in expected - {name},
                f"Unknown handoff {dep}",
            )
        assigned = sorted(i for i, skills in phases.items() if "$" + name in skills)
        require(
            [int(x) for x in cells[5].split(",")] == assigned,
            f"Incorrect catalog phases for {name}",
        )
    require(seen == expected, "Incomplete catalog inventory")


def main() -> None:
    """Validate the complete repository skill inventory and routing tables.

    Read the project instructions, validate each registered skill and compare
    the roadmap, invocation matrix and catalog. Exit with an error on the
    first mismatch.
    """
    triggers = (
        Path("AGENTS.md")
        .read_text()
        .partition("## Mandatory skill usage")[2]
        .partition("\n## ")[0]
    )
    routes = re.findall(rf"^- .+: \$({NAME})$", triggers, re.MULTILINE)
    expected = set(routes)
    root = Path(".agents/skills")
    if (
        len(routes) != 18
        or len(expected) != 18
        or {p.name for p in root.iterdir() if p.is_dir()} != expected
    ):
        raise SystemExit("Skill inventory differs from AGENTS.md")
    for name in sorted(expected):
        try:
            validate(root / name / "SKILL.md")
        except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
            raise SystemExit(f"{name}: {exc}") from exc
    try:
        phases = matrix(Path("ROADMAP.md"), expected)
        require(matrix(Path("AGENTS.md"), expected) == phases, "Phase matrix mismatch")
        catalog(expected, phases)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
    print("Validated 18 skills, required safety clauses and 11 phase assignments")


if __name__ == "__main__":
    main()
