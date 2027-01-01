"""`agora compare FOLDER FOLDER`: do two series end differently by more than chance?"""

from __future__ import annotations

import json
import re
from itertools import combinations, product
from math import comb
from pathlib import Path

import pytest
from click.testing import CliRunner
from test_spread import AGAINST, EVIL, FOR, SOURCED, VAGUE, WITHDRAWN, _asked, _debate, _rows, _save

from agora.cli import cli
from agora.series import (
    ABSENT, DIFFERENT, LEVEL, MAX_RUNS, NO_SCORE, TOO_FEW, UNCLEAR, _found, build_series_comparison, chance_to_find,
    exact_p, headline, holm, notes, p_text, rank_p, render_series_comparison, requests_note, runs_needed, runs_to_find, smallest_p,
    series_numbers, what_it_takes, what_runs_can_show, write_series_comparison,
)


def _series(scores=None, **speakers):
    """One-round runs: ``Ada="ffa"`` is a series of three in which Ada closes for, for, against.

    ``scores``: the final consensus of each run in percent; without it no run has a score and only stances are tested.
    """
    texts = {"f": FOR, "a": AGAINST, "n": VAGUE, "-": "Nothing."}
    runs = list(zip(*speakers.values()))
    return [
        _debate(
            [{n: texts[c] for n, c in zip(speakers, run) if c != "."}], () if score is None else (score / 100,)
        )
        for run, score in zip(runs, scores or [None] * len(runs))
    ]


def _by_relabelling(a, b):
    """The same p-value without any formula: deal the runs out to the two series in every possible way."""
    runs = [k for k, n in enumerate(a) for _ in range(n)] + [k for k, n in enumerate(b) for _ in range(n)]
    seen = {}
    for chosen in combinations(range(len(runs)), sum(a)):
        table = tuple(sum(1 for i in chosen if runs[i] == k) for k in range(len(a)))
        seen[table] = seen.get(table, 0) + 1
    return sum(n for n in seen.values() if n <= seen[tuple(a)]) / sum(seen.values())


@pytest.mark.parametrize("a, b, expected", [
    ([3, 1], [1, 3], 34 / 70),  # Fisher's tea tasting
    ([1, 9], [11, 3], 0.002759456),  # the example of the Wikipedia article
    ([5, 0], [0, 5], 2 / 252),
    ([4, 0], [4, 0], 1.0),
])
def test_exact_p_gives_the_published_values(a, b, expected):
    assert exact_p(a, b) == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("a, b", [
    ([4, 1, 0, 0], [1, 2, 2, 0]), ([2, 2, 2, 1], [0, 5, 0, 1]), ([3, 0, 3, 0], [0, 7, 1, 0]), ([1, 2, 1, 1], [2, 1, 1, 2]),
])
def test_exact_p_with_all_four_outcomes_matches_dealing_the_runs_out_by_hand(a, b):
    assert exact_p(a, b) == pytest.approx(_by_relabelling(a, b), rel=1e-12)
    assert exact_p(b, a) == pytest.approx(exact_p(a, b), rel=1e-12)


def test_no_result_can_be_below_the_smallest_p():
    for n, m in [(2, 2), (3, 3), (2, 4), (4, 3)]:
        tables = [
            ([x, y, n - x - y], [u, v, m - u - v])
            for x in range(n + 1) for y in range(n + 1 - x) for u in range(m + 1) for v in range(m + 1 - u)
        ]
        assert min(exact_p(a, b) for a, b in tables) == pytest.approx(smallest_p(n, m))


@pytest.mark.parametrize("a, b, expected", [
    ([1, 2, 3, 4, 5], [6, 7, 8, 9, 10], 2 / 252),
    ([1, 2, 5], [3, 4, 6, 7], 8 / 35),  # U = 2; the published table has 4 of 35 for U <= 2
    ([10, 30, 50, 70], [20, 40, 60, 80], 48 / 70),  # U = 6; 24 of 70 for U <= 6
    ([50, 50, 50], [50, 50], 1.0),
])
def test_rank_p_gives_the_values_of_the_mann_whitney_tables(a, b, expected):
    assert rank_p(a, b) == pytest.approx(expected, rel=1e-12)


@pytest.mark.parametrize("a, b", [
    ([50, 50, 60, 70], [60, 80, 80]), ([0, 0], [1, 1, 1]), ([100, 100, 0, 7], [100, 0, 0, 0, 3]), ([5], [5, 6, 9, 9]),
])
def test_rank_p_with_equal_scores_matches_dealing_the_runs_out_by_hand(a, b):
    def rank(v):
        return sum(x < v for x in (*a, *b)) + (sum(x == v for x in (*a, *b)) + 1) / 2

    ranks = [rank(v) for v in (*a, *b)]
    middle = len(a) * (len(ranks) + 1) / 2
    deals = [abs(sum(deal) - middle) for deal in combinations(ranks, len(a))]
    assert rank_p(a, b) == sum(d >= abs(sum(ranks[:len(a)]) - middle) for d in deals) / len(deals)
    assert rank_p(b, a) == rank_p(a, b)


def test_no_rank_result_can_be_below_the_smallest_p():
    for n, m in [(2, 2), (3, 3), (2, 4), (4, 3)]:
        lowest = min(
            rank_p(deal[:n], deal[n:]) for deal in product(range(4), repeat=n + m)
            if list(deal[:n]) == sorted(deal[:n]) and list(deal[n:]) == sorted(deal[n:])
        )
        assert lowest == pytest.approx(smallest_p(n, m))


