"""Main CLI entry point for agora."""

from __future__ import annotations

import os
import sys
from typing import Optional

import click
from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape

from agora.personas import list_presets, load_preset, make_neutral_agents, parse_agent_spec
from agora.debate import DebateNotSaved, DebateUnfinished, run_debate
from agora import renderer

console = Console()

PROVIDER_HELP = """LLM provider to use:
  anthropic  — Claude (default). Needs ANTHROPIC_API_KEY
  openai     — GPT. Needs OPENAI_API_KEY
  gemini     — Google Gemini. Needs GOOGLE_API_KEY
  grok       — xAI Grok. Needs XAI_API_KEY
  dryrun     — canned offline replies, no key (same as --dry-run)"""

MODEL_HELP = """Model to use (provider-specific):
  Anthropic: haiku, sonnet (default), opus
  OpenAI:    astra, sol (default), luna, gpt4o, gpt4o-mini
  Gemini:    flash (default), pro
  Grok:      grok (default), grok-mini"""


_quiet_option = click.option(
    "--quiet", "-q", is_flag=True, default=False,
    help="Print only the paths of the written files, one per line. Errors go to stderr.",
)


def _print_only_paths() -> None:
    """``--quiet``, until the command ends."""
    click.get_current_context().with_resource(renderer.paths_only())


def _print_error(exc: Exception) -> None:
    """The message; lines after the first are paths to copy, so nothing in them is cut, wrapped or replaced."""
    message, *lines = str(exc).split("\n")
    renderer.alert(f"[bold red]Error:[/bold red] {escape(message)}")
    for line in lines:
        renderer.alert(line, markup=False, emoji=False, highlight=False, soft_wrap=True)


@click.group()
@click.version_option(package_name="agora-debate")
def cli():
    """agora — Structured multi-agent debate framework powered by AI."""
    load_dotenv()


