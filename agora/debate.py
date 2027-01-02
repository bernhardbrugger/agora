"""Debate orchestration logic."""

from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from agora.agent import Agent, PHASE_LABELS
from agora.claims import request_text, source_requests
from agora.moderator import Moderator
from agora.providers.base import LLMProvider
from agora import renderer
from agora.scorecard import build_scorecard, scorecard_markdown
from agora.transcript import NO_SYNTHESIS, build_transcript, save_transcript, write_whole


# ---------------------------------------------------------------------------
# Phase mapping
# ---------------------------------------------------------------------------

def determine_phase(round_num: int, total_rounds: int) -> str:
    """Map a round number to a debate phase name."""
    if round_num == 1:
        return "opening"
    if round_num == total_rounds:
        return "closing"
    # With 4+ rounds, second-to-last is cross-examination
    if total_rounds >= 4 and round_num == total_rounds - 1:
        return "cross_examination"
    return "rebuttal"


# ---------------------------------------------------------------------------
# Position polarity
# ---------------------------------------------------------------------------

_POSITION_RE = re.compile(r"POSITION:\s*(.+?)(?:\n|$)", re.IGNORECASE)
_FOR_WORDS = {"support", "favor", "favour", "agree", "endorse", "beneficial", "for", "yes", "should"}
_AGAINST_WORDS = {"oppose", "against", "reject", "harmful", "disagree", "no", "should not", "bad"}


def position_polarity(text: str) -> float:
    """Polarity of the POSITION: line, -1.0 (against) to 1.0 (for); 0.0 without a tag."""
    m = _POSITION_RE.search(text)
    if not m:
        return 0.0
    pos = m.group(1).lower()

    def has(word: str) -> bool:
        # whole words only: "economic" must not count as "no", "before" not as "for"
        return re.search(rf"\b{re.escape(word)}\b", pos) is not None

    score = -sum(1.0 for w in _AGAINST_WORDS if has(w))
    pos = re.sub(r"\bshould not\b", " ", pos)  # "should not" must not also count as "should"
    score += sum(1.0 for w in _FOR_WORDS if has(w))
    return max(-1.0, min(1.0, score))


# ---------------------------------------------------------------------------
# Consensus calculation
# ---------------------------------------------------------------------------

def calculate_consensus(history: list[dict], round_num: int) -> float:
    """
    Calculate a consensus score (0.0–1.0) for the given round.

    Uses a weighted combination of:
    - Keyword-overlap Jaccard similarity across agent responses (60%)
    - Positional polarity alignment extracted from POSITION: tags (40%)
    """
    round_entries = [e for e in history if e["round"] == round_num]
    round_texts = [e["text"] for e in round_entries]

    if len(round_texts) < 2:
        return 1.0

    # ── Keyword overlap ─────────────────────────────────────────────
    _STOP = {
        "this", "that", "with", "from", "have", "been", "will", "would",
        "could", "should", "also", "about", "into", "than", "them", "then",
        "their", "there", "these", "those", "what", "when", "where", "which",
        "while", "more", "some", "such", "each", "make", "like", "just",
        "over", "very", "much", "many", "most", "other", "being", "does",
        "oder", "aber", "auch", "noch", "schon", "kann", "eine", "einen",
        "einem", "nicht", "sich", "sind", "wird", "dass", "dies", "diese",
        "position", "round", "argue", "argument", "think", "believe",
        "point", "agree", "disagree", "must", "need", "want", "said",
    }

    def keywords(text: str) -> set[str]:
        words = re.findall(r"\b[a-zA-ZäöüÄÖÜß]{4,}\b", text.lower())
        return {w for w in words if w not in _STOP}

    kw_sets = [keywords(t) for t in round_texts]
    sims: list[float] = []
    for i in range(len(kw_sets)):
        for j in range(i + 1, len(kw_sets)):
            a, b = kw_sets[i], kw_sets[j]
            if not a and not b:
                sims.append(0.5)
            elif not a or not b:
                sims.append(0.0)
            else:
                sims.append(len(a & b) / len(a | b))
    keyword_score = sum(sims) / len(sims) if sims else 0.5

    polarities = [position_polarity(t) for t in round_texts]
    if any(p != 0.0 for p in polarities):
        avg = sum(polarities) / len(polarities)
        variance = sum((p - avg) ** 2 for p in polarities) / len(polarities)
        position_score = max(0.0, 1.0 - variance)
        return 0.6 * keyword_score + 0.4 * position_score

    return keyword_score


# ---------------------------------------------------------------------------
# Main debate runner
# ---------------------------------------------------------------------------