def test_the_consensus_is_tested_together_with_the_stances():
    low, high = [50, 51, 52, 53, 54], [60, 61, 62, 63, 64]
    c = build_series_comparison(_series(low, Ada="fffff"), _series(high, Ada="aaaaa"))
    assert (c["tested"], c["tests"]) == (1, 2)
    assert c["consensus"]["p"] == c["speakers"][0]["p"] == pytest.approx(2 * 2 / 252)  # two tests, one correction
    assert c["consensus"]["result"] == DIFFERENT and c["consensus"]["higher"] == "B"
    assert headline(c).endswith("The final consensus is higher in series B by more than chance explains.")
    swapped = build_series_comparison(_series(high, Ada="fffff"), _series(low, Ada="aaaaa"))
    assert swapped["consensus"]["higher"] == "A"


def test_the_consensus_test_makes_the_correction_of_the_stances_stricter():
    # p = 0.048 for the stance alone passes, together with a second test it does not
    same = [50, 60, 70, 80, 90]
    c = build_series_comparison(_series(same, Ada="fffff"), _series(same, Ada="faaaa"))
    assert (c["speakers"][0]["result"], c["consensus"]["result"]) == (UNCLEAR, UNCLEAR)
    assert c["speakers"][0]["p"] == pytest.approx(2 * exact_p([5, 0], [1, 4]))
    assert headline(c).endswith("The final consensus shows no difference beyond chance.")


def test_scores_that_look_equal_on_the_page_are_equal_in_the_test():
    c = build_series_comparison(_series([50.1] * 5, Ada="fffff"), _series([50.3] * 5, Ada="fffff"))
    assert c["consensus"]["p"] == 1.0


def test_runs_without_a_score_are_left_out_and_named():
    a = _series([50, 51, 52, 53, 54, None], Ada="ffffff")
    b = _series([60, 61, 62, 63, 64], Ada="fffff")
    c = build_series_comparison(a, b)
    assert c["consensus"]["scores"] == [5, 5]
    assert c["consensus"]["p"] == pytest.approx(2 * 2 / 252)
    assert any("without a consensus score: 1 in series A, 0 in series B." in n for n in notes(c))
    assert not any("without a consensus score" in n for n in notes(build_series_comparison(b, b)))
    few = build_series_comparison(a, _series([60, 61, None, None, None], Ada="fffff"))
    assert few["consensus"]["result"] == TOO_FEW and few["speakers"][0]["result"] == UNCLEAR
    assert headline(few).endswith("Too few runs have a consensus score to test it.")
    assert any(n.startswith("With so few runs") for n in notes(few))


def test_a_score_of_zero_is_a_score():
    c = build_series_comparison(_series([0] * 5, Ada="fffff"), _series([9] * 5, Ada="fffff"))
    assert c["consensus"]["scores"] == [5, 5] and c["consensus"]["higher"] == "B"


def test_the_runs_needed_count_the_consensus_test_too():
    six = {f"S{i}": "fff" for i in range(6)}  # 5 runs would do for 6 tests, 7 tests need 6
    c = build_series_comparison(_series([1, 2, 3], **six), _series([4, 5, 6], **six))
    assert any("7 test(s)" in n and "at least 6 runs" in n for n in notes(c))


def test_a_series_without_any_score_is_not_tested_and_does_not_count():
    c = build_series_comparison(_series([50] * 5, Ada="fffff"), _series(Ada="aaaaa"))
    assert (c["consensus"]["result"], c["consensus"]["p"], c["tests"]) == (NO_SCORE, None, 1)
    assert c["speakers"][0]["p"] == pytest.approx(2 / 252)
    assert headline(c).endswith("The final consensus is not tested, a series has no score.")


def test_the_consensus_is_tested_even_when_no_speaker_is_in_both_series():
    c = build_series_comparison(_series([50] * 5, Bo="fffff"), _series([60] * 5, Cy="aaaaa"))
    assert c["consensus"]["p"] == pytest.approx(2 / 252)
    assert headline(c) == (
        "No speaker is in both series, so no closing stance is tested. "
        "The final consensus is higher in series B by more than chance explains."
    )


def test_holm_corrects_for_the_number_of_tests():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.6, 0.9]) == [1.0, 1.0]
    assert holm([]) == []


def test_a_complete_swing_is_found_and_a_steady_speaker_is_not():
    c = build_series_comparison(_series(Ada="fffff", Bo="fafaf"), _series(Ada="aaaaa", Bo="fafaa"))
    ada, bo = c["speakers"]
    assert (ada["result"], bo["result"]) == (DIFFERENT, UNCLEAR)
    assert ada["p"] == pytest.approx(2 * 2 / 252)  # two speakers, so twice the single p-value
    assert headline(c).startswith("1 of 2 speaker(s) closed differently")


def test_a_result_that_is_only_significant_without_the_correction_does_not_count():
    # 5 to 0 against 1 to 4: p = 0.048 for a single speaker
    alone = build_series_comparison(_series(Ada="fffff"), _series(Ada="faaaa"))
    assert exact_p([5, 0], [1, 4]) == pytest.approx(0.0476, abs=1e-4)
    assert alone["speakers"][0]["result"] == DIFFERENT
    pair = build_series_comparison(_series(Ada="fffff", Bo="fffff"), _series(Ada="faaaa", Bo="fffff"))
    assert pair["speakers"][0]["result"] == UNCLEAR