@cli.command()
@click.option(
    "--topic", required=True,
    help="The debate topic or question.",
)
@click.option(
    "--agents", default="3",
    help="Comma-separated agent names OR a number for neutral archetypes (e.g. '3' or 'CEO,CTO,CFO').",
)
@click.option(
    "--rounds", default=None, type=int,
    help="Number of debate rounds (default: 5, or the format's own). Minimum 3 recommended for full phase coverage.",
)
@click.option(
    "--preset", default=None,
    help="Use a built-in persona preset (e.g. investment_styles). Run 'agora presets' to list all.",
)
@click.option(
    "--format", "format_id", default=None,
    help="Run an institutional format with fixed roles, phases and output (e.g. committee). Run 'agora formats' to list all.",
)
@click.option(
    "--provider", default="anthropic",
    help=PROVIDER_HELP,
)
@click.option(
    "--model", default=None,
    help=MODEL_HELP,
)
@click.option(
    "--output", default="reports",
    help="Directory to save the Markdown report (default: reports/).",
)
@click.option(
    "--no-stream", is_flag=True,
    help="Disable streaming output (show responses only after completion).",
)
@click.option(
    "--dynamic", is_flag=True, default=False,
    help="Dynamically terminate the debate when consensus is reached, adding a closing round.",
)
@click.option(
    "--convergence", default=0.75, type=float, show_default=True,
    help="Consensus score threshold for dynamic termination (0.0–1.0).",
)
@click.option(
    "--no-interventions", is_flag=True, default=False,
    help="Disable moderator interventions between rounds.",
)
@click.option(
    "--ask-sources", "ask_sources", is_flag=True, default=False,
    help="From round 2 on, the moderator quotes figures and studies of the last round that came without a source "
         "and asks the speaker for a source or a withdrawal. Costs no extra model calls.",
)
@click.option(
    "--replay", "make_replay", is_flag=True, default=False,
    help="Also write the HTML replay page next to the report (same as running 'agora replay' on the transcript).",
)
@click.option(
    "--evidence", "evidence_files", multiple=True,
    type=click.Path(exists=True, dir_okay=False),
    help="A UTF-8 text file every speaker gets as an evidence card (E1, E2, ... in order; cite as [source: E1]). Repeat for more files.",
)
@click.option(
    "--mcp-server", "mcp_server", default=None, metavar="COMMAND",
    help="Start this local MCP server (stdio) to fetch evidence cards with --mcp-call, e.g. \"python -m quantdesk mcp\". Needs: pip install \"mcp>=1.2\".",
)
@click.option(
    "--mcp-call", "mcp_calls", multiple=True, metavar="'TOOL {JSON}'",
    help="Call this tool of --mcp-server once before the debate; its result becomes the next evidence card. Use read-only tools. Repeat for more.",
)
@click.option(
    "--repeat", default=1, type=click.IntRange(1, 50), show_default=True, metavar="N",
    help="Hold the same debate N times and write a page that shows how much the results differ. "
         "Costs N times the model calls; the number is shown, and confirmed, before the first one.",
)
@click.option(
    "--json", "numbers", default=None, metavar="FILE", type=click.Path(dir_okay=False),
    help="With --repeat: also write the numbers behind the spread page to this JSON file.",
)
@click.option(
    "--yes", "-y", is_flag=True, default=False,
    help="Do not ask before a long or repeated debate (for scripts).",
)
@click.option(
    "--quiet", "-q", is_flag=True, default=False,
    help="Print only the paths of the written files, one per line. Warnings, errors and the question about the cost "
         "go to stderr.",
)
@click.option(
    "--dry-run", "dry_run", is_flag=True, default=False,
    help="Use canned offline replies instead of a model: no API key, no cost. Shows the flow, not a debate.",
)
def run(
    topic: str,
    agents: str,
    rounds: Optional[int],
    preset: Optional[str],
    format_id: Optional[str],
    provider: str,
    model: Optional[str],
    output: str,
    no_stream: bool,
    dynamic: bool,
    convergence: float,
    no_interventions: bool,
    ask_sources: bool,
    make_replay: bool,
    evidence_files: tuple[str, ...],
    mcp_server: Optional[str],
    mcp_calls: tuple[str, ...],
    repeat: int,
    numbers: Optional[str],
    yes: bool,
    quiet: bool,
    dry_run: bool,
) -> None:
    """Run a structured multi-agent debate on any topic."""
    if quiet:
        _print_only_paths()
    if dry_run:
        provider, model = "dryrun", None

    if numbers:
        from pathlib import Path

        from agora.spread import refuse_a_harmful_place
        try:
            if repeat < 2:
                raise ValueError("--json needs --repeat 2 or more; a single debate has no counts to write")
            refuse_a_harmful_place(Path(numbers))  # now, not after the calls are paid for
        except ValueError as exc:
            renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
            sys.exit(1)

    from agora.evidence import EvidenceError, load_evidence
    try:
        evidence = load_evidence(evidence_files)
        if mcp_calls or mcp_server:
            if not mcp_calls:
                raise EvidenceError("--mcp-server needs at least one --mcp-call")
            from agora.mcp_evidence import load_mcp_evidence
            evidence += load_mcp_evidence(mcp_server or "", mcp_calls, first_number=len(evidence) + 1)
    except EvidenceError as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)

    # Validate provider and API key early
    try:
        from agora.providers.base import LLMProvider
        LLMProvider.resolve(provider, model=model)
    except EnvironmentError as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)
    except ValueError as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)
    except ImportError as exc:
        renderer.alert(f"[bold red]Missing dependency:[/bold red] {escape(str(exc))}")
        renderer.alert("Install it with: pip install <package>")
        sys.exit(1)

    debate_format = None
    if format_id:
        if preset:
            renderer.alert("[bold red]Error:[/bold red] use either --format or --preset, not both.")
            sys.exit(1)
        from agora.formats import FormatError, load_format
        try:
            debate_format = load_format(format_id)
        except (FileNotFoundError, FormatError) as exc:
            renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
            sys.exit(1)
        if rounds is not None and rounds != len(debate_format["phases"]):
            renderer.alert(
                f"[bold red]Error:[/bold red] the {format_id} format has "
                f"{len(debate_format['phases'])} rounds; leave out --rounds."
            )
            sys.exit(1)
        rounds = len(debate_format["phases"])
    elif rounds is None:
        rounds = 5

    if rounds > 12:
        renderer.alert(
            f"[bold yellow]Warning:[/bold yellow] {rounds} rounds will make this "
            "debate long and expensive."
        )
        if not yes and not renderer.confirm("Continue?"):
            sys.exit(0)

    if rounds < 2:
        renderer.alert("[bold red]Error:[/bold red] --rounds must be at least 2.")
        sys.exit(1)

    # ── Resolve agent configs ────────────────────────────────────────────
    if debate_format:
        agent_configs = debate_format["agents"]
    elif preset:
        try:
            data = load_preset(preset)
        except FileNotFoundError as exc:
            renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
            sys.exit(1)
        agent_configs = data["agents"]
    else:
        parsed = parse_agent_spec(agents)
        if parsed is None:
            count = int(agents)
            if count > 8:
                renderer.alert(
                    "[bold yellow]Warning:[/bold yellow] More than 8 agents may be slow and expensive."
                )
                if not yes and not renderer.confirm("Continue?"):
                    sys.exit(0)
            agent_configs = make_neutral_agents(count)
        else:
            if len(parsed) > 8:
                renderer.alert(
                    "[bold yellow]Warning:[/bold yellow] More than 8 agents may be slow and expensive."
                )
                if not yes and not renderer.confirm("Continue?"):
                    sys.exit(0)
            agent_configs = parsed

    debate = dict(
        topic=topic,
        agent_configs=agent_configs,
        rounds=rounds,
        model=model,
        provider_name=provider,
        stream=not no_stream,
        dynamic=dynamic,
        convergence_threshold=convergence,
        moderator_interventions=not no_interventions,
        debate_format=debate_format,
        evidence=evidence,
        ask_sources=ask_sources,
    )
    if repeat > 1:
        _run_repeated(repeat, output, debate, make_replay, numbers, ask=not yes)
        return
    _check_output_or_exit(output)
    try:
        report_path = run_debate(output_dir=output, **debate)
    except DebateNotSaved as exc:
        _say_not_saved(exc)
        sys.exit(1)
    except DebateUnfinished as exc:
        _say_unfinished(exc, make_replay)
        sys.exit(1)
    if make_replay and not _write_replay_of(report_path):
        sys.exit(1)


