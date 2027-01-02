"""`agora spread` and `agora run --repeat`: how much of a debate's result is chance."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import unquote

import pytest
from click.testing import CliRunner

from agora import renderer
from agora.cli import _print_error, cli
from agora.replay import write_replay
from agora.spread import (
    build_spread,
    could_still_differ,
    headline,
    notes,
    refuse_a_harmful_place,
    render_spread,
    requests_text,
    spread_numbers,
    write_spread,
)
from agora.transcript import build_transcript, save_transcript

EVIL = '<script>alert("x")</script><img src=x onerror=alert(1)>'
FOR, AGAINST, VAGUE = "POSITION: I support it.", "POSITION: I oppose it.", "POSITION: It depends."


def _debate(turns, scores, **kw):
    """``turns``: one dict per round, speaker name -> text."""
    names = list(dict.fromkeys(name for rnd in turns for name in rnd))
    args = dict(
        topic="Ban cars?",
        agent_configs=[{"name": n} for n in names],
        planned_rounds=2,
        provider_label="fake/one",
        history=[
            {"round": i, "phase": "opening", "agent": name, "text": text}
            for i, rnd in enumerate(turns, 1) for name, text in rnd.items()
        ],
        synthesis="Synthesis.",
        consensus_scores=list(scores),
    )
    args.update(kw)
    return build_transcript(**args)


def _runs():
    return [
        _debate([{"Ada": FOR, "Bo": AGAINST}, {"Ada": FOR, "Bo": AGAINST}], (0.2, 0.3)),
        _debate([{"Ada": FOR, "Bo": AGAINST}, {"Ada": FOR, "Bo": FOR}], (0.4, 0.9)),
        _debate([{"Ada": AGAINST, "Bo": VAGUE}, {"Ada": FOR, "Bo": VAGUE}], (0.1, 0.5)),
        _debate([{"Ada": FOR, "Bo": "Nothing."}, {"Ada": FOR, "Bo": "Nothing."}], (0.3, 0.4)),
    ]


def _save(folder, transcripts):
    return [save_transcript(folder / f"run{i}.json", t) for i, t in enumerate(transcripts, 1)]


def _rows(page: str, heading: str) -> list[list[str]]:
    """The body rows of the first table after ``heading``, cells without tags."""
    table = re.search(rf"<h2>{heading}</h2>.*?<tbody>(.*?)</tbody>", page, re.S).group(1)
    return [
        [re.sub(r"<[^>]+>", "", cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)
    ]


def test_closing_stances_are_counted_per_speaker():
    ada, bo = build_spread(_runs())["speakers"]
    assert ada["counts"] == {"for": 4}
    assert (ada["always"], ada["moved"], ada["runs"]) == ("for", 1, 4)
    assert bo["counts"] == {"for": 1, "against": 1, "neutral": 1, "no position": 1}
    assert (bo["always"], bo["moved"]) == (None, 1)


def test_consensus_range_uses_the_last_round_of_every_run():
    spread = build_spread(_runs())
    assert spread["final"] == {"low": 30, "median": 45, "high": 90, "scores": 4}
    assert spread["final_each"] == [30, 90, 50, 40]
    assert [r["percent"]["high"] for r in spread["rounds"]] == [40, 90]
    assert headline(spread) == (
        "1 of 2 speaker(s) ended with the same stance in all 4 runs. Final consensus: 30% to 90%, median 45%."
    )


def test_a_run_cut_short_counts_with_its_own_last_round():
    short = _debate([{"Ada": FOR, "Bo": FOR}], (0.8,))
    runs = [*_runs()[:2], short]
    spread = build_spread(runs)
    assert spread["final_each"] == [30, 90, 80]
    assert [r["held"] for r in spread["rounds"]] == [3, 2]
    last = _rows(render_spread(runs, ["a", "b", "c"]), "Consensus")[-1]
    assert last[:5] == ["Last round of each run", "3", "30%", "80%", "90%"]


def test_never_stating_a_position_is_not_a_stable_stance():
    silent = [_debate([{"Ada": "Nothing."}], (0.5,)) for _ in range(3)]
    spread = build_spread(silent)
    assert spread["speakers"][0]["always"] is None
    assert spread["speakers"][0]["counts"] == {"no position": 3}


def test_a_speaker_missing_from_one_run_did_not_end_the_same_in_all():
    both = [{"Ada": FOR, "Bo": FOR}]
    runs = [_debate(both, (0.5,)), _debate([{"Ada": FOR}], (0.5,)), _debate(both, (0.5,))]
    spread = build_spread(runs)
    assert [s["always"] for s in spread["speakers"]] == ["for", None]
    assert _rows(render_spread(runs, ["a", "b", "c"]), "Every run")[1][2] == "not there"


def test_a_missing_score_is_left_out_not_counted_as_zero():
    runs = _runs()[:2]
    runs[0]["rounds"][-1]["consensus"] = None
    spread = build_spread(runs)
    assert spread["final"] == {"low": 90, "median": 90, "high": 90, "scores": 1}
    assert _rows(render_spread(runs, ["a", "b"]), "Every run")[0][4] == "no score"
    runs[1]["rounds"][-1]["consensus"] = 0.0  # a real score of zero is not a missing one
    assert build_spread(runs)["final"] == {"low": 0, "median": 0, "high": 0, "scores": 1}
    runs[1]["rounds"][-1]["consensus"] = None
    assert "No run has a consensus score." in headline(build_spread(runs))


@pytest.mark.parametrize("change, named", [
    (dict(provider_label="fake/two"), "model"),
    (dict(planned_rounds=7), "planned rounds"),
    (dict(agent_configs=[{"name": "Ada"}, {"name": "Bo", "role": "New role."}]), "speakers"),
    (dict(evidence=[{"id": "E1", "title": "a.txt", "text": "x", "truncated": False}]), "evidence cards"),
    (dict(debate_format={"id": "court", "name": "Court", "disclaimer": "No advice."}), "format"),
])
def test_another_setup_is_not_passed_off_as_chance(change, named):
    turns = [{"Ada": FOR, "Bo": FOR}]
    spread = build_spread([_debate(turns, (0.5,)), _debate(turns, (0.5,), **change)])
    assert spread["differs"] == [named]
    assert f"they differ in: {named}." in notes(spread)[0]


def test_equal_setups_get_no_such_warning():
    spread = build_spread(_runs())
    assert spread["differs"] == []
    assert not any("differ in" in n or "Canned" in n for n in notes(spread))


def test_the_limit_for_identical_results_is_the_exact_binomial_one():
    # the chance to see n identical results in a row when another one has this probability is 5%
    for n in (2, 5, 20):
        assert (1 - could_still_differ(n)) ** n == pytest.approx(0.05)
    assert "in up to 53% of further runs" in notes(build_spread(_runs()))[-1]


def test_page_lists_every_run_and_every_round():
    page = render_spread(_runs(), ["r1.json", "r2.json", "r3.json", "r4.json"])
    assert _rows(page, "Every run")[1] == ["2", "for", "for", "2", "90%", "r2.json"]
    assert _rows(page, "Every run")[3] == ["4", "for", "no position", "2", "40%", "r4.json"]
    assert len(_rows(page, "Consensus")) == 2  # equally long runs need no extra line for the last round
    assert _rows(page, "Consensus")[0][:5] == ["Round 1", "4", "10%", "25%", "40%"]
    assert _rows(page, "Where each speaker ended")[0] == ["Ada", "for 4", "in 1 of 4 runs"]


def test_every_table_wraps_on_a_phone_and_each_cell_knows_its_column():
    evil = _asked([(EVIL, None)], names=(EVIL, "Bo"))
    page = render_spread([evil, evil], ["a.json", "b.json"])
    tables = re.findall(r'<div class="([^"]*)"><table>(.*?)</table>', page, re.S)
    kinds = ["closing", "rounds", "asked", "runs"]
    assert [kind for kind, _ in tables] == [f"scroll wrap {k}" for k in kinds]
    assert page.count("<table>") == len(tables)
    for _, table in tables:
        heads = re.findall(r"<th [^>]*>(.*?)</th>", table)
        for row in re.findall(r"<tr>(<td.*?)</tr>", table, re.S):
            assert re.findall(r'<td data-label="([^"]*)">', row) == heads
    # the heads are out of sight on a phone, so there and only there the cells show them, in every kind of table
    wide, phone = page.split("<style>")[1].split("</style>")[0].split("\n@media (max-width:640px){\n.wrap", 1)
    assert "data-label" not in wide
    labelled = " ".join(line for line in phone.splitlines() if "content:attr(data-label)" in line)
    assert all(f".{kind} td" in labelled for kind in kinds)


@pytest.mark.parametrize("names", [("Ada", "Bo"), ("Ada", "Bo", "Cy", "Di", "Ed")])
def test_on_a_wide_screen_a_file_name_has_its_own_line_and_a_stance_stays_below_its_speaker(names):
    run = _debate([dict.fromkeys(names, FOR)], (0.5,))
    page = render_spread([run, run], ["a.json", "b.json"])
    css = page.split("<style>")[1].split("</style>")[0]
    wide = css.split("@media (min-width:641px){\n")[1].split("\n}")[0]  # the phone rules end at 640px
    # Run, one column per speaker, Rounds, Final consensus; the last cell, the file name, is not a column
    columns = re.search(r"\.runs table\{display:grid;grid-template-columns:auto repeat\((\d+),.*?\) repeat\(2,", wide)
    assert int(columns.group(1)) == len(names)
    assert len(_rows(page, "Every run")[0]) == 1 + len(names) + 2 + 1
    assert ".runs tr{display:grid;grid-column:1/-1;grid-template-columns:subgrid}" in wide
    assert re.search(r"\.runs td:last-child\{grid-column:2/-1;", wide)
    assert ".file{white-space:nowrap}" not in css  # a long name wraps instead of widening the table


def test_open_questions_name_the_run_they_come_from():
    runs = _runs()[:2]
    runs[1]["rounds"][0]["turns"][0]["text"] = f"CRUX: Do buses run at night?\n{FOR}"
    page = render_spread(runs, ["a", "b"])
    assert "Ada (1 of 2 runs)" in page
    assert "<li>Run 2: Do buses run at night?</li>" in page
    assert "No speaker named a crux in any run." in render_spread(_runs(), list("abcd"))


def test_model_text_is_escaped_and_nothing_is_loaded():
    evil = _debate(
        [{EVIL: f"{EVIL}\nCRUX: {EVIL}\nPOSITION: for {EVIL}"}], (0.5,), topic=EVIL, provider_label=EVIL,
        synthesis=EVIL, debate_format={"id": "x", "name": EVIL, "disclaimer": f"Not advice. {EVIL}"},
    )
    page = render_spread([evil, evil], [EVIL, EVIL])
    assert not re.search(r"<(script|link|iframe|img|object|embed)\b", page, re.I)
    assert not re.search(r"https?://|@import|url\(", page, re.I)
    assert "default-src 'none'" in page
    assert page.count("Not advice. &lt;script&gt;") == 1


def test_cli_writes_the_page_next_to_the_first_transcript(tmp_path):
    result = CliRunner().invoke(cli, ["spread", *_save(tmp_path, _runs())])
    assert result.exit_code == 0, result.output
    assert "Bo: for 1, against 1, neutral 1, no position 1" in " ".join(result.output.split())
    assert "30% to 90%" in (tmp_path / "spread.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("break_it, message", [
    (lambda f: f[:1], "at least two"),
    (lambda f: [f[0], f[1], f[0]], "given twice"),
    (lambda f: [f[0], _overwrite(f[1], topic="Ban bikes?")], "is about 'Ban bikes?'"),
    (lambda f: [f[0], _overwrite(f[1], schema="other")], "not an agora transcript"),
    (lambda f: [f[0], _overwrite(f[1], rounds=None)], "missing a field"),
])
def test_cli_refuses_bad_input_with_a_message(tmp_path, break_it, message):
    files = break_it(_save(tmp_path, _runs()))
    result = CliRunner().invoke(cli, ["spread", *files])
    assert result.exit_code == 1
    assert message in " ".join(result.output.split())
    assert not list(tmp_path.glob("*.html"))


def _overwrite(path: str, **fields) -> str:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    Path(path).write_text(json.dumps({**data, **fields}), encoding="utf-8")
    return path


def test_case_and_the_question_mark_do_not_make_another_topic(tmp_path):
    runs = _runs()[:2]
    runs[1]["topic"] = "  ban  CARS"
    path, spread = write_spread(_save(tmp_path, runs))
    assert spread["runs"] == 2 and Path(path).name == "spread.html"


def _asked(outcomes, names=("Ada", "Bo"), rounds=None):
    """A debate with ``--ask-sources``: ``outcomes`` is (speaker, answer or None) per request in round 2."""
    requests = [
        {"id": f"C{i}", "agent": name, "round": 1, "text": f"Claim {i} rose 5%."}
        for i, (name, _) in enumerate(outcomes, 1)
    ]
    second = {
        name: "\n".join([f"CLAIM C{i}: {answer}" for i, (who, answer) in enumerate(outcomes, 1)
                         if who == name and answer] + [FOR])
        for name in names
    }
    return _debate([{name: FOR for name in names}, second], (0.5, 0.5), source_requests={2: requests})


SOURCED, WITHDRAWN = "[source: City report 2024]", "withdrawn, I cannot name it"


def test_source_requests_are_counted_per_speaker_over_the_runs():
    runs = [
        _asked([("Ada", SOURCED), ("Ada", None), ("Ada", "everybody knows"), ("Bo", WITHDRAWN)]),
        _asked([("Ada", WITHDRAWN)]),
        _asked([]),
    ]
    requests = build_spread(runs)["source_requests"]
    assert (requests["runs"], requests["claims"]) == (3, 5)
    ada, bo = requests["speakers"]
    assert ada["counts"] == {"sourced": 1, "withdrawn": 1, "open": 2}
    assert (ada["runs"], ada["runs_asked"], ada["open_per_run"]) == (3, 2, (0, 2))
    assert requests_text(ada) == "asked about 4 claim(s) in 2 of 3 runs: 1 sourced, 1 withdrawn, 2 left open"
    page = render_spread(runs, list("abc"))
    assert _rows(page, "When asked for a source") == [
        ["Ada", "sourced 1, withdrawn 1, open 2", "0 to 2", "2 of 3"],
        ["Bo", "withdrawn 1", "0", "1 of 3"],
    ]
    assert "did not open or check the sources" in page and "runs asked for sources" not in page
    bar = page.split("When asked for a source</h2>", 1)[1].split("</tr>", 3)[1]
    assert re.findall(r'class="(\w+)" style="width:([\d.]+)%', bar) == [
        ("sourced", "25.00"), ("withdrawn", "25.00"), ("open", "50.00"),
    ]


def test_runs_without_the_switch_are_named_not_counted_as_clean():
    runs = [_asked([("Ada", None)]), _debate([{"Ada": FOR, "Bo": FOR}] * 2, (0.5, 0.5))]
    spread = build_spread(runs)
    ada, bo = spread["source_requests"]["speakers"]
    assert (ada["runs_asked"], ada["runs"]) == (1, 1)
    assert requests_text(bo) == "asked about no claim in 1 run(s)"
    page = render_spread(runs, ["a", "b"])
    assert "Only 1 of 2 runs asked for sources; the others are not counted here." in page
    assert _rows(page, "When asked for a source")[1] == ["Bo", "no request", "-", "0 of 1"]


def test_a_speaker_only_in_runs_without_the_switch_was_not_asked():
    runs = [_asked([("Ada", None)], names=("Ada",)), _debate([{"Ada": FOR, "Bo": FOR}] * 2, (0.5, 0.5))]
    bo = build_spread(runs)["source_requests"]["speakers"][1]
    assert requests_text(bo) == "in no run that asked for sources"
    assert _rows(render_spread(runs, ["a", "b"]), "When asked for a source")[1] == ["Bo", "-", "-", "not there"]


def test_the_switch_without_any_request_gives_a_sentence_and_no_table():
    page = render_spread([_asked([]), _asked([])], ["a", "b"])
    section = page.split("When asked for a source</h2>", 1)[1].split("<h2>", 1)[0]
    assert "no claim before the last round needed one" in section and "<table>" not in section


def test_without_the_switch_the_page_has_no_section_about_requests():
    assert build_spread(_runs())["source_requests"] is None
    assert "asked for a source" not in render_spread(_runs(), list("abcd"))


def test_a_speaker_name_is_escaped_in_the_request_table():
    runs = [_asked([(EVIL, None)], names=(EVIL,)) for _ in range(2)]
    page = render_spread(runs, ["a", "b"])
    assert "When asked for a source" in page and not re.search(r"<(script|img)\b", page, re.I)


def test_cli_prints_what_came_back(tmp_path):
    def spread(folder, runs):
        folder.mkdir()
        result = CliRunner().invoke(cli, ["spread", *_save(folder, runs)])
        assert result.exit_code == 0, result.output
        return " ".join(result.output.split())

    said = spread(tmp_path / "a", [_asked([("Ada", SOURCED)]), _asked([("Ada", None)])])
    assert "Ada: asked about 2 claim(s) in 2 of 2 runs: 1 sourced, 0 withdrawn, 1 left open" in said
    assert "Bo: asked about no claim in 2 run(s)" in said and "a model can invent one" in said
    none = spread(tmp_path / "b", [_asked([]), _asked([])])
    assert "no claim before the last round needed one" in none and "asked about" not in none.replace("not asked about", "")
    assert "asked for a source" not in spread(tmp_path / "c", _runs())


def _spread_with_numbers(files, target, *more):
    result = CliRunner().invoke(cli, ["spread", *map(str, files), "--json", str(target), *more])
    return result, " ".join(result.output.split())


def test_the_numbers_file_says_the_same_as_the_page_and_the_terminal(tmp_path):
    short = _debate([{"Ada": FOR, "Cy": AGAINST}], (None,))  # one round, no score, Bo is not there
    runs = [*_runs(), short]
    (tmp_path / "series").mkdir()
    target = tmp_path / "out" / "numbers.json"
    result, said = _spread_with_numbers(_save(tmp_path / "series", runs), target)
    assert result.exit_code == 0, result.output
    assert "Numbers saved" in said
    n = json.loads(target.read_text(encoding="utf-8"))
    page = (tmp_path / "series" / "spread.html").read_text(encoding="utf-8")
    assert (n["schema"], n["schema_version"], n["series"]["name"], n["series"]["runs"]) == ("agora.spread", 1, "series", 5)

    ended = {row[0]: row[1:] for row in _rows(page, "Where each speaker ended")}
    assert [s["name"] for s in n["speakers"]] == list(ended) == ["Ada", "Bo", "Cy"]
    for s in n["speakers"]:
        stances = {k: s[k] for k in ("for", "against", "neutral", "no_position")}
        shown = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in stances.items() if v)
        assert ended[s["name"]] == [shown, f"in {s['runs_with_a_changed_position']} of {s['runs']} runs"]
        assert f"{s['name']}: {shown}" in said
        assert sum(stances.values()) == s["runs"]
    assert [s["same_in_all_runs"] for s in n["speakers"]] == ["for", None, None]
    assert [s["runs"] for s in n["speakers"]] == [5, 4, 1]

    def percent(numbers):
        return [f"{numbers[k]}%" for k in ("low", "median", "high")]

    consensus = _rows(page, "Consensus")
    assert [[f"Round {r['round']}", str(r["runs"]), *percent(r["consensus_percent"])] for r in n["rounds"]] == [
        row[:5] for row in consensus[:-1]
    ]
    assert percent(n["series"]["consensus_percent"]) == consensus[-1][2:5]

    for number, (run, row) in enumerate(zip(n["each_run"], _rows(page, "Every run")), 1):
        closing = ["not there" if c is None else c.replace("_", " ") for c in run["closing"].values()]
        score = run["consensus_percent"]
        final = "no score" if score is None else f"{score}%"
        assert row == [str(number), *closing, str(run["rounds"]), final, run["transcript"]]
    assert n["each_run"][4] == {
        "transcript": "run5.json", "rounds": 1, "consensus_percent": None,
        "closing": {"Ada": "for", "Bo": None, "Cy": "against"},
    }
    assert n["each_run"][3]["closing"]["Bo"] == "no_position"  # spelled like the key in "speakers"
    assert n["series"]["consensus_percent_each_run"] == [r["consensus_percent"] for r in n["each_run"]]
    assert n["headline"] in said and n["notes"] and all(note in said for note in n["notes"])
    assert n["could_still_differ"] == could_still_differ(5)
    assert n["source_requests"] is None


def test_the_numbers_count_what_came_back_when_asked_for_sources():
    runs = [
        _asked([("Ada", SOURCED), ("Ada", None), ("Ada", None), ("Bo", WITHDRAWN)]),
        _asked([("Ada", WITHDRAWN)]),
        _debate([{"Ada": FOR, "Bo": FOR, "Cy": FOR}] * 2, (0.5, 0.5)),
    ]
    requests = spread_numbers(runs, list("abc"))["source_requests"]
    assert (requests["runs"], requests["claims"]) == (2, 5)
    ada, bo, cy = requests["speakers"]
    assert ada == {
        "name": "Ada", "runs": 2, "runs_with_a_request": 2, "claims": 4, "sourced": 1, "withdrawn": 1, "open": 2,
        "open_per_run": {"low": 0, "high": 2},
    }
    assert (bo["runs"], bo["runs_with_a_request"], bo["withdrawn"]) == (2, 1, 1)
    assert (cy["runs"], cy["claims"], cy["open_per_run"]) == (0, 0, None)  # only in the run that did not ask


def test_one_series_has_the_same_numbers_here_and_in_a_comparison():
    from agora.series import series_numbers

    runs = [_asked([("Ada", SOURCED), ("Bo", None)]), _asked([("Ada", None)])]
    here, there = spread_numbers(runs, ["1", "2"], "x"), series_numbers(runs, runs, ("x", "y"))
    assert here["series"] == there["series"]["a"]
    for mine, theirs in zip(here["speakers"], there["speakers"]):
        assert theirs["a"].items() <= mine.items() and len(theirs["a"]) == 5
    for mine, theirs in zip(here["source_requests"]["speakers"], there["source_requests"]["speakers"]):
        assert theirs["a"].items() <= mine.items() and len(theirs["a"]) == 6


def test_transcripts_from_several_folders_have_no_series_name(tmp_path):
    files = []
    for name, run in zip("ab", _runs()):
        (tmp_path / name).mkdir()
        files += _save(tmp_path / name, [run])
    assert _spread_with_numbers(files, tmp_path / "numbers.json")[0].exit_code == 0
    assert json.loads((tmp_path / "numbers.json").read_text(encoding="utf-8"))["series"]["name"] is None
    result, said = _spread_with_numbers(files, tmp_path / "b" / "numbers.json")  # neither folder takes it
    assert result.exit_code == 1 and "is inside a series" in said


@pytest.mark.parametrize("where, message", [
    ("runs/run2.json", "refusing to overwrite a transcript"),
    ("elsewhere.json", "refusing to overwrite a transcript"),  # of a debate that is not in this series
    ("runs/numbers.json", "is inside a series"),
    ("other/numbers.json", "is inside a series"),  # the next look at that one would break
    ("page.html", "cannot both go to"),
    ("elsewhere.json/numbers.json", "Error:"),  # its folder is a file
])
def test_the_numbers_never_cost_a_debate_or_the_page(tmp_path, where, message):
    (tmp_path / "runs").mkdir()
    (tmp_path / "other").mkdir()
    files = _save(tmp_path / "runs", _runs())
    _save(tmp_path / "other", _runs())
    (tmp_path / "elsewhere.json").write_bytes(Path(files[0]).read_bytes())
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    result, said = _spread_with_numbers(files, tmp_path / where, "-o", str(tmp_path / "page.html"))
    assert result.exit_code == 1 and message in said and "Traceback" not in said
    assert isinstance(result.exception, SystemExit)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.json")} == before
    assert "Numbers saved" not in said


def test_spread_passes_over_numbers_saved_by_agora(tmp_path):
    """`agora spread runs/*.json` hands them over together with the transcripts."""
    (tmp_path / "runs").mkdir()
    (tmp_path / "else").mkdir()
    files, own = _save(tmp_path / "runs", _runs()), tmp_path / "else" / "a.json"
    own.write_text('{"schema": "agora.spread"}', encoding="utf-8")
    result, said = _spread_with_numbers([str(own), *files], tmp_path / "numbers.json")
    assert result.exit_code == 0, result.output
    note = "Passed over, numbers saved by agora and no debate: a.json."
    n = json.loads((tmp_path / "numbers.json").read_text(encoding="utf-8"))
    # the page goes next to the first transcript, and the folder of the series is the one of the transcripts
    assert note in said and note in n["notes"] and note in (tmp_path / "runs" / "spread.html").read_text(encoding="utf-8")
    assert (n["series"]["name"], n["series"]["runs"]) == ("runs", len(files))
    with pytest.raises(ValueError, match="at least two finished debates. Passed over"):
        write_spread([files[0], own])
    with pytest.raises(ValueError, match="refusing to overwrite"):
        write_spread([*files, own], own)


def test_spread_names_the_file_that_is_not_json(tmp_path):
    files = _save(tmp_path, _runs())
    Path(files[1]).write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="run2.json is not valid JSON"):
        write_spread(files)


def _page_numbers_and_output(given, folder: Path) -> tuple[str, dict, str]:
    """What `agora spread` leaves behind; the page is taken away again, so the next call starts from the same folder."""
    result, _ = _spread_with_numbers(given, folder.parent / "numbers.json")
    assert result.exit_code == 0, result.output
    page = (folder / "spread.html").read_text(encoding="utf-8")
    (folder / "spread.html").unlink()
    return page, json.loads((folder.parent / "numbers.json").read_text(encoding="utf-8")), result.output


def test_a_folder_gives_the_same_page_and_numbers_as_its_files(tmp_path):
    folder = tmp_path / "runs"
    (folder / "deeper").mkdir(parents=True)
    files = _save(folder, _runs())
    _save(folder / "deeper", [_debate([{"Ada": FOR}], (0.1,), topic="Another topic")])  # only files directly in it count
    (folder / "run1.md").write_text("a report", encoding="utf-8")
    by_name, by_folder = (_page_numbers_and_output(given, folder) for given in (files, [folder]))
    assert by_folder == by_name
    assert (by_folder[1]["series"]["name"], by_folder[1]["series"]["runs"]) == ("runs", len(files))


def test_in_a_folder_unfinished_debates_and_numbers_are_passed_over(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    files = _save(folder, _runs()[:3])
    _overwrite(files[2], unfinished={"reason": "stopped"})
    (folder / "a.json").write_text('{"schema": "agora.spread"}', encoding="utf-8")
    page, numbers, _ = _page_numbers_and_output([folder], folder)
    assert numbers["series"]["runs"] == 2
    for note in ("Not counted, because the debate broke off: run3.json.", "no debate: a.json."):
        assert note in page and any(note in said for said in numbers["notes"])
    _overwrite(files[1], unfinished={"reason": "stopped"})
    with pytest.raises(ValueError, match="at least two finished debates. Not counted"):
        write_spread([folder])


@pytest.mark.parametrize("spoil, message", [
    (lambda runs, other: [runs, other / "run1.json"], "give one folder or the transcripts, not both"),
    (lambda runs, other: [other / "run1.json", runs], "give one folder or the transcripts, not both"),
    (lambda runs, other: [runs, other], "agora compare takes two folders"),
    (lambda runs, other: [_overwrite(runs / "run2.json", topic="Tax robots?") and runs], "is about 'Tax robots?'"),
    (lambda runs, other: [(runs / "foreign.json").write_text("{}", encoding="utf-8") and runs], "foreign.json"),
    (lambda runs, other: [other], "has 1 transcript(s) (.json); a series needs at least two runs"),
])
def test_a_folder_that_is_no_single_series_is_refused(tmp_path, spoil, message):
    runs, other = tmp_path / "runs", tmp_path / "other"
    runs.mkdir()
    other.mkdir()
    _save(runs, _runs())
    _save(other, _runs()[:1])
    result, said = _spread_with_numbers(spoil(runs, other), tmp_path / "numbers.json")
    assert result.exit_code == 1 and message in said and "Traceback" not in said
    assert isinstance(result.exception, SystemExit)
    assert not list(tmp_path.rglob("*.html")) and not (tmp_path / "numbers.json").exists()


def test_numbers_do_not_go_into_the_folder_that_was_given(tmp_path):
    (tmp_path / "runs").mkdir()
    _save(tmp_path / "runs", _runs())
    result, said = _spread_with_numbers([tmp_path / "runs"], tmp_path / "runs" / "numbers.json")
    assert result.exit_code == 1 and "is inside a series" in said
    assert not (tmp_path / "runs" / "spread.html").exists()


def _dated_series(folder: Path, day: int, runs: int = 2) -> Path:
    """A series whose last run was written on that day of May 2026; the files themselves are all equally old."""
    folder.mkdir(parents=True)
    _save(folder, [{**t, "created": f"2026-05-{day - i:02}T10:00:00Z"} for i, t in enumerate(_runs()[:runs])])
    return folder


def _named(given) -> tuple[str, list[str]]:
    """The error of `agora spread` and the paths below it, as printed."""
    result = CliRunner().invoke(cli, ["spread", *map(str, given)])
    assert result.exit_code == 1 and isinstance(result.exception, SystemExit)
    head, colon, paths = result.output.partition("give the folder of one of them")
    return " ".join((head + colon).split()), paths.partition(":\n")[2].splitlines()


def test_a_folder_of_series_names_them_newest_first(tmp_path):
    old = _dated_series(tmp_path / "a", 10)
    new, middle = _dated_series(tmp_path / "b [red]", 25), _dated_series(tmp_path / "c", 15)
    _dated_series(tmp_path / "deeper" / "d", 20)  # not directly in the folder
    _dated_series(tmp_path / "only_one_run", 20, runs=1)
    (tmp_path / "empty").mkdir()
    said, paths = _named([tmp_path])
    assert "has 0 transcript(s) (.json); a series needs at least two runs" in said and "holds 3 series" in said
    assert paths == [str(new), str(middle), str(old)]
    assert not list(tmp_path.rglob("*.html"))


def test_a_path_below_an_error_is_printed_as_it_is(capsys, monkeypatch):
    monkeypatch.setattr(renderer.console, "width", 30)
    path = "/runs/:smile: [red]/a path longer than the terminal is wide"  # Windows allows no colon in a folder name
    _print_error(ValueError(f"no [red] series\n{path}"))
    assert capsys.readouterr().out.splitlines() == ["Error: no [red] series", path]


def test_many_series_are_counted_and_the_newest_listed(tmp_path):
    for day in range(10, 22):
        _dated_series(tmp_path / f"s{day}", day)
    result = CliRunner().invoke(cli, ["spread", str(tmp_path)])
    assert "holds 12 series; give the folder of one of them (the newest 10 are listed):" in result.output
    assert _named([tmp_path])[1] == [str(tmp_path / f"s{day}") for day in range(21, 11, -1)]


def test_single_debates_next_to_a_series_do_not_hide_it(tmp_path):
    series = _dated_series(tmp_path / "series", 10)
    for singles, message in ((1, "has 1 transcript(s)"), (2, "is about 'Tax robots?'")):
        files = _save(tmp_path, _runs()[:singles])
        if singles == 2:
            _overwrite(files[1], topic="Tax robots?")
        said, paths = _named([tmp_path])
        assert message in said and paths == [str(series)]


def test_without_a_series_below_the_error_stays_as_it_was(tmp_path):
    (tmp_path / "sub").mkdir()
    _save(tmp_path / "sub", _runs()[:1])
    with pytest.raises(ValueError) as error:
        write_spread([tmp_path])
    assert str(error.value) == f"{tmp_path} has 0 transcript(s) (.json); a series needs at least two runs"


def test_a_folder_of_runs_is_read_although_it_holds_a_series(tmp_path):
    _dated_series(tmp_path / "series", 10)
    _save(tmp_path, _runs())
    assert write_spread([tmp_path])[1]["runs"] == len(_runs())


def test_numbers_stay_out_of_a_series_without_dates(tmp_path):
    files = _save(tmp_path, _runs())
    for path in files:
        _overwrite(path, created=None)
    with pytest.raises(ValueError, match="is inside a series"):
        refuse_a_harmful_place(tmp_path / "numbers.json")


def test_an_unfinished_first_debate_still_decides_where_the_page_goes(tmp_path):
    (tmp_path / "first").mkdir()
    (tmp_path / "rest").mkdir()
    broken, rest = _save(tmp_path / "first", _runs()[:1]), _save(tmp_path / "rest", _runs())
    _overwrite(broken[0], unfinished={"reason": "stopped"})
    assert write_spread([*broken, *rest])[0] == str(tmp_path / "first" / "spread.html")


def _links(page: str | Path) -> list[str]:
    return re.findall(r'<a href="([^"]*)"', Path(page).read_text(encoding="utf-8"))


def test_each_run_with_a_replay_page_links_to_it(tmp_path):
    files = _save(tmp_path, _runs())
    for run in (files[0], files[2]):
        write_replay(run)
    page, _ = write_spread(files)
    html = Path(page).read_text(encoding="utf-8")
    assert _links(page) == ["run1.html", "run3.html"]
    assert [row[-1] for row in _rows(html, "Every run")] == ["run1.json replay", "run2.json", "run3.json replay", "run4.json"]
    assert 'aria-label="Replay of run 3"' in html
    assert "default-src 'none'" in html and "src=" not in html.split("</style>")[1]  # a link, nothing that loads


def test_an_unfinished_run_does_not_shift_the_links(tmp_path):
    files = _save(tmp_path, _runs())
    _overwrite(files[0], unfinished="stopped")
    for run in files[:2]:
        write_replay(run)
    page, _ = write_spread(files)
    assert _links(page) == ["run2.html"]
    assert _rows(Path(page).read_text(encoding="utf-8"), "Every run")[0][-1] == "run2.json replay"


def test_a_file_name_is_encoded_in_the_link(tmp_path):
    name = "50% a&b #1 'ü'"
    files = [save_transcript(tmp_path / f"{n}.json", t) for n, t in zip((name, "b"), _runs())]
    write_replay(files[0])
    (link,) = _links(write_spread(files)[0])
    assert re.fullmatch(r"[\w%.-]+", link, re.A) and unquote(link) == f"{name}.html"


def test_a_page_above_the_runs_links_down_and_the_links_survive_a_move(tmp_path):
    files = _save(tmp_path / "old" / "my runs", _runs())
    for run in files:
        write_replay(run)
    write_spread(files, tmp_path / "old" / "all.html")
    moved = (tmp_path / "old").rename(tmp_path / "new")
    links = _links(moved / "all.html")
    assert links == [f"my%20runs/run{i}.html" for i in range(1, 5)]
    assert all((moved / unquote(link)).is_file() for link in links)


def test_a_page_elsewhere_has_no_links_and_names_no_folder(tmp_path):
    files = _save(tmp_path / "secret client", _runs())
    for run in files:
        write_replay(run)
    page, _ = write_spread(files, tmp_path / "share" / "spread.html")
    assert _links(page) == []
    assert "secret" not in Path(page).read_text(encoding="utf-8")


def test_only_a_replay_page_is_linked(tmp_path):
    files = _save(tmp_path, _runs())
    (tmp_path / "run1.html").write_text("<p>my notes</p>", encoding="utf-8")
    (tmp_path / "run2.html").write_bytes(b"\xff\xfe not UTF-8")
    (tmp_path / "run3.html").mkdir()
    write_replay(files[3])
    page, _ = write_spread(files, tmp_path / "run4.html")  # the page takes the place of that replay
    assert _links(page) == []
