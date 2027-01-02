"""`agora resume`: go on with a debate that broke off, from its transcript.

The transcript holds speakers, roles, speeches, moderator messages, evidence cards, provider and model; its field
``resume`` adds the settings that show nowhere else. ``run_debate(earlier=...)`` takes the finished part over and
calls the model only for the rest. The file is read, never changed.
"""

from __future__ import annotations

from pathlib import Path

from agora.personas import AGENT_COLORS
from agora.repeat import model_calls
from agora.replay import load_transcript


def load_unfinished(path: str | Path) -> dict:
    """The transcript in ``path`` if a debate can go on from it, else ``ValueError`` with the reason."""
    try:
        t = load_transcript(path)
        if not t.get("unfinished"):
            raise ValueError(f"{path} is a finished debate; there is nothing to resume")
        if "resume" not in t:
            raise ValueError(
                f"{path} was saved by an older agora that did not record the settings of the debate, so it cannot go on"
            )
        _check_speeches(t, path)
        debate_arguments(t)
        calls_left(t)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"{path} is missing a field that resuming needs: {exc}") from None
    return t


def _check_speeches(t: dict, path: str | Path) -> None:
    """Every round complete and in the order of the speakers, only the last one may stop early."""
    names, rounds = [a["name"] for a in t["agents"]], t["rounds"]
    for number, r in enumerate(rounds, start=1):
        r["phase"], r["moderator"]
        spoke = [turn["agent"] for turn in r["turns"] if isinstance(turn["text"], str)]
        expected = names if number < len(rounds) else names[:len(spoke)]
        if r["number"] != number or not spoke or spoke != expected or len(rounds) > t["planned_rounds"]:
            raise ValueError(f"{path} cannot be resumed: round {number} does not fit the speakers and rounds of the debate")


def debate_arguments(t: dict) -> dict:
    """The arguments of ``run_debate`` that go on with the debate in ``t``; the caller adds ``output_dir``."""
    provider, _, model = t["provider"].partition("/")
    debate_format = None
    if "format" in t:
        from agora.formats import load_format

        debate_format = load_format(t["format"]["id"])
        if len(debate_format["phases"]) != t["planned_rounds"]:
            raise ValueError(f"the {t['format']['id']} format has other rounds now than when this debate was held")
    return dict(
        topic=t["topic"],
        agent_configs=[
            {"name": a["name"], "role": a["role"], "color": AGENT_COLORS[i % len(AGENT_COLORS)]}
            for i, a in enumerate(t["agents"])
        ],
        rounds=t["planned_rounds"],
        model=model or None,
        provider_name=provider,
        dynamic=t["resume"]["dynamic"],
        convergence_threshold=t["resume"]["convergence"],
        moderator_interventions=t["resume"]["interventions"],
        debate_format=debate_format,
        evidence=t.get("evidence"),
        ask_sources=t.get("ask_sources", False),
        earlier=t,
    )


def calls_left(t: dict) -> int:
    """Model calls until the synthesis; with ``--dynamic`` the most there can be."""
    settings, rounds = t["resume"], t["rounds"]
    checks = len(rounds) - 1 + ("moderator" in settings) if settings["interventions"] else 0
    everything = model_calls(len(t["agents"]), t["planned_rounds"], settings["interventions"])
    return everything - checks - sum(len(r["turns"]) for r in rounds)
