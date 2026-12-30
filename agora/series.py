"""Series comparison: two folders of repeated debates, with exact tests.

One pair of debates cannot separate a real difference from chance. Two series can, when they are
long enough: for each speaker the closing stances of both series go into Fisher's exact test, the
final consensus scores into an exact rank test, and all p-values are corrected together for the
number of tests (Holm). Everything is computed from the JSON transcripts, no model involved. Like
the replay page the result loads nothing from outside and escapes every string from the transcripts.
"""

from __future__ import annotations

import json
from functools import lru_cache
from html import escape
from math import comb
from pathlib import Path
from typing import Optional

from agora.compare import _COMPARE_CSS, _topic_key
from agora.replay import _CSS, DISCLAIMER, _write_page, load_transcript
from agora.spread import (
    _SPREAD_CSS, NO_POSITION, OUTCOMES_MEAN, STANCES, _phone_css, _range, _requests_row, _setup, _split,
    _wrapping_table, build_spread,
)
from agora.transcript import SCHEMA_ID as TRANSCRIPT_ID

NUMBERS_ID = "agora.series_comparison"
NUMBERS_VERSION = 1  # raise it when a reader of the --json file would break

LEVEL = 0.05
GOOD_CHANCE = 0.8  # how often a series should find a shift to be called long enough
MAX_RUNS = 50  # the most `agora run --repeat` takes

DIFFERENT, UNCLEAR, TOO_FEW, ABSENT = "different", "could be chance", "too few runs", "not in both series"
NO_SCORE = "not tested, a series has no score"

# A and B stand side by side below the speaker.
_SERIES_CSS = _phone_css(
    labelled=(
        ".stances td:nth-child(n+3)", ".setup td:nth-child(2)", ".setup td:nth-child(3)",
        ".scores td:nth-child(n+2)", ".requests td:nth-child(n+4)",
    ),
    rules="""
.setup td:nth-child(2){grid-area:2/1}.setup td:nth-child(3){grid-area:2/2}.setup td:nth-child(4){grid-area:1/2}
.scores tr{grid-template-columns:1.2em repeat(4,minmax(0,1fr))}
.scores td:last-child{grid-column:2/-1}
.requests tr{grid-template-columns:1.2em minmax(0,1fr) minmax(0,1fr)}
.requests td:first-child{grid-column:1/-1}
.requests td:nth-child(3){grid-column:2/-1}
.requests td:nth-child(4){grid-column:2}
""",
)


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


def _double_ranks(values: list[int]) -> list[int]:
    """Twice the rank of each value, so that the shared rank of equal values stays a whole number."""
    ordered = sorted(values)
    return [2 * ordered.index(v) + ordered.count(v) + 1 for v in values]