def test_too_few_runs_are_named_as_such():
    c = build_series_comparison(_series(Ada="fff", Bo="fff"), _series(Ada="aaa", Bo="fff"))
    assert [s["result"] for s in c["speakers"]] == [TOO_FEW, TOO_FEW]
    assert headline(c) == "3 and 3 runs are too few to tell a real difference from chance."
    assert any("2 test(s), one per speaker and one for the consensus, need at least 5 runs" in n for n in notes(c))
    scored = build_series_comparison(_series([1, 2, 3], Ada="fff"), _series([4, 5, 6], Ada="fff"))
    assert scored["consensus"]["result"] == TOO_FEW
    assert headline(scored) == "3 and 3 runs are too few to tell a real difference from chance."
    assert any("2 test(s)" in n for n in notes(c))


def test_runs_needed_is_the_first_number_that_can_pass():
    for speakers in (1, 2, 3, 5):
        n = runs_needed(speakers)
        names = [f"S{i}" for i in range(speakers)]
        for k, expected in ((n, DIFFERENT), (n - 1, TOO_FEW)):
            a = _series(**{name: "f" * k for name in names})
            b = _series(**{name: ("a" if name == "S0" else "f") * k for name in names})
            assert build_series_comparison(a, b)["speakers"][0]["result"] == expected


def test_the_chance_to_find_a_shift_is_how_often_the_comparison_calls_it_different():
    """Every possible pair of series goes through the real comparison, weighted by how likely it is."""
    runs, before, after = 6, 0.9, 0.2
    found = 0.0
    for x, y in product(range(runs + 1), repeat=2):
        a, b = (
            _series([50] * runs, Ada="f" * n + "a" * (runs - n), Ben="f" * runs, Cy="a" * runs) for n in (x, y)
        )
        if build_series_comparison(a, b)["speakers"][0]["result"] == DIFFERENT:
            found += comb(runs, x) * before**x * (1 - before) ** (runs - x) * (
                comb(runs, y) * after**y * (1 - after) ** (runs - y))
    assert 0.1 < found < 0.9
    assert chance_to_find(runs, 4, before, after) == pytest.approx(found, rel=1e-9)


def test_the_chances_named_in_the_readme():
    assert [round(100 * chance_to_find(n, 4, 0.9, after)) for n, after in [(10, 0.1), (10, 0.5), (20, 0.5), (50, 0.5)]
            ] == [87, 15, 50, 97]


def test_what_a_number_of_runs_can_show():
    assert "in 87% of cases, 90% against 50% in 15%." in what_runs_can_show(10, 3)
    assert "second series of 20 runs" in what_runs_can_show(20, 3)
    assert "in over 99% of cases" in what_runs_can_show(20, 3)  # 99.96%, not a promise
    assert "under 1%" in what_runs_can_show(6, 4)  # five tests, 0.9%


@pytest.mark.parametrize("speakers, enough", [(2, 5), (3, 5), (6, 6)])
def test_too_few_runs_are_named_before_they_are_paid_for(speakers, enough):
    said = what_runs_can_show(enough - 1, speakers)
    assert said.startswith(f"{enough - 1} runs are too few") and f"at least {enough} runs in each series" in said
    assert "too few" not in what_runs_can_show(enough, speakers)


@pytest.mark.parametrize("runs, tests", [(2, 1), (5, 4), (12, 3), (20, 4), (21, 7)])
def test_the_pairs_that_count_as_found_are_the_ones_the_exact_test_finds(runs, tests):
    pairs = product(range(runs + 1), repeat=2)
    assert sorted(_found(runs, tests)) == [
        (x, y) for x, y in pairs if exact_p([x, runs - x], [y, runs - y]) * tests < LEVEL
    ]


@pytest.mark.parametrize("tests, runs", [(3, 30), (4, 31), (5, 33), (6, 34), (7, 35), (48, 46)])
def test_the_runs_to_find_a_shift_are_enough_from_there_on(tests, runs):
    assert runs_to_find(tests, 0.9, 0.5) == runs
    assert chance_to_find(runs - 1, tests, 0.9, 0.5) < 0.8
    assert all(chance_to_find(n, tests, 0.9, 0.5) >= 0.8 for n in range(runs, MAX_RUNS + 1))


def test_a_number_of_runs_after_which_the_chance_drops_again_is_not_named():
    assert chance_to_find(14, 7, 0.9, 0.25) >= 0.8 > chance_to_find(15, 7, 0.9, 0.25)
    assert runs_to_find(7, 0.9, 0.25) == 16


def test_what_it_takes_names_runs_and_calls_or_says_it_is_out_of_reach():
    assert "at least 80% of cases takes 31 runs in each series, 558 model calls per series." in what_it_takes(3, 18)
    assert "at most 558 model calls per series" in what_it_takes(3, 18, at_most=True)
    assert "not possible within 50 runs" in what_it_takes(200, 18)


def test_the_most_runs_are_the_ones_the_command_takes():
    repeat = next(p for p in cli.commands["run"].params if p.name == "repeat")
    assert repeat.type.max == MAX_RUNS


def _shift_notes(a, b):
    return [n for n in notes(build_series_comparison(a, b)) if "50% in the other" in n]


