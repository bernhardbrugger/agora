"""Output sent to a file or pipe whose encoding has no emoji (Windows: cp1252) must not end a debate."""

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agora import cli

RUN = ["run", "--topic", "Ban cars?", "--preset", "investment_styles", "--rounds", "2", "--dry-run", "--no-stream"]


class _Stream(io.TextIOWrapper):
    def __init__(self, encoding, errors="strict", tty=False):
        super().__init__(io.BytesIO(), encoding=encoding, errors=errors)
        self._tty = tty

    def isatty(self):
        return self._tty

    def data(self):
        self.flush()
        return self.buffer.getvalue()


@pytest.fixture(autouse=True)
def _no_chosen_encoding(monkeypatch):
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)


def _main(monkeypatch, args, out):
    with monkeypatch.context() as patch, pytest.raises(SystemExit) as end:
        patch.setattr(sys, "stdout", out)
        patch.setattr(sys, "argv", ["agora", *args])
        cli.main()
    return end.value.code


def _series(monkeypatch, folder, runs=2):
    for _ in range(runs):
        assert _main(monkeypatch, [*RUN, "--output", str(folder)], _Stream("cp1252")) == 0
    return sorted(str(p) for p in Path(folder).glob("debate_*.json"))


def test_run_compare_and_spread_write_utf8_to_a_cp1252_file(monkeypatch, tmp_path):
    out = _Stream("cp1252")
    assert _main(monkeypatch, [*RUN, "--output", str(tmp_path / "a")], out) == 0
    assert "\N{MICROPHONE} Opening Statement" in out.data().decode("utf-8")

    files = _series(monkeypatch, tmp_path / "b")
    _series(monkeypatch, tmp_path / "c")
    for args in (["compare", *files], ["compare", str(tmp_path / "b"), str(tmp_path / "c")], ["spread", *files]):
        out = _Stream("cp1252")
        code = _main(monkeypatch, [*args, "--output", str(tmp_path / "page.html")], out)
        assert code == 0, (args, out.data())
        out.data().decode("utf-8")


def test_an_encoding_the_user_chose_is_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    out = _Stream("cp1252")
    assert _main(monkeypatch, [*RUN, "--output", str(tmp_path)], out) == 0
    assert out.encoding == "cp1252"
    assert "? Opening Statement" in out.data().decode("cp1252")


@pytest.mark.parametrize(
    "stream, encoding, errors",
    [
        (_Stream("cp1252", tty=True), "cp1252", "replace"),
        (_Stream("cp1252", errors="backslashreplace", tty=True), "cp1252", "backslashreplace"),
        (_Stream("utf-8"), "utf-8", "strict"),
    ],
)
def test_terminals_and_utf8_keep_their_encoding(monkeypatch, stream, encoding, errors):
    monkeypatch.setattr(sys, "stdout", stream)
    cli._make_output_encodable()
    assert (stream.encoding, stream.errors) == (encoding, errors)


def test_a_replaced_stdout_without_reconfigure_is_left_alone(monkeypatch):
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    cli._make_output_encodable()


def test_a_real_process_redirected_to_a_file(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    with open(tmp_path / "out.txt", "wb") as out:
        done = subprocess.run(
            [sys.executable, "-m", "agora", *RUN, "--output", str(tmp_path)],
            stdout=out, stderr=subprocess.PIPE, env=env, timeout=120,
        )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert "\N{MICROPHONE} Opening Statement" in (tmp_path / "out.txt").read_bytes().decode("utf-8")
