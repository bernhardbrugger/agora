"""`agora run --repeat N`: the same debate several times, with its cost said first."""

from __future__ import annotations

import json
import re

import pytest
from click.testing import CliRunner

from agora.cli import cli
from agora.formats import load_format
from agora.providers.base import LLMProvider
from agora.repeat import model_calls, repeat_folder


class Scripted(LLMProvider):
    """Counts its calls; ends each debate with the next stance of ``endings``; can fail at one call."""

    display_name = "scripted"

    def __init__(self, endings=("support",), fail_at=None, error=RuntimeError("quota [used] up")):
        self.endings, self.fail_at, self.error = endings, fail_at, error
        self.calls = self.debates = 0

    def complete(self, system, messages, max_tokens=1024):
        self.calls += 1
        if self.calls == self.fail_at:
            raise self.error
        if "Socratic" in system:
            return "NONE"
        if "debate analyst" in system:
            self.debates += 1
            return "Synthesis."
        return f"Words.\nPOSITION: I {self.endings[self.debates % len(self.endings)]} it."

    def stream(self, system, messages, max_tokens=1024):
        yield self.complete(system, messages, max_tokens)


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *a, **k: None)

    def invoke(provider, *args, answer=None):
        if provider:
            monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: provider))
        result = CliRunner().invoke(
            cli, ["run", "--topic", "Ban cars?", "--output", str(tmp_path), "--no-stream", *args], input=answer
        )
        result.flat = " ".join(result.output.split())
        return result

    return invoke


@pytest.mark.parametrize("extra, interventions", [([], True), (["--no-interventions"], False)])
@pytest.mark.parametrize("speakers, rounds", [(2, 2), (3, 5)])
def test_the_announced_number_of_calls_is_the_real_one(run, speakers, rounds, extra, interventions):
    fake = Scripted()
    result = run(fake, "--agents", str(speakers), "--rounds", str(rounds), "--repeat", "3", "--yes", *extra)
    assert result.exit_code == 0, result.output
    assert fake.calls == 3 * model_calls(speakers, rounds, interventions)
    assert f"= {fake.calls} calls" in result.flat
    assert result.flat.index("model calls") < result.flat.index("Run 1 of 3")


def test_a_format_counts_its_own_speakers_and_rounds(run):
    fake = Scripted()
    result = run(fake, "--format", "court", "--repeat", "2", "--yes")
    assert result.exit_code == 0, result.output
    assert f"= {fake.calls} calls" in result.flat


def test_dynamic_debates_announce_a_maximum(run):
    fake = Scripted()
    result = run(fake, "--agents", "2", "--rounds", "5", "--dynamic", "--convergence", "0.1", "--repeat", "2", "--yes")
    announced = int(re.search(r"at most (\d+) calls", result.flat).group(1))
    assert announced == 2 * model_calls(2, 5)
    assert 0 < fake.calls < announced


def test_every_run_is_saved_and_the_spread_shows_the_different_endings(run, tmp_path):
    fake = Scripted(endings=("support", "oppose", "support"))
    result = run(fake, "--agents", "Ann,Bob", "--rounds", "2", "--repeat", "3", "--yes", "--replay")
    assert result.exit_code == 0, result.output
    assert "Ann: for 2, against 1" in result.flat
    (folder,) = tmp_path.iterdir()
    assert len(list(folder.glob("debate_*.md"))) == len(list(folder.glob("debate_*.json"))) == 3
    assert len(list(folder.glob("debate_*.html"))) == 3
    assert "0 of 2 speaker(s) ended with the same stance in all 3 runs" in (folder / "spread.html").read_text("utf-8")
    page = (folder / "spread.html").read_text("utf-8")
    assert all(f'<a href="{replay.name}"' in page for replay in folder.glob("debate_*.html"))


def test_a_paid_series_asks_first_and_no_means_no_call(run, tmp_path):
    fake = Scripted()
    result = run(fake, "--rounds", "2", "--repeat", "2", answer="n\n")
    assert result.exit_code == 0
    assert "on your own API key" in result.flat
    assert fake.calls == 0
    assert not list(tmp_path.iterdir())