def _say_unfinished(exc: DebateUnfinished, make_replay: bool) -> None:
    """Say that the debate broke off, write its page if wanted, and name the command that goes on with it."""
    renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
    if make_replay:
        _write_replay_of(exc.report)
    _say_how_to_resume(exc)


def _say_how_to_resume(exc: DebateUnfinished) -> None:
    from pathlib import Path

    renderer.alert("To go on from there and pay only for what is missing:")
    command = f'agora resume "{Path(exc.report).with_suffix(".json")}"'  # to copy, so nothing in it is cut or replaced
    renderer.alert(command, markup=False, emoji=False, highlight=False, soft_wrap=True)


def _say_not_saved(exc: DebateNotSaved) -> None:
    """Name where the debate went; when it went nowhere, print the transcript, the last copy of it."""
    renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
    if not exc.rescued:
        renderer.alert("The transcript follows on stderr. Save it as a .json file, then `agora replay FILE` shows it.")
        click.echo(exc.transcript_json, err=True)


def _check_output_or_exit(output: str) -> None:
    """End with a message when nothing can be saved in ``output``; said before the first call, not after the last."""
    from agora.debate import check_output_dir

    try:
        check_output_dir(output)
    except OSError as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)


def _write_replay_of(report_path: str) -> bool:
    """Write the page of a saved debate; False, after a message, when it cannot be written."""
    from pathlib import Path

    from agora.replay import write_replay

    try:
        page = write_replay(Path(report_path).with_suffix(".json"))
    except OSError as exc:  # report and transcript are there, so the page can be made again
        renderer.alert(f"[bold red]Error:[/bold red] the debate is saved, but not its replay page: {escape(str(exc))}")
        return False
    renderer.print_saved_line(page, "Replay")
    return True


