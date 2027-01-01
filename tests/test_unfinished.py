"""A debate that breaks off keeps its finished speeches, marked as unfinished, and never counts as a run."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from test_repeat import Scripted

from agora.cli import cli
from agora.mcp_server import debate
from agora.providers.base import LLMProvider
from agora.repeat import model_calls

jsonschema = pytest.importorskip("jsonschema")
SCHEMA = json.loads((Path(__file__).parents[1] / "docs" / "transcript.schema.json").read_text(encoding="utf-8"))
CALLS = model_calls(2, 3)  # round 1: calls 1-2, round 2: 3 (moderator), 4-5, round 3: 6, 7-8, synthesis: 9
SECRET = RuntimeError("bad key sk-[abc]")


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *a, **k: None)

    def invoke(fake, *more, command="run"):
        monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: fake))
        args = ["run", "--topic", "Ban cars?", "--agents", "Ann,Bob", "--rounds", "3", "--yes", "--output", str(tmp_path)]
        result = CliRunner().invoke(cli, [*(args if command == "run" else [command]), *more])
        result.flat = " ".join(result.output.split())
        return result

    return invoke


def _files(folder: Path) -> tuple[str, dict]:
    [report], [transcript] = folder.rglob("*_unfinished.md"), folder.rglob("*_unfinished.json")
    assert report.with_suffix(".json") == transcript
    data = json.loads(transcript.read_text(encoding="utf-8"))
    jsonschema.validate(data, SCHEMA)
    return report.read_text(encoding="utf-8"), data


def _speeches(data: dict) -> list[int]:
    return [len(r["turns"]) for r in data["rounds"]]


@pytest.mark.parametrize("mode", [[], ["--no-stream"]])
@pytest.mark.parametrize("error, kind, said", [
    (SECRET, "error: RuntimeError", "RuntimeError: bad key sk-[abc]"),
    (KeyboardInterrupt(), "stopped by the user", "stopped by you"),
])
@pytest.mark.parametrize("fail_at, speeches, scores, place", [
    (2, [1], 0, "round 1 of 3"), (5, [2, 1], 1, "round 2 of 3"), (6, [2, 2], 2, "round 3 of 3"),
    (CALLS, [2, 2, 2], 3, "round 3 of 3"),
])
def test_the_finished_speeches_are_saved(run, tmp_path, mode, error, kind, said, fail_at, speeches, scores, place):
    fake = Scripted(fail_at=fail_at, error=error)
    result = run(fake, *mode)
    assert result.exit_code == 1 and fake.calls == fail_at
    assert f"the debate broke off in {place} ({said}). Its {sum(speeches)} finished speech(es) are saved" in result.flat
    report, data = _files(tmp_path)
    assert len(list(tmp_path.iterdir())) == 2
    assert (_speeches(data), data["unfinished"], data["synthesis"]) == (speeches, kind, "")
    assert sum(r["consensus"] is not None for r in data["rounds"]) == scores
    assert f"> **Unfinished:** this debate broke off ({kind})." in report
    assert report.split("# Moderator Synthesis")[1].strip().startswith("The moderator has not summed it up")
    assert report.count("### Ann") + report.count("### Bob") == sum(speeches)
    assert "sk-" not in report + json.dumps(data)  # the files get shared, an error text can quote a key


@pytest.mark.parametrize("mode", [[], ["--no-stream"]])
def test_before_the_first_speech_there_is_nothing_to_save(run, tmp_path, mode):
    result = run(Scripted(fail_at=1), *mode)
    assert result.exit_code == 1 and not list(tmp_path.iterdir()) and "unfinished" not in result.output


def test_a_finished_debate_carries_no_mark(run, tmp_path):
    assert run(Scripted()).exit_code == 0
    [transcript] = tmp_path.glob("*.json")
    assert "unfinished" not in transcript.name + transcript.read_text(encoding="utf-8")
    page = Path(str(transcript)).with_suffix(".html")
    assert run(None, str(transcript), command="replay").exit_code == 0
    assert "Unfinished" not in page.read_text(encoding="utf-8")


def test_the_replay_page_says_it_and_escapes_the_reason(run, tmp_path):
    assert run(Scripted(fail_at=5), "--replay").exit_code == 1
    [page], [transcript] = tmp_path.glob("*.html"), tmp_path.glob("*.json")
    html = page.read_text(encoding="utf-8")
    assert "<strong>Unfinished:</strong> this debate broke off (error: RuntimeError)." in html
    assert html.count("<article") == 3 and "has not summed it up" in html.split('id="synthesis"')[1]
    data = {**json.loads(transcript.read_text(encoding="utf-8")), "unfinished": "<b>x"}
    transcript.write_text(json.dumps(data), encoding="utf-8")
    assert run(None, str(transcript), command="replay").exit_code == 0
    assert "(&lt;b&gt;x)" in page.read_text(encoding="utf-8")


def _series(run, folder: Path, runs: int = 2, broken: bool = True) -> Path:
    """A folder with finished debates and, if wanted, one that broke off."""
    fake = Scripted(fail_at=runs * CALLS + 5 if broken else None)
    result = run(fake, "--repeat", str(runs + broken), "--output", str(folder))
    assert result.exit_code == int(broken), result.output
    [series] = folder.iterdir()
    return series


def test_a_series_keeps_the_broken_run_but_does_not_count_it(run, tmp_path):
    result = run(Scripted(fail_at=2 * CALLS + 5), "--repeat", "4", "--replay")
    assert result.exit_code == 1 and "run 3 of 4 did not finish (see the error above). 2 finished run(s)" in result.flat
    assert "The 3 finished speech(es) of run 3 are there, too, marked as unfinished" in result.flat
    assert _speeches(_files(tmp_path)[1]) == [2, 1]
    assert len(list(tmp_path.rglob("debate_*.html"))) == 3
    [page] = tmp_path.rglob("spread.html")
    assert "all 2 runs" in page.read_text(encoding="utf-8")


def test_spread_passes_over_it_by_name(run, tmp_path):
    files = sorted(_series(run, tmp_path / "a").glob("*.json"))
    odd = files[-1].with_name("broken [red]_unfinished.json")  # the name is shown, not read as markup
    [broken] = [f for f in files if "_unfinished" in f.name]
    broken.rename(odd)
    files = [odd, *(f for f in files if f != broken)]
    target = tmp_path / "numbers.json"
    result = run(None, *map(str, files), "--json", str(target), command="spread")
    assert result.exit_code == 0, result.output
    said = f"Not counted, because the debate broke off: {odd.name}."
    numbers = json.loads(target.read_text(encoding="utf-8"))
    assert said in result.flat and said in numbers["notes"]
    assert said in (odd.parent / "spread.html").read_text(encoding="utf-8")
    assert numbers["series"]["runs"] == 2 and [r["transcript"] for r in numbers["each_run"]] == [f.name for f in files[1:]]


def test_spread_needs_two_finished_debates(run, tmp_path):
    folder = _series(run, tmp_path / "a")
    finished, broken = next(folder.glob("*[0-9].json")), next(folder.glob("*_unfinished.json"))
    result = run(None, str(finished), str(broken), command="spread")
    assert result.exit_code == 1 and "at least two finished debates" in result.flat
    assert broken.name in "".join(result.output.split())


@pytest.mark.parametrize("swap", [False, True])
def test_comparing_two_series_passes_over_it_by_name(run, tmp_path, swap):
    a, b = _series(run, tmp_path / "a"), _series(run, tmp_path / "b", broken=False)
    [broken] = a.glob("*_unfinished.json")
    page, target = tmp_path / "page.html", tmp_path / "numbers.json"
    folders = [str(b), str(a)] if swap else [str(a), str(b)]
    result = run(None, *folders, "-o", str(page), "--json", str(target), command="compare")
    assert result.exit_code == 0, result.output
    said = f"Series {'B' if swap else 'A'}: Not counted, because the debate broke off: {broken.name}."
    numbers = json.loads(target.read_text(encoding="utf-8"))
    assert said in numbers["notes"] and said in page.read_text(encoding="utf-8")
    assert "".join(said.split()) in "".join(result.output.split())
    assert [numbers["series"][side]["runs"] for side in ("a", "b")] == [2, 2]


def test_a_series_needs_two_finished_debates(run, tmp_path):
    a, b = _series(run, tmp_path / "a", runs=1), _series(run, tmp_path / "b", broken=False)
    result = run(None, str(a), str(b), command="compare")
    assert result.exit_code == 1 and "has 1 finished debate(s); a series needs at least two" in result.flat


@pytest.mark.parametrize("swap", [False, True])
def test_comparing_two_debates_refuses_it(run, tmp_path, swap):
    folder = _series(run, tmp_path / "a")
    files = [str(next(folder.glob("*_unfinished.json"))), str(next(folder.glob("*[0-9].json")))]
    result = run(None, *(files[::-1] if swap else files), command="compare")
    assert result.exit_code == 1 and "is an unfinished debate" in result.flat
    assert Path(files[0]).name in "".join(result.output.split())
    assert not list(folder.glob("*_vs_*"))


@pytest.mark.parametrize("nowhere", [False, True])
def test_when_it_cannot_be_saved_either_the_message_does_not_call_it_finished(run, tmp_path, monkeypatch, nowhere):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    real = Path.open

    def full(path, mode="r", *args, **kwargs):
        if "w" in mode and (nowhere or path.parent == tmp_path):
            raise OSError("No space left on device")
        return real(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", full)
    result = run(Scripted(fail_at=5))
    assert result.exit_code == 1
    assert "the debate broke off in round 2 of 3 (RuntimeError: quota [used] up) but could not be saved" in result.flat
    if nowhere:
        [line] = [line for line in result.output.splitlines() if line.startswith("{")]
        assert _speeches(json.loads(line)) == [2, 1] and "unfinished" in json.loads(line)
    else:
        assert _speeches(_files(tmp_path / "temp")[1]) == [2, 1]


def _over_mcp(monkeypatch, tmp_path, error):
    monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: Scripted(fail_at=5, error=error)))
    return debate("T", tmp_path, agents="2", rounds=3)


def test_over_mcp_it_is_an_answer_with_a_warning(monkeypatch, tmp_path):
    text = _over_mcp(monkeypatch, tmp_path, RuntimeError("quota"))
    assert text.startswith("Warning: the debate broke off in round 2 of 3 (RuntimeError: quota).")
    assert "> **Unfinished:**" in text and re.search(r"^Replay: .*_unfinished\.html$", text, re.M)
    assert _speeches(_files(tmp_path)[1]) == [2, 1]


def test_over_mcp_stopping_the_server_is_not_answered(monkeypatch, tmp_path):
    with pytest.raises(KeyboardInterrupt):
        _over_mcp(monkeypatch, tmp_path, KeyboardInterrupt())


def test_stopping_the_gallery_is_no_unfinished_debate(monkeypatch, tmp_path, run):
    result = run(Scripted(fail_at=5, error=KeyboardInterrupt()), "-o", str(tmp_path / "g"), command="gallery")
    assert result.exit_code == 1 and "Aborted" in result.output and not list(tmp_path.rglob("*unfinished*"))
