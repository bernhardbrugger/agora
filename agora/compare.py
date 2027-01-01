"""Comparison page: two debates on the same topic side by side, as one self-contained HTML file.

Everything on the page is computed from the two JSON transcripts, no model involved. Like the
replay page it loads nothing from outside and escapes every string from the transcripts.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Optional

from agora.replay import _CSS, DISCLAIMER, _write_page, load_transcript
from agora.scorecard import build_scorecard, latest_cruxes, stance

NOTE = (
    "Two runs of the same model on the same topic already differ by chance. One pair of debates shows what "
    "was different, not why, and not which one is right."
)

_COMPARE_CSS = """
main{max-width:1080px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start}
.pair>.turn{margin:0;min-width:0}
th,td{text-align:left;vertical-align:top}
td{overflow-wrap:anywhere;min-width:5.5em}
.chip{display:inline-block;margin:1px;padding:0 .45em;border-radius:3px;border:1px solid var(--none);white-space:nowrap}
.chip.for{border-color:var(--for);color:var(--for)}.chip.against{border-color:var(--against);color:var(--against)}
.headline{font-size:1.1rem}
@media (max-width:640px){.pair{grid-template-columns:1fr}}
"""


def _topic_key(topic: str) -> str:
    """The topic without differences in case, spacing and closing punctuation."""
    return " ".join(topic.split()).rstrip(" .?!").casefold()


def same_topic(a: dict, b: dict) -> bool:
    return _topic_key(a["topic"]) == _topic_key(b["topic"])


def _setup(t: dict) -> list[tuple[str, str]]:
    """What can make two debates differ before anybody speaks, as (label, value)."""
    fmt = t.get("format")
    return [
        ("Model", t["provider"]),
        ("Format", fmt["name"] if fmt else "none"),
        ("Rounds", f"{len(t['rounds'])} of {t['planned_rounds']} planned"),
        ("Speakers", ", ".join(a["name"] for a in t["agents"])),
        ("Evidence cards", ", ".join(c["title"] for c in t.get("evidence") or []) or "none"),
        ("Asked for sources", "yes" if t.get("ask_sources") else "no"),
    ]


def _stances(t: dict) -> dict[str, list[tuple[int, Optional[str]]]]:
    """Per speaker the stance of every round they spoke in; None without a POSITION: line."""
    out: dict[str, list[tuple[int, Optional[str]]]] = {a["name"]: [] for a in t["agents"]}
    for r in t["rounds"]:
        for turn in r["turns"]:
            said = stance(turn["polarity"]) if turn["position"] else None
            out.setdefault(turn["agent"], []).append((r["number"], said))
    return out


def _final_consensus(t: dict) -> Optional[int]:
    """The last round's score in whole percent, as shown on the page; None without a score."""
    score = t["rounds"][-1]["consensus"] if t["rounds"] else None
    return None if score is None else round(score * 100)


def build_comparison(a: dict, b: dict) -> dict:
    """The numbers behind the page: speakers, consensus per round and what was still open."""
    cards = [build_scorecard(a), build_scorecard(b)]
    rows = [{r["name"]: r for r in card["agents"]} for card in cards]
    stances = [_stances(a), _stances(b)]
    speakers = []
    for name in [*rows[0], *(n for n in rows[1] if n not in rows[0])]:
        present = [name in side for side in rows]
        closing = [side[name]["closing"] if name in side else None for side in rows]
        speakers.append({
            "name": name,
            "present": present,
            "stances": [side.get(name, []) for side in stances],
            "closing": closing,
            # None: cannot be compared (absent from one debate, or never stated a position there)
            "same_closing": closing[0] == closing[1] if None not in closing else None,
        })
    scores = [
        {r["number"]: None if r["consensus"] is None else round(r["consensus"] * 100) for r in t["rounds"]}
        for t in (a, b)
    ]
    return {
        "speakers": speakers,
        "consensus": [
            {"round": n, "held": [n in side for side in scores], "percent": [side.get(n) for side in scores]}
            for n in sorted({*scores[0], *scores[1]})
        ],
        "final_consensus": [_final_consensus(a), _final_consensus(b)],
        "scorecards": cards,
        "cruxes": [dict(latest_cruxes(card)) for card in cards],
    }


