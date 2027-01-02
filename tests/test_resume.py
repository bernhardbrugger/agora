"""`agora resume`: a debate that broke off goes on from its transcript, and only the missing calls are made."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from agora.cli import cli
from agora.providers.base import LLMProvider
from agora.providers.dryrun import DryRunProvider

jsonschema = pytest.importorskip("jsonschema")
SCHEMA = json.loads((Path(__file__).parents[1] / "docs" / "transcript.schema.json").read_text(encoding="utf-8"))


class Echo(LLMProvider):
    """Every reply depends on the whole prompt, so one changed word anywhere changes all replies after it."""

    display_name = "echo"

    def __init__(self, fail_at=None, error=RuntimeError("quota [used] up")):
        self.fail_at, self.error, self.calls = fail_at, error, 0

    def complete(self, system, messages, max_tokens=1024):
        self.calls += 1
        if self.calls == self.fail_at:
            raise self.error
        seen = hashlib.sha256((system + json.dumps(messages)).encode()).hexdigest()
        word = seen.translate(str.maketrans("0123456789", "ghijklmnop"))  # letters only, so the consensus score sees it
        if "Socratic" in system:
            return "NONE" if int(seen, 16) % 2 else f"Challenge {seen}?"
        if "debate analyst" in system:
            return f"Synthesis {seen}."
        return f"A study found that {int(seen[:4], 16)} percent agree.\n{word}\nPOSITION: I support it."

    def stream(self, system, messages, max_tokens=1024):
        yield self.complete(system, messages, max_tokens)


class BreakingDryRun(DryRunProvider):
    def __init__(self, fail_at=None):
        super().__init__()
        self.fail_at, self.calls = fail_at, 0

    def complete(self, system, messages, max_tokens=1024):
        self.calls += 1
        if self.calls == self.fail_at:
            raise RuntimeError("quota")
        return super().complete(system, messages, max_tokens)


@pytest.fixture
def agora(monkeypatch):
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *a, **k: None)
    asked_for = []

    def invoke(provider, *args):
        def resolve(name, model=None):
            asked_for.append((name, model))
            return provider

        monkeypatch.setattr(LLMProvider, "resolve", staticmethod(resolve))
        result = CliRunner().invoke(cli, [str(a) for a in args])
        result.flat = " ".join(result.output.split())
        result.asked_for = asked_for
        return result

    return invoke


def _run(agora, provider, folder, *more):
    args = [] if "--format" in more else ["--agents", "Ann,Bob", "--rounds", "4"]
    return agora(provider, "run", "--topic", "Ban cars?", "--output", folder, *args, *more)


def _content(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.validate(data, SCHEMA)
    return {k: v for k, v in data.items() if k != "created"}


def _finished(folder: Path) -> dict:
    [path] = [f for f in folder.glob("*.json") if "_unfinished" not in f.name]
    return _content(path)


def _broken(folder: Path) -> Path:
    [path] = folder.glob("*_unfinished*.json")
    return path


SETUPS = {
    "plain": [],
    "no stream": ["--no-stream"],
    "no interventions": ["--no-interventions"],
    "sources": ["--ask-sources"],
    "sources only": ["--ask-sources", "--no-interventions"],
    "dynamic": ["--dynamic", "--convergence", "0.3"],
    "dynamic, too high": ["--dynamic", "--convergence", "0.9"],
    "format": ["--format", "committee"],
}


@pytest.mark.parametrize("setup", SETUPS)
def test_resumed_after_any_call_it_is_the_same_debate_for_the_same_number_of_calls(agora, tmp_path, setup):
    card = tmp_path / "card.txt"
    card.write_text("Card text.", encoding="utf-8")
    options = [*SETUPS[setup], "--evidence", card]
    whole = Echo()
    assert _run(agora, whole, tmp_path / "whole", *options).exit_code == 0
    expected = _finished(tmp_path / "whole")
    assert len(expected["rounds"]) == (3 if setup == "dynamic" else expected["planned_rounds"])
    for fail_at in range(2, whole.calls + 1):
        folder = tmp_path / str(fail_at)
        broken = _run(agora, Echo(fail_at), folder, *options)
        file = _broken(folder)
        before = file.read_bytes()
        _content(file)
        assert broken.exit_code == 1 and f'agora resume "{file}"' in broken.output

        rest = Echo()
        result = agora(rest, "resume", file, *(["--no-stream"] if setup == "no stream" else []))
        assert result.exit_code == 0, result.output
        assert _finished(folder) == expected, fail_at
        assert rest.calls == whole.calls - (fail_at - 1)
        said = int(re.search(r"(\d+) model call\(s\) to go", result.output).group(1))
        assert said >= rest.calls if "dynamic" in setup else said == rest.calls
        assert ("at most" in result.flat) == ("dynamic" in setup)
        assert file.read_bytes() == before


def test_it_can_break_off_again_and_again(agora, tmp_path):
    """One new call per attempt: the files of the last attempt are always enough to go on."""
    whole = Echo()
    _run(agora, whole, tmp_path / "whole", "--ask-sources")
    _run(agora, Echo(2), tmp_path / "0", "--ask-sources")
    for attempt in range(1, whole.calls):
        fake = Echo(2)
        result = agora(fake, "resume", _broken(tmp_path / str(attempt - 1)), "--output", tmp_path / str(attempt))
        if result.exit_code == 0:
            break
        assert fake.calls == 2
    assert attempt == whole.calls - 1 and fake.calls == 1
    assert _finished(tmp_path / str(attempt)) == _finished(tmp_path / "whole")


@pytest.mark.parametrize("mode", [[], ["--no-stream"]])
@pytest.mark.parametrize("error, said", [
    (RuntimeError("quota [used] up"), "RuntimeError: quota [used] up"), (KeyboardInterrupt(), "stopped by you"),
])
def test_without_anything_new_nothing_is_saved(agora, tmp_path, mode, error, said):
    _run(agora, Echo(5), tmp_path)
    before = sorted(tmp_path.iterdir())
    result = agora(Echo(1, error), "resume", _broken(tmp_path), *mode)
    assert result.exit_code == 1 and sorted(tmp_path.iterdir()) == before
    assert f"broke off again before anything was added ({said})" in result.flat and "is as it was" in result.flat


def test_a_dry_run_keeps_its_stances(agora, tmp_path):
    whole = BreakingDryRun()
    _run(agora, whole, tmp_path / "whole")
    expected = _finished(tmp_path / "whole")
    assert {t["polarity"] for t in expected["rounds"][0]["turns"]} == {1.0, -1.0}
    for fail_at in range(2, whole.calls + 1):
        folder = tmp_path / str(fail_at)
        _run(agora, BreakingDryRun(fail_at), folder)
        assert agora(BreakingDryRun(), "resume", _broken(folder)).exit_code == 0
        assert _finished(folder) == expected, fail_at


def test_provider_and_model_are_those_of_the_debate(agora, tmp_path):
    fake = Echo(4)
    fake.display_name = "some/model-1"
    _run(agora, fake, tmp_path, "--provider", "openai", "--model", "some/model-1")
    result = agora(fake, "resume", _broken(tmp_path))
    assert result.exit_code == 0 and set(result.asked_for) == {("openai", "some/model-1")}


def test_only_the_missing_part_is_printed(agora, tmp_path):
    _run(agora, Echo(6), tmp_path, "--ask-sources")  # round 1: calls 1-2, round 2: 3-5, round 3 breaks off at the moderator
    result = agora(Echo(), "resume", _broken(tmp_path))
    assert "4 finished speech(es) are taken over; 7 model call(s) to go" in result.flat
    assert _finished(tmp_path)["rounds"][1]["moderator"]
    assert not re.search(r"Round [12]\b", result.output) and "Round 3 of 4" in result.output


def test_quiet_and_replay_print_three_paths(agora, tmp_path):
    _run(agora, Echo(5), tmp_path)
    file = _broken(tmp_path)
    result = agora(Echo(), "resume", file, "--quiet", "--replay")
    paths = [Path(line) for line in result.stdout.splitlines()]
    assert [p.suffix for p in paths] == [".md", ".json", ".html"] and all(p.parent == tmp_path for p in paths)


def test_a_resumed_run_counts_in_its_series(agora, tmp_path):
    fake = Echo(2 * 12 + 5)  # a debate has 12 calls
    broken = _run(agora, fake, tmp_path, "--repeat", "3", "--yes")
    [series] = tmp_path.iterdir()
    file = _broken(series)
    assert broken.exit_code == 1 and f'agora resume "{file}"' in broken.output
    assert agora(Echo(), "resume", file).exit_code == 0
    numbers = tmp_path / "numbers.json"
    assert agora(None, "spread", series, "--json", numbers).exit_code == 0
    data = json.loads(numbers.read_text(encoding="utf-8"))
    assert data["series"]["runs"] == 3 and any(file.name in note for note in data["notes"])


def _change(file: Path, change) -> None:
    data = json.loads(file.read_text(encoding="utf-8"))
    change(data)
    file.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("change, message", [
    (lambda d: d.pop("unfinished"), "is a finished debate; there is nothing to resume"),
    (lambda d: d.pop("resume"), "was saved by an older agora that did not record the settings"),
    (lambda d: d.update(schema="other"), "is not an agora transcript"),
    (lambda d: d.pop("provider"), "is missing a field that resuming needs: 'provider'"),
    (lambda d: d["resume"].pop("dynamic"), "is missing a field that resuming needs: 'dynamic'"),
    (lambda d: d["rounds"][0]["turns"].pop(), "round 1 does not fit"),
    (lambda d: d["rounds"][1]["turns"][0].update(agent="Eve"), "round 2 does not fit"),
    (lambda d: d["rounds"][1].update(number=3), "round 2 does not fit"),
    (lambda d: d["rounds"][1]["turns"].clear(), "round 2 does not fit"),
    (lambda d: d.update(planned_rounds=1), "does not fit the speakers and rounds"),
    (lambda d: d.update(planned_rounds=9, format={"id": "committee", "name": "x", "disclaimer": "y"}), "has other rounds now"),
    (lambda d: d.update(format={"id": "nope", "name": "x", "disclaimer": "y"}), "nope"),
])
def test_what_cannot_go_on_is_refused_before_any_call(agora, tmp_path, change, message):
    _run(agora, Echo(5), tmp_path)
    file = _broken(tmp_path)
    _change(file, change)
    before = sorted(tmp_path.iterdir())
    fake = Echo()
    result = agora(fake, "resume", file)
    assert result.exit_code == 1 and fake.calls == 0 and sorted(tmp_path.iterdir()) == before
    assert message in result.flat, result.output


def test_a_missing_key_and_a_bad_folder_are_said_before_any_call(agora, tmp_path, monkeypatch):
    _run(agora, Echo(5), tmp_path)
    file, fake = _broken(tmp_path), Echo()
    result = agora(fake, "resume", file, "--output", file)
    assert result.exit_code == 1 and "cannot write to the folder" in result.flat and fake.calls == 0

    def no_key(name, model=None):
        raise EnvironmentError("KEY is not set")

    monkeypatch.setattr(LLMProvider, "resolve", staticmethod(no_key))
    result = CliRunner().invoke(cli, ["resume", str(file)])
    assert result.exit_code == 1 and "KEY is not set" in result.output
