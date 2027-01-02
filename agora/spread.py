"""Spread page: several runs of the same debate, to see how much of the result is chance.

One debate shows one outcome. Repeating it with the same setup shows how often each speaker
ends for or against and how far the consensus score moves. Everything is computed from the JSON
transcripts, no model involved. Like the replay page the result loads nothing from outside and
escapes every string from the transcripts.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from html import escape
from pathlib import Path
from statistics import median
from typing import Iterator, Optional, Sequence
from urllib.parse import quote

from agora.claims import MAX_PER_SPEAKER
from agora.compare import _COMPARE_CSS, _topic_key
from agora.replay import _CSS, DISCLAIMER, REPLAY_MARK, _write_page, check_transcript
from agora.scorecard import build_scorecard, latest_cruxes
from agora.transcript import SCHEMA_ID as TRANSCRIPT_ID

NUMBERS_ID = "agora.spread"
SERIES_NUMBERS_ID = "agora.series_comparison"  # written by series.py, known here because both are passed over
NUMBERS_VERSION = 1  # raise it when a reader of the --json file would break
MAX_SERIES_NAMED = 10
_INSIDE_A_SERIES = "{} is inside a series, a folder that should hold only its runs; choose another folder"

STANCES = ("for", "against", "neutral")
NO_POSITION = "no position"
OUTCOMES = ("sourced", "withdrawn", "open")
OUTCOMES_MEAN = (
    "Sourced means the speaker named something, not that it exists: agora did not open or check the sources, "
    "and a model can invent one. Open means neither a source nor a withdrawal came. Claims of the last round are "
    f"not asked about, and at most {MAX_PER_SPEAKER} per speaker and round, so the number of requests is not the "
    "number of unsupported claims."
)

_SPREAD_CSS = """
.range{position:relative;height:10px;min-width:9em;background:var(--line);border-radius:5px;margin-top:4px}
.range span{position:absolute;top:0;height:100%;min-width:3px;background:var(--accent);opacity:.45;border-radius:5px}
.range i{position:absolute;top:-3px;width:3px;height:16px;margin-left:-1px;background:var(--fg)}
.split{display:flex;height:14px;min-width:9em;border-radius:3px;overflow:hidden;background:var(--line);margin-top:4px}
.split .for{background:var(--for)}.split .against{background:var(--against)}
.split .neutral{background:var(--none)}
.split .sourced{background:var(--accent)}.split .withdrawn{background:var(--muted)}
.split .open{background:var(--none)}
details{margin:.5em 0}summary{cursor:pointer;overflow-wrap:anywhere}
"""


def _phone_css(labelled: tuple[str, ...], rules: str) -> str:
    """The rules that wrap the rows of ``_wrapping_table`` on a narrow screen instead of letting them run out of view.

    A cell matched by ``labelled`` shows its column head itself (``data-label``), because the head is no longer
    above it; ``rules`` places the cells of each kind of table.
    """
    return """
@media (max-width:640px){
.wrap{position:relative}
.wrap table,.wrap thead,.wrap tbody{display:block}
.wrap thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.wrap tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:4px 14px;padding:8px 0;border-bottom:1px solid var(--line)}
.wrap td{min-width:0;padding:0;border:0}
.wrap td:empty{display:none}
.wrap .split,.wrap .range{min-width:0}
""" + ",".join(f"{cell}::before" for cell in labelled) + (
        "{content:attr(data-label);display:block;color:var(--muted);font-size:.8rem}" + rules + "}\n"
    )


_SPREAD_PHONE_CSS = _phone_css(
    labelled=(
        ".closing td:nth-child(3)", ".rounds td:nth-child(n+2)", ".asked td:nth-child(n+3)", ".runs td:nth-child(n+2)",
    ),
    rules="""
