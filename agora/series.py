"""Series comparison: two folders of repeated debates, with an exact test per speaker.

One pair of debates cannot separate a real difference from chance. Two series can, when they are
long enough: for each speaker the closing stances of both series go into Fisher's exact test, and
the p-values are corrected for the number of speakers (Holm). Everything is computed from the JSON
transcripts, no model involved. Like the replay page the result loads nothing from outside and
escapes every string from the transcripts.
"""

from __future__ import annotations

import json
from html import escape
from math import comb
from pathlib import Path
from typing import Optional

from agora.compare import _COMPARE_CSS, _table, _topic_key
from agora.replay import _CSS, DISCLAIMER, _write_page, load_transcript
from agora.spread import _SPREAD_CSS, NO_POSITION, STANCES, _range, _setup, _split, build_spread, counts_text

LEVEL = 0.05

DIFFERENT, UNCLEAR, TOO_FEW, ABSENT = "different", "could be chance", "too few runs", "not in both series"


def exact_p(a: list[int], b: list[int]) -> float:
    """Fisher's exact test for two rows of counts (Freeman-Halton for more than two columns).

    The chance of a table at most as likely as this one when both rows come from the same source,
    with row and column totals fixed. Whole numbers until the last step, so ties are exact.
    """
    columns = [x + y for x, y in zip(a, b)]
    observed = 1
    for total, x in zip(columns, a):
        observed *= comb(total, x)

    def as_unlikely(index: int, left: int, ways: int) -> int:
        """Ways to fill the columns from ``index`` on, over all tables at most as likely as the observed one."""
        if index == len(columns):
            return ways if left == 0 and ways <= observed else 0
        return sum(
            as_unlikely(index + 1, left - x, ways * comb(columns[index], x))
            for x in range(min(left, columns[index]) + 1)
        )

    return as_unlikely(0, sum(a), 1) / comb(sum(columns), sum(a))


def smallest_p(runs_a: int, runs_b: int) -> float:
    """The lowest p-value these run numbers can give: no closing stance occurs in both series."""
    return (2 if runs_a == runs_b else 1) / comb(runs_a + runs_b, runs_a)


def runs_needed(speakers: int) -> int:
    """Runs per series from which one speaker's complete swing passes the test despite the correction."""
    runs = 2
    while smallest_p(runs, runs) * speakers >= LEVEL:
        runs += 1
    return runs


def holm(p_values: list[float]) -> list[float]:
    """Holm's correction for several tests at once, valid for speakers who influence each other."""
    adjusted = [0.0] * len(p_values)
    highest = 0.0
    for rank, i in enumerate(sorted(range(len(p_values)), key=p_values.__getitem__)):
        highest = max(highest, min(1.0, p_values[i] * (len(p_values) - rank)))
        adjusted[i] = highest
    return adjusted


def build_series_comparison(a: list[dict], b: list[dict]) -> dict:
    """The numbers behind the page: both spreads, one tested row per speaker and the setup differences."""
    spreads = [build_spread(a), build_spread(b)]
    sides = [{s["name"]: s for s in spread["speakers"]} for spread in spreads]
    speakers = []
    for name in dict.fromkeys([*sides[0], *sides[1]]):
        speakers.append({"name": name, "sides": [side.get(name) for side in sides], "p": None, "result": ABSENT})
    tested = [s for s in speakers if None not in s["sides"]]
    raw = [
        exact_p(*([side["counts"].get(c, 0) for c in (*STANCES, NO_POSITION)] for side in s["sides"]))
        for s in tested
    ]
    for speaker, p in zip(tested, holm(raw)):
        speaker["p"] = p
        if p < LEVEL:
            speaker["result"] = DIFFERENT
        elif smallest_p(*(side["runs"] for side in speaker["sides"])) * len(tested) >= LEVEL:
            speaker["result"] = TOO_FEW
        else:
            speaker["result"] = UNCLEAR
    setups = [_setup(a[0]), _setup(b[0])]
    return {
        "spreads": spreads,
        "speakers": speakers,
        "tested": len(tested),
        "same_topic": _topic_key(a[0]["topic"]) == _topic_key(b[0]["topic"]),
        "between": [key for key in setups[0] if setups[0][key] != setups[1][key]],
    }