def test_an_unclear_result_names_the_chance_these_runs_had_and_the_runs_it_takes():
    same = {"Ada": "f" * 20, "Bo": "f" * 20, "Cy": "f" * 20}
    note, = _shift_notes(_series([50] * 20, **same), _series([50] * 20, **same))
    assert "20 runs in each series find a speaker who ends for in 90% of runs" in note and "in 50% of cases" in note
    assert "at least 80% of cases with 4 test(s), it takes 31 runs in each." in note
    # the figures `agora run --repeat` gave before the runs were paid for
    assert "90% against 50% in 50%." in what_runs_can_show(20, 3) and "takes 31 runs" in what_it_takes(3, 1)
    # without scores there is one test less to correct for
    note, = _shift_notes(_series(**same), _series(**same))
    assert "in 55% of cases" in note and "with 3 test(s), it takes 30 runs in each." in note


def test_too_few_runs_name_the_runs_a_medium_shift_takes_as_well():
    note, = _shift_notes(_series(Ada="fff"), _series(Ada="aaa"))
    assert note.startswith("3 runs in each series find") and "in under 1% of cases" in note


def test_the_runs_it_takes_are_named_as_long_as_one_speaker_is_unclear():
    assert not _shift_notes(_series(Ada="fffff"), _series(Ada="aaaaa"))
    assert len(_shift_notes(_series(Ada="fffff", Bo="fffff"), _series(Ada="aaaaa", Bo="fffff"))) == 1
    assert not _shift_notes(_series(Bo="ff"), _series(Cy="aa"))  # nobody is tested


def test_series_of_unequal_length_get_no_chance_but_the_runs_it_takes():
    note, = _shift_notes(_series(Ada="fffff"), _series(Ada="fffffff"))
    assert "not worked out: that is done for series of equal length only, these have 5 to 7 runs per speaker." in note
    assert "it takes" in note and "find that in at least 80%" in note
    # as many debates on both sides, but the speaker was missing in one of them
    note, = _shift_notes(_series(Ada="fffff", Bo="fffff"), _series(Ada="fffff", Bo="ffff."))
    assert "these have 4 to 5 runs per speaker" in note


def test_the_chance_is_worked_out_up_to_the_most_runs_the_command_takes(monkeypatch):
    note, = _shift_notes(_series(Ada="f" * MAX_RUNS), _series(Ada="f" * MAX_RUNS))
    assert note.startswith("50 runs in each series find")
    longer = _series(Ada="f" * (MAX_RUNS + 1))
    note, = _shift_notes(longer, longer)
    assert "not worked out: that is done for up to 50 runs only." in note
    monkeypatch.setattr("agora.series.runs_to_find", lambda *_: None)
    note, = _shift_notes(longer, longer)
    assert note.endswith("even 50 runs in each series are not enough.")


def test_a_missing_position_line_is_an_outcome_of_its_own():
    c = build_series_comparison(_series(Ada="fffff"), _series(Ada="-----"))
    assert c["speakers"][0]["result"] == DIFFERENT


def test_speakers_of_one_series_only_are_listed_but_not_tested():
    c = build_series_comparison(_series(Ada="fffff", Bo="fffff"), _series(Ada="aaaaa", Cy="aaaaa"))
    assert [(s["name"], s["result"]) for s in c["speakers"]] == [("Ada", DIFFERENT), ("Bo", ABSENT), ("Cy", ABSENT)]
    assert c["tested"] == 1 and c["speakers"][0]["p"] == pytest.approx(2 / 252)
    nobody = build_series_comparison(_series(Bo="ff"), _series(Cy="aa"))
    assert headline(nobody) .startswith("No speaker is in both series and a series has no consensus score, so")
    assert "not there" in render_series_comparison(_series(Bo="ff"), _series(Cy="aa"), ("a", "b"))


def test_notes_name_what_weakens_the_result():
    a, b = _series(Ada="fffff"), _series(Ada="aaaaa")
    assert any("record no difference in the setup" in n for n in notes(build_series_comparison(a, b)))
    for t in b:
        t["provider"] = "fake/two"
    one = notes(build_series_comparison(a, b))
    assert not any("setup of the two series" in n or "more than one thing" in n or "Canned" in n for n in one)
    for t in b:
        t["planned_rounds"] = 7
    assert any("more than one thing: model, planned rounds." in n for n in notes(build_series_comparison(a, b)))
    b[0]["provider"] = "dryrun/canned"
    mixed = notes(build_series_comparison(a, b))
    assert any("inside series B are not pure repeats, they differ in: model" in n for n in mixed)
    assert any("Canned --dry-run replies" in n for n in mixed)


def test_p_is_never_rounded_to_zero_or_across_the_line():
    assert [p_text(p) for p in (1e-9, 0.0079, 0.0476, 0.4857, 1.0)] == [
        "p < 0.001", "p = 0.008", "p = 0.048", "p = 0.49", "p = 1.00",
    ]
    assert p_text(0.04996) == "p = 0.049960"