.closing td:first-child,.rounds td:first-child,.asked td:first-child,.runs td:first-child{grid-column:1/-1}
.rounds tr{grid-template-columns:repeat(4,minmax(0,1fr))}
.rounds td:last-child,.asked td:nth-child(2),.runs td:last-child{grid-column:1/-1}
.runs td:first-child{font-weight:700}
.runs td:first-child::before{content:attr(data-label) " "}
.runs td:nth-last-child(3){grid-column:1}
""",
)


def _runs_css(speakers: int) -> str:
    """The table of all runs on a screen wider than a phone: the file name has a line of its own below its run.

    In a column of its own a file name made the table wider than the page. All rows share the columns of the table
    (``subgrid``), so each stance stays below its speaker.
    """
    return f"""
@media (min-width:641px){{
.runs table{{display:grid;grid-template-columns:auto repeat({speakers},minmax(5.5em,1fr)) repeat(2,fit-content(6.5em))}}
.runs thead,.runs tbody,.runs tr{{display:grid;grid-column:1/-1;grid-template-columns:subgrid}}
.runs tr{{border-bottom:1px solid var(--line)}}
.runs th,.runs td{{min-width:auto;border:0;overflow-wrap:break-word}}
.runs th{{hyphens:auto}}
.runs th:last-child,.runs td:last-child{{grid-column:2/-1;min-width:0;padding-top:0}}
.runs .chip{{white-space:normal}}
.runs th:last-child,.runs .file{{color:var(--muted);font-weight:400}}
}}
.runs a{{color:var(--accent)}}
"""


def could_still_differ(runs: int) -> float:
    """Upper 95% limit for how often another result can still occur after ``runs`` identical ones."""
    return 1 - 0.05 ** (1 / runs)


def _setup(t: dict) -> dict[str, object]:
    """Everything recorded in a transcript that must be equal for two debates to be repeats."""
    fmt = t.get("format")
    return {
        "model": t["provider"],
        "format": fmt["id"] if fmt else None,
        "planned rounds": t["planned_rounds"],
        "speakers": [(a["name"], a.get("role", "")) for a in t["agents"]],
        "evidence cards": [(c["title"], c["text"]) for c in t.get("evidence") or []],
        "asked for sources": bool(t.get("ask_sources")),
    }


def _percentages(scores: list[Optional[float]]) -> Optional[dict]:
    """Lowest, middle and highest score in whole percent; None when no run had a score."""
    known = [s for s in scores if s is not None]
    if not known:
        return None
    return {
        "low": round(min(known) * 100), "median": round(median(known) * 100),
        "high": round(max(known) * 100), "scores": len(known),
    }


def _source_requests(cards: list[dict], names: list[str]) -> Optional[dict]:
    """What came back when the moderator asked for sources, per speaker over all runs.

    None when no run had ``--ask-sources``. Runs without the switch are left out: nobody was
    asked there, which is not the same as having nothing to answer for.
    """
    asked = [card for card in cards if card["source_requests"] is not None]
    if not asked:
        return None
    speakers = []
    for name in names:
        # one list of outcomes per run the speaker was in
        per_run = [
            [r["outcome"] for r in card["source_requests"] if r["agent"] == name]
            for card in asked if any(a["name"] == name for a in card["agents"])
        ]
        said = [outcome for run in per_run for outcome in run]
        open_each = [run.count("open") for run in per_run if run]
        speakers.append({
            "name": name,
            "runs": len(per_run),
            "runs_asked": len(open_each),
            "claims": len(said),
            "counts": {o: said.count(o) for o in OUTCOMES},
            "open_per_run": (min(open_each), max(open_each)) if open_each else None,
        })
    return {"runs": len(asked), "claims": sum(s["claims"] for s in speakers), "speakers": speakers}


def read_transcripts(files: Sequence[Path]) -> tuple[list[Path], list[dict], list[str]]:
    """The transcripts among ``files`` with their paths, and the names of the files in which agora saved numbers.

    Such a numbers file is no run and is passed over; any other file that is no transcript raises ``ValueError``.
    """
    paths, transcripts, numbers = [], [], []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:  # these do not name the file
            raise ValueError(f"{path} is not valid JSON: {exc}") from exc
        if isinstance(data, dict) and data.get("schema") in (NUMBERS_ID, SERIES_NUMBERS_ID):
            numbers.append(path.name)
        else:
            transcripts.append(check_transcript(data, path))
            paths.append(path)
    return paths, transcripts, numbers


def series_files(folder: Path) -> list[Path]:
    """Every ``.json`` file directly in ``folder``; fewer than two are no series."""
    files = sorted(folder.glob("*.json"))
    if len(files) < 2:
        raise ValueError(f"{folder} has {len(files)} transcript(s) (.json); a series needs at least two runs")
    return files


def without_unfinished(paths: list[Path], transcripts: list[dict]) -> tuple[list[Path], list[dict], list[str]]:
    """The finished debates with their paths, and the file names of those that broke off: they are no runs."""
    finished = [(path, t) for path, t in zip(paths, transcripts) if "unfinished" not in t]
    left_out = [path.name for path, t in zip(paths, transcripts) if "unfinished" in t]
    return [path for path, _ in finished], [t for _, t in finished], left_out


def left_out_text(unfinished: list[str], numbers: list[str]) -> str:
    """One sentence for each kind of file that is no run, with the names, or nothing."""
    out = []
    if unfinished:
        out.append(f"Not counted, because the debate broke off: {', '.join(unfinished)}.")
    if numbers:
        out.append(f"Passed over, numbers saved by agora and no debate: {', '.join(numbers)}.")
    return " ".join(out)


def build_spread(transcripts: list[dict], left_out: str = "") -> dict:
    """The numbers behind the page, in the order the transcripts were given; ``left_out`` is `left_out_text`."""
    cards = [build_scorecard(t) for t in transcripts]
    by_name = [{a["name"]: a for a in card["agents"]} for card in cards]
    names = list(dict.fromkeys(name for side in by_name for name in side))
    speakers = []
    for name in names:
        # None: the speaker was not in that debate
        closing = [(side[name]["closing"] or NO_POSITION) if name in side else None for side in by_name]
        here = [c for c in closing if c is not None]
        counts = {s: here.count(s) for s in (*STANCES, NO_POSITION) if s in here}
        speakers.append({
            "name": name,
            "closing": closing,
            "runs": len(here),
            "counts": counts,
            "moved": sum(1 for side in by_name if name in side and side[name]["moved"]),
            "always": here[0] if len(counts) == 1 and len(here) == len(cards) and here[0] != NO_POSITION else None,
        })

    rounds = []
    for number in sorted({r["number"] for t in transcripts for r in t["rounds"]}):
        scores = [r["consensus"] for t in transcripts for r in t["rounds"] if r["number"] == number]
        rounds.append({"round": number, "held": len(scores), "percent": _percentages(scores)})
    last = [t["rounds"][-1]["consensus"] if t["rounds"] else None for t in transcripts]

    first = _setup(transcripts[0])
    return {
        "runs": len(transcripts),
        "left_out": left_out,
        "differs": [key for key in first if any(_setup(t)[key] != first[key] for t in transcripts[1:])],
        "canned": any(t["provider"].startswith("dryrun/") for t in transcripts),
        "speakers": speakers,
        "rounds": rounds,
        "final": _percentages(last),
        "final_each": [None if s is None else round(s * 100) for s in last],
        "cruxes": [dict(latest_cruxes(card)) for card in cards],
        "source_requests": _source_requests(cards, names),
    }


def headline(spread: dict) -> str:
    """Two sentences with the result; contains no text from the transcripts."""
    speakers = spread["speakers"]
    same = sum(1 for s in speakers if s["always"])
    final = spread["final"]
    consensus = (
        f"Final consensus: {final['low']}% to {final['high']}%, median {final['median']}%." if final
        else "No run has a consensus score."
    )
    return (
        f"{same} of {len(speakers)} speaker(s) ended with the same stance in all {spread['runs']} runs. {consensus}"
    )


def counts_text(speaker: dict) -> str:
    """``for 4, against 1``"""
    return ", ".join(f"{stance} {n}" for stance, n in speaker["counts"].items())


def requests_text(speaker: dict) -> str:
    """``asked about 5 claim(s) in 2 of 3 runs: 1 sourced, 1 withdrawn, 3 left open``"""
    if not speaker["runs"]:
        return "in no run that asked for sources"
    if not speaker["claims"]:
        return f"asked about no claim in {speaker['runs']} run(s)"
    c = speaker["counts"]
    return (
        f"asked about {speaker['claims']} claim(s) in {speaker['runs_asked']} of {speaker['runs']} runs: "
        f"{c['sourced']} sourced, {c['withdrawn']} withdrawn, {c['open']} left open"
    )


def requests_note(requests: dict, runs: int) -> str:
    """How to read the counts of the source requests; contains no text from the transcripts."""
    out = ""
    if requests["runs"] < runs:
        out = f"Only {requests['runs']} of {runs} runs asked for sources; the others are not counted here. "
    if not requests["claims"]:
        return out + "The moderator was set to ask for missing sources, but no claim before the last round needed one."
    return out + OUTCOMES_MEAN


def notes(spread: dict) -> list[str]:
    """What the reader has to know before trusting the numbers."""
    out = [spread["left_out"]] if spread["left_out"] else []
    if spread["differs"]:
        out.append(
            f"These debates are not pure repeats, they differ in: {', '.join(spread['differs'])}. "
            "The spread below mixes that with chance."
        )
    if spread["canned"]:
        out.append("Canned --dry-run replies are the same every time, so this shows the layout, not a real spread.")
    limit = round(could_still_differ(spread["runs"]) * 100)
    out.append(
        f"After {spread['runs']} runs, even a result that came out the same every time could still come out "
        f"differently in up to {limit}% of further runs (95% confidence limit). A stable result means the model "
        "keeps saying it, not that it is right."
    )
    return out


def _split(speaker: dict) -> str:
    parts = "".join(
        f'<span class="{s}" style="width:{100 * speaker["counts"][s] / speaker["runs"]:.2f}%"></span>'
        for s in STANCES if s in speaker["counts"]
    )
    return f'{escape(counts_text(speaker))}<div class="split" aria-hidden="true">{parts}</div>'


def _requests_row(speaker: dict) -> list[str]:
    name = escape(speaker["name"])
    runs = f"{speaker['runs_asked']} of {speaker['runs']}" if speaker["runs"] else "not there"
    if not speaker["claims"]:
        return [name, "no request" if speaker["runs"] else "-", "-", runs]
    counts, (low, high) = speaker["counts"], speaker["open_per_run"]
    parts = "".join(
        f'<span class="{o}" style="width:{100 * counts[o] / speaker["claims"]:.2f}%"></span>'
        for o in OUTCOMES if counts[o]
    )
    said = ", ".join(f"{o} {counts[o]}" for o in OUTCOMES if counts[o])
    return [
        name, f'{said}<div class="split" aria-hidden="true">{parts}</div>',
        str(low) if low == high else f"{low} to {high}", runs,
    ]


def _wrapping_table(kind: str, head: list[str], rows: list[list[str]]) -> str:
    """A table that wraps its rows on a narrow screen, ``kind`` says how. Cells are HTML: the caller escapes."""
    return "\n".join([
        f'<div class="scroll wrap {kind}"><table><thead><tr>' + "".join(f'<th scope="col">{h}</th>' for h in head)
        + "</tr></thead><tbody>",
        *(
            "<tr>" + "".join(f'<td data-label="{h}">{cell}</td>' for h, cell in zip(head, row)) + "</tr>"
            for row in rows
        ),
        "</tbody></table></div>",
    ])


def _range(percent: Optional[dict]) -> str:
    if percent is None:
        return "no score"
    low, mid, high = percent["low"], percent["median"], percent["high"]
    return (
        f'<div class="range" aria-hidden="true"><span style="left:{low}%;width:{high - low}%"></span>'
        f'<i style="left:{mid}%"></i></div>'
    )


def _replay_link(transcript: Path, page: Path) -> Optional[str]:
    """The address, as seen from ``page``, of the replay page next to ``transcript``; None when there is none.

    Only a replay in the folder of ``page`` or below it: such a link survives moving the folder, and it cannot carry
    the names of other folders of this computer into a page that is made to be shared.
    """
    replay = transcript.parent.resolve() / transcript.with_suffix(".html").name
    page = page.parent.resolve() / page.name
    try:
        inside = replay.relative_to(page.parent)
        # the page itself can have that name (--output), and so can any other page
        if replay == page or REPLAY_MARK not in replay.read_text(encoding="utf-8"):
            return None
    except (OSError, ValueError):  # not below the page; not there or not readable; no UTF-8
        return None
    return quote(os.fsencode(inside.as_posix()))


def render_spread(
    transcripts: list[dict], labels: list[str], left_out: str = "", replays: Sequence[Optional[str]] = ()
) -> str:
    """Return the spread page as one HTML string; ``labels`` name the runs (file names), ``replays`` are the
    addresses of their replay pages, None for a run without one."""
    e = escape  # quote=True by default: safe in text and in attribute values
    s = build_spread(transcripts, left_out)
    first = transcripts[0]
    n = s["runs"]
    out: list[str] = []
    add = out.append

    def table(kind: str, head: list[str], rows: list[list[str]]) -> None:
        add(_wrapping_table(kind, head, rows))

    add("<!doctype html>")
    add('<html lang="en"><head><meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width, initial-scale=1">')
    add("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">")
    add(f"<title>{n} runs: {e(first['topic'])}</title>")
    css = _CSS + _COMPARE_CSS + _SPREAD_CSS + _SPREAD_PHONE_CSS + _runs_css(len(s["speakers"]))
    add(f"<style>{css}</style></head><body><main>")

    add(f"<header><small>agora: one debate, {n} runs</small>")
    add(f"<h1>{e(first['topic'])}</h1>")
    add(f'<p class="headline">{e(headline(s))}</p>')
    fmt = first.get("format")
    models = ", ".join(dict.fromkeys(t["provider"] for t in transcripts))
    add(f'<p class="meta">{e(models)} · {int(first["planned_rounds"])} planned rounds · '
        f'format: {e(fmt["name"]) if fmt else "none"}</p>')
    for text in notes(s):
        add(f'<p class="note">{e(text)}</p>')
    for text in dict.fromkeys(t["format"]["disclaimer"] for t in transcripts if t.get("format")):
        add(f'<p class="note"><strong>Disclaimer:</strong> {e(text)}</p>')
    add(f'<p class="note">{e(DISCLAIMER)}</p></header>')

    add("<h2>Where each speaker ended</h2>")
    table("closing", ["Speaker", "Closing stance", "Changed position"], [
        [e(x["name"]), _split(x), f"in {x['moved']} of {x['runs']} runs"] for x in s["speakers"]
    ])
    add('<p class="meta">The closing stance is the last one stated in a POSITION: line, found by simple word '
        'matching; "neutral" can also mean that no known word was in the line.</p>')

    add("<h2>Consensus</h2>")

    def consensus_row(label: str, held: str, percent: Optional[dict]) -> list[str]:
        numbers = [f"{percent[k]}%" for k in ("low", "median", "high")] if percent else ["-"] * 3
        return [label, held, *numbers, _range(percent)]

    rows = [consensus_row(f"Round {int(r['round'])}", str(r["held"]), r["percent"]) for r in s["rounds"]]
    if any(r["held"] != n for r in s["rounds"]):  # runs of different length end in different rounds
        rows.append(consensus_row("<strong>Last round of each run</strong>", str(n), s["final"]))
    table("rounds", ["", "Runs", "Lowest", "Median", "Highest", "0 to 100%"], rows)
    add('<p class="meta">How close the speeches of a round were, not who is right. The band runs from the lowest to '
        "the highest run, the mark is the median.</p>")

    requests = s["source_requests"]
    if requests is not None:
        add("<h2>When asked for a source</h2>")
        if requests["claims"]:
            table(
                "asked",
                ["Speaker", "What came back, claims", "Left open per run", "Runs with a request"],
                [_requests_row(x) for x in requests["speakers"]],
            )
        add(f'<p class="meta">{e(requests_note(requests, n))}</p>')

    def file_cell(i: int) -> str:
        name = f'<span class="file">{e(labels[i])}</span>'
        if not any(replays[i:i + 1]):
            return name
        return f'{name} <a href="{e(replays[i])}" aria-label="Replay of run {i + 1}">replay</a>'

    add("<h2>Every run</h2>")
    table("runs", ["Run", *(e(x["name"]) for x in s["speakers"]), "Rounds", "Final consensus", "Transcript"], [
        [
            str(i + 1),
            *(f'<span class="chip {x["closing"][i]}">{x["closing"][i]}</span>' if x["closing"][i] else "not there"
              for x in s["speakers"]),
            str(len(t["rounds"])),
            "no score" if s["final_each"][i] is None else f"{s['final_each'][i]}%",
            file_cell(i),
        ]
        for i, t in enumerate(transcripts)
    ])

    add("<h2>Open questions</h2>")
    add('<p class="meta">Each speaker\'s latest CRUX: line per run, the question that would change their position.</p>')
    asked = False
    for x in s["speakers"]:
        said = [(i, side[x["name"]]["text"]) for i, side in enumerate(s["cruxes"], 1) if x["name"] in side]
        if said:
            asked = True
            add(f"<details><summary>{e(x['name'])} ({len(said)} of {x['runs']} runs)</summary><ul>")
            out.extend(f"<li>Run {i}: {e(text)}</li>" for i, text in said)
            add("</ul></details>")
    if not asked:
        add("<p>No speaker named a crux in any run.</p>")

    add("<h2>Moderator syntheses</h2>")
    for i, t in enumerate(transcripts, 1):
        add(f'<details><summary>Run {i}</summary><div class="turn"><div class="text">{e(t["synthesis"])}'
            "</div></div></details>")
    add("</main></body></html>")
    return "\n".join(out) + "\n"


def _setup_numbers(t: dict, spread: dict, name: Optional[str]) -> dict:
    """One series as the --json files describe it; ``t`` is its first run."""
    fmt, final = t.get("format"), spread["final"]
    return {
        "name": name,
        "topic": t["topic"],
        "runs": spread["runs"],
        "model": t["provider"],
        "format": fmt["id"] if fmt else None,
        "planned_rounds": t["planned_rounds"],
        "asked_for_sources": bool(t.get("ask_sources")),
        "canned": spread["canned"],
        "differs_inside": spread["differs"],
        "consensus_percent": _percent_numbers(final),
        "consensus_percent_each_run": spread["final_each"],
    }


def _percent_numbers(percent: Optional[dict]) -> dict:
    return {k: percent and percent[k] for k in ("low", "median", "high")}


def _stance_key(stance: str) -> str:
    return stance.replace(" ", "_")


def _stance_numbers(speaker: dict) -> dict:
    return {
        "runs": speaker["runs"],
        **{_stance_key(s): speaker["counts"].get(s, 0) for s in (*STANCES, NO_POSITION)},
    }


def _request_numbers(speaker: dict) -> dict:
    return {
        "runs": speaker["runs"], "runs_with_a_request": speaker["runs_asked"], "claims": speaker["claims"],
        **speaker["counts"],
    }


def spread_numbers(
    transcripts: list[dict], labels: list[str], name: Optional[str] = None, left_out: str = ""
) -> dict:
    """What `--json` writes: the numbers of the page under stable keys, None where the page has nothing to say.

    Keys that `agora compare --json` has too mean the same there. ``labels`` name the runs, ``name`` the series.
    """
    s = build_spread(transcripts, left_out)
    requests = s["source_requests"]
    return {
        "schema": NUMBERS_ID,
        "schema_version": NUMBERS_VERSION,
        "series": _setup_numbers(transcripts[0], s, name),
        "speakers": [
            {
                "name": x["name"],
                **_stance_numbers(x),
                "runs_with_a_changed_position": x["moved"],
                "same_in_all_runs": x["always"],
            }
            for x in s["speakers"]
        ],
        "rounds": [
            {"round": r["round"], "runs": r["held"], "consensus_percent": _percent_numbers(r["percent"])}
            for r in s["rounds"]
        ],
        "source_requests": requests and {
            "runs": requests["runs"],
            "claims": requests["claims"],
            "speakers": [
                {
                    "name": x["name"],
                    **_request_numbers(x),
                    "open_per_run": x["open_per_run"] and dict(zip(("low", "high"), x["open_per_run"])),
                }
                for x in requests["speakers"]
            ],
        },
        "each_run": [
            {
                "transcript": label,
                "rounds": len(t["rounds"]),
                "consensus_percent": s["final_each"][i],
                "closing": {x["name"]: x["closing"][i] and _stance_key(x["closing"][i]) for x in s["speakers"]},
            }
            for i, (label, t) in enumerate(zip(labels, transcripts))
        ],
        "could_still_differ": could_still_differ(s["runs"]),
        "headline": headline(s),
        "notes": notes(s),
        "disclaimers": [
            *dict.fromkeys(t["format"]["disclaimer"] for t in transcripts if t.get("format")), DISCLAIMER,
        ],
    }


def _last_run(folder: Path) -> Optional[str]:
    """When the newest run of the series in ``folder`` was written; None when `agora compare` would not take the
    folder as a series now. One foreign ``.json`` in it ends that, a numbers file of agora does not."""
    from agora.series import _load_series  # avoid an import cycle

    try:
        return max(str(t.get("created", "")) for t in _load_series(folder)[1])
    except (ValueError, OSError, KeyError, TypeError):  # what the command turns into an error message
        return None


@contextmanager
def naming_series_in(folder: Path) -> Iterator[None]:
    """When ``folder`` turns out to be no series, add the series in the folders directly in it to the error.

    Each path gets a line of its own, newest series first, so that it can be copied.
    """
    try:
        yield
    except ValueError as exc:
        try:
            found = [(last, sub) for sub in sorted(folder.iterdir()) if sub.is_dir()
                     and (last := _last_run(sub)) is not None]
        except OSError:
            found = []
        if not found:
            raise
        found.sort(key=lambda item: item[0], reverse=True)
        lines = [str(sub) for _, sub in found[:MAX_SERIES_NAMED]]
        head = f"{folder} holds {len(found)} series; give the folder of one of them"
        if len(found) > len(lines):
            head += f" (the newest {len(lines)} are listed)"
        raise ValueError("\n".join([str(exc), f"{head}:", *lines])) from exc


def refuse_a_harmful_place(target: Path) -> None:
    """Raise ``ValueError`` when numbers in ``target`` would replace a saved debate or spoil a finished series."""
    if target.is_file():  # a folder there cannot hold a debate; writing fails later, after the page
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:  # not JSON, so no transcript
            data = None
        if isinstance(data, dict) and data.get("schema") == TRANSCRIPT_ID:
            raise ValueError(f"refusing to overwrite a transcript: {target}")
    if target.suffix.lower() == ".json" and _last_run(target.resolve().parent) is not None:
        raise ValueError(_INSIDE_A_SERIES.format(target))


def _check_numbers_target(target: Path, page: Path, folders: list[Path]) -> None:
    """Refuse a place for the numbers that would cost the user a debate, the page or the next look at the series."""
    if target.resolve() == page.resolve():
        raise ValueError(f"the page and the numbers cannot both go to {target}")
    refuse_a_harmful_place(target)
    if target.suffix.lower() == ".json" and target.resolve().parent in folders:  # also when they are no series yet
        raise ValueError(_INSIDE_A_SERIES.format(target))


class NumbersNotWritten(OSError):
    """The page is finished, the numbers file could not be written; ``written`` is what the call would have returned."""

    def __init__(self, target: Path, reason: OSError, written: tuple[str, dict]):
        super().__init__(f"the page is written, but not the numbers: cannot write {target}: {reason}")
        self.written = written


def _write_numbers(target: Path, numbers: dict, written: tuple[str, dict]) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(numbers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise NumbersNotWritten(target, exc, written) from exc


def _read_runs(paths: list[Path]) -> tuple[list[Path], list[Path], list[dict], str]:
    """Every debate among ``paths``, the finished ones, which must be repeats on one topic, with their transcripts,
    and what to say about the other files."""
    if len(paths) < 2:
        raise ValueError("a spread needs at least two transcripts of the same debate")
    seen = set()
    for path in paths:
        if path.resolve() in seen:
            raise ValueError(f"{path} was given twice; it would count as two runs")
        seen.add(path.resolve())
    debates, transcripts, numbers = read_transcripts(paths)
    runs, transcripts, unfinished = without_unfinished(debates, transcripts)
    left_out = left_out_text(unfinished, numbers)
    if len(runs) < 2:
        raise ValueError(f"a spread needs at least two finished debates. {left_out}")
    for path, t in zip(runs[1:], transcripts[1:]):
        if _topic_key(t["topic"]) != _topic_key(transcripts[0]["topic"]):
            raise ValueError(f"{path} is about {t['topic']!r}, {runs[0]} about {transcripts[0]['topic']!r}")
    return debates, runs, transcripts, left_out


def write_spread(
    files: list[str | Path], output: str | Path | None = None, numbers_output: str | Path | None = None
) -> tuple[str, dict]:
    """Read the transcripts of one repeated debate; return the page's path and the numbers.

    ``files`` are the transcripts, or only the folder that holds them (every ``.json`` directly in it).
    The page goes next to the first transcript as ``spread.html`` unless ``output`` is given;
    ``numbers_output`` also writes `spread_numbers` to a JSON file.
    Unfinished debates and numbers files of agora are passed over and named in the notes.
    A run whose replay page lies next to its transcript gets a link to it (see `_replay_link`).
    Raises ``ValueError`` for fewer than two finished ones, for a file given twice, for a file that is no
    transcript, for a folder together with anything else, for different topics (for a folder with series in
    the folders directly in it, the message names them), and for a
    ``numbers_output`` that is a transcript, the page itself or a ``.json`` file in the folder of a
    transcript or of any other series; `NumbersNotWritten` when only the page could be written.
    """
    paths = [Path(f) for f in files]
    if any(path.is_dir() for path in paths):
        if len(paths) > 1:
            raise ValueError("give one folder or the transcripts, not both; agora compare takes two folders")
        with naming_series_in(paths[0]):
            given = series_files(paths[0])
            paths, runs, transcripts, left_out = _read_runs(given)
    else:
        given = paths
        paths, runs, transcripts, left_out = _read_runs(given)
    labels = [p.name for p in runs]
    target = Path(output) if output else paths[0].with_name("spread.html")
    page = render_spread(transcripts, labels, left_out, [_replay_link(run, target) for run in runs])
    folders = list(dict.fromkeys(p.resolve().parent for p in paths))
    if numbers_output:
        _check_numbers_target(Path(numbers_output), target, folders)  # before the page, so a refusal writes nothing
    _write_page(target, page, *given)
    written = str(target), build_spread(transcripts, left_out)
    if numbers_output:
        name = folders[0].name if len(folders) == 1 else None
        _write_numbers(Path(numbers_output), spread_numbers(transcripts, labels, name, left_out), written)
    return written