def _run_repeated(
    times: int, output: str, debate: dict, make_replay: bool, numbers: Optional[str], ask: bool
) -> None:
    """``agora run --repeat``: say what it costs, hold the debates, write the spread page."""
    from pathlib import Path

    from agora.repeat import model_calls, repeat_debate, repeat_folder
    from agora.series import what_it_takes, what_runs_can_show

    speakers = len(debate["agent_configs"])
    each = model_calls(speakers, debate["rounds"], debate["moderator_interventions"])
    offline = debate["provider_name"].lower() == "dryrun"
    ask = ask and not offline
    say = renderer.alert if ask else renderer.console.print  # the cost must be readable where the question is
    say(
        f"  {times} debates x {'up to ' if debate['dynamic'] else ''}{each} model calls = "
        f"{'at most ' if debate['dynamic'] else ''}{times * each} calls"
        f"{' (canned replies, no cost)' if offline else ', plus retries, on your own API key'}.",
        highlight=False,
    )
    say(f"  {what_runs_can_show(times, speakers)}", highlight=False)
    say(f"  {what_it_takes(speakers, each, debate['dynamic'])}", highlight=False)
    if ask and not renderer.confirm("Continue?"):
        sys.exit(0)
    _check_output_or_exit(output)
    if numbers:
        try:
            Path(numbers).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # said before the first call, not after the last
            renderer.alert(f"[bold red]Error:[/bold red] cannot write {escape(numbers)}: {escape(str(exc))}")
            sys.exit(1)

    folder = repeat_folder(output, debate["topic"])
    reports, stopped = repeat_debate(
        times, folder, lambda number: renderer.console.rule(f"[bold]Run {number} of {times}[/bold]"), **debate
    )
    unfinished = stopped if isinstance(stopped, DebateUnfinished) else None
    if unfinished:
        stopped = unfinished.__cause__
    saved = [*reports, unfinished.report] if unfinished else reports
    pages_written = [_write_replay_of(report) for report in saved] if make_replay else []
    if isinstance(stopped, DebateNotSaved):
        _say_not_saved(stopped)
        renderer.alert(
            f"The series ends with run {len(reports) + 1} of {times}. "
            f"{len(reports)} run(s) before it are in {escape(str(folder))}."
        )
    elif stopped is not None:
        if isinstance(stopped, KeyboardInterrupt) or (isinstance(stopped, SystemExit) and not stopped.code):
            reason = "stopped by you"
        elif isinstance(stopped, SystemExit):
            reason = "see the error above"
        else:
            reason = f"{type(stopped).__name__}: {stopped}"
        renderer.alert(
            f"[bold red]Error:[/bold red] run {len(reports) + 1} of {times} did not finish ({escape(reason)}). "
            f"{len(reports)} finished run(s) are in {escape(str(folder))}."
        )
        if unfinished:
            renderer.alert(
                f"The {unfinished.speeches} finished speech(es) of run {len(reports) + 1} are there, too, marked as "
                "unfinished; they do not count as a run."
            )
            _say_how_to_resume(unfinished)
    if len(reports) > 1:
        _print_spread([str(Path(report).with_suffix(".json")) for report in reports], None, numbers)
    if stopped is not None or not all(pages_written):
        sys.exit(1)


