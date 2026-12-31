"""An output that cannot be written ends with a message that names it, not with a traceback."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from test_repeat import Scripted
from test_spread import FOR, _debate, _save

from agora.cli import cli
from agora.debate import check_output_dir
from agora.providers.base import LLMProvider
from agora.repeat import model_calls, repeat_folder


@pytest.fixture
def transcripts(tmp_path):
    for side in "ab":
        (tmp_path / side).mkdir()
    debates = [_debate([{"Bull": FOR}], [0.5])] * 2
    return [_save(tmp_path / side, debates) for side in "ab"]


@pytest.mark.parametrize("command, target", [
    *((command, target) for command in ("replay", "compare", "compare folders", "spread")
      for target in ("taken/page.html", "folder")),  # the parent is a file; the page is a folder
    ("gallery", "taken"),
])
def test_an_output_that_cannot_be_written_is_said(tmp_path, transcripts, command, target):
    (tmp_path / "taken").write_text("mine", encoding="utf-8")
    (tmp_path / "folder").mkdir()
    a, b = transcripts
    inputs = {
        "replay": a[:1], "compare": [a[0], b[0]], "spread": a, "gallery": [],
        "compare folders": [str(Path(a[0]).parent), str(Path(b[0]).parent)],
    }[command]
    result = CliRunner().invoke(cli, [command.split()[0], *inputs, "-o", str(tmp_path / target)])
    assert result.exit_code == 1 and isinstance(result.exception, SystemExit)
    said = "".join(result.output.split())  # long paths are wrapped
    assert said.startswith("Error:") and target.split("/")[0] in said
    assert (tmp_path / "taken").read_text(encoding="utf-8") == "mine"


class TakesThePlace(Scripted):
    """While the debates run, something else puts a folder where the numbers should go."""

    def __init__(self, target: Path, **more):
        super().__init__(**more)
        self.target = target

    def complete(self, *args, **kwargs):
        self.target.mkdir(exist_ok=True)
        return super().complete(*args, **kwargs)


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
@pytest.mark.parametrize("command, result_line", [
    ("spread", "Bull: for 2"), ("compare", "Final consensus:"),
    ("run", "The Analyst: for 2"), ("run that stops early", "The Analyst: for 2"),
])
def test_a_finished_page_is_named_when_only_the_numbers_fail(
    tmp_path, transcripts, monkeypatch, capsys, command, result_line, quiet
):
    (tmp_path / "taken").write_text("mine", encoding="utf-8")
    page, numbers = tmp_path / "out" / "page.html", tmp_path / "taken" / "n.json"
    a, b = transcripts
    if command.startswith("run"):
        numbers = tmp_path / "n.json"
        fake = TakesThePlace(numbers, fail_at=2 * model_calls(2, 2) + 1 if "stops" in command else None)
        monkeypatch.setattr("agora.cli.load_dotenv", lambda *args, **kwargs: None)
        monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: fake))
        args = ["run", "--topic", "T", "--agents", "2", "--rounds", "2", "--yes", "--no-stream",
                "--repeat", "3" if "stops" in command else "2", "--output", str(tmp_path / "out")]
    elif command == "spread":
        args = ["spread", *a, "-o", str(page)]
    else:
        args = ["compare", str(Path(a[0]).parent), str(Path(b[0]).parent), "-o", str(page)]
    with pytest.raises(SystemExit) as end:
        cli([*args, "--json", str(numbers), *quiet])
    out, err = capsys.readouterr()
    assert end.value.code == 1
    if command.startswith("run"):
        [page] = (tmp_path / "out").glob("*/spread.html")
    assert "<html" in page.read_text(encoding="utf-8")
    if quiet:
        assert Path(out.splitlines()[-1]) == page  # the last finished file; the numbers are not listed
        assert "the page is written, but not the numbers" in " ".join(err.split())
    else:
        said = "".join(out.split())  # long paths are wrapped
        assert result_line.replace(" ", "") in said and "Numberssaved" not in said
        assert said.index("".join(str(page).split())) < said.index("thepageiswritten,butnotthenumbers")
    assert (tmp_path / "taken").read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("more", [[], ["--repeat", "2"], ["--quiet"]])
@pytest.mark.parametrize("where", ["taken", "taken/reports"])  # the folder is a file; a folder above it is
def test_a_report_folder_that_cannot_be_written_is_said_before_the_first_call(
    tmp_path, monkeypatch, capsys, where, more
):
    (tmp_path / "taken").write_text("mine", encoding="utf-8")
    fake = Scripted()
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: fake))
    with pytest.raises(SystemExit) as end:
        cli(["run", "--topic", "T", "--agents", "2", "--rounds", "2", "--yes", "--output", str(tmp_path / where), *more])
    out, err = capsys.readouterr()
    assert (end.value.code, fake.calls) == (1, 0)
    assert "cannot write to the folder" in " ".join((err if "--quiet" in more else out).split())
    assert [p.name for p in tmp_path.iterdir()] == ["taken"]
    assert (tmp_path / "taken").read_text(encoding="utf-8") == "mine"


def test_a_folder_that_takes_no_files_is_found_and_a_good_one_stays_empty(tmp_path, monkeypatch):
    check_output_dir(tmp_path / "new" / "reports")
    assert not list((tmp_path / "new" / "reports").iterdir())

    def refuse(**kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr("agora.debate.tempfile.TemporaryFile", refuse)
    with pytest.raises(OSError, match="cannot write to the folder .*read-only"):
        check_output_dir(tmp_path)


def test_a_series_in_a_place_that_is_a_file_is_an_error_not_an_endless_search(tmp_path, monkeypatch):
    (tmp_path / "taken").write_text("mine", encoding="utf-8")
    tries, mkdir = [], Path.mkdir

    def counted(self, *args, **kwargs):
        tries.append(self)
        assert len(tries) < 20, "looks for a free name for ever"
        return mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", counted)
    with pytest.raises(OSError):
        repeat_folder(tmp_path / "taken", "T")