def test_page_shows_counts_result_and_setup():
    a = _series([50, 51, 52, 53, 54], Ada="fffff", Bo="fafaf")
    b = _series([60, 61, 62, 63, 65], Ada="aaaaa", Bo="fafaa")
    b[0]["provider"] = "fake/two"
    page = render_series_comparison(a, b, ("sonnet", "opus"))
    assert _rows(page, "Where each speaker ended")[0] == ["Ada", "different, p = 0.024", "for 5", "against 5"]
    setup = _rows(page, "Setup")
    assert setup[0] == ["Series", "sonnet", "opus", ""]
    assert setup[2] == ["Model", "fake/one", "fake/two", "different"]
    assert [row[3] for row in setup[3:]] == ["same"] * 5
    for run in b:
        run["ask_sources"] = True
    setup = _rows(render_series_comparison(a, b, ("sonnet", "opus")), "Setup")
    assert setup[-1] == ["Asked for sources", "no", "yes", "different"]
    assert _rows(page, "Final consensus")[1][:5] == ["B", "5", "60%", "62%", "65%"]
    assert "<p>Result: <strong>different, p = 0.024, higher in B</strong></p>" in page
    unscored = render_series_comparison(_series(Ada="ff"), _series(Ada="ff"), ("a", "b"))
    assert "<p>Result: not tested, a series has no score</p>" in unscored
    assert _rows(unscored, "Final consensus")[0] == ["A", "0", "-", "-", "-", "no score"]


def test_every_table_wraps_on_a_phone_and_each_cell_knows_its_column():
    runs = [_asked([("Ada", None)])] * 2
    page = render_series_comparison(runs, runs, ("a", "b"))
    tables = re.findall(r'<div class="([^"]*)"><table>(.*?)</table>', page, re.S)
    assert [kind for kind, _ in tables] == [f"scroll wrap {k}" for k in ("stances", "scores", "requests", "setup")]
    assert page.count("<table>") == len(tables)
    for _, table in tables:
        heads = re.findall(r"<th [^>]*>(.*?)</th>", table)
        for row in re.findall(r"<tr>(<td.*?)</tr>", table, re.S):
            assert re.findall(r'<td data-label="([^"]*)">', row) == heads
    # the heads are out of sight on a phone, so there and only there the cells show them
    wide, phone = page.split("<style>")[1].split("</style>")[0].split("\n@media (max-width:640px){\n.wrap", 1)
    assert "content:attr(data-label)" in phone and "data-label" not in wide


def test_model_text_is_escaped_and_nothing_is_loaded():
    evil = _debate(
        [{EVIL: f"{EVIL}\nPOSITION: for {EVIL}"}], (0.5,), topic=EVIL, provider_label=EVIL,
        evidence=[{"id": "E1", "title": EVIL, "text": EVIL, "truncated": False}],
        debate_format={"id": "x", "name": EVIL, "disclaimer": f"Not advice. {EVIL}"},
    )
    other = {**evil, "topic": f"Other {EVIL}"}  # the second topic is only shown when it differs
    page = render_series_comparison([evil, evil], [other, other], (EVIL, EVIL))
    assert "B debated: Other &lt;script&gt;" in page
    assert not re.search(r"<(script|link|iframe|img|object|embed)\b", page, re.I)
    assert not re.search(r"https?://|@import|url\(", page, re.I)
    assert "default-src 'none'" in page
    assert page.count("Not advice. &lt;script&gt;") == 1


ASKED = "When asked for a source"


def _requests_section(page: str) -> str:
    return page.split(f"<h2>{ASKED}</h2>", 1)[1].split("<h2>", 1)[0]


def test_what_came_back_stands_side_by_side_per_speaker():
    a = [_asked([("Ada", SOURCED), ("Ada", None), ("Ada", None), ("Bo", WITHDRAWN)]), _asked([("Ada", None)])]
    b = [_asked([("Bo", SOURCED)]), _asked([("Bo", None), ("Ada", WITHDRAWN)]), _asked([])]
    page = render_series_comparison(a, b, ("a", "b"))
    assert _rows(page, ASKED) == [
        ["Ada", "A", "sourced 1, open 3", "1 to 2", "2 of 2"],
        ["", "B", "withdrawn 1", "0", "1 of 3"],
        ["Bo", "A", "withdrawn 1", "0", "1 of 2"],
        ["", "B", "sourced 1, open 1", "0 to 1", "2 of 3"],
    ]
    section = _requests_section(page)
    assert "Counted, not tested" in section and "did not open or check the sources" in section
    assert "are not counted here" not in section and "nothing to compare" not in section


def test_a_speaker_of_one_series_only_has_no_requests_in_the_other():
    page = render_series_comparison(
        [_asked([("Ada", None)], names=("Ada",))] * 2, [_asked([("Bo", None)], names=("Bo",))] * 2, ("a", "b")
    )
    assert _rows(page, ASKED) == [
        ["Ada", "A", "open 2", "1", "2 of 2"], ["", "B", "-", "-", "not there"],
        ["Bo", "A", "-", "-", "not there"], ["", "B", "open 2", "1", "2 of 2"],
    ]


@pytest.mark.parametrize("asking, silent", [(0, "B"), (1, "A")])
def test_when_only_one_series_asked_the_page_says_so_and_compares_nothing(asking, silent):
    series = [_series(Ada="ff"), _series(Ada="ff")]
    series[asking] = [_asked([("Ada", None)])] * 2
    section = _requests_section(render_series_comparison(*series, ("a", "b")))
    assert f"Series {silent} did not ask for sources, so there is nothing to compare." in section
    assert "<table>" not in section and "Counted, not tested" not in section
    assert "no claim before" not in section  # nobody was asked, which is not the same as a clean series


def test_series_without_the_switch_have_no_section_about_requests():
    a = _series(Ada="ff")
    assert build_series_comparison(a, a)["source_requests"] is None
    assert ASKED not in render_series_comparison(a, a, ("a", "b"))