@cli.command(name="resume")
@click.argument("transcript", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--output", default=None,
    help="Directory to save the finished debate (default: the folder of the transcript).",
)
@click.option("--no-stream", is_flag=True, help="Disable streaming output (show responses only after completion).")
@click.option(
    "--replay", "make_replay", is_flag=True, default=False,
    help="Also write the HTML replay page next to the report.",
)
@_quiet_option
def resume_cmd(transcript: str, output: Optional[str], no_stream: bool, make_replay: bool, quiet: bool) -> None:
    """Go on with a debate that broke off, from its ..._unfinished.json.

    The finished speeches are taken over; model calls are made, with the same provider and model, only for the
    missing ones and the synthesis. The result is saved as a new debate, the unfinished file stays as it is.
    """
    from pathlib import Path

    from agora.providers.base import LLMProvider
    from agora.resume import calls_left, debate_arguments, load_unfinished

    if quiet:
        _print_only_paths()
    try:
        earlier = load_unfinished(transcript)
        debate = debate_arguments(earlier)
        LLMProvider.resolve(debate["provider_name"], model=debate["model"])
    except (ValueError, OSError, ImportError) as exc:  # OSError: also a missing API key
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)
    folder = output or str(Path(transcript).parent)
    _check_output_or_exit(folder)
    speeches = sum(len(r["turns"]) for r in earlier["rounds"])
    renderer.console.print(
        f"  {speeches} finished speech(es) are taken over; {'at most ' if debate['dynamic'] else ''}"
        f"{calls_left(earlier)} model call(s) to go"
        f"{' (canned replies, no cost)' if debate['provider_name'].lower() == 'dryrun' else ', plus retries'}.",
        highlight=False,
    )
    try:
        report_path = run_debate(output_dir=folder, stream=not no_stream, **debate)
    except DebateNotSaved as exc:
        _say_not_saved(exc)
        sys.exit(1)
    except DebateUnfinished as exc:
        _say_unfinished(exc, make_replay)
        sys.exit(1)
    except (Exception, KeyboardInterrupt, SystemExit) as exc:  # nothing new, so nothing was saved
        from agora.debate import reason_of

        renderer.alert(
            f"[bold red]Error:[/bold red] the debate broke off again before anything was added ({escape(reason_of(exc))}). "
            f"{escape(transcript)} is as it was."
        )
        sys.exit(1)
    if make_replay and not _write_replay_of(report_path):
        sys.exit(1)


@cli.command(name="replay")
@click.argument("transcript", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "-o", "--output", default=None,
    help="Where to write the HTML page (default: next to the transcript, .html).",
)
@_quiet_option
def replay_cmd(transcript: str, output: Optional[str], quiet: bool) -> None:
    """Turn a saved JSON transcript into a self-contained HTML replay page."""
    from agora.replay import write_replay

    if quiet:
        _print_only_paths()
    try:
        path = write_replay(transcript, output)
    except (ValueError, OSError) as exc:  # the message already names the file
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)
    except (KeyError, TypeError) as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(transcript)} is missing a field the replay needs: {escape(str(exc))}")
        sys.exit(1)
    renderer.print_saved_line(path, "Replay")


@cli.command(name="compare")
@click.argument("first", type=click.Path(exists=True))
@click.argument("second", type=click.Path(exists=True))
@click.option(
    "-o", "--output", default=None,
    help="Where to write the HTML page (default: next to FIRST, as FIRST_vs_SECOND.html).",
)
@click.option("--any-topic", is_flag=True, help="Compare two debates even when their topics differ.")
@click.option(
    "--json", "numbers", default=None, metavar="FILE", type=click.Path(dir_okay=False),
    help="With two folders: also write the numbers behind the page to this JSON file.",
)
@_quiet_option
def compare_cmd(
    first: str, second: str, output: Optional[str], any_topic: bool, numbers: Optional[str], quiet: bool
) -> None:
    """Compare two debates on the same topic on one HTML page: two JSON transcripts side by side.

    Give two folders instead (each from `agora run --repeat`) to compare two series: exact tests then say
    whether a speaker's closing stances or the final consensus differ by more than chance.
    """
    from pathlib import Path

    from agora.compare import write_comparison
    from agora.series import headline, notes, requests_note, result_text, write_series_comparison
    from agora.spread import NumbersNotWritten, requests_text

    if quiet:
        _print_only_paths()
    series = failed = None
    try:
        if Path(first).is_dir() != Path(second).is_dir():
            raise ValueError("give two transcripts or two folders, not one of each")
        if Path(first).is_dir():
            try:
                path, series = write_series_comparison(first, second, output, any_topic, numbers)
            except NumbersNotWritten as exc:
                (path, series), failed = exc.written, exc
            summary = headline(series)
        elif numbers:
            raise ValueError("--json needs two folders; two single debates have no counts or tests to write")
        else:
            path, summary = write_comparison(first, second, output, any_topic)
    except (ValueError, OSError) as exc:
        _print_error(exc)
        sys.exit(1)
    except (KeyError, TypeError) as exc:
        renderer.alert(f"[bold red]Error:[/bold red] a transcript is missing a field the comparison needs: {escape(str(exc))}")
        sys.exit(1)
    renderer.console.print(f"  {summary}", highlight=False)
    if series:
        for speaker in series["speakers"]:
            renderer.console.print(f"  {escape(speaker['name'])}: {result_text(speaker)}", highlight=False)
        renderer.console.print(f"  Final consensus: {result_text(series['consensus'])}", highlight=False)
        if series["source_requests"]:
            renderer.console.print("  When asked for a source:", highlight=False)
            for speaker in series["source_requests"]["speakers"]:
                for label, side in zip("AB", speaker["sides"]):
                    renderer.console.print(f"    {escape(speaker['name'])}, {label}: {requests_text(side)}", highlight=False)
            renderer.console.print(f"  [dim]{requests_note(series)}[/dim]", highlight=False)
        for note in notes(series):
            renderer.console.print(f"  [dim]{escape(note)}[/dim]", highlight=False)
    renderer.print_saved_line(path, "Comparison")
    if numbers:
        _print_numbers_line(numbers, failed)