def run_debate(
    topic: str,
    agent_configs: list[dict],
    rounds: int = 5,
    model: Optional[str] = None,
    provider_name: str = "anthropic",
    output_dir: str = "reports",
    stream: bool = True,
    dynamic: bool = False,
    convergence_threshold: float = 0.75,
    moderator_interventions: bool = True,
    debate_format: Optional[dict] = None,
    evidence: Optional[list[dict]] = None,
    ask_sources: bool = False,
    earlier: Optional[dict] = None,
) -> str:
    """
    Run a full structured debate and return the path to the saved report.

    When it breaks off after at least one speech (an error or Ctrl+C), the finished speeches are saved, marked as
    unfinished, and ``DebateUnfinished`` is raised; before the first speech the error passes through unchanged.

    ``evidence`` (from ``agora.evidence.load_evidence``) is given to every speaker,
    listed in the report and recorded in the transcript.

    ``ask_sources`` adds the last round's unsupported claims to the moderator's message and asks
    for a source or a withdrawal (``agora.claims``). It works without interventions, too, and
    makes no model call of its own.

    ``earlier`` (from ``agora.resume``, with the matching arguments) is the transcript of this debate as it broke off:
    its speeches and moderator messages are taken over and no model is called for them. When the debate breaks off
    again before anything was added, the error passes through and nothing is saved.

    Debate structure:
      Round 1              → Opening statements
      Rounds 2 … N-2       → Rebuttals (with optional moderator interventions)
      Round N-1 (if N ≥ 4) → Cross-examination
      Round N              → Closing arguments

    With --dynamic, the debate can terminate early if the convergence threshold
    is met, jumping immediately to a closing round.

    ``debate_format`` (from ``agora.formats.load_format``) fixes the phase of every
    round, adds its disclaimer to the terminal and the report, and replaces the
    moderator's synthesis outline with the format's own (e.g. a decision memo).
    """
    phases = debate_format["phases"] if debate_format else None
    disclaimer = debate_format["disclaimer"] if debate_format else None
    llm = LLMProvider.resolve(provider_name, model=model)
    provider_label = f"{provider_name}/{llm.display_name}"

    agents = [
        Agent(
            name=cfg["name"],
            role=cfg["role"],
            color=cfg.get("color", "white"),
            provider=llm,
            evidence=evidence,
        )
        for cfg in agent_configs
    ]
    agent_names = [a.name for a in agents]
    moderator = Moderator(provider=llm)

    renderer.print_header(topic, agent_names, rounds, provider_label)
    if debate_format:
        renderer.print_disclaimer(debate_format["name"], disclaimer)

    history: list[dict] = []
    consensus_scores: list[float] = []
    interventions: dict[int, Optional[str]] = {}  # every round that was opened; None: the moderator had nothing to say
    asked: dict[int, list[dict]] = {}

    effective_rounds = rounds
    current_round = 0
    synthesis = ""
    broke_off: Optional[BaseException] = None

    rounds_before = earlier["rounds"] if earlier else []
    speeches_before = sum(len(r["turns"]) for r in rounds_before)
    opened = {r["number"]: r["moderator"] for r in rounds_before}
    if earlier and "moderator" in earlier["resume"]:  # asked for, but nobody has answered it yet
        opened[len(opened) + 1] = earlier["resume"]["moderator"]
    opened_before = len(opened)

    try:
        while current_round < effective_rounds:
            current_round += 1
            before = rounds_before[current_round - 1] if current_round <= len(rounds_before) else None
            said = before["turns"] if before else []
            show = len(said) < len(agents)  # a round taken over as a whole is not printed again
            if before:
                phase = before["phase"]
            elif phases and effective_rounds == len(phases):
                phase = phases[current_round - 1]
            else:  # no format, or --dynamic cut the debate short
                phase = determine_phase(current_round, effective_rounds)
            if show:
                renderer.print_round_header(current_round, effective_rounds, phase)

            # ── Moderator intervention (skip round 1 — no history yet) ──────
            intervention: Optional[str] = None
            if current_round in opened:
                intervention = opened[current_round]
            elif moderator_interventions and current_round > 1 and consensus_scores:
                last_score = consensus_scores[-1]
                intervention = moderator.generate_intervention(
                    topic, history, agent_names, current_round, last_score
                )
            if ask_sources:
                requests = source_requests(history, current_round, 1 + sum(len(r) for r in asked.values()))
                if requests:
                    asked[current_round] = requests
                    if current_round not in opened:
                        intervention = "\n\n".join(filter(None, [intervention, request_text(requests)]))
            interventions[current_round] = intervention
            if intervention and show:
                renderer.print_moderator_intervention(intervention, current_round)

            # ── Agent responses ──────────────────────────────────────────────
            for turn in said:
                history.append({"round": current_round, "phase": phase, "agent": turn["agent"], "text": turn["text"]})
            for agent in agents[len(said):]:
                if stream:
                    text = renderer.print_agent_response_stream(
                        agent, topic, current_round, effective_rounds,
                        history, phase, intervention,
                    )
                else:
                    renderer.print_thinking(agent.name)
                    text = agent.respond(
                        topic, current_round, effective_rounds,
                        history, phase, intervention,
                    )
                    renderer.print_agent_response(agent.name, text, agent.color, phase)

                history.append({
                    "round": current_round,
                    "phase": phase,
                    "agent": agent.name,
                    "text": text,
                })

            # ── Consensus tracking ───────────────────────────────────────────
            score = calculate_consensus(history, current_round)
            consensus_scores.append(score)
            if show:
                renderer.print_consensus_meter(score, current_round, consensus_scores)

            # ── Dynamic early termination ────────────────────────────────────
            if (
                dynamic
                and current_round >= 2
                and score >= convergence_threshold
                and current_round < effective_rounds
                and phase != "closing"
            ):
                renderer.print_convergence_notice(score)
                effective_rounds = current_round + 1  # one more closing round

        # ── Moderator final synthesis ────────────────────────────────────────
        renderer.print_thinking("Moderator")
        synthesis = moderator.synthesize(
            topic, history, agent_names, consensus_scores,
            instructions=debate_format["synthesis"] if debate_format else None,
        )
    except (Exception, KeyboardInterrupt, SystemExit) as exc:  # SystemExit: how the renderer ends a failed stream
        if not history or (earlier and len(history) <= speeches_before and len(interventions) <= opened_before):
            raise
        broke_off = exc
    else:
        renderer.print_moderator_synthesis(synthesis)

    transcript = build_transcript(
        topic, agent_configs, rounds, provider_label,
        history, synthesis, consensus_scores, interventions,
        debate_format=debate_format, evidence=evidence,
        source_requests=asked if ask_sources else None,
        unfinished=_kind_of_stop(broke_off) if broke_off else None,
    )
    if broke_off:
        transcript["resume"] = {
            "interventions": moderator_interventions, "dynamic": dynamic, "convergence": convergence_threshold,
        }
        following = len(transcript["rounds"]) + 1
        if following in interventions:  # paid for, but no speech has followed that would carry it
            transcript["resume"]["moderator"] = interventions[following]

    def save(folder: str) -> str:
        report_path = _save_report(
            topic, agent_configs, effective_rounds, provider_label,
            history, synthesis, consensus_scores, folder,
            format_name=debate_format["name"] if debate_format else None,
            disclaimer=disclaimer,
            scorecard=scorecard_markdown(build_scorecard(transcript)),
            evidence=evidence,
            unfinished=transcript.get("unfinished"),
        )
        transcript_path = save_transcript(Path(report_path).with_suffix(".json"), transcript)
        renderer.print_saved(report_path)
        renderer.print_saved(transcript_path, "Transcript")
        return report_path

    state = "is finished"
    if broke_off:
        state = f"broke off in round {current_round} of {effective_rounds} ({reason_of(broke_off)})"
    try:
        report = save(output_dir)
    except OSError as exc:  # the replies are paid for: keep them somewhere else
        try:
            rescued = save(tempfile.mkdtemp(prefix="agora_"))
        except OSError as second:
            raise DebateNotSaved(output_dir, exc, transcript, also=second, state=state) from exc
        raise DebateNotSaved(output_dir, exc, transcript, rescued, state=state) from exc
    if broke_off:
        raise DebateUnfinished(report, state, len(history)) from broke_off
    return report