def test_a_series_in_which_no_claim_needed_a_source_is_named():
    c = build_series_comparison([_asked([("Ada", None)])] * 2, [_asked([])] * 2)
    assert requests_note(c) == "In series B no claim before the last round needed a source."
    assert c["source_requests"]["speakers"] == []


def test_runs_that_did_not_ask_are_named_with_their_series():
    asked = _asked([("Ada", None)])
    without = _debate([{"Ada": FOR, "Bo": FOR}] * 2, (0.5, 0.5))
    note = requests_note(build_series_comparison([asked, asked], [asked, without, without]))
    assert "Only 1 of 3 runs in series B asked for sources; the others are not counted here." in note
    assert "in series A asked" not in note


def test_a_speaker_name_is_escaped_in_the_table_of_requests():
    runs = [_asked([(EVIL, None)], names=(EVIL,))] * 2
    section = _requests_section(render_series_comparison(runs, runs, ("a", "b")))
    assert "&lt;script&gt;" in section and not re.search(r"<(script|img)\b", section, re.I)


def _folders(tmp_path, a, b):
    for name, runs in (("one", a), ("two", b)):
        (tmp_path / name).mkdir()
        _save(tmp_path / name, runs)
    return [str(tmp_path / "one"), str(tmp_path / "two")]


def test_cli_compares_two_folders_and_ignores_other_files(tmp_path):
    folders = _folders(tmp_path, _series([50] * 5, Ada="fffff"), _series([60, 60, 60, 60, 50], Ada="aaaaa"))
    (tmp_path / "one" / "spread.html").write_text("x", encoding="utf-8")
    result = CliRunner().invoke(cli, ["compare", *folders])
    assert result.exit_code == 0, result.output
    assert "Ada: different, p = 0.016" in result.output
    assert "Final consensus: different, p = 0.048" in result.output
    assert "different, p = 0.016" in (tmp_path / "one_vs_two.html").read_text(encoding="utf-8")


def test_cli_prints_what_came_back_in_both_series(tmp_path):
    def compare(folder, a, b):
        folder.mkdir()
        result = CliRunner().invoke(cli, ["compare", *_folders(folder, a, b)])
        assert result.exit_code == 0, result.output
        return " ".join(result.output.split())

    asked = [_asked([("Ada", SOURCED)]), _asked([("Ada", None)])]
    said = compare(tmp_path / "both", asked, [_asked([("Bo", WITHDRAWN)])] * 2)
    assert "Ada, A: asked about 2 claim(s) in 2 of 2 runs: 1 sourced, 0 withdrawn, 1 left open" in said
    assert "Ada, B: asked about no claim in 2 run(s)" in said
    assert "Bo, B: asked about 2 claim(s) in 2 of 2 runs: 0 sourced, 2 withdrawn, 0 left open" in said
    assert "Counted, not tested" in said
    one = compare(tmp_path / "one_side", asked, _series(Ada="ff", Bo="ff"))
    assert "Series B did not ask for sources, so there is nothing to compare." in one and "Ada, A:" not in one
    assert ASKED not in compare(tmp_path / "none", _series(Ada="ff"), _series(Ada="ff"))


@pytest.mark.parametrize("break_it, message", [
    (lambda a, b: [a, a], "given twice"),
    (lambda a, b: [a, str(Path(b) / "run1.json")], "two transcripts or two folders"),
    (lambda a, b: [a, _only_one_left(b)], "has 1 transcript(s)"),
    (lambda a, b: [a, _spoil(b, "{")], "run1.json is not valid JSON"),
    (lambda a, b: [a, _spoil(b, "{}")], "not an agora transcript"),
    (lambda a, b: [a, _spoil(b, None)], "is about"),
])
def test_cli_refuses_bad_input_with_a_message(tmp_path, break_it, message):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    result = CliRunner().invoke(cli, ["compare", *break_it(*folders)])
    assert result.exit_code == 1
    assert message in " ".join(result.output.split())
    assert not list(tmp_path.rglob("*.html"))


def _only_one_left(folder: str) -> str:
    (Path(folder) / "run2.json").unlink()
    return folder


def _spoil(folder: str, text) -> str:
    path = Path(folder) / "run1.json"
    if text is None:
        text = path.read_text(encoding="utf-8").replace("Ban cars?", "Ban bikes?")
    path.write_text(text, encoding="utf-8")
    return folder


def test_another_topic_needs_the_switch_and_is_named(tmp_path):
    other = _series(Ada="aa")
    for t in other:
        t["topic"] = "Ban bikes?"
    folders = _folders(tmp_path, _series(Ada="ff"), other)
    with pytest.raises(ValueError, match="--any-topic"):
        write_series_comparison(*folders)
    path, _ = write_series_comparison(*folders, any_topic=True)
    assert "B debated: Ban bikes?" in Path(path).read_text(encoding="utf-8")


def test_an_input_transcript_is_never_overwritten(tmp_path):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    victim = Path(folders[1]) / "run2.json"
    before = victim.read_bytes()
    with pytest.raises(ValueError, match="refusing to overwrite"):
        write_series_comparison(*folders, output=victim)
    assert victim.read_bytes() == before


def _compare_with_numbers(folders, target, *more):
    result = CliRunner().invoke(cli, ["compare", *folders, "--json", str(target), *more])
    return result, " ".join(result.output.split())