def _print_numbers_line(numbers: str, failed: Optional[OSError]) -> None:
    """The last line of a page with ``--json``: the numbers file, or why only the page above it was written."""
    if failed:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(failed))}")
        sys.exit(1)
    renderer.print_saved_line(numbers, "Numbers")


def _print_spread(files: list[str], output: Optional[str], numbers: Optional[str]) -> None:
    """Write the spread page (and the numbers file) and print its numbers; a bad file ends with a message."""
    from agora.spread import (
        NumbersNotWritten, counts_text, headline, notes, requests_note, requests_text, write_spread,
    )

    failed = None
    try:
        path, spread = write_spread(files, output, numbers)
    except NumbersNotWritten as exc:
        (path, spread), failed = exc.written, exc
    except (ValueError, OSError) as exc:
        _print_error(exc)
        sys.exit(1)
    except (KeyError, TypeError) as exc:
        renderer.alert(f"[bold red]Error:[/bold red] a transcript is missing a field the spread needs: {escape(str(exc))}")
        sys.exit(1)
    renderer.console.print(f"  [bold]{headline(spread)}[/bold]", highlight=False)
    for speaker in spread["speakers"]:
        renderer.console.print(f"  {escape(speaker['name'])}: {counts_text(speaker)}", highlight=False)
    requests = spread["source_requests"]
    if requests is not None:
        renderer.console.print("  [bold]When asked for a source[/bold]", highlight=False)
        for speaker in requests["speakers"] if requests["claims"] else []:
            renderer.console.print(f"  {escape(speaker['name'])}: {requests_text(speaker)}", highlight=False)
        renderer.console.print(f"  [dim]{requests_note(requests, spread['runs'])}[/dim]", highlight=False)
    for note in notes(spread):
        renderer.console.print(f"  [dim]{escape(note)}[/dim]", highlight=False)
    renderer.print_saved_line(path, "Spread")
    if numbers:
        _print_numbers_line(numbers, failed)


@cli.command(name="spread")
@click.argument("transcripts", nargs=-1, required=True, metavar="FOLDER | TRANSCRIPTS...", type=click.Path(exists=True))
@click.option(
    "-o", "--output", default=None,
    help="Where to write the HTML page (default: spread.html next to the first transcript).",
)
@click.option(
    "--json", "numbers", default=None, metavar="FILE", type=click.Path(dir_okay=False),
    help="Also write the numbers behind the page to this JSON file, outside the folder of the transcripts.",
)
@_quiet_option
def spread_cmd(transcripts: tuple[str, ...], output: Optional[str], numbers: Optional[str], quiet: bool) -> None:
    """Show how much several runs of the same debate differ: closing stances and consensus range.

    Give the folder of a series (from `agora run --repeat`) or its JSON transcripts one by one.
    """
    if quiet:
        _print_only_paths()
    _print_spread(list(transcripts), output, numbers)


@cli.command(name="gallery")
@click.option(
    "-o", "--output", default="gallery", show_default=True, metavar="DIR",
    help="Directory for index.html and one replay page per sample.",
)
@_quiet_option
def gallery_cmd(output: str, quiet: bool) -> None:
    """Build the sample gallery offline: one dry-run replay per format and an index page."""
    from agora.gallery import build_gallery

    if quiet:
        _print_only_paths()
    try:
        paths = build_gallery(output)
    except OSError as exc:
        renderer.alert(f"[bold red]Error:[/bold red] {escape(str(exc))}")
        sys.exit(1)
    for path in paths:
        renderer.print_saved_line(path)
    renderer.console.print("[dim]Speeches are canned --dry-run placeholder text; the pages show the layout.[/dim]")


