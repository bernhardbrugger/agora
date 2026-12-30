"""`agora run --quiet`: stdout is the list of written files, everything a person must read goes to stderr."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agora import renderer
from agora.cli import cli
from agora.providers.base import LLMProvider
from agora.repeat import model_calls
from test_repeat import Scripted

PER_RUN = model_calls(2, 2)


@pytest.fixture
def quiet(tmp_path, monkeypatch, capsys):
    """Run `agora run --quiet`; return exit code, stdout lines and stderr as one line."""
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *a, **k: None)

    def invoke(provider, *args, answer=""):
        if provider:
            monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: provider))
        monkeypatch.setattr(sys, "stdin", io.StringIO(answer))
        with pytest.raises(SystemExit) as end:
            cli(["run", "--topic", "Ban cars?", "--agents", "2", "--rounds", "2", "--output", str(tmp_path / "out"),
                 "--quiet", *args])
        out, err = capsys.readouterr()
        return end.value.code or 0, out.splitlines(), " ".join(err.split())

    return invoke


def _files(folder: Path) -> set[Path]:
    return {p for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("stream", [[], ["--no-stream"]])
def test_a_debate_prints_its_files_and_nothing_else(quiet, tmp_path, stream):
    code, lines, err = quiet(None, "--dry-run", "--replay", *stream)
    assert (code, err) == (0, "")
    assert [Path(line).suffix for line in lines] == [".md", ".json", ".html"]
    assert {Path(line) for line in lines} == _files(tmp_path)


def test_a_series_prints_every_file_it_wrote_once(quiet, tmp_path):
    numbers = tmp_path / "numbers" / "n.json"
    code, lines, err = quiet(None, "--dry-run", "--repeat", "3", "--replay", "--json", str(numbers))
    assert (code, err) == (0, "")
    assert len(lines) == 3 * 3 + 2
    assert {Path(line) for line in lines} == _files(tmp_path)
    assert Path(lines[-2]).name == "spread.html" and Path(lines[-1]) == numbers


def test_a_paid_series_still_asks_and_the_question_with_the_cost_is_on_stderr(quiet, tmp_path):
    fake = Scripted()
    code, lines, err = quiet(fake, "--repeat", "2", answer="n\n")
    assert (code, lines, fake.calls) == (0, [], 0)
    assert err.index(f"= {2 * PER_RUN} calls") < err.index("Continue?")
    code, lines, err = quiet(fake, "--repeat", "2", answer="y\n")
    assert code == 0 and "Continue?" in err
    assert len(lines) == 2 * 2 + 1 and {Path(line) for line in lines} == _files(tmp_path)


def test_without_an_answer_a_paid_series_makes_no_call(quiet):
    fake = Scripted()
    code, lines, _ = quiet(fake, "--repeat", "2")  # stdin is empty, as in a script that forgot --yes
    assert (code, lines, fake.calls) == (1, [], 0)


def test_yes_leaves_nothing_to_say(quiet):
    code, lines, err = quiet(Scripted(), "--repeat", "2", "--yes")
    assert (code, len(lines), err) == (0, 5, "")


@pytest.mark.parametrize("stream, said", [
    ([], "API Error: RuntimeError: quota"), (["--no-stream"], "did not finish (RuntimeError: quota"),
])
def test_a_series_that_fails_lists_the_finished_files_and_the_error(quiet, tmp_path, stream, said):
    fake = Scripted(fail_at=2 * PER_RUN + 1, error=RuntimeError("quota"))
    code, lines, err = quiet(fake, "--repeat", "3", "--yes", *stream)
    assert code == 1 and said in err and "run 3 of 3 did not finish" in err
    assert len(lines) == 2 * 2 + 1 and {Path(line) for line in lines} == _files(tmp_path)


def test_a_single_debate_that_fails_prints_no_path(quiet, tmp_path):
    code, lines, err = quiet(Scripted(fail_at=2, error=RuntimeError("quota")))
    assert (code, lines) == (1, []) and "API Error: RuntimeError: quota" in err
    assert not _files(tmp_path)


@pytest.mark.parametrize("args, said", [
    (["--preset", "no_such_panel"], "no_such_panel"),
    (["--format", "court", "--preset", "neutral"], "not both"),
    (["--rounds", "1"], "at least 2"),
    (["--json", "n.json"], "--json needs --repeat"),
])
def test_a_wrong_option_is_said_on_stderr(quiet, args, said):
    code, lines, err = quiet(None, "--dry-run", *args)
    assert (code, lines) == (1, []) and said in err


def test_the_terminal_is_back_afterwards(quiet, capsys):
    before = renderer.console
    quiet(None, "--dry-run")
    quiet(None, "--dry-run", "--rounds", "1")
    assert renderer.console is before
    renderer.print_saved("a.md")
    renderer.alert("careful")
    out, err = capsys.readouterr()
    assert "Report saved: a.md" in out and "careful" in out and err == ""


def test_a_real_process_can_be_piped(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    done = subprocess.run(
        [sys.executable, "-m", "agora", "run", "--topic", "Sind Übergänge gut?", "--agents", "2", "--rounds", "2",
         "--dry-run", "--quiet", "--output", str(tmp_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120,
    )
    assert (done.returncode, done.stderr) == (0, b"")
    paths = [Path(line) for line in done.stdout.decode("utf-8").splitlines()]
    assert "Übergänge" in paths[0].name or "übergänge" in paths[0].name
    assert set(paths) == _files(tmp_path)