def headline(c: dict) -> str:
    """One or two sentences with the result; contains no text from the transcripts."""
    runs = " and ".join(str(s["runs"]) for s in c["spreads"])
    if not c["tested"]:
        return "No speaker is in both series, so there is nothing to test."
    results = [s["result"] for s in c["speakers"]]
    if results.count(TOO_FEW) == c["tested"]:
        return f"{runs} runs are too few to tell a real difference from chance."
    return (
        f"{results.count(DIFFERENT)} of {c['tested']} speaker(s) closed differently in the two series by more than "
        f"chance explains ({runs} runs, exact test, 5% level)."
    )


def notes(c: dict) -> list[str]:
    """What the reader has to know before trusting the result."""
    out = []
    if any(s["canned"] for s in c["spreads"]):
        out.append(
            "Canned --dry-run replies are the same every time, so any difference passes the test. This shows the "
            "layout, not a result."
        )
    for label, spread in zip("AB", c["spreads"]):
        if spread["differs"]:
            out.append(
                f"The debates inside series {label} are not pure repeats, they differ in: "
                f"{', '.join(spread['differs'])}. The test assumes repeats of one setup."
            )
    if len(c["between"]) > 1:
        out.append(
            f"The two series differ in more than one thing: {', '.join(c['between'])}. The test cannot say which "
            "of them made a difference."
        )
    elif not c["between"]:
        out.append("The transcripts record no difference in the setup of the two series.")
    if any(s["result"] == TOO_FEW for s in c["speakers"]):
        out.append(
            f"With so few runs even a speaker who always ends for in one series and always against in the other can "
            f"stay unproven. {c['tested']} speaker(s) need at least {runs_needed(c['tested'])} runs in each series, "
            "and far more to notice a smaller shift."
        )
    out.append(
        '"Could be chance" does not mean the series are the same, only that these runs do not show a difference. '
        "A difference says that the setups lead to other closing stances, not which of them is right."
    )
    return out


def p_text(p: float) -> str:
    """``p = 0.03``; never rounded across the 5% line and never to zero."""
    if p < 0.001:
        return "p < 0.001"
    text = f"{p:.2f}" if p >= 0.1 else f"{p:.3f}"
    if p < LEVEL <= float(text):
        text = f"{p:.6f}"
    return f"p = {text}"


def result_text(speaker: dict) -> str:
    """``different, p = 0.008``"""
    return speaker["result"] if speaker["p"] is None else f"{speaker['result']}, {p_text(speaker['p'])}"