# ---------------------------------------------------------------------------
# Report serialisation
# ---------------------------------------------------------------------------

def _behind(stop: BaseException) -> BaseException:
    """What made the renderer end a stream with ``SystemExit``, or ``stop`` itself."""
    return stop.__context__ or stop if isinstance(stop, SystemExit) else stop


def _kind_of_stop(stop: BaseException) -> str:
    """Why a debate broke off, for its files: they get shared, and an error text can quote part of an API key."""
    cause = _behind(stop)
    return "stopped by the user" if isinstance(cause, KeyboardInterrupt) else f"error: {type(cause).__name__}"


def reason_of(stop: BaseException) -> str:
    """The same for the terminal, with the text of the error."""
    cause = _behind(stop)
    return "stopped by you" if isinstance(cause, KeyboardInterrupt) else f"{type(cause).__name__}: {cause}"


class DebateUnfinished(Exception):
    """A debate broke off after ``speeches`` finished speeches; they are saved in ``report`` and its transcript.

    ``__cause__`` is the error, ``KeyboardInterrupt`` or ``SystemExit`` that ended it.
    """

    def __init__(self, report: str, state: str, speeches: int):
        self.report, self.speeches = report, speeches
        super().__init__(f"the debate {state}. Its {speeches} finished speech(es) are saved, marked as unfinished.")