def test_what_the_runs_can_show_is_said_before_the_question(run):
    result = run(Scripted(), "--agents", "3", "--rounds", "2", "--repeat", "10", answer="n\n")
    assert result.flat.index("in 87% of cases") < result.flat.index("Continue?")
    result = run(Scripted(), "--format", "court", "--repeat", "3", answer="n\n")
    speakers = len(load_format("court")["agents"])
    assert "3 runs are too few" in result.flat and f"With {speakers} speakers" in result.flat


def test_the_runs_that_would_be_enough_are_named_before_the_question(run):
    result = run(Scripted(), "--agents", "3", "--rounds", "2", "--repeat", "3", answer="n\n")
    said = f"takes 31 runs in each series, {31 * model_calls(3, 2)} model calls per series."
    assert result.flat.index(said) < result.flat.index("Continue?")
    result = run(Scripted(), "--agents", "3", "--rounds", "3", "--repeat", "3", "--dynamic", answer="n\n")
    assert f"at most {31 * model_calls(3, 3)} model calls per series." in result.flat


def test_a_dry_run_does_not_ask(run):
    result = run(None, "--rounds", "2", "--repeat", "2", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "no cost" in result.flat and "Continue?" not in result.flat
    assert "not a real spread" in result.flat


@pytest.mark.parametrize("error, said", [
    (RuntimeError("quota [used] up"), "RuntimeError: quota [used] up"), (KeyboardInterrupt(), "stopped by you"),
])
def test_an_error_keeps_the_finished_runs_and_stops(run, tmp_path, error, said):
    per_run = model_calls(2, 2)
    fake = Scripted(fail_at=2 * per_run + 1, error=error)
    result = run(fake, "--agents", "2", "--rounds", "2", "--repeat", "5", "--yes")
    assert result.exit_code == 1
    assert f"run 3 of 5 did not finish ({said})" in result.flat
    assert fake.calls == 2 * per_run + 1  # no further call after the failure
    (folder,) = tmp_path.iterdir()
    assert len(list(folder.glob("debate_*.json"))) == 2
    assert "all 2 runs" in (folder / "spread.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("error, shown, said", [
    (RuntimeError("quota used up"), "API Error: RuntimeError: quota used up", "see the error above"),
    (KeyboardInterrupt(), "Debate interrupted.", "stopped by you"),
])
def test_an_error_while_streaming_keeps_the_finished_runs_too(monkeypatch, tmp_path, error, shown, said):
    fake = Scripted(fail_at=2 * model_calls(2, 2) + 1, error=error)
    monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: fake))
    result = CliRunner().invoke(cli, [
        "run", "--topic", "Ban cars?", "--output", str(tmp_path), "--agents", "2", "--rounds", "2",
        "--repeat", "5", "--yes",
    ])
    flat = " ".join(result.output.split())
    assert result.exit_code == 1
    assert flat.index(shown) < flat.index(f"run 3 of 5 did not finish ({said})")
    assert fake.calls == 2 * model_calls(2, 2) + 1
    (folder,) = tmp_path.iterdir()
    assert "all 2 runs" in (folder / "spread.html").read_text(encoding="utf-8")


def test_one_finished_run_is_no_spread(run, tmp_path):
    result = run(Scripted(fail_at=model_calls(2, 2) + 1), "--agents", "2", "--rounds", "2", "--repeat", "3", "--yes")
    assert result.exit_code == 1
    assert "1 finished run(s)" in result.flat
    assert "at least two" not in result.flat  # the user did nothing wrong, so no second error about that
    assert not list(tmp_path.rglob("spread.html"))


def test_a_single_run_writes_no_folder_and_no_spread(run, tmp_path):
    result = run(Scripted(), "--agents", "2", "--rounds", "2")
    assert result.exit_code == 0, result.output
    assert "model calls" not in result.flat
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".json", ".md"]


def test_yes_also_answers_the_question_about_many_rounds(run):
    fake = Scripted()
    assert run(fake, "--agents", "2", "--rounds", "13", "--yes").exit_code == 0
    assert fake.debates == 1


def test_two_series_of_the_same_second_get_their_own_folder(tmp_path):
    folders = {repeat_folder(tmp_path, "Ban cars?") for _ in range(5)}
    assert len(folders) == 5
    assert all(json.dumps(f.name).startswith('"repeat_ban_cars_') for f in folders)


