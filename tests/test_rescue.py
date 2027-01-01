"""A finished debate that cannot be saved in its folder is not lost: its replies were paid for."""

from __future__ import annotations

import errno
import json
import tempfile
from pathlib import Path

import pytest
from test_repeat import Scripted

from agora.cli import cli
from agora.mcp_server import debate
from agora.providers.base import LLMProvider
from agora.repeat import model_calls
from agora.transcript import save_transcript

CALLS = model_calls(2, 2)


class FullDisk:
    """Files with these endings take half of their text and then fail, but only below the folder ``where``."""

    def __init__(self, monkeypatch, where: Path, *endings: str, after: int = 0):
        self.where, self.endings, self.after, self.hits = where, endings, after, 0
        real = Path.open

        def opened(path, mode="r", *args, **kwargs):
            file = real(path, mode, *args, **kwargs)
            if "w" in mode and path.suffix in self.endings and self.where in path.parents:
                self.hits += 1
                if self.hits > self.after:
                    write = file.write

                    def half(text):
                        write(text[: len(text) // 2])
                        raise OSError(errno.ENOSPC, "No space left on device")

                    file.write = half
            return file

        monkeypatch.setattr(Path, "open", opened)


@pytest.fixture
def places(tmp_path, monkeypatch):
    """The report folder and the temporary folder of the system, both below ``tmp_path``."""
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *args, **kwargs: None)
    return tmp_path / "out", tmp_path / "temp"


@pytest.fixture
def run(places, monkeypatch, capsys):
    def invoke(*more):
        fake = Scripted()
        monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: fake))
        with pytest.raises(SystemExit) as end:
            cli(["run", "--topic", "Städte?", "--agents", "2", "--rounds", "2", "--yes", "--output", str(places[0]), *more])
        out, err = capsys.readouterr()
        return end.value.code, out, err, fake.calls

    return invoke


def _complete(folder: Path) -> None:
    [report], [transcript] = folder.glob("**/*.md"), folder.glob("**/*.json")
    assert report.read_text(encoding="utf-8").count("### The ") == 4 and report.with_suffix(".json") == transcript
    assert len(json.loads(transcript.read_text(encoding="utf-8"))["rounds"]) == 2


@pytest.mark.parametrize("more", [[], ["--no-stream"], ["--quiet"]])
@pytest.mark.parametrize("ending", [".md", ".json"])
def test_report_and_transcript_go_to_a_temporary_folder(places, monkeypatch, run, ending, more):
    out_dir, temp = places
    FullDisk(monkeypatch, out_dir, ending)
    code, out, err, calls = run(*more)
    assert (code, calls) == (1, CALLS)
    _complete(temp)
    assert not list(out_dir.glob(f"*{ending}"))  # no cut-off file that a comparison would read
    if "--quiet" in more:
        assert [Path(line).suffix for line in out.splitlines()] == [".md", ".json"]
        assert all(Path(line).is_file() and temp in Path(line).parents for line in out.splitlines())
        out = err
    said = "".join(out.split())  # long paths are wrapped
    assert "couldnotbesaved" in said and "Nospaceleft" in said
    assert "".join(str(next(temp.iterdir())).split()) in said


@pytest.mark.parametrize("more", [[], ["--quiet"]])
def test_with_no_place_at_all_the_transcript_is_printed(tmp_path, monkeypatch, run, more):
    FullDisk(monkeypatch, tmp_path, ".md", ".json")
    code, out, err, _ = run(*more)
    assert code == 1
    [line] = [line for line in err.splitlines() if line.startswith("{")]
    transcript = json.loads(line)
    assert transcript["topic"] == "Städte?" and sum(len(r["turns"]) for r in transcript["rounds"]) == 4
    assert not out or not more  # --quiet: no path of a file that is not there


def test_a_series_stops_and_keeps_the_runs_before(places, monkeypatch, run):
    out_dir, temp = places
    FullDisk(monkeypatch, out_dir, ".json", after=2)
    code, out, _, calls = run("--repeat", "4")
    assert (code, calls) == (1, 3 * CALLS)  # no fourth run is paid for
    _complete(temp)
    said = " ".join(out.split())
    assert "The series ends with run 3 of 4. 2 run(s) before it are in" in said
    assert len(list(out_dir.glob("*/*.json"))) == 2 and len(list(out_dir.glob("*/spread.html"))) == 1


@pytest.mark.parametrize("repeat", [[], ["--repeat", "2"]])
def test_a_replay_page_that_fails_is_said_and_the_debate_stays(places, monkeypatch, run, repeat):
    def refuse(path):
        raise OSError("No space left on device")

    monkeypatch.setattr("agora.replay.write_replay", refuse)
    code, out, _, _ = run("--replay", *repeat)
    assert code == 1 and "the debate is saved, but not its replay page" in " ".join(out.split())
    assert len(list(places[0].glob("**/*.json"))) == (2 if repeat else 1)
    assert len(list(places[0].glob("*/spread.html"))) == (1 if repeat else 0)


def test_over_mcp_the_debate_is_answered_with_a_warning(places, monkeypatch):
    out_dir, temp = places
    FullDisk(monkeypatch, out_dir, ".json")
    text = debate("T", out_dir, agents="2", rounds=2, dry_run=True)
    assert text.startswith("Warning: the debate is finished but could not be saved in")
    assert "# Debate: T" in text and len(list(temp.glob("*/*.html"))) == 1
    _complete(temp)


def test_over_mcp_with_no_place_at_all_the_transcript_is_the_answer(tmp_path, places, monkeypatch):
    FullDisk(monkeypatch, tmp_path, ".md", ".json")
    head, _, rest = debate("T", places[0], agents="2", rounds=2, dry_run=True).partition("\n\n")
    assert head.startswith("Warning:") and len(json.loads(rest)["rounds"]) == 2


def test_over_mcp_a_failed_replay_page_does_not_lose_the_report(places, monkeypatch):
    monkeypatch.setattr("agora.replay.write_replay", lambda path: (_ for _ in ()).throw(OSError("full")))
    text = debate("T", places[0], agents="2", rounds=2, dry_run=True)
    assert "Warning: the replay page could not be written: full" in text and "# Debate: T" in text


def test_a_file_that_cannot_be_opened_is_not_removed(tmp_path, monkeypatch):
    (tmp_path / "t.json").write_text("mine", encoding="utf-8")

    def refuse(path, *args, **kwargs):
        raise PermissionError("read-only")

    with monkeypatch.context() as patched:
        patched.setattr(Path, "open", refuse)
        with pytest.raises(PermissionError):
            save_transcript(tmp_path / "t.json", {})
    assert (tmp_path / "t.json").read_text(encoding="utf-8") == "mine"