class DebateNotSaved(OSError):
    """A debate could not be written to its folder; ``state`` says whether it is finished or broke off.

    ``rescued`` is the report in a temporary folder, with the transcript next to it. It is None when that failed,
    too (``also``, e.g. a full disk); then ``transcript_json`` is the only copy and has to be shown.
    """

    def __init__(
        self, folder: str | Path, error: OSError, transcript: dict,
        rescued: Optional[str] = None, also: Optional[OSError] = None, state: str = "is finished",
    ):
        self.rescued = rescued
        self.transcript_json = json.dumps(transcript, ensure_ascii=False)
        where = (
            f"Report and transcript are in {Path(rescued).parent} instead; move them from there, it is a temporary folder."
            if rescued else f"A temporary folder failed, too: {also}."
        )
        super().__init__(f"the debate {state} but could not be saved in {folder}: {error}. {where}")


def check_output_dir(output_dir: str | Path) -> None:
    """Create the folder and write a trial file in it; call this before the first model call.

    Raises ``OSError``: after the debate, the same error would lose every reply that was paid for.
    """
    try:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=output_dir):
            pass
    except OSError as exc:
        raise OSError(f"cannot write to the folder {output_dir}: {exc}") from exc


def _claim_path(directory: Path, stem: str) -> Path:
    """Create ``stem.md``, or ``stem_2.md``, ``stem_3.md``, ... when a debate of the same second has it."""
    number = 1
    while True:
        path = directory / (f"{stem}.md" if number == 1 else f"{stem}_{number}.md")
        try:
            path.open("x").close()  # create it here: a check before writing would race with another process
            return path
        except FileExistsError:
            number += 1


def _save_report(
    topic: str,
    agent_configs: list[dict],
    rounds: int,
    provider_label: str,
    history: list[dict],
    synthesis: str,
    consensus_scores: list[float],
    output_dir: str,
    format_name: Optional[str] = None,
    disclaimer: Optional[str] = None,
    scorecard: Optional[str] = None,
    evidence: Optional[list[dict]] = None,
    unfinished: Optional[str] = None,
) -> str:
    """Serialise the full debate as a Markdown report (the scorecard section goes last).

    Evidence cards are listed by id and file name only; their text is in the transcript.
    ``unfinished`` (why the debate broke off) goes into the file name and to the top of the report.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = re.sub(r"[^\w]+", "_", topic.lower())[:40].strip("_")
    path = _claim_path(out, f"debate_{slug}_{timestamp}{'_unfinished' if unfinished else ''}")

    trend = " → ".join(f"{s:.0%}" for s in consensus_scores)

    lines = [
        f"# Debate: {topic}",
        "",
        f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ]
    if format_name:
        lines.append(f"**Format:** {format_name}")
    lines += [
        f"**Rounds:** {rounds}",
        f"**Provider:** {provider_label}",
        f"**Agents:** {', '.join(a['name'] for a in agent_configs)}",
        f"**Consensus trend:** {trend}",
        "",
    ]
    if unfinished:
        lines += [f"> **Unfinished:** this debate broke off ({unfinished}). {NO_SYNTHESIS}", ""]
    if disclaimer:
        lines += [f"> **Disclaimer:** {disclaimer}", ""]
    if evidence:
        lines += ["**Evidence cards** (given to every speaker; cite as `[source: E1]`):", ""]
        for card in evidence:
            cut = ", cut" if card["truncated"] else ""
            title = card["title"].replace("`", "'")  # keep the file name inside its code span
            lines.append(f"- `{card['id']}` `{title}` ({len(card['text'])} characters{cut})")
        lines.append("")
    lines += ["---", ""]

    current_round: Optional[int] = None
    for entry in history:
        if entry["round"] != current_round:
            current_round = entry["round"]
            phase = entry.get("phase", "")
            phase_label = PHASE_LABELS.get(phase, phase.upper()) if phase else ""
            score = consensus_scores[current_round - 1] if current_round <= len(consensus_scores) else None
            heading = f"## Round {current_round}"
            if phase_label:
                heading += f" · {phase_label}"
            if score is not None:
                heading += f" · Consensus: {score:.0%}"
            lines.append(heading)
            lines.append("")
        lines.append(f"### {entry['agent']}")
        lines.append("")
        lines.append(entry["text"])
        lines.append("")

    lines += [
        "---",
        "",
        "# Moderator Synthesis",
        "",
        NO_SYNTHESIS if unfinished else synthesis,
        "",
    ]
    if scorecard:
        lines += ["---", "", scorecard, ""]

    write_whole(path, "\n".join(lines))
    return str(path)