def test_the_numbers_file_says_the_same_as_the_page_and_the_terminal(tmp_path):
    a = _series([50, 51, 52, 53, 54, None], Ada="ffffff", Bo="ffaan-", Cy="......")
    b = _series([60, 61, 62, 63, 64], Ada="aaaaa", Bo="fffaa", Cy="fffff")
    target = tmp_path / "out" / "numbers.json"
    result, said = _compare_with_numbers(_folders(tmp_path, a, b), target)
    assert result.exit_code == 0, result.output
    assert "Numbers saved" in said
    n = json.loads(target.read_text(encoding="utf-8"))
    page = (tmp_path / "one_vs_two.html").read_text(encoding="utf-8")

    rows = {row[0]: row[1:] for row in _rows(page, "Where each speaker ended")}
    assert [s["name"] for s in n["speakers"]] == list(rows) == ["Ada", "Bo", "Cy"]
    for s in n["speakers"]:
        shown = s["result"] if s["p"] is None else f"{s['result']}, {p_text(s['p'])}"
        assert rows[s["name"]][0] == shown and f"{s['name']}: {shown}" in said
        for side, cell in zip("ab", rows[s["name"]][1:]):
            counted = {k.replace("_", " "): v for k, v in (s[side] or {}).items() if k != "runs" and v}
            assert cell == (", ".join(f"{k} {v}" for k, v in counted.items()) or "not there")
            assert s[side] is None or sum(counted.values()) == s[side]["runs"]
    assert n["speakers"][2]["a"] is None
    assert n["speakers"][1]["a"] == {"runs": 6, "for": 2, "against": 2, "neutral": 1, "no_position": 1}

    test = n["consensus"]
    assert f"Result: <strong>{test['result']}, {p_text(test['p'])}, higher in {test['higher'].upper()}</strong>" in page
    for key, row in zip("ab", _rows(page, "Final consensus")):
        c = n["series"][key]["consensus_percent"]
        assert row[2:5] == [f"{c[k]}%" for k in ("low", "median", "high")]
    assert n["series"]["a"]["consensus_percent_each_run"] == [50, 51, 52, 53, 54, None]
    assert (n["series"]["a"]["name"], n["series"]["b"]["name"]) == ("one", "two")
    assert (n["series"]["a"]["runs"], n["series"]["b"]["runs"]) == (6, 5)
    assert n["tests"] == 3 and n["headline"] in said and all(note in said for note in n["notes"])


def test_the_numbers_hold_the_full_p_value_after_the_correction():
    a, b = _series([50] * 5, Ada="fffff"), _series([50] * 5, Ada="aaaaa")
    n = series_numbers(a, b, ("a", "b"))
    assert n["speakers"][0]["p"] == 2 * exact_p([5, 0], [0, 5]) != round(n["speakers"][0]["p"], 6)
    # equal scores: nobody is higher, so the file must not name a series
    assert n["consensus"] == {"result": UNCLEAR, "p": 1.0, "higher": None}


def test_the_numbers_name_the_setup_of_each_series_and_what_differs():
    a, b = _series(Ada="ff"), _series(Ada="ff")
    for t in b:
        t["provider"] = "dryrun/other"
    n = series_numbers(a, b, ("a", "b"))
    assert n["setup_differs"] == ["model"]
    assert [n["series"][k]["model"] for k in "ab"] == ["fake/one", "dryrun/other"]
    assert [n["series"][k]["canned"] for k in "ab"] == [False, True]
    assert n["series"]["a"]["topic"] == "Ban cars?" and n["series"]["a"]["format"] is None
    assert n["consensus"]["result"] == NO_SCORE and n["consensus"]["p"] is None
    assert n["series"]["a"]["consensus_percent"] == {"low": None, "median": None, "high": None}


def test_the_numbers_count_what_came_back_when_asked_for_sources():
    asked = [_asked([("Ada", SOURCED)]), _asked([("Ada", None)])]
    requests = series_numbers(asked, [_asked([("Bo", WITHDRAWN)])] * 2, ("a", "b"))["source_requests"]
    assert (requests["runs"], requests["claims"]) == ({"a": 2, "b": 2}, {"a": 2, "b": 2})
    ada = next(s for s in requests["speakers"] if s["name"] == "Ada")
    assert ada["a"] == {"runs": 2, "runs_with_a_request": 2, "claims": 2, "sourced": 1, "withdrawn": 0, "open": 1}
    assert ada["b"]["claims"] == 0
    # one side did not ask: 0 runs, and no speaker who looks clean
    one = series_numbers(asked, _series(Ada="ff"), ("a", "b"))["source_requests"]
    assert one["runs"] == {"a": 2, "b": 0} and one["speakers"] == []
    assert series_numbers(_series(Ada="ff"), _series(Ada="ff"), ("a", "b"))["source_requests"] is None


@pytest.mark.parametrize("where, message", [
    ("two/run2.json", "refusing to overwrite a transcript"),
    ("elsewhere.json", "refusing to overwrite a transcript"),  # of a debate that is not compared here
    ("one/numbers.json", "is inside a series"),
    ("three/numbers.json", "is inside a series"),  # the next comparison with that one would break
    ("page.html", "cannot both go to"),
])
def test_the_numbers_never_cost_a_debate_the_page_or_the_next_comparison(tmp_path, where, message):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    (tmp_path / "three").mkdir()
    _save(tmp_path / "three", _series(Ada="af"))
    (tmp_path / "elsewhere.json").write_bytes((tmp_path / "one" / "run1.json").read_bytes())
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    result, said = _compare_with_numbers(folders, tmp_path / where, "-o", str(tmp_path / "page.html"))
    assert result.exit_code == 1 and message in said
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.json")} == before
    assert not list(tmp_path.rglob("*.html"))