@cli.command(name="presets")
def list_presets_cmd() -> None:
    """List all available persona presets with their participants."""
    presets = list_presets()
    if not presets:
        console.print("[dim]No presets found.[/dim]")
        return
    console.print("[bold]Available presets:[/bold]")
    console.print()
    for name in presets:
        data = load_preset(name)
        agents_str = ", ".join(a["name"] for a in data.get("agents", []))
        console.print(f"  [cyan bold]{escape(name)}[/cyan bold] — {escape(data.get('name', name))}")
        console.print(f"  [dim]  {escape(agents_str)}[/dim]")
        console.print()


@cli.command(name="formats")
def list_formats_cmd() -> None:
    """List the built-in debate formats with their roles and rounds."""
    from agora.formats import list_formats, load_format

    console.print("[bold]Available formats:[/bold]")
    console.print()
    for fmt_id in list_formats():
        fmt = load_format(fmt_id)
        roles = ", ".join(a["name"] for a in fmt["agents"])
        console.print(f"  [cyan bold]{fmt_id}[/cyan bold] — {fmt['name']} ({len(fmt['phases'])} rounds)")
        console.print(f"  [dim]  {fmt['description']}[/dim]")
        console.print(f"  [dim]  {roles}[/dim]")
        console.print()


@cli.command(name="mcp")
@click.option(
    "--output", default=None, metavar="DIR",
    help="Where debates started over MCP save their files (default: ~/agora-reports).",
)
def mcp_cmd(output: Optional[str]) -> None:
    """Serve agora over MCP (stdio) so Claude Desktop or another client can start debates."""
    if sys.version_info < (3, 10):
        console.print("[bold red]Error:[/bold red] the MCP server needs Python 3.10 or newer.")
        sys.exit(1)
    try:
        import mcp  # noqa: F401
    except ImportError:
        console.print('[bold red]Missing dependency:[/bold red] pip install "mcp>=1.2"')
        sys.exit(1)
    from agora.mcp_server import DEFAULT_OUTPUT, serve

    serve(output or DEFAULT_OUTPUT)


@cli.command(name="providers")
def list_providers_cmd() -> None:
    """List available LLM providers and their models."""
    console.print("[bold]Available providers:[/bold]\n")
    providers = [
        ("anthropic", "ANTHROPIC_API_KEY", "Claude", "haiku, sonnet*, opus"),
        ("openai",    "OPENAI_API_KEY",    "GPT",    "astra, sol*, luna, gpt4o, gpt4o-mini"),
        ("gemini",    "GOOGLE_API_KEY",    "Gemini", "flash*, pro"),
        ("grok",      "XAI_API_KEY",       "Grok",   "grok*, grok-mini"),
    ]
    for name, env_var, display, models in providers:
        has_key = bool(os.environ.get(env_var))
        status = "[green]ready[/green]" if has_key else f"[red]needs {env_var}[/red]"
        console.print(f"  [cyan]{name:12s}[/cyan] {display:8s} {status}")
        console.print(f"               Models: {models}  (* = default)")
        console.print()


def _make_output_encodable() -> None:
    """Keep a debate from dying on an emoji that the output cannot encode.

    On Windows, output sent to a file or a pipe uses the ANSI code page (cp1252 and the like), which has no emoji.
    Such output becomes UTF-8, like the report files. An encoding the user chose (PYTHONIOENCODING) and the encoding
    of a terminal stay as they are; characters they lack are replaced.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("_", "-")
        if not hasattr(stream, "reconfigure") or encoding in ("utf-8", "utf8"):
            continue
        if not stream.isatty() and not os.environ.get("PYTHONIOENCODING"):
            stream.reconfigure(encoding="utf-8", errors="replace")
        elif stream.errors == "strict":
            stream.reconfigure(errors="replace")


def main() -> None:
    _make_output_encodable()
    cli()


if __name__ == "__main__":
    main()
