"""Adapt repository-only links for the standalone documentation site."""

import re
from typing import Any


def on_page_markdown(markdown: str, **kwargs: Any) -> str:
    """Show local skill paths without publishing private instruction files.

    Parameters
    ----------
    markdown : str
        Original Markdown with repository-relative skill links.
    **kwargs : Any
        Page, file collection and configuration supplied by MkDocs.

    Returns
    -------
    str
        Markdown with skill names and their checkout paths as tooltips.
    """
    marker = "<!-- trading-cli-reference -->"
    if marker in markdown:
        markdown = markdown.replace(marker, cli_reference())
    return re.sub(
        r"\[([a-z-]+)\]\(\.\./(\.agents/skills/\1/SKILL\.md)\)",
        r'<abbr title="\2">\1</abbr>',
        markdown,
    )


def cli_reference() -> str:
    """Render command paths and their local parameters without invoking callbacks.

    Returns
    -------
    str
        Markdown with argument order, option names and defaults from Typer.
    """
    from typer.main import get_command

    from trading_platform.cli import app

    def render(command: Any, path: str, depth: int) -> list[str]:
        """List parameters at their owning level, including registered aliases."""
        lines = ["#" * depth + " `" + path + "`", ""]
        if command.help:
            lines.extend([command.help.splitlines()[0], ""])
        for param in command.params:
            names = " / ".join(f"`{opt}`" for opt in param.opts + param.secondary_opts)
            detail = "required argument" if param.required else "optional"
            if param.default is not None:
                detail = f"default `{param.default}`"
            lines.append(f"- {names} — {detail}")
        lines.append("")
        for name, child in getattr(command, "commands", {}).items():
            lines.extend(render(child, f"{path} {name}", depth + 1))
        return lines

    return "\n".join(render(get_command(app), "trading", 3))
