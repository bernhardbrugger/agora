"""`--ask-sources`: the moderator asks for a source of last round's unsupported claims.

No model is involved in asking: the claims are the ones the scorecard finds
(``unsupported_claims``), and the request is fixed text added to the round's
moderator message, so a debate needs exactly as many model calls as without it.
The speaker answers each claim in a ``CLAIM C1: ...`` line, which the scorecard reads.
"""

from __future__ import annotations

from agora.scorecard import unsupported_claims

MAX_PER_SPEAKER = 3  # a turn has 3-5 paragraphs; more requests than this would crowd out the debate


def source_requests(history: list[dict], round_num: int, first_number: int = 1) -> list[dict]:
    """What to ask before ``round_num``: the unsupported claims of the round before.

    Returns ``{"id", "agent", "round", "text"}`` per claim, where ``round`` is the round it was
    said in; at most ``MAX_PER_SPEAKER`` per speaker, the first ones they said. Ids go on from
    ``first_number``, so they stay unique over the whole debate.
    """
    out: list[dict] = []
    for entry in history:
        if entry["round"] != round_num - 1:
            continue
        for claim in list(dict.fromkeys(unsupported_claims(entry["text"])))[:MAX_PER_SPEAKER]:
            out.append({
                "id": f"C{first_number + len(out)}",
                "agent": entry["agent"],
                "round": entry["round"],
                "text": claim,
            })
    return out


def request_text(requests: list[dict]) -> str:
    """The moderator's words for the requests: every claim with its speaker and how to answer."""
    lines = ["These claims from the last round came without a source:"]
    lines += [f'- {r["id"]}, {r["agent"]}: "{r["text"]}"' for r in requests]
    example = requests[0]["id"]
    lines += [
        "",
        "If a claim is yours, answer it in one line of its own before your STEELMAN sentence, either",
        f"CLAIM {example}: [source: <publication, organisation or URL>]",
        "or, when you cannot name a source or it was your own estimate,",
        f"CLAIM {example}: withdrawn",
        "Never invent a source: a withdrawn claim costs you less than a made-up one. "
        "Do not answer for another speaker, and do not rely on a claim that was withdrawn.",
    ]
    return "\n".join(lines)
