"""The terminal consensus meter must show the same numbers as the saved report."""

from __future__ import annotations

import io

import pytest
from click.testing import CliRunner
from rich.console import Console

from agora import renderer
from agora.cli import cli
from agora.providers.base import LLMProvider


def _meter(monkeypatch, score, history=None):
    out = io.StringIO()
    monkeypatch.setattr(renderer, "console", Console(file=out, width=120, color_system=None))
    renderer.print_consensus_meter(score, len(history or [score]), history)
    return out.getvalue()


def test_meter_rounds_like_the_report(monkeypatch):
    # the report writes f"{0.466:.0%}" == "47%"; truncation would print 46%
    text = _meter(monkeypatch, 0.466, [0.30, 0.466])
    assert " 47% — Mixed Positions" in text
    assert "[30% 47%]" in text


def test_meter_band_and_bar_follow_the_rounded_percent(monkeypatch):
    # 0.799 rounds to 80%: the label and the bar must agree with the printed number
    text = _meter(monkeypatch, 0.799)
    assert "█" * 40 + "░" * 10 + " 80% — High Consensus" in text


def test_a_moderator_text_with_square_brackets_is_printed_in_full(monkeypatch):
    # rich reads "[source: ...]" as a style tag and drops it; "[/b]" without an opening tag even raises
    out = io.StringIO()
    monkeypatch.setattr(renderer, "console", Console(file=out, width=120, color_system=None))
    renderer.print_moderator_intervention("Ana, where is [source: City budget] from? [/b]", 2)
    assert "Ana, where is [source: City budget] from? [/b]" in out.getvalue()


@pytest.mark.parametrize("message", ["limit [requests] reached", "unexpected [/b] in the reply"])
def test_an_error_with_square_brackets_is_shown_as_it_is(monkeypatch, tmp_path, message):
    class Failing(LLMProvider):
        display_name = "failing"

        def complete(self, system, messages, max_tokens=1024):
            raise RuntimeError(message)

        def stream(self, system, messages, max_tokens=1024):
            raise RuntimeError(message)
            yield

    monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: Failing()))
    result = CliRunner().invoke(cli, ["run", "--topic", "Ban cars?", "--output", str(tmp_path)])
    assert result.exit_code == 1
    assert f"API Error: RuntimeError: {message}" in " ".join(result.output.split())


def test_a_wrong_name_with_square_brackets_is_shown_as_it_is():
    result = CliRunner().invoke(cli, ["run", "--topic", "Ban cars?", "--dry-run", "--preset", "no[/b]"])
    assert result.exit_code == 1 and "no[/b]" in result.output