def headline(comparison: dict) -> str:
    """One or two sentences with the main difference; contains no text from the transcripts."""
    comparable = [s for s in comparison["speakers"] if s["same_closing"] is not None]
    if comparable:
        changed = sum(1 for s in comparable if not s["same_closing"])
        first = f"{changed} of {len(comparable)} comparable speaker(s) ended with a different stance."
    else:
        first = "No speaker stated a position in both debates, so closing stances cannot be compared."
    a, b = ("no score" if p is None else f"{p}%" for p in comparison["final_consensus"])
    return f"{first} Final consensus: A {a}, B {b}."


def _chips(stances: list[tuple[int, Optional[str]]]) -> str:
    return " ".join(
        f'<span class="chip {s or "none"}">R{int(n)} {s or "-"}</span>' for n, s in stances
    )


def _closing_cell(speaker: dict) -> str:
    if not all(speaker["present"]):
        return f"only in {'A' if speaker['present'][0] else 'B'}"
    if speaker["same_closing"] is None:
        return "not comparable: no position stated"
    a, b = speaker["closing"]
    return f"same ({a})" if speaker["same_closing"] else f"different ({a} / {b})"


def _consensus_cell(held: bool, percent: Optional[int]) -> str:
    if not held:
        return "not held"
    if percent is None:
        return "no score"
    return f'{percent}%<div class="bar"><span style="width:{percent}%"></span></div>'