def test_the_numbers_may_replace_an_older_file_of_their_own(tmp_path):
    folders, target = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa")), tmp_path / "numbers.json"
    target.write_text("not JSON", encoding="utf-8")
    for _ in range(2):
        assert _compare_with_numbers(folders, target)[0].exit_code == 0
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == "agora.series_comparison"


def test_the_numbers_need_two_folders(tmp_path):
    one, two = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    result, said = _compare_with_numbers([f"{one}/run1.json", f"{two}/run1.json"], tmp_path / "numbers.json")
    assert result.exit_code == 1 and "--json needs two folders" in said
    assert not (tmp_path / "numbers.json").exists() and not list(tmp_path.rglob("*.html"))


OWN = {"numbers.json": {"schema": "agora.spread", "schema_version": 1}, "old.json": {"schema": "agora.series_comparison"}}


def _put(folder, files):
    for name, data in files.items():
        (Path(folder) / name).write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("swap", [False, True])
def test_numbers_saved_by_agora_in_a_series_are_passed_over_by_name(tmp_path, swap):
    folders, target = _folders(tmp_path, _series(Ada="fff"), _series(Ada="aaa")), tmp_path / "out.json"
    _put(folders[0], OWN)
    result, said = _compare_with_numbers(folders[::-1] if swap else folders, target)
    assert result.exit_code == 0, result.output
    note = f"Series {'B' if swap else 'A'}: Passed over, numbers saved by agora and no debate: numbers.json, old.json."
    n = json.loads(target.read_text(encoding="utf-8"))
    [page] = tmp_path.glob("*_vs_*.html")
    assert note in said and note in n["notes"] and note in page.read_text(encoding="utf-8")
    assert said.count("Passed over") == 1
    assert [n["series"][side]["runs"] for side in "ab"] == [3, 3]


def test_a_numbers_file_from_a_real_run_does_not_spoil_the_next_comparison(tmp_path):
    folders, target = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa")), tmp_path / "numbers.json"
    for command in (["compare", *folders], ["spread", *map(str, sorted(Path(folders[1]).glob("*.json")))]):
        assert CliRunner().invoke(cli, [*command, "--json", str(target)]).exit_code == 0
        target.replace(Path(folders[0]) / f"{command[0]}.json")  # where agora left it before 2026-12-31
    result = CliRunner().invoke(cli, ["compare", *folders])
    assert result.exit_code == 0 and "compare.json, spread.json" in " ".join(result.output.split())


def test_numbers_do_not_count_towards_the_two_runs_of_a_series(tmp_path):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    _put(_only_one_left(folders[1]), OWN)
    result = CliRunner().invoke(cli, ["compare", *folders])
    said = " ".join(result.output.split())
    assert result.exit_code == 1 and "has 1 finished debate(s); a series needs at least two. Passed over" in said


@pytest.mark.parametrize("foreign", [{"schema": "agora.other"}, {"schema": ["agora.spread"]}, ["agora.spread"], {}])
def test_any_other_foreign_file_in_a_series_is_still_an_error(tmp_path, foreign):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    _put(folders[0], {**OWN, "zz.json": foreign})
    result = CliRunner().invoke(cli, ["compare", *folders])
    said = "".join(result.output.split())
    assert result.exit_code == 1 and "zz.jsonisnotanagoratranscript" in said


def test_a_series_that_already_holds_numbers_takes_no_more_of_them(tmp_path):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    third = tmp_path / "three"
    third.mkdir()
    _save(third, _series(Ada="af"))
    _put(third, OWN)
    for name in ("new.json", "numbers.json"):
        result, said = _compare_with_numbers(folders, third / name)
        assert result.exit_code == 1 and "is inside a series" in said
    assert json.loads((third / "numbers.json").read_text(encoding="utf-8")) == OWN["numbers.json"]
    assert not (third / "new.json").exists() and not list(tmp_path.glob("*.html"))


def test_a_page_never_replaces_the_numbers_it_passed_over(tmp_path):
    folders = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    _put(folders[0], OWN)
    with pytest.raises(ValueError, match="refusing to overwrite"):
        write_series_comparison(*folders, output=Path(folders[0]) / "numbers.json")


@pytest.mark.parametrize("position", [0, 1])
def test_a_folder_of_series_names_them_in_a_comparison_too(tmp_path, position):
    series, _ = _folders(tmp_path, _series(Ada="ff"), _series(Ada="aa"))
    (tmp_path / "reports").mkdir()
    below = Path(_folders(tmp_path / "reports", _series(Ada="ff"), _series(Ada="f"))[0])  # "two" has a single run
    given = [series]
    given.insert(position, str(tmp_path / "reports"))
    result = CliRunner().invoke(cli, ["compare", *given])
    assert result.exit_code == 1
    said = " ".join(result.output.split())
    assert "has 0 transcript(s)" in said and "holds 1 series; give the folder of one of them:" in said
    assert result.output.splitlines()[-1] == str(below.resolve())
    assert not list(tmp_path.rglob("*.html"))