def render_series_comparison(a: list[dict], b: list[dict], labels: tuple[str, str]) -> str:
    """Return the page as one HTML string; ``labels`` name the two series (folder names)."""
    e = escape  # quote=True by default: safe in text and in attribute values
    c = build_series_comparison(a, b)
    first = [a[0], b[0]]
    out: list[str] = []
    add = out.append

    def table(head: list[str], rows: list[list[str]]) -> None:
        add(_table(head, rows))

    add("<!doctype html>")
    add('<html lang="en"><head><meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width, initial-scale=1">')
    add("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">")
    add(f"<title>Two series: {e(first[0]['topic'])}</title>")
    add(f"<style>{_CSS}{_COMPARE_CSS}{_SPREAD_CSS}</style></head><body><main>")

    add(f"<header><small>agora: two series, {len(a)} and {len(b)} runs</small>")
    add(f"<h1>{e(first[0]['topic'])}</h1>")
    if not c["same_topic"]:
        add(f'<p class="note"><strong>Different topics.</strong> B debated: {e(first[1]["topic"])}</p>')
    add(f'<p class="headline">{e(headline(c))}</p>')
    for text in notes(c):
        add(f'<p class="note">{e(text)}</p>')
    for text in dict.fromkeys(t["format"]["disclaimer"] for t in (*a, *b) if t.get("format")):
        add(f'<p class="note"><strong>Disclaimer:</strong> {e(text)}</p>')
    add(f'<p class="note">{e(DISCLAIMER)}</p></header>')

    add("<h2>Where each speaker ended</h2>")
    table(["Speaker", "Result", "A", "B"], [
        [
            e(s["name"]),
            f"<strong>{result_text(s)}</strong>" if s["result"] == DIFFERENT else result_text(s),
            *(_split(side) if side else "not there" for side in s["sides"]),
        ]
        for s in c["speakers"]
    ])
    add('<p class="meta">Fisher\'s exact test on the closing stances, one per speaker, p-values corrected for '
        f"{c['tested']} speaker(s) with Holm's method. A missing POSITION: line counts as its own outcome. Stances "
        "are found by simple word matching. Speakers are matched by name.</p>")

    add("<h2>Final consensus</h2>")
    table(["", "Lowest", "Median", "Highest", "0 to 100%"], [
        [label, *([f"{f[k]}%" for k in ("low", "median", "high")] if f else ["-"] * 3), _range(f)]
        for label, f in zip("AB", (s["final"] for s in c["spreads"]))
    ])
    add('<p class="meta">Last round of each run, how close the speeches were, not who is right. Shown, not '
        "tested.</p>")

    add("<h2>Setup</h2>")

    def setup_cells(t: dict) -> list[str]:
        fmt = t.get("format")
        return [
            e(t["provider"]), e(fmt["name"]) if fmt else "none", str(int(t["planned_rounds"])),
            e(", ".join(x["name"] for x in t["agents"])),
            e(", ".join(x["title"] for x in t.get("evidence") or [])) or "none",
            "yes" if t.get("ask_sources") else "no",
        ]

    keys = ("model", "format", "planned rounds", "speakers", "evidence cards", "asked for sources")
    table(["", "A", "B", ""], [
        ["Series", e(labels[0]), e(labels[1]), ""],
        ["Runs", str(len(a)), str(len(b)), ""],
        *([key.capitalize(), left, right, "<strong>different</strong>" if key in c["between"] else "same"]
          for key, left, right in zip(keys, setup_cells(first[0]), setup_cells(first[1]))),
    ])
    add('<p class="meta">Taken from the first run of each series. Speakers and evidence cards also count as '
        "different when only their role or text differs.</p>")
    add("</main></body></html>")
    return "\n".join(out) + "\n"


def _load_series(folder: Path) -> tuple[list[Path], list[dict]]:
    """Every transcript directly in ``folder``; they must be runs of one topic."""
    paths = sorted(folder.glob("*.json"))
    if len(paths) < 2:
        raise ValueError(f"{folder} has {len(paths)} transcript(s) (.json); a series needs at least two runs")
    transcripts = []
    for path in paths:
        try:
            transcripts.append(load_transcript(path))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:  # these do not name the file
            raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    for path, t in zip(paths[1:], transcripts[1:]):
        if _topic_key(t["topic"]) != _topic_key(transcripts[0]["topic"]):
            raise ValueError(f"{path} is about {t['topic']!r}, {paths[0]} about {transcripts[0]['topic']!r}")
    return paths, transcripts


def write_series_comparison(
    first: str | Path, second: str | Path, output: Optional[str | Path] = None, any_topic: bool = False
) -> tuple[str, dict]:
    """Compare two folders of transcripts; return the page's path and the numbers.

    The page goes next to the first folder as ``FIRST_vs_SECOND.html`` unless ``output`` is given.
    Raises ``ValueError`` for the same folder twice, for a folder with fewer than two transcripts,
    for a file that is no transcript, for mixed topics inside a series, and for two different topics
    unless ``any_topic`` is set (the page then says so).
    """
    folders = [Path(first).resolve(), Path(second).resolve()]
    if folders[0] == folders[1]:
        raise ValueError(f"{first} was given twice; a comparison needs two series")
    (paths_a, a), (paths_b, b) = (_load_series(folder) for folder in folders)
    numbers = build_series_comparison(a, b)
    if not any_topic and not numbers["same_topic"]:
        raise ValueError(
            f"the topics differ: {a[0]['topic']!r} and {b[0]['topic']!r}; pass --any-topic to compare them anyway"
        )
    labels = (folders[0].name, folders[1].name)
    target = Path(output) if output else folders[0].with_name(f"{labels[0]}_vs_{labels[1]}.html")
    _write_page(target, render_series_comparison(a, b, labels), *paths_a, *paths_b)
    return str(target), numbers