def _table(head: list[str], rows: list[list[str]]) -> str:
    """One table that scrolls inside the page. Cells are HTML: the caller escapes."""
    return "\n".join([
        '<div class="scroll"><table><thead><tr>' + "".join(f'<th scope="col">{h}</th>' for h in head)
        + "</tr></thead><tbody>",
        *("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows),
        "</tbody></table></div>",
    ])


def render_comparison(a: dict, b: dict) -> str:
    """Return the comparison page for two transcripts as one HTML string."""
    e = escape  # quote=True by default: safe in text and in attribute values
    c = build_comparison(a, b)
    out: list[str] = []
    add = out.append

    def pair(left: str, right: str) -> None:
        add(f'<div class="pair"><div class="turn"><h3>A</h3>{left}</div>'
            f'<div class="turn"><h3>B</h3>{right}</div></div>')

    def table(head: list[str], rows: list[list[str]]) -> None:
        add(_table(head, rows))

    add("<!doctype html>")
    add('<html lang="en"><head><meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width, initial-scale=1">')
    add("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">")
    add(f"<title>Two debates: {e(a['topic'])}</title>")
    add(f"<style>{_CSS}{_COMPARE_CSS}</style></head><body><main>")

    add("<header><small>agora debate comparison</small>")
    add(f"<h1>{e(a['topic'])}</h1>")
    if not same_topic(a, b):
        add(f'<p class="note"><strong>Different topics.</strong> B debated: {e(b["topic"])}</p>')
    add(f'<p class="headline">{e(headline(c))}</p>')
    add(f'<p class="note">{e(NOTE)}</p>')
    disclaimers = dict.fromkeys(t["format"]["disclaimer"] for t in (a, b) if t.get("format"))
    for text in disclaimers:
        add(f'<p class="note"><strong>Disclaimer:</strong> {e(text)}</p>')
    add(f'<p class="note">{e(DISCLAIMER)}</p></header>')

    add("<h2>Setup</h2>")
    setup = [[e(label), e(left), e(right), "same" if left == right else "<strong>different</strong>"]
             for (label, left), (_, right) in zip(_setup(a), _setup(b))]
    table(["", "A", "B", ""], [["Written", e(a["created"]), e(b["created"]), ""], *setup])

    add("<h2>Positions</h2>")
    table(["Speaker", "A", "B", "Closing stance"], [
        [e(s["name"]), _chips(s["stances"][0]), _chips(s["stances"][1]), e(_closing_cell(s))]
        for s in c["speakers"]
    ])
    add('<p class="meta">Stance per round from each speech\'s POSITION: line; "-" means the line was missing. '
        "Speakers are matched by name. The closing stance is the last one stated.</p>")

    add("<h2>Consensus</h2>")
    rows = []
    for r in c["consensus"]:
        left, right = r["percent"]
        diff = "" if left is None or right is None else f"{right - left:+d} points" if left != right else "same"
        rows.append([f"Round {int(r['round'])}", _consensus_cell(r["held"][0], left),
                     _consensus_cell(r["held"][1], right), diff])
    table(["", "A", "B", "B compared with A"], rows)
    add('<p class="meta">How close the speeches of a round were, not who is right. The score depends on the number '
        "of speakers, so compare it with care when the panels differ.</p>")

    add("<h2>Open questions</h2>")
    add('<p class="meta">Each speaker\'s latest CRUX: line, the question that would change their position.</p>')
    cruxes = []
    for s in c["speakers"]:
        said = [side.get(s["name"]) for side in c["cruxes"]]
        if any(said):
            cruxes.append([e(s["name"]), *(f"{e(x['text'])} <small>(round {int(x['round'])})</small>" if x else "-"
                                           for x in said)])
    if cruxes:
        table(["Speaker", "A", "B"], cruxes)
    else:
        add("<p>No speaker named a crux in either debate.</p>")

    add("<h2>Scorecards</h2>")
    ca, cb = c["scorecards"]

    def count(label: str, value) -> list[str]:
        return [label, str(value(ca)), str(value(cb))]

    table(["", "A", "B"], [
        count("Speakers who changed position", lambda k: f"{len(k['moved'])} of {len(k['agents'])}"),
        count("Repeated sentences", lambda k: k["repeats"]),
        count("Sources cited", lambda k: sum(len(x["sources"]) for x in k["agents"])),
        count("Unsupported claims", lambda k: k["unsupported"]),
        count("Steelman lines given / asked", lambda k: f"{k['steelmen']} / {k['steelman_due']}"),
        count("Crux lines given / asked", lambda k: f"{k['cruxes']} / {k['crux_due']}"),
    ])
    add('<p class="meta">Totals of the scorecard in each report. They grow with the number of rounds and speakers. '
        "agora does not check sources or claims.</p>")

    add("<h2>Moderator synthesis</h2>")
    pair(*(f'<div class="text">{e(t["synthesis"])}</div>' for t in (a, b)))
    add("</main></body></html>")
    return "\n".join(out) + "\n"



def write_comparison(
    first: str | Path, second: str | Path, output: str | Path | None = None, any_topic: bool = False
) -> tuple[str, str]:
    """Compare two transcript files; return the page's path and the headline.

    The page goes next to the first transcript unless ``output`` is given. Raises ``ValueError``
    for the same file twice, for a file that is no transcript or an unfinished debate, and for two different topics
    unless ``any_topic`` is set (the page then says so).
    """
    first, second = Path(first), Path(second)
    if first.resolve() == second.resolve():
        raise ValueError(f"{first} was given twice; a comparison needs two transcripts")
    a, b = load_transcript(first), load_transcript(second)
    for path, t in ((first, a), (second, b)):
        if "unfinished" in t:
            raise ValueError(f"{path} is an unfinished debate; its last stances are no result to compare")
    if not any_topic and not same_topic(a, b):
        raise ValueError(
            f"the topics differ: {a['topic']!r} and {b['topic']!r}; pass --any-topic to compare them anyway"
        )
    page = render_comparison(a, b)
    target = Path(output) if output else first.with_name(f"{first.stem}_vs_{second.stem}.html")
    _write_page(target, page, first, second)
    return str(target), headline(build_comparison(a, b))
