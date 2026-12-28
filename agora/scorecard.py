"""Debate scorecard: who changed position and who repeated themselves.

The scorecard is computed from the transcript without calling a model, so it is
cheap, deterministic and the same for every provider. It scores the *debate*,
never the truth of the topic: a speaker who moved may have been persuaded by a
good argument or by a bad one.

* **Stance per round** comes from the ``POSITION:`` line of each turn
  (``for`` / ``against`` / ``neutral``; ``-`` when the line is missing).
* **Shifts** counts how often a speaker's stance changed between rounds in which
  they stated one.
* **Repeats** counts sentences that restate one of the speaker's own earlier
  sentences almost word for word (same words, at least 80% overlap, 8+ words).
* **Sources** are the inline ``[source: ...]`` citations a speaker gave. agora
  lists them as cited; it does not open or check them. With evidence cards
  (``--evidence``), a citation of a card id that was never given (``E7`` when
  only ``E1``-``E2`` exist) is named as an unknown card.
* **Unsupported** counts sentences that state a figure (a percentage, an amount
  in millions or billions, a multiple) or lean on a study, survey, report or
  statistic, with no ``[source: ...]`` in the same sentence or right after it.
  Every list item stands for itself. This is a word pattern, not fact checking:
  a claim phrased without such words is missed. The report and the replay page
  quote each one with its speaker and round.
* **Steelman** counts the turns from round 2 on in which a speaker stated the
  best argument of the other side in a ``STEELMAN:`` line, out of the turns
  where one was asked for. agora checks that the line is there, not how good
  it is.
* **Crux** counts the turns in which a speaker named, in a ``CRUX:`` line, the
  one question of fact or value that would change their position if it were
  answered the other way, out of all their turns. The Cruxes list quotes each
  speaker's latest one: what was still open for them when they last spoke.
  agora checks that the line is there; it does not match cruxes across speakers.
* **Source requests** (only with ``--ask-sources``) lists every claim the
  moderator asked about and what came back in the speaker's ``CLAIM C1:`` line:
  ``sourced``, ``withdrawn`` or ``open`` (no line, or one with neither a source
  nor a withdrawal). A named source is not opened or checked.

``POSITION:``, ``STEELMAN:``, ``CRUX:`` and ``CLAIM C1:`` lines never count as
repeats or as unsupported claims (a steelman restates the other side, a crux is
a question, a claim line restates the claim it answers).
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

REPEAT_MIN_WORDS = 8
REPEAT_OVERLAP = 0.8

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z0-9']+")
_SOURCE = re.compile(r"\[source:\s*([^\]]+?)\s*\]", re.I)
_CLAIM = re.compile(
    r"\d[\d,.]*\s?(?:%|percent\b|per cent\b|million\b|billion\b|trillion\b|x\b|times\b)"
    r"|\b(?:stud(?:y|ies)|surveys?|statistics?|according to|research (?:shows?|finds?|found)"
    r"|data (?:shows?|suggests?)|reports? (?:that|shows?|found))\b",
    re.I,
)
# a new paragraph or list item starts a new claim even when the text before it has no full stop
_BLOCK_SPLIT = re.compile(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+•]|\d+[.)])[ \t])")
_LIST_MARK = re.compile(r"^(?:[-*+•]|\d+[.)])[ \t]+")
# while sentences are split a citation is "\0<index>\0", so "[source: U.S. Census]" is not cut at its full stops
_HELD = re.compile("\0(\\d+)\0")
_LEADING_CITATIONS = re.compile("(?:[(\\s]*\0\\d+\0[),;.\\s]*)+")
# "STEELMAN: ..." at the start of a line, also with Markdown emphasis such as "**STEELMAN:** ..."
_STEELMAN = re.compile(r"^[ \t*_>]*STEELMAN[ \t*_]*:[ \t*_]*(.*?)[ \t*_]*$", re.I | re.M)
_CRUX = re.compile(r"^[ \t*_>]*CRUX[ \t*_]*:[ \t*_]*(.*?)[ \t*_]*$", re.I | re.M)
# the answer to a source request: "CLAIM C2: [source: ...]" or "- **CLAIM C2:** withdrawn"
_CLAIM_ANSWER = re.compile(r"^[ \t*_>-]*CLAIMS?[ \t]+(C\d+(?:[ \t]*(?:,|&|and)[ \t]*C\d+)*)[ \t*_]*:[ \t*_]*(.*?)[ \t*_]*$", re.I | re.M)
_WITHDRAWN = re.compile(r"(?:I[ \t]+(?:hereby[ \t]+)?)?withdraw(?:n|ing)?\b", re.I)
# "[source: none]" and the like, or the placeholder copied from the request, names nothing
_NO_SOURCE = re.compile(r"(?:none|no source|unknown|n/?a|(?:my |our )?own estimate|<publication, .*>)\.?$", re.I)
# a citation that names evidence cards only: "E3", "E1, E3", "e2; E4"
_CARD_REFS = re.compile(r"^E\d+(?:\s*[,;]\s*E\d+)*$", re.I)


def stance(polarity: float) -> str:
    """Map a polarity (-1.0 to 1.0) to ``for``, ``against`` or ``neutral``."""
    if polarity > 0:
        return "for"
    if polarity < 0:
        return "against"
    return "neutral"


def _body(text: str) -> str:
    """The turn without its POSITION, STEELMAN, CRUX and CLAIM lines."""
    return "\n".join(
        line for line in text.splitlines()
        if not line.strip().upper().startswith("POSITION:")
        and not any(pattern.match(line) for pattern in (_STEELMAN, _CRUX, _CLAIM_ANSWER))
    )


def _first_line(pattern: re.Pattern, text: str) -> Optional[str]:
    for match in pattern.finditer(text):
        said = " ".join(match.group(1).split())
        if said:
            return said
    return None


def steelman(text: str) -> Optional[str]:
    """The text of the first non-empty ``STEELMAN:`` line of a turn, or None."""
    return _first_line(_STEELMAN, text)


def crux(text: str) -> Optional[str]:
    """The text of the first non-empty ``CRUX:`` line of a turn, or None."""
    return _first_line(_CRUX, text)


def _names_a_source(cited: str, cards: set[str]) -> bool:
    if _NO_SOURCE.match(cited):
        return False
    if cards and _CARD_REFS.match(cited):  # an evidence card that was never given is no source
        return all(c in cards for c in re.findall(r"E\d+", cited.upper()))
    return True


def claim_answer(text: str, claim_id: str, cards: Iterable[str] = ()) -> tuple[str, Optional[str]]:
    """What a turn says about a claim it was asked to back: ``(outcome, the words after CLAIM C1:)``.

    ``withdrawn`` when the line starts with a withdrawal, ``sourced`` when it names a
    ``[source: ...]``, else ``open``. When a claim has several lines the last one counts.
    """
    said = [
        " ".join(m.group(2).split()) for m in _CLAIM_ANSWER.finditer(text)
        if claim_id in re.findall(r"C\d+", m.group(1).upper())
    ]
    if not said or not said[-1]:
        return "open", None
    answer = said[-1]
    if _WITHDRAWN.match(answer):
        return "withdrawn", answer
    if any(_names_a_source(cited, set(cards)) for cited in sources(answer)):
        return "sourced", answer
    return "open", answer


def source_request_results(transcript: dict) -> Optional[list[dict]]:
    """Every request of the moderator with ``asked_in``, ``outcome`` and ``answer``; None without ``--ask-sources``.

    Only the asked speaker's turn in the round that opened with the request counts as an answer.
    """
    if not transcript.get("ask_sources"):
        return None
    cards = [c["id"] for c in transcript.get("evidence") or []]
    out = []
    for rnd in transcript.get("rounds", []):
        for request in rnd.get("source_requests") or []:
            said = "\n".join(t["text"] for t in rnd["turns"] if t["agent"] == request["agent"])
            outcome, answer = claim_answer(said, request["id"], cards)
            out.append({**request, "asked_in": rnd["number"], "outcome": outcome, "answer": answer})
    return out


def source_requests_note(results: list[dict]) -> str:
    """One sentence with the totals, the same in the report and on the replay page."""
    if not results:
        return "The moderator was set to ask for missing sources, but no claim before the last round needed one."
    count = {o: sum(1 for r in results if r["outcome"] == o) for o in ("sourced", "withdrawn", "open")}
    return (
        f"The moderator asked for a source of {len(results)} claim(s): {count['sourced']} got one, "
        f"{count['withdrawn']} withdrawn, {count['open']} left open. agora did not open or check the sources; "
        "a model can invent one. Claims of the last round are not asked about."
    )


def unknown_cards(scorecard: dict) -> list[tuple[str, str]]:
    """``(speaker, card id)`` for every cited card id that was not among the given cards.

    Only a citation made of card ids alone (``E3`` or ``E1, E3``) is checked, and only
    when the debate had evidence cards; any other source is left as cited.
    """
    given = set(scorecard.get("cards", []))
    if not given:
        return []
    out: list[tuple[str, str]] = []
    for a in scorecard["agents"]:
        for cited in a["sources"]:
            if _CARD_REFS.match(cited):
                out += [(a["name"], c) for c in re.findall(r"E\d+", cited.upper())
                        if c not in given and (a["name"], c) not in out]
    return out


def sources(text: str) -> list[str]:
    """The ``[source: ...]`` citations in a turn, in order, without duplicates."""
    out: list[str] = []
    for match in _SOURCE.finditer(text):
        cited = " ".join(match.group(1).split())
        if cited not in out:
            out.append(cited)
    return out


def unsupported_claims(text: str) -> list[str]:
    """The sentences with a figure or a study/statistic cue but no ``[source: ...]``, in order.

    A citation counts for the sentence it stands in, or for the claim it directly
    follows (``Costs fell 40%. [source: City budget]``).
    """
    held: list[str] = []

    def hold(match: re.Match) -> str:
        held.append(match.group(0))
        return f"\0{len(held) - 1}\0"

    masked = _SOURCE.sub(hold, _body(text).replace("\0", " "))
    open_claims: list[str] = []
    for block in _BLOCK_SPLIT.split(masked):
        follows_claim = False
        for sentence in _SENTENCE_SPLIT.split(_LIST_MARK.sub("", block.strip())):
            leading = _LEADING_CITATIONS.match(sentence)
            if leading and follows_claim:
                open_claims.pop()
                sentence = sentence[leading.end():]
            follows_claim = bool(_CLAIM.search(_HELD.sub(" ", sentence))) and not _HELD.search(sentence)
            if follows_claim:
                open_claims.append(" ".join(sentence.split()))
    return open_claims


def unsupported(text: str) -> int:
    """How many sentences :func:`unsupported_claims` finds."""
    return len(unsupported_claims(text))


def _sentences(text: str) -> list[frozenset[str]]:
    """Word sets of the sentences long enough to count, without the POSITION line."""
    out = []
    for sentence in _SENTENCE_SPLIT.split(_body(text)):
        words = _WORD.findall(sentence.lower())
        if len(words) >= REPEAT_MIN_WORDS:
            out.append(frozenset(words))
    return out


def _overlap(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b)


def _row(name: str) -> dict:
    return {
        "name": name, "stances": [], "shifts": 0, "repeats": 0, "sources": [], "unsupported": 0,
        "unsupported_claims": [],
        "steelman_due": 0, "steelmen": [], "crux_due": 0, "cruxes": [],
    }


def build_scorecard(transcript: dict) -> dict:
    """Return the scorecard of a transcript (as written by ``build_transcript``)."""
    rows: dict[str, dict] = {a["name"]: _row(a["name"]) for a in transcript.get("agents", [])}
    said: dict[str, list[frozenset[str]]] = {name: [] for name in rows}

    for rnd in transcript.get("rounds", []):
        for index, turn in enumerate(rnd.get("turns", [])):
            name = turn["agent"]
            row = rows.setdefault(name, _row(name))
            earlier = said.setdefault(name, [])
            row["stances"].append(stance(turn.get("polarity", 0.0)) if turn.get("position") else None)
            sentences = _sentences(turn.get("text", ""))
            row["repeats"] += sum(1 for s in sentences if any(_overlap(s, e) >= REPEAT_OVERLAP for e in earlier))
            earlier.extend(sentences)
            text = turn.get("text", "")
            row["sources"] += [c for c in sources(text) if c not in row["sources"]]
            claims = [
                {"agent": name, "round": rnd.get("number", 1), "turn": index, "text": claim}
                for claim in unsupported_claims(text)
            ]
            row["unsupported"] += len(claims)
            row["unsupported_claims"] += claims
            if rnd.get("number", 1) > 1:
                row["steelman_due"] += 1
                said_steelman = steelman(text)
                if said_steelman:
                    row["steelmen"].append({"round": rnd["number"], "text": said_steelman})
            row["crux_due"] += 1
            said_crux = crux(text)
            if said_crux:
                row["cruxes"].append({"round": rnd.get("number", 1), "text": said_crux})

    for row in rows.values():
        stated = [s for s in row["stances"] if s is not None]
        row["shifts"] = sum(1 for prev, cur in zip(stated, stated[1:]) if prev != cur)
        row["opening"] = stated[0] if stated else None
        row["closing"] = stated[-1] if stated else None
        row["moved"] = bool(stated) and stated[0] != stated[-1]

    agents = list(rows.values())
    return {
        "agents": agents,
        "moved": [a["name"] for a in agents if a["moved"]],
        "repeats": sum(a["repeats"] for a in agents),
        "unsupported": sum(a["unsupported"] for a in agents),
        "steelman_due": sum(a["steelman_due"] for a in agents),
        "steelmen": sum(len(a["steelmen"]) for a in agents),
        "crux_due": sum(a["crux_due"] for a in agents),
        "cruxes": sum(len(a["cruxes"]) for a in agents),
        "cards": [c["id"] for c in transcript.get("evidence") or []],
        "source_requests": source_request_results(transcript),
    }


def unknown_cards_note(scorecard: dict) -> Optional[str]:
    """One sentence naming cited card ids that were never given; None when there are none."""
    unknown = unknown_cards(scorecard)
    if not unknown:
        return None
    given = scorecard["cards"]
    cited = "; ".join(f"{name} cited {card}" for name, card in unknown)
    verb = "was" if len(given) == 1 else "were"
    return f"Unknown cards: {cited}, but only {', '.join(given)} {verb} given."


def steelman_cell(agent: dict) -> str:
    """``given/asked`` for one speaker, ``-`` when no steelman was asked for (a one-round debate)."""
    return f"{len(agent['steelmen'])}/{agent['steelman_due']}" if agent["steelman_due"] else "-"


def crux_cell(agent: dict) -> str:
    """``given/asked`` for one speaker, ``-`` when they never spoke."""
    return f"{len(agent['cruxes'])}/{agent['crux_due']}" if agent["crux_due"] else "-"


def latest_cruxes(scorecard: dict) -> list[tuple[str, dict]]:
    """Each speaker's latest crux as ``(name, {"round", "text"})``, in speaker order."""
    return [(a["name"], a["cruxes"][-1]) for a in scorecard["agents"] if a["cruxes"]]


