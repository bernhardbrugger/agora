"""An output that cannot be written ends with a message that names it, not with a traceback."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from test_spread import FOR, _debate, _save

from agora.cli import cli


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
