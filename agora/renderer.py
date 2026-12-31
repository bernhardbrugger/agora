"""Rich terminal output for debates."""

from __future__ import annotations

import sys
from contextlib import contextmanager, nullcontext, redirect_stdout
from typing import Iterator, Optional

import click
from rich.console import Console
from rich.markup import escape
from rich.live import Live
from rich.panel import Panel
from rich.markdown import Markdown
from rich.rule import Rule
from rich.table import Table

console = Console()
_paths_only = False


@contextmanager
def paths_only() -> Iterator[None]:
    """``--quiet``: stdout gets the path of every saved file and nothing else, alerts go to stderr."""
    global console, _paths_only
    before = console, _paths_only
    console, _paths_only = Console(quiet=True), True
    try:
        yield
    finally:
        console, _paths_only = before


@contextmanager
def silenced() -> Iterator[None]:
    """Print nothing at all, not even a path, for debates whose files are only steps to another one."""
    global console, _paths_only
    before = console, _paths_only
    console, _paths_only = Console(quiet=True), False
    try:
        yield
    finally:
        console, _paths_only = before


def alert(message: str, **options) -> None:
    """Print an error, a warning or a question's reason: like any output, but on stderr when stdout is for paths."""
    (Console(stderr=True) if _paths_only else console).print(message, **options)


def confirm(question: str) -> bool:
    """Ask yes or no, on the same stream as ``alert``."""
    # click 8.1 (the newest for Python 3.9) prints a space to stdout even with err=True
    with redirect_stdout(sys.stderr) if _paths_only else nullcontext():
        return click.confirm(question, err=_paths_only)


# ── Phase metadata ────────────────────────────────────────────────────────────

_PHASE_LABELS: dict[str, str] = {
    "opening": "🎤 Opening Statement",
    "rebuttal": "⚔️  Rebuttal",
    "cross_examination": "🔍 Cross-Examination",
    "closing": "🏁 Closing Argument",
}

_PHASE_COLORS: dict[str, str] = {
    "opening": "bright_blue",
    "rebuttal": "bright_red",
    "cross_examination": "bright_yellow",
    "closing": "bright_green",
}


# ── Header ────────────────────────────────────────────────────────────────────

def print_header(
    topic: str,
    agent_names: list[str],
    rounds: int,
    model: str = "sonnet",
) -> None:
    """Print the debate header with structured metadata."""
    console.print()
    console.print(Rule(
        "[bold]🏛️  AGORA[/bold] — Structured Multi-Agent Debate",
        style="bright_blue",
    ))
    console.print()

    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold dim", justify="right")
    grid.add_column()
    grid.add_row("Topic", f"[bold]{escape(topic)}[/bold]")
    grid.add_row("Participants", escape(", ".join(agent_names)))
    grid.add_row("Rounds", str(rounds))
    grid.add_row("Model", escape(model))
    console.print(grid)

    console.print()
    console.print(Rule(style="bright_blue"))
    console.print()


def print_disclaimer(format_name: str, disclaimer: str) -> None:
    """Print a format's name and disclaimer before the first round."""
    console.print(f"[bold]Format:[/bold] {escape(format_name)}")
    console.print(f"[bold yellow]Disclaimer:[/bold yellow] {escape(disclaimer)}")
    console.print()


# ── Round / phase headers ─────────────────────────────────────────────────────

def print_round_header(round_num: int, total_rounds: int, phase: str = "rebuttal") -> None:
    """Print a round separator that includes the current debate phase."""
    label = _PHASE_LABELS.get(phase, phase.upper())
    color = _PHASE_COLORS.get(phase, "dim")
    console.print()
    console.print(Rule(
        f"[bold]Round {round_num} of {total_rounds}[/bold]  ·  [{color}]{label}[/{color}]",
        style="dim",
    ))
    console.print()


# ── Agent responses ───────────────────────────────────────────────────────────

def _agent_panel_title(agent_name: str, phase: str) -> str:
    label = _PHASE_LABELS.get(phase, "")
    title = f"[bold]{escape(agent_name)}[/bold]"
    if label:
        title += f"  [dim]{label}[/dim]"
    return title


def print_agent_response(
    agent_name: str,
    text: str,
    color: str = "white",
    phase: str = "",
) -> None:
    """Print an agent's response in a styled panel."""
    console.print(Panel(
        Markdown(text),
        title=_agent_panel_title(agent_name, phase),
        border_style=color,
        padding=(1, 2),
    ))