def claims_in_order(scorecard: dict) -> list[dict]:
    """Every unsupported claim (``agent``, ``round``, ``turn``, ``text``) in the order they were said."""
    claims = [c for a in scorecard["agents"] for c in a["unsupported_claims"]]
    return sorted(claims, key=lambda c: (c["round"], c["turn"]))


def scorecard_markdown(scorecard: dict) -> str:
    """The scorecard as a Markdown section for the report."""
    lines = [
        "## Scorecard",
        "",
        "Computed from the transcript, no model involved. It scores the debate, not the truth of the topic.",
        "",
        "| Agent | Stance by round | Shifts | Moved | Repeats | Sources | Unsupported | Steelman | Crux |",
        "|-------|-----------------|--------|-------|---------|---------|-------------|----------|------|",
    ]
    for a in scorecard["agents"]:
        by_round = " → ".join(s or "-" for s in a["stances"]) or "-"
        moved = f"yes ({a['opening']} → {a['closing']})" if a["moved"] else "no"
        lines.append(f"| {a['name']} | {by_round} | {a['shifts']} | {moved} | {a['repeats']} | {len(a['sources'])} | {a['unsupported']} | {steelman_cell(a)} | {crux_cell(a)} |")
    lines.append("")
    if scorecard["moved"]:
        lines.append(f"**Changed position:** {', '.join(scorecard['moved'])}.")
    else:
        lines.append("**Changed position:** nobody.")
    lines.append("")
    lines.append(
        f"**Repeated arguments:** {scorecard['repeats']} sentence(s) restated a speaker's own earlier sentence "
        f"(at least {REPEAT_OVERLAP:.0%} the same words)."
    )
    lines.append("")
    lines.append(
        f"**Unsupported claims:** {scorecard['unsupported']} sentence(s) gave a figure or leaned on a study, "
        "survey or statistic without a `[source: ...]` (a word pattern, not a fact check)."
    )
    claims = claims_in_order(scorecard)
    if claims:
        lines += ["", "### Unsupported claims", ""]
        lines.append("Ask for a source before you rely on one of these. Unsupported does not mean wrong.")
        lines.append("")
        lines += [f"- **{c['agent']}** (round {c['round']}): {c['text']}" for c in claims]
    requests = scorecard["source_requests"]
    if requests is not None:
        lines += ["", "### Source requests", "", source_requests_note(requests)]
        if requests:
            lines.append("")
            lines += [
                f"- **{r['id']}, {r['agent']}** (round {r['round']}): {r['text']} **{r['outcome']}**"
                + (f": {r['answer']}" if r["answer"] else "")
                for r in requests
            ]
    cited = [(a["name"], c) for a in scorecard["agents"] for c in a["sources"]]
    lines += ["", "### Evidence", ""]
    if cited:
        lines.append("Sources as cited by the speakers. agora did not open or check them; a model can invent a source.")
        lines.append("")
        lines += [f"- **{name}:** {c}" for name, c in cited]
        note = unknown_cards_note(scorecard)
        if note:
            lines += ["", f"**{note}**"]
    else:
        lines.append("No speaker cited a source.")
    lines += ["", "### Steelman", ""]
    if scorecard["steelman_due"]:
        lines.append(
            f"{scorecard['steelmen']} of {scorecard['steelman_due']} turn(s) from round 2 on stated the other side's "
            "best argument in a `STEELMAN:` line. agora checks that the line is there, not how good it is."
        )
        stated = [(a["name"], s) for a in scorecard["agents"] for s in a["steelmen"]]
        if stated:
            lines.append("")
            lines += [f"- **{name}** (round {s['round']}): {s['text']}" for name, s in stated]
    else:
        lines.append("A one-round debate asks for no steelman.")
    lines += ["", "### Cruxes", ""]
    lines.append(
        f"{scorecard['cruxes']} of {scorecard['crux_due']} turn(s) named, in a `CRUX:` line, the question that would "
        "change the speaker's position. Each speaker's latest one, what was still open when they last spoke:"
    )
    lines.append("")
    open_cruxes = latest_cruxes(scorecard)
    if open_cruxes:
        lines += [f"- **{name}** (round {c['round']}): {c['text']}" for name, c in open_cruxes]
    else:
        lines.append("No speaker named a crux.")
    return "\n".join(lines)
