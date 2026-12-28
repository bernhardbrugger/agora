"""`--ask-sources`: the moderator asks about unsupported claims, the scorecard says what came back."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from click.testing import CliRunner

from agora.claims import MAX_PER_SPEAKER, request_text, source_requests
from agora.cli import cli
from agora.compare import render_comparison
from agora.providers.base import LLMProvider
from agora.repeat import model_calls
from agora.replay import render_replay
from agora.scorecard import build_scorecard, claim_answer, scorecard_markdown, unsupported_claims
from agora.spread import build_spread

SCHEMA = json.loads((Path(__file__).parent.parent / "docs" / "transcript.schema.json").read_text(encoding="utf-8"))
ASKED = "These claims from the last round came without a source:"


class Panel(LLMProvider):
    """Speaks the lines of ``speeches[(name, round)]`` and keeps every prompt."""

    display_name = "scripted"

    def __init__(self, speeches, intervention="NONE"):
        self.speeches, self.intervention = speeches, intervention
        self.prompts: dict[tuple[str, int], str] = {}
        self.calls = 0

    def complete(self, system, messages, max_tokens=1024):
        self.calls += 1
        if "Socratic" in system:
            return self.intervention
        if "debate analyst" in system:
            return "Synthesis."
        name = system.split("You are '", 1)[1].split("'", 1)[0]
        number = int(system.split("(Round ", 1)[1].split(" ", 1)[0])
        self.prompts[name, number] = messages[-1]["content"]
        return self.speeches.get((name, number), "Nothing to add.") + "\nPOSITION: I support it."

    def stream(self, system, messages, max_tokens=1024):
        yield self.complete(system, messages, max_tokens)


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr("agora.cli.load_dotenv", lambda *a, **k: None)

    def invoke(provider, *args, rounds=3):
        monkeypatch.setattr(LLMProvider, "resolve", staticmethod(lambda name, model=None: provider))
        out = tmp_path / str(len(list(tmp_path.iterdir())))
        result = CliRunner().invoke(cli, [
            "run", "--topic", "Ban cars?", "--agents", "Ana,Ben", "--rounds", str(rounds),
            "--no-stream", "--output", str(out), *args,
        ])
        assert result.exit_code == 0, result.output
        (path,) = out.glob("*.json")
        transcript = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.validate(transcript, SCHEMA)
        return transcript, path.with_suffix(".md").read_text(encoding="utf-8"), result.output

    return invoke


SPEECHES = {
    ("Ana", 1): "Traffic fell 40% in Ghent. Shops gained 12% [source: City report].",
    ("Ben", 1): "A study found the opposite. Costs rose 3 billion.",
    ("Ana", 2): "CLAIM C1: [source: Ghent mobility survey 2024]\nThe air is 20% cleaner.",
    ("Ben", 2): "CLAIM C2: withdrawn, I cannot name it\nMore on costs.",
    ("Ana", 3): "CLAIM C4: it is common knowledge\nDeaths fell 9%.",
}


def test_a_debate_asks_for_sources_and_the_scorecard_says_what_came_back(run):
    panel = Panel(SPEECHES)
    transcript, report, output = run(panel, "--ask-sources")

    assert "C1" not in panel.prompts["Ana", 1]
    for name in ("Ana", "Ben"):  # the whole panel hears it, the sourced claim is not asked about
        prompt = panel.prompts[name, 2]
        assert ASKED in prompt
        assert '- C1, Ana: "Traffic fell 40% in Ghent."' in prompt
        assert '- C2, Ben: "A study found the opposite."' in prompt
        assert '- C3, Ben: "Costs rose 3 billion."' in prompt
        assert "Shops gained" not in prompt.split(ASKED, 1)[1]
    third = panel.prompts["Ana", 3].split(ASKED, 1)[1]
    assert '- C4, Ana: "The air is 20% cleaner."' in third and "C1" not in third  # asked once, ids go on
    assert "[source: <publication, organisation or URL>]" in output  # not swallowed as terminal markup

    assert transcript["ask_sources"] is True
    assert [[q["id"] for q in r.get("source_requests", [])] for r in transcript["rounds"]] == [[], ["C1", "C2", "C3"], ["C4"]]
    results = build_scorecard(transcript)["source_requests"]
    assert [(q["id"], q["asked_in"], q["outcome"]) for q in results] == [
        ("C1", 2, "sourced"), ("C2", 2, "withdrawn"), ("C3", 2, "open"), ("C4", 3, "open"),
    ]
    section = report.split("### Source requests", 1)[1].split("###", 1)[0]
    assert "source of 4 claim(s): 1 got one, 1 withdrawn, 2 left open" in section
    assert "- **C1, Ana** (round 1): Traffic fell 40% in Ghent. **sourced**: [source: Ghent mobility survey 2024]" in section
    assert "- **C3, Ben** (round 1): Costs rose 3 billion. **open**\n" in section
    assert "Deaths fell 9%" not in section  # nobody can answer after the last round


def test_a_debate_without_claims_asks_nothing_and_says_so(run):
    panel = Panel({})
    transcript, report, output = run(panel, "--ask-sources")
    assert ASKED not in output and not any(ASKED in p for p in panel.prompts.values())
    assert transcript["ask_sources"] is True
    assert all("source_requests" not in r and r["moderator"] is None for r in transcript["rounds"])
    assert "no claim before the last round needed one" in report


def test_without_the_switch_nothing_changes(run):
    panel = Panel(SPEECHES)
    transcript, report, _ = run(panel)
    assert not any(ASKED in p for p in panel.prompts.values())
    assert "ask_sources" not in transcript and "Source requests" not in report
    assert "Source requests" not in render_replay(transcript)


@pytest.mark.parametrize("extra, interventions", [([], True), (["--no-interventions"], False)])
def test_asking_costs_no_model_call(run, extra, interventions):
    panel = Panel(SPEECHES)
    transcript, _, _ = run(panel, "--ask-sources", *extra)
    assert panel.calls == model_calls(2, 3, interventions)
    assert transcript["rounds"][1]["source_requests"]  # it did ask, also with --no-interventions


def test_the_request_follows_the_moderators_own_challenge(run):
    transcript, _, _ = run(Panel(SPEECHES, intervention="Who pays?"), "--ask-sources")
    assert transcript["rounds"][1]["moderator"].startswith("Who pays?\n\n" + ASKED)
    quiet, _, _ = run(Panel({}, intervention="Who pays?"), "--ask-sources")
    assert quiet["rounds"][1]["moderator"] == "Who pays?"


def test_at_most_three_claims_per_speaker_and_no_claim_twice():
    text = "Rent rose 1%. Rent rose 1%. Rent rose 2%. Rent rose 3%. Rent rose 4%."
    history = [{"round": 1, "agent": "Ana", "text": "Old: 7%."}] + [
        {"round": 2, "agent": name, "text": text} for name in ("Ana", "Ben")
    ]
    asked = source_requests(history, 3, first_number=5)
    assert MAX_PER_SPEAKER == 3
    assert [(q["id"], q["agent"], q["round"], q["text"]) for q in asked] == [
        (f"C{5 + i}", name, 2, f"Rent rose {n}%.")
        for i, (name, n) in enumerate((name, n) for name in ("Ana", "Ben") for n in (1, 2, 3))
    ]
    assert "CLAIM C5: withdrawn" in request_text(asked)


@pytest.mark.parametrize("line, outcome", [
    ("CLAIM C1: [source: City budget]", "sourced"),
    ("- **CLAIM C1:** The figure is from the budget [source: City budget].", "sourced"),
    ("claim c1: Withdrawn.", "withdrawn"),
    ("CLAIM C1: I withdraw this.", "withdrawn"),
    ("CLAIMS C2 and C1: withdrawn", "withdrawn"),
    ("CLAIM C1: withdrawn, not from [source: City budget]", "withdrawn"),
    ("CLAIM C1: not withdrawn, everybody knows it", "open"),
    ("CLAIM C1: [source: none]", "open"),
    ("CLAIM C1: [source: my own estimate]", "open"),
    ("CLAIM C1: [source: <publication, organisation or URL>]", "open"),
    ("CLAIM C1: [source: <https://example.org/budget>]", "sourced"),
    ("CLAIM C1: [source: None of Us Is Safe, 2021]", "sourced"),
    ("CLAIM C1:", "open"),
    ("CLAIM C11: [source: City budget]", "open"),
    ("CLAIM C2: [source: City budget]", "open"),
    ("I stand by it [source: City budget].", "open"),
    ("CLAIM C1: withdrawn\nCLAIM C1: [source: City budget]", "sourced"),
])
def test_what_counts_as_an_answer(line, outcome):
    assert claim_answer(f"Words before.\n{line}\nPOSITION: I support it.", "C1")[0] == outcome


def test_an_evidence_card_that_was_never_given_is_no_source():
    assert claim_answer("CLAIM C1: [source: E1]", "C1", ["E1", "E2"])[0] == "sourced"
    assert claim_answer("CLAIM C1: [source: E1, E7]", "C1", ["E1", "E2"])[0] == "open"
    assert claim_answer("CLAIM C1: [source: E7]", "C1")[0] == "sourced"  # no cards given: could be any name


def test_the_scorecard_knows_which_cards_were_given(run, tmp_path_factory):
    card = tmp_path_factory.mktemp("cards") / "notes.md"
    card.write_text("Trips are short.", encoding="utf-8")
    speeches = {("Ana", 1): "Traffic fell 40%. Costs fell 3%.",
                ("Ana", 2): "CLAIM C1: [source: E1]\nCLAIM C2: [source: E2]"}
    transcript, _, _ = run(Panel(speeches), "--ask-sources", "--evidence", str(card))
    assert [q["outcome"] for q in build_scorecard(transcript)["source_requests"]] == ["sourced", "open"]


def test_only_the_asked_speaker_can_answer(run):
    speeches = {("Ana", 1): "Traffic fell 40%.", ("Ben", 2): "CLAIM C1: [source: City report]"}
    transcript, _, _ = run(Panel(speeches), "--ask-sources")
    (result,) = build_scorecard(transcript)["source_requests"]
    assert (result["agent"], result["outcome"], result["answer"]) == ("Ana", "open", None)


def test_an_answer_line_is_neither_a_new_claim_nor_a_repeat():
    said = "CLAIM C1: a study found that 40% of all trips in the city are short"
    assert unsupported_claims(said) == []
    turn = {"agent": "Ana", "text": said, "position": None, "polarity": 0.0}
    card = build_scorecard({"agents": [], "rounds": [{"number": n, "turns": [turn]} for n in (1, 2)]})
    assert card["repeats"] == 0


def test_the_replay_page_links_each_answer_and_escapes_it(run):
    evil = "<script>alert(1)</script>"
    speeches = {("Ben", 1): f"Costs rose 3 billion {evil}.", ("Ben", 2): f"CLAIM C1: [source: {evil}]"}
    transcript, _, _ = run(Panel(speeches), "--ask-sources")
    page = render_replay(transcript)
    section = page.split("<h3>Source requests</h3>", 1)[1].split("<h3>", 1)[0]
    assert '<strong>C1, Ben</strong> (round 1): Costs rose 3 billion &lt;script&gt;' in section
    assert '<strong><a href="#r2-t1">sourced</a></strong>: [source: &lt;script&gt;' in section
    assert 'id="r2-t1"' in page and "<script" not in page


def test_compare_and_spread_name_the_switch_as_a_difference(run):
    plain, _, _ = run(Panel({}))
    asked, _, _ = run(Panel({}), "--ask-sources")
    page = render_comparison(plain, asked)
    row = page.split("Asked for sources", 1)[1].split("</tr>", 1)[0]
    assert ">no<" in row and ">yes<" in row
    assert "asked for sources" in json.dumps(build_spread([plain, asked]))
    assert "asked for sources" not in json.dumps(build_spread([plain, plain]))


def test_markdown_of_an_older_transcript_has_no_section():
    assert "Source requests" not in scorecard_markdown(build_scorecard({"agents": [], "rounds": []}))