def print_agent_response_stream(
    agent,
    topic: str,
    round_num: int,
    total_rounds: int,
    history: list[dict],
    phase: str = "rebuttal",
    moderator_prompt: Optional[str] = None,
) -> str:
    """
    Stream an agent's response with a live-updating panel.
    Returns the full collected text.
    """
    collected: list[str] = []
    title = _agent_panel_title(agent.name, phase)

    try:
        with Live(
            Panel(
                "[dim]composing...[/dim]",
                title=title,
                border_style=agent.color,
                padding=(1, 2),
            ),
            console=console,
            refresh_per_second=10,
        ) as live:
            for chunk in agent.respond_stream(
                topic, round_num, total_rounds, history, phase, moderator_prompt
            ):
                collected.append(chunk)
                live.update(Panel(
                    Markdown("".join(collected)),
                    title=title,
                    border_style=agent.color,
                    padding=(1, 2),
                ))
    except KeyboardInterrupt:
        alert("\n  [dim]Debate interrupted.[/dim]")
        raise SystemExit(0)
    except Exception as exc:
        etype = type(exc).__name__
        emsg = str(exc)
        if "AuthenticationError" in etype or "401" in emsg:
            alert(
                "  [bold red]Error:[/bold red] Invalid API key. "
                "Check your ANTHROPIC_API_KEY."
            )
            raise SystemExit(1)
        elif "NotFoundError" in etype or "could not resolve" in emsg.lower():
            alert(
                "  [bold yellow]Warning:[/bold yellow] "
                "Model unavailable for streaming — falling back to non-streaming."
            )
            text = agent.respond(topic, round_num, total_rounds, history, phase, moderator_prompt)
            print_agent_response(agent.name, text, agent.color, phase)
            return text
        else:
            alert(f"  [bold red]API Error:[/bold red] {etype}: {escape(emsg)}")
            raise SystemExit(1)

    return "".join(collected)


# ── Moderator UI ──────────────────────────────────────────────────────────────

def print_thinking(name: str) -> None:
    """Show a brief 'thinking' indicator."""
    console.print(f"  [dim]⏳ {escape(name)} is thinking...[/dim]")


def print_moderator_intervention(prompt: str, round_num: int) -> None:
    """Display a moderator intervention before a round begins."""
    console.print()
    console.print(Panel(
        f"[italic]{escape(prompt)}[/italic]",
        title=f"[bold bright_yellow]🏛️  Moderator Intervention — Round {round_num}[/bold bright_yellow]",
        border_style="bright_yellow",
        padding=(1, 2),
    ))
    console.print()


def print_moderator_synthesis(text: str) -> None:
    """Display the moderator's final synthesis."""
    console.print()
    console.print(Rule(
        "[bold bright_yellow]🏛️  MODERATOR SYNTHESIS[/bold bright_yellow]",
        style="bright_yellow",
    ))
    console.print()
    console.print(Panel(
        Markdown(text),
        title="[bold bright_yellow]Final Analysis & Recommendation[/bold bright_yellow]",
        border_style="bright_yellow",
        padding=(1, 2),
    ))


# ── Consensus meter ───────────────────────────────────────────────────────────

def _percent(score: float) -> int:
    """Whole percent, rounded exactly as the saved report writes it ({score:.0%})."""
    return int(f"{score:.0%}".rstrip("%"))


def print_consensus_meter(
    score: float,
    round_num: int,
    all_scores: Optional[list[float]] = None,
) -> None:
    """Print a visual consensus bar with trend tracking."""
    pct = _percent(score)

    if pct < 25:
        color, label = "red", "Strong Disagreement"
    elif pct < 45:
        color, label = "yellow", "Divergent Positions"
    elif pct < 65:
        color, label = "dark_orange", "Mixed Positions"
    elif pct < 80:
        color, label = "green", "Emerging Consensus"
    else:
        color, label = "bright_green", "High Consensus"

    filled = pct // 2
    bar = "█" * filled + "░" * (50 - filled)

    console.print()
    console.print(f"  [bold]Consensus Meter (Round {round_num}):[/bold]")
    console.print(f"  [{color}]{bar}[/{color}] {pct}% — {label}")

    if all_scores and len(all_scores) >= 2:
        delta = all_scores[-1] - all_scores[-2]
        if delta > 0.03:
            trend = f"[green]▲ +{delta:.0%} (converging)[/green]"
        elif delta < -0.03:
            trend = f"[red]▼ {delta:.0%} (diverging)[/red]"
        else:
            trend = "[dim]→ stable[/dim]"
        history_bar = " ".join(f"{_percent(s)}%" for s in all_scores)
        console.print(f"  Trend: {trend}  [{history_bar}]")

    console.print()


def print_convergence_notice(score: float) -> None:
    """Announce that convergence has been reached and a closing round will follow."""
    console.print()
    console.print(Panel(
        f"[bold green]Convergence threshold reached ({score:.0%} consensus).[/bold green]\n"
        "Advancing directly to closing arguments.",
        title="[bold]🎯 Convergence Detected[/bold]",
        border_style="green",
        padding=(1, 2),
    ))
    console.print()


# ── Misc ──────────────────────────────────────────────────────────────────────

def print_saved(path: str, label: str = "Report") -> None:
    """Print where a file was saved."""
    console.print()
    print_saved_line(path, label)
    console.print()


def print_saved_line(path: str, label: str = "") -> None:
    """One finished file; with ``paths_only`` just its path, at once, so that a later failure cannot lose it."""
    if _paths_only:
        click.echo(path)
    else:
        said = f"{label} saved: [underline]{escape(str(path))}[/underline]" if label else escape(str(path))
        console.print(f"  [bold green]✓[/bold green] {said}")