def rank_p(a: list[int], b: list[int]) -> float:
    """Exact two-sided rank test (Wilcoxon, Mann-Whitney) for two lists of scores, equal scores allowed.

    The share of all ways to deal the scores out to two series of these sizes in which the rank sum
    of the first is at least as far from its expected value as here.
    """
    ranks, runs = _double_ranks([*a, *b]), len(a) + len(b)
    # ways[k] counts the choices of k scores by rank sum. One big number holds all counts, the one for
    # rank sum r in the bits from r * width on; no count reaches 2 ** runs, so they never overlap.
    width = runs + 1
    ways = [1] + [0] * len(a)
    for rank in ranks:
        for k in range(len(a), 0, -1):
            ways[k] += ways[k - 1] << (rank * width)
    expected = len(a) * sum(ranks)  # times the number of runs, to stay with whole numbers
    observed = abs(runs * sum(ranks[:len(a)]) - expected)
    counts = ways[len(a)].to_bytes((sum(ranks) + 1) * width // 8 + 1, "little")
    as_far = 0
    for rank_sum in range(sum(ranks) + 1):
        if abs(runs * rank_sum - expected) >= observed:
            start = rank_sum * width
            chunk = int.from_bytes(counts[start // 8:(start + width) // 8 + 1], "little")
            as_far += chunk >> (start % 8) & ((1 << width) - 1)
    return as_far / comb(runs, len(a))


def smallest_p(runs_a: int, runs_b: int) -> float:
    """The lowest p-value these run numbers can give in either test: the series have no result in common."""
    return (2 if runs_a == runs_b else 1) / comb(runs_a + runs_b, runs_a)


def runs_needed(tests: int) -> int:
    """Runs per series from which a complete swing in one of ``tests`` tests passes despite the correction."""
    runs = 2
    while smallest_p(runs, runs) * tests >= LEVEL:
        runs += 1
    return runs


@lru_cache(maxsize=None)
def _found(runs: int, tests: int) -> list[tuple[int, int]]:
    """All pairs "x of ``runs`` for in one series, y in the other" that `compare` calls different, the rest against."""
    found = []
    for total in range(2 * runs + 1):
        # `exact_p` for every split of the same total at once; asking it pair by pair takes seconds for 50 runs
        ways = {x: comb(runs, x) * comb(runs, total - x) for x in range(max(0, total - runs), min(total, runs) + 1)}
        for x, observed in ways.items():
            if sum(w for w in ways.values() if w <= observed) / comb(2 * runs, total) * tests < LEVEL:
                found.append((x, total - x))
    return found


def chance_to_find(runs: int, tests: int, before: float, after: float) -> float:
    """How often two series of ``runs`` show a speaker who ends for with chance ``before`` in one, ``after`` in the other.

    Exact, by adding up every possible pair of counts. The speaker is taken as the only difference, so its
    p-value gets the full correction for ``tests`` tests; it would be a little easier if others moved as well.
    """
    def likely(share: float, x: int) -> float:
        return comb(runs, x) * share**x * (1 - share) ** (runs - x)

    return sum(likely(before, x) * likely(after, y) for x, y in _found(runs, tests))


def runs_to_find(tests: int, before: float, after: float) -> Optional[int]:
    """Runs per series from which `chance_to_find` stays at ``GOOD_CHANCE`` or more, None if `MAX_RUNS` are too few.

    Searched from the top, because the chance can drop a little from one number of runs to the next.
    """
    enough = None
    for runs in range(MAX_RUNS, 1, -1):
        if chance_to_find(runs, tests, before, after) < GOOD_CHANCE:
            break
        enough = runs
    return enough


def what_it_takes(speakers: int, calls_each: int, at_most: bool = False) -> str:
    """Said next to `what_runs_can_show`: the runs that find the medium shift, and their model calls."""
    runs = runs_to_find(speakers + 1, 0.9, 0.5)
    shift = f"90% against 50% in at least {GOOD_CHANCE:.0%} of cases"
    if runs is None:
        return f"Finding {shift} is not possible within {MAX_RUNS} runs in each series, the most --repeat allows."
    return (
        f"Finding {shift} takes {runs} runs in each series, "
        f"{'at most ' if at_most else ''}{runs * calls_each} model calls per series."
    )


def what_runs_can_show(runs: int, speakers: int) -> str:
    """Said before a series is paid for: what a comparison with a second one of the same length could find."""
    tests = speakers + 1  # one per speaker and one for the final consensus
    if runs < runs_needed(tests):
        return (
            f"{runs} runs are too few to compare with a second series later (agora compare): even a speaker who always "
            f"ends for in one and always against in the other could be chance. With {speakers} speakers that takes at "
            f"least {runs_needed(tests)} runs in each series, and far more for a smaller shift."
        )
    large, small = (_percent(chance_to_find(runs, tests, 0.9, after)) for after in (0.1, 0.5))
    return (
        f"Compared with a second series of {runs} runs (agora compare), a speaker who ends for in 90% of runs in one "
        f"and 10% in the other would be found in {large} of cases, 90% against 50% in {small}."
    )


def _shift_note(c: dict) -> Optional[str]:
    """What a stance result without a difference is worth: the chance these runs had, and the runs it takes."""
    tested = [s for s in c["speakers"] if s["p"] is not None]
    if all(s["result"] == DIFFERENT for s in tested):
        return None
    lengths = sorted({side["runs"] for s in tested for side in s["sides"]})
    shift = "a speaker who ends for in 90% of runs in one series and 50% in the other"
    if len(lengths) > 1:
        had = (
            f"How often these runs would find {shift} is not worked out: that is done for series of equal length only, "
            f"these have {lengths[0]} to {lengths[-1]} runs per speaker."
        )
    elif lengths[0] > MAX_RUNS:
        had = f"How often these runs would find {shift} is not worked out: that is done for up to {MAX_RUNS} runs only."
    else:
        chance = _percent(chance_to_find(lengths[0], c["tests"], 0.9, 0.5))
        had = f"{lengths[0]} runs in each series find {shift} in {chance} of cases."
    runs = runs_to_find(c["tests"], 0.9, 0.5)
    needed = f"even {MAX_RUNS} runs in each series are not enough" if runs is None else f"it takes {runs} runs in each"
    return f"{had} To find that in at least {GOOD_CHANCE:.0%} of cases with {c['tests']} test(s), {needed}."


def _percent(share: float) -> str:
    """``87%``; a chance is never rounded to never or always."""
    return "under 1%" if share < 0.01 else "over 99%" if share > 0.99 else f"{share:.0%}"


def holm(p_values: list[float]) -> list[float]:
    """Holm's correction for several tests at once, valid for results that influence each other."""
    adjusted = [0.0] * len(p_values)
    highest = 0.0
    for rank, i in enumerate(sorted(range(len(p_values)), key=p_values.__getitem__)):
        highest = max(highest, min(1.0, p_values[i] * (len(p_values) - rank)))
        adjusted[i] = highest
    return adjusted


def build_series_comparison(a: list[dict], b: list[dict]) -> dict:
    """The numbers behind the page: both spreads, a test per speaker and one of the consensus, setup differences."""
    spreads = [build_spread(a), build_spread(b)]
    sides = [{s["name"]: s for s in spread["speakers"]} for spread in spreads]
    speakers = []
    for name in dict.fromkeys([*sides[0], *sides[1]]):
        speakers.append({"name": name, "sides": [side.get(name) for side in sides], "p": None, "result": ABSENT})
    shared = [s for s in speakers if None not in s["sides"]]
    # the whole percent the page shows, so equal numbers on the page are equal in the test
    scores = [[score for score in spread["final_each"] if score is not None] for spread in spreads]
    consensus = {"scores": [len(x) for x in scores], "p": None, "result": NO_SCORE, "higher": None}

    # what is tested, its p-value before the correction, the runs in both series
    tests = [
        (
            s,
            exact_p(*([side["counts"].get(c, 0) for c in (*STANCES, NO_POSITION)] for side in s["sides"])),
            [side["runs"] for side in s["sides"]],
        )
        for s in shared
    ]
    if all(scores):
        tests.append((consensus, rank_p(*scores), consensus["scores"]))
        ranks = _double_ranks([*scores[0], *scores[1]])
        means = [sum(part) / len(part) for part in (ranks[:len(scores[0])], ranks[len(scores[0]):])]
        consensus["higher"] = "B" if means[1] > means[0] else "A"
    for (row, _, runs), p in zip(tests, holm([p for _, p, _ in tests])):
        row["p"] = p
        if p < LEVEL:
            row["result"] = DIFFERENT
        elif smallest_p(*runs) * len(tests) >= LEVEL:
            row["result"] = TOO_FEW
        else:
            row["result"] = UNCLEAR
    setups = [_setup(a[0]), _setup(b[0])]
    return {
        "spreads": spreads,
        "speakers": speakers,
        "consensus": consensus,
        "tested": len(shared),
        "tests": len(tests),
        "source_requests": _requests_side_by_side(spreads, [s["name"] for s in speakers]),
        "same_topic": _topic_key(a[0]["topic"]) == _topic_key(b[0]["topic"]),
        "between": [key for key in setups[0] if setups[0][key] != setups[1][key]],
    }


def _requests_side_by_side(spreads: list[dict], names: list[str]) -> Optional[dict]:
    """What came back in each series when the moderator asked for sources; None when neither series asked.

    ``speakers`` stays empty unless both series asked about a claim: with one side only there is nothing to compare.
    """
    sides = [spread["source_requests"] for spread in spreads]
    if sides == [None, None]:
        return None
    speakers = []
    if all(side and side["claims"] for side in sides):
        by_name = [{s["name"]: s for s in side["speakers"]} for side in sides]
        absent = {"runs": 0, "claims": 0}
        speakers = [{"name": n, "sides": [side.get(n, {"name": n, **absent}) for side in by_name]} for n in names]
    return {
        "runs": [side["runs"] if side else 0 for side in sides],
        "claims": [side["claims"] if side else 0 for side in sides],
        "speakers": speakers,
    }


def requests_note(c: dict) -> str:
    """How to read what came back in both series; contains no text from the transcripts."""
    requests, out = c["source_requests"], []
    for label, runs, claims, spread in zip("AB", requests["runs"], requests["claims"], c["spreads"]):
        if not runs:
            out.append(f"Series {label} did not ask for sources, so there is nothing to compare.")
        elif runs < spread["runs"]:
            out.append(f"Only {runs} of {spread['runs']} runs in series {label} asked for sources; the others are not counted here.")
        if runs and not claims:
            out.append(f"In series {label} no claim before the last round needed a source.")
    if requests["speakers"]:
        out.append(
            "Counted, not tested: claims of one run depend on each other, so a gap between A and B can be chance. "
            "Compare the shares, the series need not have the same number of requests."
        )
        out.append(OUTCOMES_MEAN)
    return " ".join(out)


def headline(c: dict) -> str:
    """Two or three sentences with the result; contains no text from the transcripts."""
    runs = " and ".join(str(s["runs"]) for s in c["spreads"])
    if not c["tests"]:
        return "No speaker is in both series and a series has no consensus score, so there is nothing to test."
    results = [s["result"] for s in c["speakers"]]
    if results.count(TOO_FEW) == c["tested"] and c["consensus"]["result"] in (TOO_FEW, NO_SCORE):
        return f"{runs} runs are too few to tell a real difference from chance."
    if c["tested"]:
        stances = (
            f"{results.count(DIFFERENT)} of {c['tested']} speaker(s) closed differently in the two series by more "
            f"than chance explains ({runs} runs, exact test, 5% level)."
        )
    else:
        stances = "No speaker is in both series, so no closing stance is tested."
    return f"{stances} {_consensus_sentence(c['consensus'])}"


def _consensus_sentence(consensus: dict) -> str:
    return {
        DIFFERENT: f"The final consensus is higher in series {consensus['higher']} by more than chance explains.",
        UNCLEAR: "The final consensus shows no difference beyond chance.",
        TOO_FEW: "Too few runs have a consensus score to test it.",
        NO_SCORE: "The final consensus is not tested, a series has no score.",
    }[consensus["result"]]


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
    if any(row["result"] == TOO_FEW for row in (*c["speakers"], c["consensus"])):
        out.append(
            f"With so few runs even a speaker who always ends for in one series and always against in the other can "
            f"stay unproven. {c['tests']} test(s), one per speaker and one for the consensus, need at least "
            f"{runs_needed(c['tests'])} runs in each series, and far more to notice a smaller shift."
        )
    shift = _shift_note(c)
    if shift:
        out.append(shift)
    unscored = [spread["runs"] - scored for spread, scored in zip(c["spreads"], c["consensus"]["scores"])]
    if any(unscored):
        out.append(
            f"Runs without a consensus score: {unscored[0]} in series A, {unscored[1]} in series B. They are left "
            "out of the consensus test."
        )
    out.append(
        '"Could be chance" does not mean the series are the same, only that these runs do not show a difference. '
        "A difference says that the setups lead to other results, not which of them is right."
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


def result_text(row: dict) -> str:
    """``different, p = 0.008`` for a speaker or for the consensus"""
    return row["result"] if row["p"] is None else f"{row['result']}, {p_text(row['p'])}"


def render_series_comparison(a: list[dict], b: list[dict], labels: tuple[str, str]) -> str:
    """Return the page as one HTML string; ``labels`` name the two series (folder names)."""
    e = escape  # quote=True by default: safe in text and in attribute values
    c = build_series_comparison(a, b)
    first = [a[0], b[0]]
    out: list[str] = []
    add = out.append

    def table(kind: str, head: list[str], rows: list[list[str]]) -> None:
        add(_wrapping_table(kind, head, rows))

    add("<!doctype html>")
    add('<html lang="en"><head><meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width, initial-scale=1">')
    add("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">")
    add(f"<title>Two series: {e(first[0]['topic'])}</title>")
    add(f"<style>{_CSS}{_COMPARE_CSS}{_SPREAD_CSS}{_SERIES_CSS}</style></head><body><main>")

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
    table("stances", ["Speaker", "Result", "A", "B"], [
        [
            e(s["name"]),
            f"<strong>{result_text(s)}</strong>" if s["result"] == DIFFERENT else result_text(s),
            *(_split(side) if side else "not there" for side in s["sides"]),
        ]
        for s in c["speakers"]
    ])
    add('<p class="meta">Fisher\'s exact test on the closing stances, one per speaker. All p-values on this '
        f"page are corrected together for {c['tests']} test(s) with Holm's method. A missing POSITION: line counts as its own outcome. Stances "
        "are found by simple word matching. Speakers are matched by name.</p>")

    add("<h2>Final consensus</h2>")
    test = c["consensus"]
    result = result_text(test) + (f", higher in {test['higher']}" if test["result"] == DIFFERENT else "")
    add(f"<p>Result: {f'<strong>{result}</strong>' if test['result'] == DIFFERENT else result}</p>")
    table("scores", ["", "Scores", "Lowest", "Median", "Highest", "0 to 100%"], [
        [label, str(scored), *([f"{f[k]}%" for k in ("low", "median", "high")] if f else ["-"] * 3), _range(f)]
        for label, scored, f in zip("AB", test["scores"], (s["final"] for s in c["spreads"]))
    ])
    add('<p class="meta">Last round of each run, how close the speeches were, not who is right. Exact rank '
        "test (Mann-Whitney) on the whole percent shown here: it finds scores that are higher in one series, not "
        "scores that only vary more. The score also counts the stances, so a speaker who closes differently can move "
        "it; the two results are not independent evidence.</p>")

    requests = c["source_requests"]
    if requests is not None:
        add("<h2>When asked for a source</h2>")
        if requests["speakers"]:
            table("requests", ["Speaker", "Series", "What came back, claims", "Left open per run", "Runs with a request"], [
                [name if label == "A" else "", label, *cells]
                for s in requests["speakers"]
                for label, (name, *cells) in zip("AB", map(_requests_row, s["sides"]))
            ])
        add(f'<p class="meta">{e(requests_note(c))}</p>')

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
    table("setup", ["", "A", "B", ""], [
        ["Series", e(labels[0]), e(labels[1]), ""],
        ["Runs", str(len(a)), str(len(b)), ""],
        *([key.capitalize(), left, right, "<strong>different</strong>" if key in c["between"] else "same"]
          for key, left, right in zip(keys, setup_cells(first[0]), setup_cells(first[1]))),
    ])
    add('<p class="meta">Taken from the first run of each series. Speakers and evidence cards also count as '
        "different when only their role or text differs.</p>")
    add("</main></body></html>")
    return "\n".join(out) + "\n"


def series_numbers(a: list[dict], b: list[dict], labels: tuple[str, str]) -> dict:
    """What `--json` writes: the numbers of the page under stable keys, None where the page has nothing to say.

    ``p`` is the p-value after the correction, unrounded. Series, speakers and requests carry their two sides as
    ``a`` and ``b``.
    """
    c = build_series_comparison(a, b)

    def series(t: dict, spread: dict, name: str) -> dict:
        fmt, final = t.get("format"), spread["final"] or {}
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
            "consensus_percent": {k: final.get(k) for k in ("low", "median", "high")},
            "consensus_percent_each_run": spread["final_each"],
        }

    def stances(side: Optional[dict]) -> Optional[dict]:
        if side is None:
            return None
        return {"runs": side["runs"], **{s.replace(" ", "_"): side["counts"].get(s, 0) for s in (*STANCES, NO_POSITION)}}

    def answers(side: dict) -> Optional[dict]:
        if not side["runs"]:
            return None
        return {"runs": side["runs"], "runs_with_a_request": side["runs_asked"], "claims": side["claims"], **side["counts"]}

    requests, test = c["source_requests"], c["consensus"]
    return {
        "schema": NUMBERS_ID,
        "schema_version": NUMBERS_VERSION,
        "series": {
            key: series(t, spread, name)
            for key, t, spread, name in zip("ab", (a[0], b[0]), c["spreads"], labels)
        },
        "setup_differs": c["between"],
        "level": LEVEL,
        "tests": c["tests"],
        "speakers": [
            {"name": s["name"], "result": s["result"], "p": s["p"], **dict(zip("ab", map(stances, s["sides"])))}
            for s in c["speakers"]
        ],
        "consensus": {
            "result": test["result"],
            "p": test["p"],
            "higher": test["higher"].lower() if test["result"] == DIFFERENT else None,
        },
        "source_requests": requests and {
            "runs": dict(zip("ab", requests["runs"])),
            "claims": dict(zip("ab", requests["claims"])),
            "speakers": [
                {"name": s["name"], **dict(zip("ab", map(answers, s["sides"])))} for s in requests["speakers"]
            ],
        },
        "headline": headline(c),
        "notes": notes(c),
        "disclaimers": [
            *dict.fromkeys(t["format"]["disclaimer"] for t in (*a, *b) if t.get("format")), DISCLAIMER,
        ],
    }


def _check_numbers_target(target: Path, page: Path, folders: list[Path]) -> None:
    """Refuse a place for the numbers that would cost the user a debate, the page or the next comparison."""
    if target.resolve() == page.resolve():
        raise ValueError(f"the page and the numbers cannot both go to {target}")
    if target.exists():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:  # not JSON, so no transcript
            data = None
        if isinstance(data, dict) and data.get("schema") == TRANSCRIPT_ID:
            raise ValueError(f"refusing to overwrite a transcript: {target}")
    if target.suffix.lower() == ".json" and target.resolve().parent in folders:
        raise ValueError(f"{target} is inside a series, the next comparison would read it as a run; choose another folder")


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
    first: str | Path, second: str | Path, output: Optional[str | Path] = None, any_topic: bool = False,
    numbers_output: Optional[str | Path] = None,
) -> tuple[str, dict]:
    """Compare two folders of transcripts; return the page's path and the numbers.

    The page goes next to the first folder as ``FIRST_vs_SECOND.html`` unless ``output`` is given;
    ``numbers_output`` also writes `series_numbers` to a JSON file.
    Raises ``ValueError`` for the same folder twice, for a folder with fewer than two transcripts,
    for a file that is no transcript, for mixed topics inside a series, and for two different topics
    unless ``any_topic`` is set (the page then says so), and for a ``numbers_output`` that is a
    transcript, the page itself or a ``.json`` file inside one of the two folders.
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
    if numbers_output:
        _check_numbers_target(Path(numbers_output), target, folders)  # before the page, so a refusal writes nothing
    _write_page(target, render_series_comparison(a, b, labels), *paths_a, *paths_b)
    if numbers_output:
        text = json.dumps(series_numbers(a, b, labels), ensure_ascii=False, indent=2)
        Path(numbers_output).parent.mkdir(parents=True, exist_ok=True)
        Path(numbers_output).write_text(text + "\n", encoding="utf-8")
    return str(target), numbers