def test_a_series_writes_its_numbers_outside_its_own_folder(run, tmp_path):
    target = tmp_path / "out" / "numbers.json"
    fake = Scripted(endings=("support", "oppose", "support"))
    result = run(fake, "--agents", "Ann,Bob", "--rounds", "2", "--repeat", "3", "--yes", "--json", str(target))
    assert result.exit_code == 0, result.output
    assert "Numbers saved" in result.flat
    numbers = json.loads(target.read_text(encoding="utf-8"))
    (folder,) = tmp_path.glob("repeat_*")
    assert (numbers["series"]["name"], numbers["series"]["runs"]) == (folder.name, 3)
    assert [(s["name"], s["for"], s["against"]) for s in numbers["speakers"]] == [("Ann", 2, 1), ("Bob", 2, 1)]
    assert {r["transcript"] for r in numbers["each_run"]} == {p.name for p in folder.glob("*.json")}


@pytest.mark.parametrize("where, repeat, said", [
    ("old.json", "2", "refusing to overwrite a transcript"),
    ("old.json/numbers.json", "2", "cannot write"),  # its folder is a file
    ("numbers.json", "1", "--json needs --repeat"),
])
def test_a_bad_place_for_the_numbers_is_refused_before_the_first_call(run, tmp_path, where, repeat, said):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"schema": "agora.transcript"}), encoding="utf-8")
    before, fake = old.read_bytes(), Scripted()
    result = run(fake, "--agents", "2", "--rounds", "2", "--repeat", repeat, "--yes", "--json", str(tmp_path / where))
    assert result.exit_code == 1 and said in result.flat
    assert fake.calls == 0
    assert [p.name for p in tmp_path.iterdir()] == ["old.json"] and old.read_bytes() == before


def _debate_file(folder, name, topic="Ban cars?"):
    folder.mkdir(exist_ok=True)
    turns = [{"agent": "Ann", "content": "Words.", "position": "I support it."}]
    (folder / name).write_text(json.dumps({
        "schema": "agora.transcript", "schema_version": 1, "topic": topic, "rounds": [{"number": 1, "turns": turns}],
    }), encoding="utf-8")


@pytest.mark.parametrize("name", ["numbers.json", "NUMBERS.JSON"])
def test_numbers_inside_an_earlier_series_are_refused_before_the_first_call(run, tmp_path, name):
    for number in (1, 2):
        _debate_file(tmp_path / "earlier", f"run{number}.json")
    fake = Scripted()
    result = run(
        fake, "--agents", "2", "--rounds", "2", "--repeat", "2", "--yes", "--json", str(tmp_path / "earlier" / name)
    )
    assert result.exit_code == 1 and "is inside a series" in result.flat
    assert fake.calls == 0
    assert sorted(p.name for p in tmp_path.rglob("*")) == ["earlier", "run1.json", "run2.json"]


@pytest.mark.parametrize("topics, name", [
    (["Ban cars?"], "numbers.json"),  # one debate is no series
    (["Ban cars?", "Ban bikes?"], "numbers.json"),  # single debates, as in reports/
    (["Ban cars?", "Ban cars?"], "numbers.txt"),  # never read as a run
])
def test_numbers_next_to_debates_that_are_no_series_are_fine(run, tmp_path, topics, name):
    for number, topic in enumerate(topics):
        _debate_file(tmp_path / "single", f"run{number}.json", topic)
    target = tmp_path / "single" / name
    result = run(Scripted(), "--agents", "2", "--rounds", "2", "--repeat", "2", "--yes", "--json", str(target))
    assert result.exit_code == 0, result.output
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == "agora.spread"


def test_no_to_the_cost_leaves_nothing_behind_for_the_numbers(run, tmp_path):
    result = run(Scripted(), "--rounds", "2", "--repeat", "2", "--json", str(tmp_path / "out" / "n.json"), answer="n\n")
    assert result.exit_code == 0 and not list(tmp_path.iterdir())


def test_a_series_that_stops_early_writes_the_numbers_of_the_finished_runs(run, tmp_path):
    target = tmp_path / "numbers.json"
    fake = Scripted(fail_at=2 * model_calls(2, 2) + 1)
    result = run(fake, "--agents", "2", "--rounds", "2", "--repeat", "5", "--yes", "--json", str(target))
    assert result.exit_code == 1
    assert json.loads(target.read_text(encoding="utf-8"))["series"]["runs"] == 2
