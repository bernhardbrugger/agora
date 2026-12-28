"""`agora compare FOLDER FOLDER`: does a speaker close differently in two series by more than chance?"""

from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path

import pytest
from click.testing import CliRunner
from test_spread import AGAINST, EVIL, FOR, VAGUE, _debate, _rows, _save

from agora.cli import cli
from agora.series import (
    ABSENT, DIFFERENT, TOO_FEW, UNCLEAR, build_series_comparison, exact_p, headline, holm, notes, p_text,
    render_series_comparison, runs_needed, smallest_p, write_series_comparison,
)


def _series(**speakers):
    """One-round runs: ``Ada="ffa"`` is a series of three in which Ada closes for, for, against."""
    texts = {"f": FOR, "a": AGAINST, "n": VAGUE, "-": "Nothing."}
    runs = zip(*speakers.values())
    return [_debate([{n: texts[c] for n, c in zip(speakers, run) if c != "."}], (0.5,)) for run in runs]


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


def test_holm_corrects_for_the_number_of_speakers():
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
    assert any("2 speaker(s) need at least 5 runs in each series" in n for n in notes(c))


def test_runs_needed_is_the_first_number_that_can_pass():
    for speakers in (1, 2, 3, 5):
        n = runs_needed(speakers)
        names = [f"S{i}" for i in range(speakers)]
        for k, expected in ((n, DIFFERENT), (n - 1, TOO_FEW)):
            a = _series(**{name: "f" * k for name in names})
            b = _series(**{name: ("a" if name == "S0" else "f") * k for name in names})
            assert build_series_comparison(a, b)["speakers"][0]["result"] == expected


def test_a_missing_position_line_is_an_outcome_of_its_own():
    c = build_series_comparison(_series(Ada="fffff"), _series(Ada="-----"))
    assert c["speakers"][0]["result"] == DIFFERENT


def test_speakers_of_one_series_only_are_listed_but_not_tested():
    c = build_series_comparison(_series(Ada="fffff", Bo="fffff"), _series(Ada="aaaaa", Cy="aaaaa"))
    assert [(s["name"], s["result"]) for s in c["speakers"]] == [("Ada", DIFFERENT), ("Bo", ABSENT), ("Cy", ABSENT)]
    assert c["tested"] == 1 and c["speakers"][0]["p"] == pytest.approx(2 / 252)
    nobody = build_series_comparison(_series(Bo="ff"), _series(Cy="aa"))
    assert headline(nobody) == "No speaker is in both series, so there is nothing to test."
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
    a, b = _series(Ada="fffff", Bo="fafaf"), _series(Ada="aaaaa", Bo="fafaa")
    b[0]["provider"] = "fake/two"
    page = render_series_comparison(a, b, ("sonnet", "opus"))
    assert _rows(page, "Where each speaker ended")[0] == ["Ada", "different, p = 0.016", "for 5", "against 5"]
    setup = _rows(page, "Setup")
    assert setup[0] == ["Series", "sonnet", "opus", ""]
    assert setup[2] == ["Model", "fake/one", "fake/two", "different"]
    assert [row[3] for row in setup[3:]] == ["same"] * 5
    for run in b:
        run["ask_sources"] = True
    setup = _rows(render_series_comparison(a, b, ("sonnet", "opus")), "Setup")
    assert setup[-1] == ["Asked for sources", "no", "yes", "different"]
    assert _rows(page, "Final consensus")[1][:4] == ["B", "50%", "50%", "50%"]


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


def _folders(tmp_path, a, b):
    for name, runs in (("one", a), ("two", b)):
        (tmp_path / name).mkdir()
        _save(tmp_path / name, runs)
    return [str(tmp_path / "one"), str(tmp_path / "two")]


def test_cli_compares_two_folders_and_ignores_other_files(tmp_path):
    folders = _folders(tmp_path, _series(Ada="fffff"), _series(Ada="aaaaa"))
    (tmp_path / "one" / "spread.html").write_text("x", encoding="utf-8")
    result = CliRunner().invoke(cli, ["compare", *folders])
    assert result.exit_code == 0, result.output
    assert "Ada: different, p = 0.008" in result.output
    assert "different, p = 0.008" in (tmp_path / "one_vs_two.html").read_text(encoding="utf-8")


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
